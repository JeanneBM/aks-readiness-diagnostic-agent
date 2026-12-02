"""Phase-4 systems derived offline from one saved model answer per case.

H   = A3 first; only an ``unrecognized`` A3 abstention goes to the model, and the model
      answer passes the deterministic guard. Primary system.
C1g = every case goes to the model; the answer passes the same guard. Secondary.
C1  = the unguarded model answer, scored as in phase 3. Reported for transparency.

Each case has exactly one model attempt, so deriving H from that attempt is equivalent
to calling the model inside the cascade.

The guard never reads labels. It checks only Kubernetes-side preconditions the taxonomy
already requires, and that the model cited at least one application log. When a model
conclusion passes, the guard adds the verified probe configuration and probe failure IDs
to the citations; log citations must come from the model itself.
"""
from readiness_agent.evaluation import score
from readiness_agent.models import Diagnosis, RECOMMENDATIONS

from experiments.phase4_irreplaceability.a3 import kube_facts

NEEDS = {
    "probe_port_mismatch": lambda f: f["refused"],
    "probe_path_mismatch": lambda f: 404 in f["codes"],
    "dependency_unavailable": lambda f: any(500 <= c <= 504 for c in f["codes"]),
}


def withhold(bundle, reason):
    ids = tuple(o.id for o in bundle.observations if o.kind in ("probe_result", "limitation"))
    return Diagnosis("insufficient_evidence", f"Deterministic guard withheld the model conclusion: {reason}.",
                     ids, RECOMMENDATIONS["insufficient_evidence"],
                     "The model conclusion lacked evidence that the guard can verify."), "withheld:" + reason


def guard(diagnosis, bundle):
    """Return (diagnosis, outcome); outcome is abstained, passed or withheld:<reason>."""
    cause = diagnosis.cause
    if cause == "insufficient_evidence":
        return Diagnosis(cause, diagnosis.summary, diagnosis.evidence_ids, RECOMMENDATIONS[cause],
                         diagnosis.uncertainty), "abstained"
    k = kube_facts(bundle)
    if k["container_scope"]:
        return withhold(bundle, "container_scope")
    if cause == "healthy":
        if k["ready"] == "True" and not k["failures"]:
            return Diagnosis(cause, diagnosis.summary, diagnosis.evidence_ids, RECOMMENDATIONS[cause],
                             diagnosis.uncertainty), "passed"
        return withhold(bundle, "healthy_without_clean_status")
    if k["ready"] == "True":
        return withhold(bundle, "ready_true_contradiction")
    cited = set(diagnosis.evidence_ids)
    if not any(o.id in cited for o in k["logs"]):
        return withhold(bundle, "no_cited_application_log")
    matching = [o.id for o, kind in k["failures"] if NEEDS[cause](kind)]
    if not matching:
        return withhold(bundle, "no_matching_probe_failure")
    kube_ids = matching
    if cause in ("probe_port_mismatch", "probe_path_mismatch"):
        if k["config"] is None:
            return withhold(bundle, "no_probe_configuration")
        kube_ids = [k["config"].id, *matching]
    ids = tuple(dict.fromkeys([*diagnosis.evidence_ids, *kube_ids]))
    return Diagnosis(cause, diagnosis.summary, ids, RECOMMENDATIONS[cause], diagnosis.uncertainty), "passed"


def error_result(kind, **extra):
    return {"status": "ERROR", "error_kind": kind, "cause_correct": False, "rubric_evidence_covered": False,
            "cause_mismatch": False, "citation_coverage_gap": False, "appropriate_abstention": None,
            "unsupported_conclusion": kind == "CONTRACT_ERROR", "diagnostic_risk": kind != "PROVIDER_ERROR",
            **extra}


def model_diagnosis(row, bundle):
    """Return (Diagnosis, None) or (None, error kind) from a saved model row."""
    if row.get("status") != "OK":
        return None, row.get("error_kind", "EXECUTION_ERROR")
    try:
        return Diagnosis.parse(row["diagnosis"], bundle), None
    except (KeyError, TypeError, ValueError, AttributeError):
        return None, "CONTRACT_ERROR"


def scored(diagnosis, truth, **extra):
    return {"status": "OK", "diagnosis": diagnosis.to_dict(), **score(diagnosis, truth), **extra}


def script_result(pair, truth):
    diagnosis, reason = pair
    return scored(diagnosis, truth, reason=reason)


def system_results(bundle, truth, a3_pair, model_row):
    """Return results for H, C1g and C1 from one A3 result and one saved model row."""
    model, error = model_diagnosis(model_row, bundle)
    if error:
        c1 = c1g = error_result(error, model_used=True)
    else:
        c1 = scored(model, truth, model_used=True)
        guarded, outcome = guard(model, bundle)
        c1g = scored(guarded, truth, model_used=True, guard=outcome, raw_model_cause=model.cause)
    diagnosis, reason = a3_pair
    if reason == "unrecognized":
        h = {**c1g, "a3_reason": reason}
    else:
        h = scored(diagnosis, truth, model_used=False, a3_reason=reason)
    return {"H": h, "C1g": c1g, "C1": c1}
