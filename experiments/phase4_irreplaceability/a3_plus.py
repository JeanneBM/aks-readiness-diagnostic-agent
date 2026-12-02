"""A3+: A3 after one maintenance round on the phase-4 development sample.

Changes against A3, all generic rather than tied to sample wording:

- component status tokens (``redis=ok``, ``"db": "UP"``, ``postgres: healthy``) mark that
  component healthy and are removed before dependency nouns are matched, so a readiness
  summary that fails on an internal check is not blamed on the dependencies it lists as ok;
- negative status tokens on a dependency key (``postgres=down``, ``db.status=DOWN``) and
  failure lists naming a dependency (``failed=redis``) count as dependency failures;
- per-dependency recovery: a failure line is ignored when every dependency it names is
  later reported healthy (reconnected, ``pool ready``, ``=ok``) and never fails again;
- more failure wording (authentication, pool exhaustion, TLS, circuit breaker, Polish
  ``przekroczy...`` stems) and a few more listener phrases;
- path fallback: when no route is declared, an access log that serves a differently named
  readiness route while the probe path gets 404 supports a path mismatch.

Original A3 description follows.

A3: the strongest cheap script written before any phase-4 case existed.

A3 reads no labels, case IDs, model outputs or phase-4 cases. Besides a diagnosis it
returns an abstention reason, so a cascade can send only evidence the script could
not read to a model:

- ``unrecognized``: a probe failure and logs exist, but no relevant fact was extracted;
- ``no_supported_cause``: relevant facts were extracted and they support no cause;
- ``contradictory``: Ready=True next to failures, or several supported causes;
- ``missing``: required evidence is absent or ambiguous by construction.

Kubernetes-side parsing (``kube_facts``) is shared with the deterministic guard.
"""
import json
import re
import unicodedata

from readiness_agent.models import Diagnosis, RECOMMENDATIONS

VERSION = "A3+"
UNCERTAINTY = ("Explicit keyword and pattern rules only; logs are untrusted and may be stale. "
               "No action is authorized.")

TIMESTAMP = re.compile(r"^\s*\d{4}-\d\d-\d\d[T ][\d:.,]+(?:Z|[+-]\d\d:?\d\d)?\s+")
EXTRA = str.maketrans({"ł": "l", "Ł": "l", "ß": "ss", "ø": "o", "Ø": "o", "đ": "d", "ı": "i"})


def fold(text):
    """Lower-case and strip diacritics so keyword lists can stay ASCII."""
    text = unicodedata.normalize("NFKD", text.translate(EXTRA))
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def kw(*words):
    """Keyword matcher with a word-start boundary; a trailing '!' also requires a word end."""
    parts = [re.escape(w[:-1]) + r"(?![a-z0-9])" if w.endswith("!") else re.escape(w) for w in words]
    return re.compile(r"(?<![a-z0-9])(?:" + "|".join(parts) + ")")


# ---------------------------------------------------------------- Kubernetes side

def ready_state(bundle):
    states = set()
    for o in bundle.observations:
        if o.kind == "pod_status":
            m = re.search(r"\bready\s*[=:]\s*(true|false|unknown)\b", fold(o.text))
            states.add(m[1].capitalize() if m else "Unknown")
    if not states:
        return None
    return states.pop() if len(states) == 1 else "Unknown"


def failure_kind(text):
    t = fold(text)
    return {"refused": "connection refused" in t or "econnrefused" in t,
            "codes": {int(c) for c in re.findall(r"status\s*code\s*[:=]?\s*(\d{3})\b", t)},
            "timeout": bool(re.search(r"deadline exceeded|timeout|timed out", t))}


def probe_config(bundle):
    configs = []
    for o in bundle.observations:
        if o.kind != "probe_config":
            continue
        try:
            value = json.loads(o.text)
        except ValueError:
            continue
        if (isinstance(value, dict) and type(value.get("port")) is int
                and isinstance(value.get("path"), str)
                and str(value.get("scheme", "HTTP")).upper() == "HTTP"):
            configs.append((o, value))
    return configs[0] if len(configs) == 1 else (None, None)


