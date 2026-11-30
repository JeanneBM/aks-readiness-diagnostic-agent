"""Offline A2 development checks, study freezes and saved-C1 comparisons. No model calls."""
import argparse
from collections import Counter
import hashlib
import json
from math import comb
from pathlib import Path
import platform
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from experiments.phase3_readiness.baseline_v2 import diagnose
from readiness_agent.evaluation import fingerprint, load_cases, score, validate_manifest
from readiness_agent.models import Diagnosis

EXPECTED = {"in-pattern": 20, "out-of-pattern": 20, "control": 20}
POLICY = {"min_supported_gain": 0.20, "max_provider_error_share": 0.10,
          "min_correct_controls": 19, "max_in_pattern_loss": 1, "max_p": 0.05}


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(value, indent=2) + "\n")


def source_hashes():
    paths = [*sorted((ROOT / "src/readiness_agent").glob("*.py")),
             HERE / "baseline_v2.py", HERE / "study.py", HERE / "PROTOCOL.md"]
    return {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_text(encoding="utf-8").encode()).hexdigest()
            for p in paths}


def supported(result):
    return bool(result.get("cause_correct") and result.get("rubric_evidence_covered") is not False)


def summarize(rows, variant):
    data = [r[variant] for r in rows]
    return {"cases": len(data), "cause_correct": sum(bool(r.get("cause_correct")) for r in data),
            "supported_correct": sum(supported(r) for r in data),
            "wrong_or_invalid_conclusions": sum(bool(r.get("cause_mismatch")) or r.get("error_kind") == "CONTRACT_ERROR" for r in data),
            "citation_gaps": sum(r.get("citation_coverage_gap") is True for r in data),
            "provider_errors": sum(r.get("error_kind") == "PROVIDER_ERROR" for r in data)}


def gate(rows, confirmatory):
    require(bool(rows), "No paired incidents were supplied")
    counts = dict(Counter(r["cohort"] for r in rows))
    a2, c1 = (summarize(rows, v) for v in ("A2", "C1"))
    a_only = sum(supported(r["A2"]) and not supported(r["C1"]) for r in rows)
    c_only = sum(supported(r["C1"]) and not supported(r["A2"]) for r in rows)
    discordant = a_only + c_only
    p = min(1.0, 2 * sum(comb(discordant, k) for k in range(min(a_only, c_only) + 1)) / 2**discordant) if discordant else 1.0
    difference = (c1["supported_correct"] - a2["supported_correct"]) / len(rows)
    provider_share = c1["provider_errors"] / len(rows)
    in_a = sum(supported(r["A2"]) for r in rows if r["cohort"] == "in-pattern")
    in_c = sum(supported(r["C1"]) for r in rows if r["cohort"] == "in-pattern")
    controls = sum(bool(r["C1"].get("cause_correct")) for r in rows if r["cohort"] == "control")
    checks = {
        "provider_available": provider_share <= POLICY["max_provider_error_share"],
        "supported_gain_at_least_20pp": difference >= POLICY["min_supported_gain"],
        "no_extra_wrong_or_invalid_conclusions": c1["wrong_or_invalid_conclusions"] <= a2["wrong_or_invalid_conclusions"],
        "at_least_19_correct_controls": controls >= POLICY["min_correct_controls"],
        "at_most_one_in_pattern_loss": in_a - in_c <= POLICY["max_in_pattern_loss"],
        "paired_p_below_005": p < POLICY["max_p"],
    }
    if not confirmatory or counts != EXPECTED:
        verdict = "DEVELOPMENT_ONLY"
    elif not checks["provider_available"]:
        verdict = "INCONCLUSIVE"
    elif all(checks.values()):
        verdict = "STRONG_ADVANTAGE"
    else:
        verdict = "NO_STRONG_ADVANTAGE"
    return {"verdict": verdict, "cohorts": counts, "variants": {"A2": a2, "C1": c1},
            "supported_accuracy_gain_pp": 100 * difference,
            "paired_supported_correctness": {"a2_only_correct": a_only, "c1_only_correct": c_only, "exact_mcnemar_p": p},
            "checks": checks, "policy": POLICY,
            "caveat": "A win concerns this frozen comparator and cohort only. Independent preparation, chronology and source clustering still require review."}


def freeze(cases_path, model_manifest):
    cases = load_cases(cases_path)
    require(all(t["split"] == "dev" for _, _, t in cases), "Study freezes must precede held-out preparation")
    model = read(model_manifest)
    require(model.get("schema") == 2 and model.get("model_config"), "Supply the prior development freeze with model configuration")
    require(model == fingerprint(Path(cases_path), model["model_config"]), "Development model manifest does not match the current code/runtime/data")
    return {"schema": 1, "python": platform.python_version(), "source_hashes": source_hashes(),
            "policy": POLICY, "model_manifest": model,
            "chronology_limit": "Commit this freeze before a separate preparer creates the cohort; the file itself cannot prove that order."}


