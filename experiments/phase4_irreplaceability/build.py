"""Build phase-4 evidence bundles and labels from preparer specs.

The Kubernetes side (status, probe configuration, probe Events, collector limitation)
is generated here in the exact form recorded on kind, so it never varies between
authors. Only application log text comes from the independent preparers.

Validation is mechanical and never runs A3, A3+ or a model on the preparer's text.
The compatibility canary replaces the preparer's log text with a canonical line and
checks that A3 reads the generated Kubernetes side correctly.
"""
import json
import re

from readiness_agent.models import Bundle

ASSIGNMENTS = {
    # author: (human language of the service's own messages, probe port, probe path, controls, preparer model)
    "D01": ("English", 8080, "/ready", ("K1", "K2"), "sonnet"),
    "D02": ("Polish", 8000, "/healthz", ("K3", "K4"), "haiku"),
    "D03": ("English", 3000, "/readyz", ("K1", "K3"), "opus"),
    "T01": ("English", 8080, "/ready", ("K1", "K2"), "sonnet"),
    "T02": ("English", 8000, "/readyz", ("K3", "K4"), "opus"),
    "T03": ("Polish", 3000, "/health/ready", ("K1", "K2"), "haiku"),
    "T04": ("English", 9000, "/healthz", ("K3", "K4"), "sonnet"),
    "T05": ("German", 8081, "/api/ready", ("K1", "K2"), "opus"),
    "T06": ("English", 5000, "/status/ready", ("K3", "K4"), "haiku"),
    "T07": ("Polish", 7000, "/readiness", ("K1", "K2"), "sonnet"),
    "T08": ("English", 4000, "/_ready", ("K3", "K4"), "opus"),
    "T09": ("English", 8888, "/health/readiness", ("K1", "K2"), "haiku"),
    "T10": ("English", 9090, "/ready", ("K3", "K4"), "sonnet"),
}
FAULTS = ("port", "path", "dependency-1", "dependency-2")
CAUSE = {"port": "probe_port_mismatch", "path": "probe_path_mismatch",
         "dependency-1": "dependency_unavailable", "dependency-2": "dependency_unavailable",
         "K1": "insufficient_evidence", "K2": "insufficient_evidence",
         "K3": "insufficient_evidence", "K4": "insufficient_evidence"}
LEAKS = ("probe_port_mismatch", "probe_path_mismatch", "dependency_unavailable", "insufficient_evidence")
SNAPSHOT = ("Sequential reads are not atomic. Logs may be stale or rotated; the prefix is the beginning of "
            "available current-container logs, not guaranteed original startup.")