def kube_facts(bundle):
    config, value = probe_config(bundle)
    return {"ready": ready_state(bundle), "config": config, "probe": value,
            "failures": [(o, failure_kind(o.text)) for o in bundle.observations if o.kind == "probe_result"],
            "logs": [o for o in bundle.observations if o.kind == "app_log"],
            "container_scope": any(o.id == "container-scope" for o in bundle.observations)}


# ---------------------------------------------------------------- log normalisation

def flatten(value, prefix=""):
    if isinstance(value, dict):
        return " ".join(flatten(v, f"{prefix}{k}.") for k, v in value.items())
    if isinstance(value, list):
        return " ".join(flatten(v, prefix) for v in value)
    return f"{prefix[:-1]}={value}" if prefix else str(value)


def lines(text):
    """Yield (line without kubectl timestamp, folded searchable text); JSON is flattened."""
    for raw in text.splitlines():
        line = TIMESTAMP.sub("", raw, count=1).strip()
        if not line:
            continue
        searchable = line
        start = line.find("{")
        if start != -1:
            try:
                record = json.loads(line[start:])
            except (ValueError, RecursionError):
                record = None
            if isinstance(record, (dict, list)):
                searchable = line[:start] + " " + flatten(record)
        yield line, fold(searchable)


ACCESS_LOG = re.compile(
    r'\b(?:get|head|post|put|options|delete|patch)\]?\s+/\S*\s*(?:http/[\d.]+"?)?\s*'
    r'(?:->|=>|→|-|:|\||status[=:]?)?\s*"?\s*[1-5]\d\d\b(?!\s*(?:ms|s\b|sec|bytes?|kb|mb))'
    r'|"\s*[1-5]\d\d\s+\d+'
    r'|\bstatus(?:_?code)?[=:]\s*\d{3}\b.*\b(?:path|uri|url|route)[=:]'
    r'|\b(?:path|uri|url|route)[=:]\s*\S+.*\bstatus(?:_?code)?[=:]\s*\d{3}\b'
    r'|\bmethod[=:]\s*(?:get|head)\b.*\b[1-5]\d\d\b')
NOT_FOUND = re.compile(
    r'\bnot found\b|\bcannot get\b|\bno route (?:for|matches|found)\b|\bunknown route\b|\bno handler\b'
    r'|nie znaleziono|nicht gefunden|no encontrad|introuvable|nao encontrad|non trovat|niet gevonden')


# ---------------------------------------------------------------- listeners

LISTEN_VERB = kw(
    "listening", "listen on", "listen at", "listens on", "listener", "bound to", "binding to",
    "bind address", "serving http", "serving on", "serve on", "started on", "running on", "running at",
    "server running", "server started", "server is running", "server up", "server ready",
    "accepting connections", "available at", "available on", "responding at", "launched from",
    "launched on", "http server", "https server", "started server", "starting server", "starting http",
    "starting development server", "server at", "started serverconnector", "starting service",
    "now listening", "web server", "app listening", "api listening",
    "bound on", "binding on", "serving at", "started at", "http listener", "listen address",
    "accepting requests on", "accepting connections on", "exposed on", "open on port",
    "nasluch", "uruchomion", "wystartowal", "serwer dziala", "serwer uruchom", "dziala na porcie",
    "startuje na porcie", "dostepny pod", "dostepna pod", "dostepne pod", "slucha na",
    "lauscht", "hort auf", "horen auf", "gestartet", "lauft auf", "erreichbar unter", "gebunden an",
    "wartet auf verbindungen", "escuchando", "escucha en", "iniciado en", "arrancado en",
    "corriendo en", "servidor en", "disponible en", "ouvindo", "escutando", "rodando em",
    "rodando na", "in ascolto", "avviato su", "ecoute", "en ecoute", "demarre sur", "lance sur",
    "disponible sur", "luistert", "gestart op", "draait op", "nasloucha", "spusten na", "bezi na",
    "слуха", "слуша", "запущен")