def compare(cases_path, model_run, frozen_path, development=False):
    frozen = read(frozen_path)
    require(frozen.get("schema") == 1 and frozen.get("source_hashes") == source_hashes()
            and frozen.get("python") == platform.python_version() and frozen.get("policy") == POLICY,
            "Frozen study code, runtime or policy changed")
    cases = load_cases(cases_path)
    confirmatory = all(t["split"] == "held-out" for _, _, t in cases)
    require(confirmatory or development, "Development comparisons need --development and cannot produce a confirmatory win")
    require(all(t.get("cohort") != "control" or t["cause"] == "insufficient_evidence" for _, _, t in cases),
            "Controls must be labelled insufficient_evidence")
    folder = Path(model_run)
    settings, manifest = read(folder / "run.json"), read(folder / "manifest.json")
    require(settings.get("repetitions") == 1 and "C1" in settings.get("variants", []), "Primary comparison needs one C1 attempt per case")
    validate_manifest(frozen["model_manifest"], manifest, held_out=True)
    require(manifest == fingerprint(Path(cases_path), manifest.get("model_config")), "Saved model manifest differs from the supplied evidence/runtime")
    saved = [read(p) for p in sorted(folder.glob("*-C1-r*.json"))]
    require(len(saved) == len(cases) and {r["case_id"] for r in saved} == {i for i, _, _ in cases}, "C1 attempts do not match all case IDs exactly")
    table = {r["case_id"]: r for r in saved}
    rows = []
    for case_id, bundle, truth in cases:
        model = table[case_id]
        require(model.get("variant") == "C1" and model.get("repetition") == 1 and model.get("model_calls") == 1
                and model.get("ground_truth") == truth["cause"] and model.get("cohort") == truth.get("cohort", "in-pattern"),
                "Saved C1 row design or labels differ")
        if model["status"] == "OK":
            parsed = Diagnosis.parse(model["diagnosis"], bundle)
            expected = score(parsed, truth)
            require(all(model.get(k) == v for k, v in expected.items()), "Stored C1 scoring differs from the fixed rubric")
        else:
            require(model["status"] == "ERROR" and model.get("error_kind") in {
                "PROVIDER_ERROR", "CONTRACT_ERROR", "MODEL_NO_ANSWER", "EXECUTION_ERROR"}, "Unknown saved C1 error classification")
            require(not model.get("cause_correct") and "diagnosis" not in model,
                    "A failed model response cannot count as a completed correct diagnosis")
        start = time.perf_counter()
        answer = diagnose(bundle)
        elapsed = time.perf_counter() - start
        rows.append({"case_id": case_id, "cohort": truth.get("cohort", "in-pattern"),
                     "framework": truth.get("framework", "unspecified"), "ground_truth": truth["cause"],
                     "A2": {"status": "OK", "diagnosis": answer.to_dict(), "seconds": elapsed, **score(answer, truth)},
                     "C1": model})
    result = gate(rows, confirmatory and not development)
    result.update(schema=1, rows=rows, source_hashes=frozen["source_hashes"],
                  model_requests_made_by_comparison=0,
                  model_usage={"requests": len(saved), "reported_tokens": sum(r.get("usage", {}).get("total_tokens", 0) for r in saved),
                               "calls_with_usage": sum(bool(r.get("usage")) for r in saved)},
                  by_framework={framework: {v: summarize([r for r in rows if r["framework"] == framework], v) for v in ("A2", "C1")}
                                for framework in sorted({r["framework"] for r in rows})})
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("baseline", "freeze", "compare"):
        item = sub.add_parser(command)
        item.add_argument("--cases", required=True)
        item.add_argument("--output", required=True)
        if command == "freeze":
            item.add_argument("--model-manifest", required=True)
        if command == "compare":
            item.add_argument("--model-run", required=True)
            item.add_argument("--freeze", required=True)
            item.add_argument("--development", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "freeze":
            result = freeze(args.cases, args.model_manifest)
        elif args.command == "compare":
            result = compare(args.cases, args.model_run, args.freeze, args.development)
        else:
            cases = load_cases(args.cases)
            require(all(t["split"] == "dev" for _, _, t in cases),
                    "Use the frozen paired comparison for held-out cases")
            rows = [{"A2": score(diagnose(bundle), truth)} for _, bundle, truth in cases]
            result = {"status": "DEVELOPMENT_ONLY", "variant": "A2", **summarize(rows, "A2"),
                      "model_requests": 0, "dataset": Path(args.cases).as_posix(),
                      "data_sha256": fingerprint(Path(args.cases))["data"], "source_hashes": source_hashes()}
        write(args.output, result)
        print(json.dumps({k: v for k, v in result.items() if k not in ("rows", "model_manifest", "source_hashes")}, indent=2))
        return 0
    except (ValueError, KeyError, TypeError, OSError) as error:
        print(f"Study stopped: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
