"""Apply the protocol's provider limit to ALL requests, preserving frozen v1 code.

Run this gate instead of the unaudited study.py gate. See PROVIDER_AUDIT.md.
No provider requests are made here. Review artifacts are pinned in the v2 catch-up
record; all original code, data and run verification still happens in study.py.
"""
import argparse
import copy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from experiments.phase4_irreplaceability import study

AUDIT_FILES = (
    "experiments/phase4_irreplaceability/audit.py",
    "experiments/phase4_irreplaceability/PROVIDER_AUDIT.md",
    "tests/test_phase4_audit.py",
)


def verify_review_artifacts(freeze):
    artifacts = freeze.get("catch_up_record", {}).get("review_artifacts", {})
    study.require(set(artifacts) == set(AUDIT_FILES), "Missing frozen provider-audit artifacts")
    for relative, expected in artifacts.items():
        study.require(study.text_hash(ROOT / relative) == expected,
                      f"Provider-audit artifact changed after v2: {relative}")


def audit_report(report):
    """Tighten availability to the preregistered all-request denominator.

    C1 includes each saved model attempt. H suppresses provider errors on cases
    answered by its script, so H is the wrong denominator for this protocol check.
    Development/incomplete designs never become confirmatory through this audit.
    """
    result = copy.deepcopy(report)
    c1 = result["totals"]["C1"]
    count, errors = c1["cases"], c1["provider_errors"]
    study.require(type(count) is int and count > 0, "Invalid all-request case count")
    study.require(type(errors) is int and 0 <= errors <= count, "Invalid provider error count")
    limit = result["policy"]["max_provider_errors"]
    available = errors <= limit
    original = result["verdict"]
    result["checks"]["provider_available"] = available
    if original != "DEVELOPMENT_ONLY" and not available:
        result["verdict"] = "INCONCLUSIVE"
    result["provider_audit"] = {
        "unaudited_gate_verdict": original,
        "all_requests": count,
        "all_request_provider_errors": errors,
        "cascade_provider_errors": result["totals"]["H"]["provider_errors"],
        "max_provider_errors": limit,
        "basis": "All C1 attempts, including those H would answer without the model",
        "changes_other_thresholds": False,
    }
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", required=True)
    parser.add_argument("--freeze", required=True)
    parser.add_argument("--model-run", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--development", action="store_true")
    args = parser.parse_args(argv)
    try:
        freeze = study.read(args.freeze)
        verify_review_artifacts(freeze)
        report = study.gate_command(args.cases, args.freeze, args.model_run, args.development)
        report = audit_report(report)
        report["provider_audit"]["review_artifacts"] = freeze["catch_up_record"]["review_artifacts"]
        study.write(args.output, report)
        print(json.dumps({key: report[key] for key in (
            "verdict", "checks", "totals", "supported_gain_cases", "author_sign_test", "provider_audit"
        )}, indent=2))
        return 0
    except (ValueError, KeyError, TypeError, OSError) as error:
        print(f"Phase 4 audit stopped: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