LISTEN_FIELD = kw("port=", "port:", "addr=", "address=", "listen=", "listen_addr", "listen_address",
                  "bind=", "bind_address", "http_port", "server.port", "http.port")
OUTBOUND = kw("connect to", "connecting to", "connected to", "dial", "upstream", "proxy to",
              "forwarding to", "polaczenie z", "laczenie z", "verbindung zu", "conectando a",
              "connexion a", "jdbc:", "postgres://", "postgresql://", "mysql://", "redis://",
              "amqp://", "mongodb://", "kafka://")
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
PORT_PATTERNS = (
    re.compile(r"(?:\bport|porcie|portu|porta|puerto|poort|porte|порт\w*)(?:\(s\))?s?\s*(?:number\s*)?[:=#]?\s*(\d{2,5})\b(?![.:\d])"),
    re.compile(r"(?:https?|tcp|grpc|h2c?|wss?)://(\[[0-9a-f:]*\]|[^\s/'\",;:\]]+):(\d{2,5})\b"),
    re.compile(r"(?:(?<=[\s=(\"'{,\[@])|^)(\[[0-9a-f:]*\]|(?:\d{1,3}\.){3}\d{1,3}|localhost|::|\*|[a-z][\w-]*(?:\.[a-z][\w-]*)*)?:(\d{2,5})(?![\d:.])"),
    re.compile(r"\b(?:on|at|na|auf|en|sur|em|su|op):?\s+(\d{2,5})\b(?![.:\d])(?!\s*(?:ms|s\b|sec|%|worker|thread|core|cpu|byte|kb|mb|gb))"),
)


def listeners(text):
    """Return {port: loopback_only} for lines that describe a listening socket."""
    found = {}
    for _, t in lines(text):
        verb, field = LISTEN_VERB.search(t), LISTEN_FIELD.search(t)
        if not (verb or field) or OUTBOUND.search(t):
            continue
        if not verb and dependency_mentioned(t):
            continue
        for pattern in PORT_PATTERNS:
            for m in pattern.finditer(t):
                groups = m.groups()
                port, host = int(groups[-1]), (groups[0] if len(groups) == 2 else None)
                if not 0 < port < 65536:
                    continue
                loopback = bool(host) and host.strip("[]") in LOOPBACK
                found[port] = found.get(port, True) and loopback
    return found


# ---------------------------------------------------------------- routes

REGISTER = kw(
    "register", "mapped", "mount", "route", "endpoint", "exposing", "exposed", "path", "handler",
    "readiness", "probe", "health check at", "healthcheck at", "serving", "available at", "url",
    "zarejestr", "sciezk", "trasa", "trasy", "punkt", "registriert", "endpunkt", "pfad", "registrad",
    "ruta", "rutas", "enregistr", "chemin", "rota", "caminho", "percorso", "registrat", "pad!", "cesta")
READY_WORDS = kw("ready", "readiness", "health", "healthz", "readyz", "healthcheck", "gotow", "bereit",
                 "disponibil", "preparacion", "prontid", "pronto", "listo", "zdravi")
TABLE_WORDS = kw("routes", "route table", "mounted", "trasy", "endpoints", "rutas", "routen")
PATH = re.compile(r"(?<![\w.:/\-])(/[a-z0-9_\-.~/{}:@]*)")


def norm_path(path):
    return path.rstrip(".,;:)'\"]}").rstrip("/") or "/"


def routes(text):
    """Return (readiness routes, complete route tables) declared in startup-style lines."""
    ready, tables = set(), []
    for _, t in lines(text):
        words = PATH.sub(" ", t)  # a path such as /readiness must not count as a declaration word
        if ACCESS_LOG.search(t) or NOT_FOUND.search(t) or not REGISTER.search(words):
            continue
        paths = [norm_path(p) for p in PATH.findall(t) if len(p) > 1 and not p.startswith("//")]
        paths = [p for p in paths if not re.fullmatch(r"/[\d.]+", p)
                 and not re.search(r"\.(?:log|ya?ml|json|conf|toml|ini|py|go|js|ts|java|rb|sock|pid)$", p)]
        if not paths:
            continue
        named = [p for p in paths if READY_WORDS.search(p)]
        if named:
            ready.update(named)
        elif len(paths) == 1 and READY_WORDS.search(words):
            ready.add(paths[0])
        if len(paths) >= 2 and TABLE_WORDS.search(t):
            tables.append(set(paths))
    return ready, tables