CANONICAL = {
    "port": lambda c, a: [f"Listening on 0.0.0.0:{c['listener_port']}"],
    "path": lambda c, a: [f"Readiness endpoint: {c['readiness_route']}"],
    "dependency-1": lambda c, a: ["Readiness dependency inventory unavailable: connection refused"],
    "dependency-2": lambda c, a: ["Readiness dependency inventory unavailable: connection refused"],
    "K1": lambda c, a: ["Readiness check failed: warming up caches"],
    "K2": lambda c, a: ["Application started"],
    "K3": lambda c, a: [f"Readiness endpoint: {a[2]}"],
    "K4": lambda c, a: [f"Listening on 127.0.0.1:{a[1]}"],
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def norm_path(path):
    return path.rstrip("/") or "/"


def expected_cases(author):
    return (*FAULTS, *ASSIGNMENTS[author][3])


def validate(spec, author):
    """Mechanical checks of one preparer spec; raises ValueError with a fixable message."""
    require(isinstance(spec, dict) and spec.get("author") == author, f"{author}: author field must be {author!r}")
    require(isinstance(spec.get("stack"), str) and 1 <= len(spec["stack"].strip()) <= 200,
            f"{author}: 'stack' must be a short nonempty string")
    cases = spec.get("cases")
    require(isinstance(cases, list), f"{author}: 'cases' must be a list")
    names = [c.get("case") if isinstance(c, dict) else None for c in cases]
    require(sorted(map(str, names)) == sorted(expected_cases(author)),
            f"{author}: cases must be exactly {list(expected_cases(author))}, got {names}")
    _, probe_port, probe_path, _, _ = ASSIGNMENTS[author]
    deps = []
    for case in cases:
        name = case["case"]
        for key in ("startup_lines", "recent_lines"):
            value = case.get(key)
            require(isinstance(value, list) and all(isinstance(x, str) and x.strip() for x in value),
                    f"{author}/{name}: '{key}' must be a list of nonempty strings")
            require(all(len(x) <= 600 and "\n" not in x for x in value),
                    f"{author}/{name}: each line must be a single line of at most 600 characters")
        require(3 <= len(case["startup_lines"]) <= 25, f"{author}/{name}: startup_lines needs 3-25 lines")
        require(1 <= len(case["recent_lines"]) <= 25, f"{author}/{name}: recent_lines needs 1-25 lines")
        text = "\n".join(case["startup_lines"] + case["recent_lines"])
        startup = "\n".join(case["startup_lines"])
        require(len(text) <= 12000, f"{author}/{name}: log text exceeds 12000 characters")
        require(not any(x in text.lower() for x in LEAKS), f"{author}/{name}: logs must not contain taxonomy labels")
        if name in ("port", "K4"):
            port = case.get("listener_port")
            require(type(port) is int and 0 < port < 65536, f"{author}/{name}: listener_port must be an integer port")
            if name == "port":
                require(port != probe_port, f"{author}/port: listener_port must differ from {probe_port}")
            else:
                require(port == probe_port, f"{author}/K4: listener_port must equal {probe_port}")
                require(re.search(r"127\.0\.0\.1|localhost|::1", startup, re.I),
                        f"{author}/K4: startup_lines must show the loopback address")
            require(re.search(rf"(?<!\d){port}(?!\d)", startup), f"{author}/{name}: startup_lines must show port {port}")
        if name in ("path", "K3"):
            route = case.get("readiness_route")
            require(isinstance(route, str) and route.startswith("/") and " " not in route,
                    f"{author}/{name}: readiness_route must be a path starting with '/'")
            if name == "path":
                require(norm_path(route) != norm_path(probe_path), f"{author}/path: readiness_route must differ from {probe_path}")
            else:
                require(norm_path(route) == norm_path(probe_path), f"{author}/K3: readiness_route must equal {probe_path}")
            require(route in startup, f"{author}/{name}: startup_lines must show {route}")
        if name.startswith("dependency"):
            dep = case.get("dependency_name")
            require(isinstance(dep, str) and dep.strip(), f"{author}/{name}: dependency_name is required")
            require(dep.lower() in text.lower(), f"{author}/{name}: logs must mention {dep!r}")
            deps.append(dep.strip().lower())
    require(len(set(deps)) == 2, f"{author}: the two dependency cases must use different dependencies")
    return cases


def stamp(lines, day, offset=0):
    out = []
    for i, line in enumerate(lines):
        total = 8 * 3600 + (offset + i) * 0.137
        h, rest = divmod(total, 3600)
        m, s = divmod(rest, 60)
        out.append(f"2026-12-{day:02d}T{int(h):02d}:{int(m):02d}:{s:012.9f}Z {line}")
    return "\n".join(out) + "\n"


def event(name, probe_port, probe_path, ip):
    if name in ("port", "K4"):
        return (f'Readiness probe failed: Get "http://{ip}:{probe_port}{probe_path}": '
                f"dial tcp {ip}:{probe_port}: connect: connection refused")
    code = 404 if name in ("path", "K3") else 503
    return f"Readiness probe failed: HTTP probe failed with statuscode: {code}"


def bundle_for(author, index, case, lines):
    _, probe_port, probe_path, _, _ = ASSIGNMENTS[author]
    ip = f"10.244.0.{10 + index}"
    text = stamp(lines, 3 + index % 20)
    require(len(text) <= 16000, f"{author}/{case['case']}: stamped log text exceeds 16000 characters")
    observations = [
        {"id": "status", "kind": "pod_status", "source": "pod/status", "text": "Ready=False"},
        {"id": "probe", "kind": "probe_config", "source": "pod/spec/readinessProbe",
         "text": json.dumps({"path": probe_path, "port": probe_port, "scheme": "HTTP"})},
        {"id": "events", "kind": "probe_result", "source": "pod/events/time-ordered",
         "text": event(case["case"], probe_port, probe_path, ip)},
        {"id": "logs", "kind": "app_log", "source": "container/logs/recent-10m", "text": text},
        {"id": "startup", "kind": "app_log", "source": "container/logs/available-prefix", "text": text},
        {"id": "snapshot-limit", "kind": "limitation", "source": "collector", "text": SNAPSHOT},
    ]
    value = {"schema": 1, "target": "selected-pod/selected-container", "observations": observations}
    Bundle.parse(value)
    return value


def label_for(case, split, stack):
    name = case["case"]
    fault = name in FAULTS
    label = {"cause": CAUSE[name],
             "required_evidence_ids": (["probe", "events"] if name in ("port", "path") else ["events"]) if fault else [],
             "split": split, "origin": "phase4-ai-preparer", "framework": stack[:80],
             "scenario": name, "cohort": "out-of-pattern" if fault else "control", "injected_fault": name}
    if fault:
        label["evidence_options"] = [["logs"], ["startup"]]
    return label


def build(specs, split):
    """Return {case_id: (bundle, label, author record, canary bundle)} for a list of specs."""
    require(split in ("dev", "held-out"), "Split must be dev or held-out")
    prefix = "D" if split == "dev" else "T"
    out = {}
    authors = sorted(spec.get("author", "") for spec in specs)
    require(all(a.startswith(prefix) and a in ASSIGNMENTS for a in authors) and len(set(authors)) == len(authors),
            f"Specs for split {split} must come from distinct {prefix}xx authors")
    for spec in sorted(specs, key=lambda s: s["author"]):
        author = spec["author"]
        cases = validate(spec, author)
        language, _, _, _, model = ASSIGNMENTS[author]
        for case in cases:
            index = len(out)
            case_id = f"{author}-{case['case']}"
            lines = case["startup_lines"] + case["recent_lines"]
            canonical = CANONICAL[case["case"]](case, ASSIGNMENTS[author])
            out[case_id] = (bundle_for(author, index, case, lines), label_for(case, split, spec["stack"]),
                            {"author": author, "language": language, "preparer_model": model,
                             "stack": spec["stack"]},
                            bundle_for(author, index, case, canonical))
    return out
