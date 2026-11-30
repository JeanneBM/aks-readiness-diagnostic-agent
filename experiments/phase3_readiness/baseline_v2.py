"""A2: explicit, evidence-based adapters for the known Go, Node and Uvicorn logs.

Developed after phase-2 inspection. This is a stronger development comparator,
not a retrospectively frozen result. No labels, case IDs or model outputs are read.
"""
import json
import re

from readiness_agent.models import Diagnosis, RECOMMENDATIONS


def log_facts(text):
    ports = set(re.findall(r"(?:Listening on 0\.0\.0\.0:|Uvicorn running on http://(?:0\.0\.0\.0|127\.0\.0\.1):)(\d{1,5})\b", text))
    ports.update(re.findall(r'(?:msg="starting HTTP server"|INFO starting HTTP server) address=:(\d{1,5})\b', text))
    ports.update(re.findall(r"server listening on http://(?:0\.0\.0\.0|127\.0\.0\.1):(\d{1,5})\b", text))
    routes = set(re.findall(r"Readiness (?:endpoint: |route registered: GET )(/[^\s]+)", text))
    routes.update(re.findall(r'readiness_path=(/[^\s"]+)', text))
    dependency = bool(re.search(
        r'Dependency check failed: [\w-]+\b|Readiness dependency [\w-]+ unavailable|'
        r'(?:msg="dependency check failed"|ERROR dependency check failed) dependency=[\w-]+|'
        r'readiness check failed: [\w-]+ (?:unreachable\b|responded with HTTP [45]\d\d\b)', text))
    tables = []
    for line in text.splitlines():
        # kubectl prepends an RFC3339 timestamp; Go's JSON record follows it.
        value = re.sub(r"^\d{4}-\d\d-\d\dT\S+\s+", "", line, count=1)
        try:
            record = json.loads(value)
        except (ValueError, RecursionError):
            record = None
        if isinstance(record, dict):
            if record.get("msg") == "starting HTTP server":
                address = record.get("address")
                match = re.fullmatch(r"(?:0\.0\.0\.0|127\.0\.0\.1|\[::\])?:(\d{1,5})", address) if isinstance(address, str) else None
                if match:
                    ports.add(match[1])
                route = record.get("readiness_path")
                if isinstance(route, str) and re.fullmatch(r"/\S*", route):
                    routes.add(route)
            if record.get("msg") == "dependency check failed" and isinstance(record.get("dependency"), str):
                dependency = bool(record["dependency"].strip()) or dependency
        table = re.search(r"routes mounted: (GET /[^\s,]+(?:, GET /[^\s,]+)*)\s*$", line)
        if table:
            # The known Node lab logs the complete GET route table. Absence of the
            # configured path plus 404 supports mismatch; no /ready convention is used.
            tables.append(set(re.findall(r"GET (/[^\s,]+)", table[1])))
    return {int(p) for p in ports if 0 < int(p) < 65536}, routes, tables, dependency


def diagnose(bundle):
    failures = [o for o in bundle.observations if o.kind == "probe_result"]
    facts = [(o, log_facts(o.text)) for o in bundle.observations if o.kind == "app_log"]
    configs = []
    for observation in bundle.observations:
        if observation.kind != "probe_config":
            continue
        try:
            config = json.loads(observation.text)
            if (isinstance(config, dict) and type(config.get("port")) is int
                    and isinstance(config.get("path"), str) and config.get("scheme", "HTTP") == "HTTP"):
                configs.append((observation, config))
        except ValueError:
            pass
    candidates = []
    for config_observation, config in configs:
        for failure in failures:
            for log, (ports, routes, tables, _) in facts:
                if ports and config["port"] not in ports and "connection refused" in failure.text.lower():
                    candidates.append(("probe_port_mismatch", (config_observation.id, failure.id, log.id)))
                wrong_route = (len(routes) == 1 and config["path"] not in routes
                               or bool(tables) and all(config["path"] not in table for table in tables))
                if wrong_route and "statuscode: 404" in failure.text.lower():
                    candidates.append(("probe_path_mismatch", (config_observation.id, failure.id, log.id)))
    for failure in failures:
        if "statuscode: 503" in failure.text.lower():
            for log, (_, _, _, dependency) in facts:
                if dependency:
                    candidates.append(("dependency_unavailable", (failure.id, log.id)))
    healthy = [o for o in bundle.observations if o.kind == "pod_status" and o.text == "Ready=True"]
    unready = [o for o in bundle.observations if o.kind == "pod_status" and o.text == "Ready=False"]
    causes = {cause for cause, _ in candidates}
    if len(causes) == 1 and not healthy and not any(o.id == "container-scope" for o in bundle.observations):
        cause = next(iter(causes))
        ids = tuple(dict.fromkeys(i for c, references in candidates if c == cause for i in references))
    elif healthy and not unready and not failures and not candidates:
        cause, ids = "healthy", (healthy[0].id,)
    else:
        cause = "insufficient_evidence"
        ids = tuple(o.id for o in bundle.observations if o.kind in ("probe_result", "limitation"))
    return Diagnosis(cause, f"A2 explicit evidence classification: {cause}.", ids,
                     RECOMMENDATIONS[cause],
                     "Known log adapters only; observations are untrusted and may be stale. No action is authorized.")