ACCESS_ENTRY = (
    re.compile(r'\b(?:get|head|post|put|options|delete|patch)\]?\s+(/[^\s?"]*)\S*\s*(?:http/[\d.]+"?)?\s*'
               r'(?:->|=>|→|-|:|\||status[=:]?)?\s*"?\s*([1-5]\d\d)\b'),
    re.compile(r'\b(?:path|uri|url|route)[=:]\s*"?(/[^\s?",]*)\S*.*?\bstatus(?:_?code)?[=:]\s*"?(\d{3})\b'),
)
READY_ONLY = kw("ready", "readiness", "readyz", "gotow", "bereit", "listo", "pronto")


def served_routes(text):
    """Return {path: set of HTTP statuses} seen in access-log lines."""
    seen = {}
    for _, t in lines(text):
        for pattern in ACCESS_ENTRY:
            for m in pattern.finditer(t):
                seen.setdefault(norm_path(m[1]), set()).add(int(m[2]))
    return seen


# ---------------------------------------------------------------- dependencies

SPECIFIC_DEPENDENCY = kw(
    "database", "datastore", "db!", "dbs!", "jdbc", "postgres", "psql!", "mysql", "mariadb", "mongo",
    "redis", "memcache", "valkey", "kafka", "rabbit", "amqp", "nats!", "pulsar", "sqs!", "pubsub",
    "kinesis", "event hub", "eventhub", "service bus", "servicebus", "elasticsearch", "opensearch",
    "solr", "cassandra", "scylla", "couchbase", "couchdb", "dynamo", "cosmos", "mssql", "sql server",
    "sqlserver", "oracle", "clickhouse", "influx", "neo4j", "etcd", "consul", "zookeeper", "vault",
    "keycloak", "ldap", "smtp", "s3!", "minio", "broker", "queue", "connection pool",
    "dependency check", "dependency_check", "dependency=", "dependency:", "readiness dependency",
    "baza", "bazy", "bazie", "baze", "kolejk", "datenbank", "warteschlange", "base de datos",
    "cola!", "base de donnees", "file d'attente", "banco de dados", "fila!", "banca dati", "coda!",
    "wachtrij", "databaze", "fronta", "баз")
GENERIC_DEPENDENCY = kw(
    "service", "services", "serwis", "uslug", "dienst", "servicio", "servico", "servizio", "sluzb",
    "api!", "svc!", "upstream", "downstream", "dependency", "dependencies", "zaleznosc", "abhangigkeit",
    "dependencia", "dependance", "dipendenza", "afhankelijkheid", "zavislost", "backend", "grpc",
    "auth", "oauth", "identity", "idp!", "sso!", "token service", "storage", "blob", "bucket", "cache",
    "mail", "сервіс", "сервис")
