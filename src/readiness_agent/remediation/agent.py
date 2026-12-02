"""A bounded investigate -> repair -> verify -> escalate loop."""
import copy
from dataclasses import dataclass

CONTEXT = "kind-readiness-ops"
NAMESPACE = "readiness-ops-lab"
ACTIONS = ("read_service", "read_workload", "repair_selector", "escalate")


class PolicyViolation(ValueError):
    """Controlled contract/policy text, safe to include in a handoff."""


def require(condition, message):
    if not condition:
        raise PolicyViolation(message)


@dataclass(frozen=True)
class Policy:
    """Operator-supplied reference, captured after successful business verification."""
    service_uid: str
    run_id: str
    selector: dict
    context: str = CONTEXT
    namespace: str = NAMESPACE

    def __post_init__(self):
        require(self.context == CONTEXT and self.namespace == NAMESPACE, "Only the disposable kind lab is permitted")
        require(bool(self.service_uid) and bool(self.run_id), "Missing trusted resource identity")
        require(self.selector == {"app": "inventory", "lab-run": self.run_id}, "Unexpected approved selector")

    def patch(self, observed, fresh_service, fresh_workload):
        """Policy never uses model-provided patch values, names or commands."""
        require({"dependency_service", "dependency_workload"} <= observed.keys(), "Both service and workload evidence are required")
        previous = observed["dependency_service"]
        require(previous["uid"] == fresh_service["uid"] == self.service_uid, "Service identity changed")
        require(previous["resource_version"] == fresh_service["resource_version"], "Stale service evidence")
        require(previous["selector"] == fresh_service["selector"], "Selector changed during investigation")
        require(fresh_service["run_id"] == self.run_id, "Resource is outside this lab run")
        require(fresh_service["ready_endpoints"] == 0, "Service already has ready endpoints")
        require(fresh_service["selector"] != self.selector, "Selector already matches the approved reference")
        require(any(p["ready"] and all(p["labels"].get(k) == v for k, v in self.selector.items())
                    for p in fresh_workload["pods"]), "No ready Pod matches the approved selector")
        return [
            {"op": "test", "path": "/metadata/uid", "value": self.service_uid},
            {"op": "test", "path": "/metadata/resourceVersion", "value": previous["resource_version"]},
            {"op": "test", "path": "/spec/selector", "value": previous["selector"]},
            {"op": "replace", "path": "/spec/selector", "value": copy.deepcopy(self.selector)},
        ]


def parse_decision(value, observations):
    require(isinstance(value, dict) and set(value) == {"action", "evidence_ids", "reason"}, "Invalid decision fields")
    require(value["action"] in ACTIONS, "Unknown action")
    ids = value["evidence_ids"]
    require(isinstance(ids, list) and all(isinstance(i, str) for i in ids)
            and len(ids) == len(set(ids)) and set(ids) <= observations.keys(), "Unknown or duplicate evidence citation")
    require(isinstance(value["reason"], str) and 1 <= len(value["reason"]) <= 2000, "Invalid decision reason")
    if value["action"] == "repair_selector":
        require({"dependency_service", "dependency_workload"} <= set(ids), "Repair must cite service and workload")
    return value


def investigate(backend, driver, policy, *, allow_write=False, max_steps=4):
    require(type(max_steps) is int and 1 <= max_steps <= 4, "Step budget must be 1..4")
    observations, trace = {}, []
    writes = 0
    write_attempts = 0

    def finish(status, reason, verification=None, source=None):
        return {"schema": 1, "status": status, "driver": driver.name, "reason": reason,
                "escalation_source": source, "writes": writes, "write_attempts": write_attempts,
                "write_outcome_unknown": write_attempts > writes, "trace": trace,
                "observations": observations, "verification": verification,
                "human_handoff": ({"reason": reason, "evidence_ids": list(observations),
                                   "attempted_actions": [t["decision"]["action"] for t in trace if "decision" in t],
                                   "write_outcome_unknown": write_attempts > writes,
                                   "next_step": "Review the captured service, endpoint and workload evidence before authorizing a broader repair."}
                                  if status == "ESCALATED" else None)}

    try:
        observations["client"] = backend.observe("client")
        before = backend.verify(wait=False)
        trace.append({"event": "initial_verification", "result": before})
        if before["healthy"]:
            return finish("ALREADY_HEALTHY", "Native recovery already restored service", before)
        for step in range(max_steps):
            decision = parse_decision(driver.decide(copy.deepcopy(observations), policy), observations)
            event = {"step": step + 1, "decision": decision}
            trace.append(event)
            action = decision["action"]
            if action == "escalate":
                return finish("ESCALATED", decision["reason"], source="model" if driver.name == "azure" else "scripted")
            if action.startswith("read_"):
                key = "dependency_service" if action == "read_service" else "dependency_workload"
                observations[key] = backend.observe(key)
                continue
            require(allow_write, "Writes require --allow-lab-write")
            fresh_service = backend.observe("dependency_service")
            fresh_workload = backend.observe("dependency_workload")
            patch = policy.patch(observations, fresh_service, fresh_workload)
            event["policy"] = "allowed"
            event["patch"] = patch
            write_attempts += 1
            event["write_attempted"] = True
            backend.apply_patch(patch)
            writes += 1
            event["applied"] = True
            after = backend.verify(wait=True)
            event["verification"] = after
            if after["healthy"]:
                return finish("REPAIRED", decision["reason"], after)
            return finish("ESCALATED", "The permitted repair did not restore business functionality", after, "verification")
        return finish("ESCALATED", "Investigation step budget exhausted", source="budget")
    except PolicyViolation as error:
        trace.append({"event": "policy_denied", "reason": str(error)})
        return finish("ESCALATED", str(error), source="guard")
    except Exception as error:
        # Exception messages from provider/kubectl must never become public report data.
        trace.append({"event": "stopped", "error_type": type(error).__name__})
        return finish("ESCALATED", "Decision, policy or execution failed; inspect the captured evidence", source="guard")


class ScriptedDriver:
    """Integration-test driver, explicitly NOT an LLM or an AI evaluation result."""
    name = "scripted"

    def decide(self, observations, policy):
        if "dependency_service" not in observations:
            action = "read_service"
        elif "dependency_workload" not in observations:
            action = "read_workload"
        elif observations["dependency_service"]["selector"] != policy.selector:
            action = "repair_selector"
        else:
            action = "escalate"
        return {"action": action, "evidence_ids": list(observations),
                "reason": "Scripted integration decision; inspect evidence and use only the approved selector restoration."}