NAMED_DEPENDENCY = re.compile(r"\b[a-z][\w-]*-(?:db|svc|service|api|cache|queue|broker|store)\b")
HOST_PORT = re.compile(r"(?<![\w/.-])([a-z][\w-]*(?:\.[a-z][\w-]*)*):(\d{2,5})\b")
CODE_FILE = re.compile(r"\.(?:py|go|js|ts|java|rb|kt|cs|php|rs|exs?|scala|cpp|c|h)$")
STRONG_FAIL = kw(
    "unavailable", "not available", "unreachable", "not reachable", "cannot reach", "can't reach",
    "could not reach", "unable to reach", "refused", "econnrefused", "etimedout", "enotfound",
    "ehostunreach", "econnreset", "no route to host", "name or service not known", "name resolution",
    "unknownhost", "connectexception", "sockettimeout", "connection reset", "connection closed",
    "connection timed out", "timed out", "timeout exceeded", "timeout expired", "timeout error",
    "timeoutexception", "timeouterror", "deadline exceeded", "i/o timeout", "cannot connect",
    "can't connect", "could not connect", "couldn't connect", "unable to connect", "failed to connect",
    "connection failed", "connection error", "is down", "went down", "not responding", "no response",
    "did not respond", "didn't respond", "unhealthy", "offline", "out of service", "no healthy upstream",
    "connection lost", "lost connection", "disconnected", "not connected",
    "authentication failed", "authenticationerror", "auth failed", "invalid password",
    "password authentication failed", "wrongpass", "noauth", "pool exhausted", "pool timeout",
    "no available connection", "too many connections", "handshake failed", "certificate verify failed",
    "circuit open", "circuit breaker open", "breaker open", "anmeldung fehlgeschlagen",
    "niedostepn", "nieosiagaln", "nie odpowiada", "nie odpowiedzial", "brak odpowiedzi",
    "brak polaczenia", "nie mozna polaczyc", "nie udalo sie polaczyc", "nie mozna nawiazac",
    "polaczenie odrzucone", "odmowa polaczenia", "przekroczono czas", "lezy!", "padl!", "padla!",
    "nie dziala", "utracono polaczenie", "zerwane polaczenie", "rozlaczon",
    "nicht erreichbar", "nicht verfugbar", "keine verbindung", "verbindung fehlgeschlagen",
    "verbindung abgelehnt", "verbindung verweigert", "zeituberschreitung", "antwortet nicht",
    "keine antwort", "ausgefallen", "nicht ansprechbar", "verbindung verloren", "getrennt",
    "no disponible", "inaccesible", "no responde", "sin respuesta", "no se pudo conectar",
    "no se puede conectar", "conexion rechazada", "tiempo de espera agotado", "caido", "caida",
    "desconectado", "indisponible", "injoignable", "inaccessible", "ne repond pas", "aucune reponse",
    "impossible de se connecter", "impossible de joindre", "connexion refusee", "delai d'attente depasse",
    "hors service", "en panne", "deconnecte", "indisponivel", "inacessivel", "nao responde",
    "sem resposta", "nao foi possivel conectar", "conexao recusada", "fora do ar", "non disponibile",
    "irraggiungibile", "non risponde", "impossibile connettersi", "connessione rifiutata",
    "non raggiungibile", "disconnesso", "niet bereikbaar", "niet beschikbaar", "onbereikbaar",
    "reageert niet", "verbinding geweigerd", "verbinding mislukt", "nedostupn", "nelze se pripojit",
    "neodpovida", "spojeni odmitnuto", "недоступ", "не відповідає", "не отвечает", "не вдалося підключ",
    "не удалось подключ")
NETWORK_FAIL = kw(
    "connection refused", "refused connection", "econnrefused", "etimedout", "enotfound", "ehostunreach",
    "econnreset", "no route to host", "name or service not known", "name resolution", "unknownhost",
    "connectexception", "sockettimeout", "connection reset", "connection timed out", "connect timeout",
    "cannot connect", "can't connect", "could not connect", "couldn't connect", "unable to connect",
    "failed to connect", "connection failed", "connection error", "connection lost", "lost connection",
    "dial tcp", "i/o timeout", "host not found", "no such host", "getaddrinfo",
    "nie mozna polaczyc", "nie udalo sie polaczyc", "brak polaczenia", "polaczenie odrzucone",
    "odmowa polaczenia", "utracono polaczenie", "zerwane polaczenie", "keine verbindung",
    "verbindung fehlgeschlagen", "verbindung abgelehnt", "verbindung verweigert", "verbindung verloren",
    "no se pudo conectar", "no se puede conectar", "conexion rechazada", "impossible de se connecter",
    "connexion refusee", "nao foi possivel conectar", "conexao recusada", "impossibile connettersi",
    "connessione rifiutata", "verbinding geweigerd", "verbinding mislukt", "nelze se pripojit",
    "spojeni odmitnuto", "не вдалося підключ", "не удалось подключ")
UPSTREAM_STATUS = re.compile(r"\b(?:http|status|code|returned|responded(?: with)?|got)[\s:=]*5\d\d\b"
                             r"|bad gateway|gateway timeout|service unavailable")
CHECK_CONTEXT = kw("readiness", "ready", "health check", "healthcheck", "health-check", "check failed",
                   "dependency", "probe", "gotow", "bereit", "disponib", "kontrola", "sprawdz", "prufung")
WEAK_FAIL = kw(
    "failed", "failure", "fail!", "fails!", "error", "errors", "err=", "exception", "cannot", "unable",
    "blad", "bledu", "niepowodz", "nie udalo", "fehler", "fehlgeschlagen", "fallo", "fallid", "erreur",
    "echec", "erro!", "falha", "errore", "fallit", "fout!", "mislukt", "chyba", "selhal", "помилк", "ошибк",
    # need a specific dependency noun on the same line (they also describe inbound requests)
    "exceeded", "przekroczy", "uberschritten", "excedid", "depasse", "unauthorized", "access denied",
    "permission denied", "uwierzytelni", "odmowa dostepu", "zugriff verweigert", "rejected", "odrzuc",
    "abgelehnt", "rechaz", "refuse", "nieudan", "nieudal")
RECOVERY = kw(
    "connected to", "connection established", "successfully connected", "reconnected", "recovered",
    "restored", "back online", "is healthy", "is up!", "available again", "connection ok",
    "polaczono", "nawiazano polaczenie", "przywrocono", "verbunden mit", "wiederhergestellt",
    "conectado a", "conexion establecida", "connecte a", "connexion etablie", "ligado a", "connesso a",
    "verbonden met", "pripojeno")
INTERNAL = kw(
    "warm", "migration", "migrating", "migrate", "maintenance", "draining", "drain", "shutting down",
    "shutdown", "graceful", "initializ", "initialis", "bootstrapp", "still starting", "startup in progress",
    "not yet initialized", "loading", "preload", "rebuild", "reindex", "index build", "local cache",
    "in-memory", "in memory", "feature flag", "disabled by", "manually", "read-only mode",
    "readonly mode", "rozgrzew", "migracj", "konserwac", "wylacz", "inicjaliz", "ladowani", "przebudow",
    "tryb serwis", "wartung", "aufwarm", "vorwarm", "initialisier", "migrier", "migracion",
    "mantenimiento", "calentando", "inicializando", "mise a jour", "rechauff", "aquecimento",
    "manutencao", "manutenzione", "onderhoud", "opwarmen", "udrzba",
    "validation", "validat", "incomplete", "not loaded", "misconfigur", "invalid config",
    "walidacj", "niekomplet", "niepeln", "unvollstandig", "validierung")

# component status tokens: key=value or "key": "value" (JSON is flattened to key=value)
OK_VALUES = (r"ok|okay|up|healthy|pass|passed|passing|ready|connected|available|online|green|success"
             r"|successful|good|alive|reachable|serving|sprawn\w*|dziala|gesund|verbunden|disponible")
BAD_VALUES = (r"down|fail|failed|failing|failure|error|unavailable|unreachable|unhealthy|timeout"
              r"|timed[_ -]?out|refused|disconnected|critical|offline|ko|nok|not[_ -]?ready"
              r"|niedostepn\w*|nicht[_ -]erreichbar|indisponible|no[_ -]disponible")
STATUS_KEY = r"(?<![\w.\-/])([a-z_][\w.\-/]*)"
OK_TOKEN = re.compile(STATUS_KEY + r"\s*(?:=\s*[\"']?(?:" + OK_VALUES + r")[\"']?(?![\w-])"
                      r"|:\s*[\"']?(?:" + OK_VALUES + r")[\"']?\s*(?=[,;)}\]]|$|\s+[\w.\-]+\s*[=:]))")
BAD_TOKEN = re.compile(STATUS_KEY + r"\s*[=:]\s*[\"']?(?:" + BAD_VALUES + r")[\"']?(?![\w-])")
FAILED_LIST = re.compile(r"(?<![\w.])(?:failed|failing|failures?|failed_checks|down|unavailable|unhealthy"
                         r"|unreachable|niedostepne|ausgefallen)[=:]\s*[\"'\[]?([^\"'\]\s]+(?:[, ]+[\w.-]+)*)")
HOST_FIELD = re.compile(r"\b(?:host|hostname|server|addr|address|endpoint)[=:]\s*[\"']?([a-z][\w.-]*)")
NEGATION = re.compile(r"(?<![a-z])(?:not|no|never|nie|nicht|kein\w*|sin|sans|nao|senza)(?![a-z])")


def dependency_keys(t):
    """Names of the dependencies a folded line talks about (nouns, named services, hosts)."""
    keys = {m.group(0) for m in SPECIFIC_DEPENDENCY.finditer(t)}
    keys |= {m.group(0) for m in NAMED_DEPENDENCY.finditer(t)}
    keys |= {h for h, _ in HOST_PORT.findall(t) if not CODE_FILE.search(h)}
    keys |= {h for h in HOST_FIELD.findall(t) if not CODE_FILE.search(h)}
    return keys


def is_dependency_key(key):
    return bool(SPECIFIC_DEPENDENCY.search(key) or NAMED_DEPENDENCY.search(key))


def host_port_dependency(t):
    return any(not CODE_FILE.search(host) for host, _ in HOST_PORT.findall(t))


def dependency_mentioned(t):
    return bool(SPECIFIC_DEPENDENCY.search(t) or GENERIC_DEPENDENCY.search(t)
                or NAMED_DEPENDENCY.search(t) or host_port_dependency(t))


def dependency_lines(text):
    """Return (dependency-failure lines, internal-reason lines).

    A network failure (refused, DNS, reset ...) means the application acted as a client,
    so it is dependency evidence by itself. Availability words need a dependency noun or a
    readiness-check context, and an internal reason (warm-up, migration ...) wins over
    weak or non-network wording unless a specific dependency is named.
    """
    candidates, internal = [], []
    last_ok, last_fail = {}, {}
    for index, (line, full) in enumerate(lines(text)):
        if ACCESS_LOG.search(full):
            continue
        # Components the line itself reports healthy are not blamed for its failure words.
        healthy = {m.group(1) for m in OK_TOKEN.finditer(full)}
        t = OK_TOKEN.sub(" ", full)
        bad_keys = {m.group(1) for m in BAD_TOKEN.finditer(t) if is_dependency_key(m.group(1))}
        listed = {v for m in FAILED_LIST.finditer(t) for v in re.split(r"[,\s]+", m.group(1))
                  if v and is_dependency_key(v)}
        network = bool(NETWORK_FAIL.search(t))
        strong = network or bool(STRONG_FAIL.search(t) or UPSTREAM_STATUS.search(t) or bad_keys or listed)
        weak = bool(WEAK_FAIL.search(t))
        specific = bool(SPECIFIC_DEPENDENCY.search(t)) or bool(bad_keys or listed)
        generic = bool(GENERIC_DEPENDENCY.search(t) or NAMED_DEPENDENCY.search(t) or host_port_dependency(t))
        context = bool(CHECK_CONTEXT.search(t))
        is_internal = bool(INTERNAL.search(t))
        keys = dependency_keys(t) | bad_keys | listed
        for key in healthy:
            for k in dependency_keys(key) or ({key} if is_dependency_key(key) else set()):
                last_ok[k] = index
        recovered = (RECOVERY.search(t) or re.search(r"(?<![a-z])(?:connected|ready|established|reachable)(?![a-z])", t))
        if recovered and not strong and not weak and not NEGATION.search(t):
            for k in keys:
                last_ok[k] = index
            continue
        if RECOVERY.search(t) and not strong:
            continue
        if (network or (specific and (strong or (weak and not is_internal)))
                or ((generic or context) and strong and not is_internal)):
            candidates.append((index, line, keys))
            for k in keys:
                last_fail[k] = index
        elif is_internal and (weak or strong or READY_WORDS.search(t) or "503" in t or "not ready" in t):
            internal.append(line)
    # A failure is stale when the latest report about the dependency it names (under any of
    # its names: noun, service or host) is a recovery; a failure naming nothing is kept.
    def current(index, keys):
        return not keys or (max(last_ok.get(k, -1) for k in keys)
                            < max(index, *(last_fail.get(k, -1) for k in keys)))

    failures = [line for index, line, keys in candidates if current(index, keys)]
    stale = [line for index, line, keys in candidates if line not in failures]
    return failures, internal + stale


# ---------------------------------------------------------------- decision

def abstain(bundle, reason):
    ids = tuple(o.id for o in bundle.observations if o.kind in ("probe_result", "limitation"))
    return Diagnosis("insufficient_evidence", f"{VERSION}: no single supported cause ({reason}).", ids,
                     RECOMMENDATIONS["insufficient_evidence"], UNCERTAINTY), reason


def diagnose_with_reason(bundle):
    k = kube_facts(bundle)
    if k["container_scope"]:
        return abstain(bundle, "missing")
    failures, logs, probe = k["failures"], k["logs"], k["probe"]
    if k["ready"] == "True":
        if not failures:
            status = next(o for o in bundle.observations if o.kind == "pod_status")
            return Diagnosis("healthy", f"{VERSION}: Pod reports Ready=True without failures.",
                             (status.id,), RECOMMENDATIONS["healthy"], UNCERTAINTY), "healthy"
        return abstain(bundle, "contradictory")
    if not failures or not logs:
        return abstain(bundle, "missing")
    candidates, relevant = {}, False

    def add(cause, ids):
        bucket = candidates.setdefault(cause, [])
        bucket += [i for i in ids if i not in bucket]

    for failure, kind in failures:
        if kind["refused"] and probe:
            ports, sources = {}, []
            for log in logs:
                found = listeners(log.text)
                if found:
                    sources.append(log.id)
                    for port, loop in found.items():
                        ports[port] = ports.get(port, True) and loop
            if ports:
                relevant = True
                if probe["port"] not in ports:
                    add("probe_port_mismatch", [k["config"].id, failure.id, *sources])
        if 404 in kind["codes"] and probe:
            configured = norm_path(probe["path"])
            sources, ready, tables = [], set(), []
            for log in logs:
                r, t = routes(log.text)
                if r or t:
                    sources.append(log.id)
                    ready |= r
                    tables += t
            if ready or tables:
                relevant = True
                absent = configured not in ready and all(configured not in x for x in tables)
                if absent:
                    add("probe_path_mismatch", [k["config"].id, failure.id, *sources])
            else:
                # No declared route: a readiness-named route that the server answers (not 404)
                # while the probe path gets 404 shows the readiness route lives elsewhere.
                served, sources = {}, []
                for log in logs:
                    found = served_routes(log.text)
                    if found:
                        sources.append(log.id)
                        for path, codes in found.items():
                            served.setdefault(path, set()).update(codes)
                elsewhere = [p for p, codes in served.items()
                             if p != configured and READY_ONLY.search(p) and codes - {404}]
                if elsewhere and served.get(configured, {404}) <= {404}:
                    relevant = True
                    add("probe_path_mismatch", [k["config"].id, failure.id, *sources])
        if any(500 <= c <= 504 for c in kind["codes"]):
            sources = []
            for log in logs:
                dep, internal = dependency_lines(log.text)
                if dep:
                    sources.append(log.id)
                relevant = relevant or bool(dep or internal)
            if sources:
                add("dependency_unavailable", [failure.id, *sources])
        if kind["timeout"] and not kind["refused"] and not kind["codes"]:
            relevant = True  # a timeout alone supports no cause in this taxonomy
    if len(candidates) == 1:
        cause, ids = next(iter(candidates.items()))
        return Diagnosis(cause, f"{VERSION} explicit evidence classification: {cause}.", tuple(ids),
                         RECOMMENDATIONS[cause], UNCERTAINTY), "concluded"
    if len(candidates) > 1:
        return abstain(bundle, "contradictory")
    return abstain(bundle, "no_supported_cause" if relevant else "unrecognized")


def diagnose(bundle):
    return diagnose_with_reason(bundle)[0]
