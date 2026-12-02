"""Phase 4: is the model practically irreplaceable by a maintained script?

Commands (only ``model`` can make paid requests, and only with --allow-model-calls):
  build     preparer specs -> evidence, labels, authors.json, canaries.json
  baseline  A3 or A3plus on development cases (free)
  freeze    hash the frozen implementation (stage v1, then v2 with A3+)
  model     one GPT-4.1 request per case, no retries
  gate      derive A3, A3plus, H, C1g and C1 and apply the preregistered gate
"""
import argparse
from collections import Counter
import hashlib
import importlib
import json
from math import comb
from pathlib import Path
import platform
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from readiness_agent.errors import ContractError, ModelNoAnswer, ProviderError
from readiness_agent.evaluation import load_cases, score
from readiness_agent.llm import PROMPT, SCHEMA
from readiness_agent.models import Bundle

from experiments.phase4_irreplaceability import a3, build as builder, system

POLICY = {"cases_per_author": 6, "authors": 10, "faults": 40, "controls": 20,
          "min_supported_gain_cases": 12, "max_provider_errors": 6, "min_correct_controls": 19,
          "max_sign_test_p": 0.05}
MODEL_SETTINGS = {"provider": "azure", "api_version": "2024-10-21", "request_settings": {"max_tokens": 700, "temperature": 0},
                  "min_request_interval_seconds": 15}
RATES_PLN_PER_1K = {"input": 0.0079, "output": 0.0316, "vat": 0.23}
V1_FILES = ["experiments/phase4_irreplaceability/PROTOCOL.md", "experiments/phase4_irreplaceability/CARDS.md",
            "experiments/phase4_irreplaceability/a3.py", "experiments/phase4_irreplaceability/system.py",
            "experiments/phase4_irreplaceability/build.py", "experiments/phase4_irreplaceability/study.py"]
A3PLUS_FILE = "experiments/phase4_irreplaceability/a3_plus.py"


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def text_hash(path):
    """Hash text with normalised newlines so Windows and Linux checkouts agree."""
    return hashlib.sha256(Path(path).read_text(encoding="utf-8").encode("utf-8")).hexdigest()


def code_hashes(stage):
    paths = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "src/readiness_agent").glob("*.py"))
    paths += V1_FILES + ([A3PLUS_FILE] if stage == "v2" else [])
    return {p: text_hash(ROOT / p) for p in paths}


def data_hashes(cases):
    cases = Path(cases)
    return {p.relative_to(cases).as_posix(): text_hash(p) for p in sorted(cases.rglob("*.json"))}


def a3_plus():
    require((ROOT / A3PLUS_FILE).is_file(), "A3+ does not exist yet; run the catch-up step first")
    return importlib.import_module("experiments.phase4_irreplaceability.a3_plus")


# ---------------------------------------------------------------- build

def build_command(specs_dir, split, output):
    specs = [read(p) for p in sorted(Path(specs_dir).glob("*.json"))]
    require(specs, "No preparer specs found")
    built = builder.build(specs, split)
    output = Path(output)
    require(not output.exists(), "Output directory already exists; datasets are never overwritten")
    authors, canaries = {}, {}
    for case_id, (bundle, label, author, canary) in built.items():
        write(output / "evidence" / f"{case_id}.json", bundle)
        write(output / "labels" / f"{case_id}.json", label)
        authors[case_id] = author
        diagnosis, reason = a3.diagnose_with_reason(Bundle.parse(canary))
        canaries[case_id] = {"expected": label["cause"], "a3_on_canonical_log": diagnosis.cause,
                             "reason": reason, "passed": diagnosis.cause == label["cause"]}
    write(output / "authors.json", authors)
    write(output / "canaries.json", canaries)
    load_cases(output)  # re-validate with the shared loader
    return {"cases": len(built), "authors": len({a["author"] for a in authors.values()}),
            "canaries_passed": sum(c["passed"] for c in canaries.values()),
            "cohorts": dict(Counter(builder.CAUSE[c.split("-", 1)[1]] for c in built))}


# ---------------------------------------------------------------- baseline (development only)

def supported(row):
    return bool(row.get("cause_correct") and row.get("rubric_evidence_covered") is not False)


def summarize(rows):
    return {"cases": len(rows), "cause_correct": sum(bool(r.get("cause_correct")) for r in rows),
            "supported_correct": sum(supported(r) for r in rows),
            "wrong_or_invalid_conclusions": sum(bool(r.get("cause_mismatch")) or r.get("error_kind") == "CONTRACT_ERROR"
                                                for r in rows),
            "citation_gaps": sum(r.get("citation_coverage_gap") is True for r in rows),
            "provider_errors": sum(r.get("error_kind") == "PROVIDER_ERROR" for r in rows),
            "contract_errors": sum(r.get("error_kind") == "CONTRACT_ERROR" for r in rows),
            "no_answers": sum(r.get("error_kind") == "MODEL_NO_ANSWER" for r in rows),
            "model_calls": sum(bool(r.get("model_used")) for r in rows)}


def baseline_command(variant, cases_dir):
    cases = load_cases(cases_dir)
    require(all(t["split"] == "dev" for _, _, t in cases), "Held-out cases are scored only by the gate")
    module = a3 if variant == "A3" else a3_plus()
    rows = []
    for case_id, bundle, truth in cases:
        diagnosis, reason = module.diagnose_with_reason(bundle)
        rows.append({"case_id": case_id, "ground_truth": truth["cause"], "scenario": truth.get("scenario"),
                     "diagnosis": diagnosis.to_dict(), "reason": reason, **score(diagnosis, truth)})
    return {"status": "DEVELOPMENT_ONLY", "variant": variant, **summarize(rows), "rows": rows}


# ---------------------------------------------------------------- freeze

def freeze_command(stage, dev_cases=None, catch_up=None, v1=None):
    require(stage in ("v1", "v2"), "Stage must be v1 or v2")
    result = {"schema": 1, "stage": stage, "python": platform.python_version(), "code": code_hashes(stage),
              "prompt_sha256": hashlib.sha256(PROMPT.encode()).hexdigest(),
              "output_schema_sha256": hashlib.sha256(json.dumps(SCHEMA, sort_keys=True).encode()).hexdigest(),
              "policy": POLICY, "model_settings": MODEL_SETTINGS,
              "chronology_limit": "Commit this file before the next preparation step; the file cannot prove the order."}
    if stage == "v2":
        require(dev_cases and catch_up and v1, "Stage v2 needs --dev-cases, --catch-up-record and --v1")
        previous = read(v1)
        require(previous.get("stage") == "v1", "--v1 must be the stage-v1 freeze")
        unchanged = {p: h for p, h in result["code"].items() if p != A3PLUS_FILE}
        require(unchanged == previous["code"], "Code frozen at v1 changed before v2")
        result.update(v1_sha256=text_hash(v1), dev_data=data_hashes(dev_cases), catch_up_record=read(catch_up))
    return result


def verify_freeze(freeze):
    require(freeze.get("schema") == 1 and freeze.get("stage") == "v2", "Use the stage-v2 freeze")
    require(freeze["code"] == code_hashes("v2"), "Frozen phase-4 code changed after the v2 freeze")
    require(freeze["policy"] == POLICY and freeze["model_settings"] == MODEL_SETTINGS, "Frozen policy changed")
    require(freeze["prompt_sha256"] == hashlib.sha256(PROMPT.encode()).hexdigest(), "Model prompt changed")


# ---------------------------------------------------------------- model

def model_command(cases_dir, freeze_path, output, allow):
    require(allow, "Use --allow-model-calls for chargeable provider requests")
    from readiness_agent.llm import ModelClient
    freeze = read(freeze_path)
    verify_freeze(freeze)
    cases = load_cases(cases_dir)
    client = ModelClient.from_env()
    settings = {"provider": client.provider, "api_version": client.api_version,
                "request_settings": client.request_settings,
                "min_request_interval_seconds": client.min_request_interval_seconds}
    require(settings == MODEL_SETTINGS, f"Model settings differ from the protocol: {settings}")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    write(output / "run.json", {"schema": 1, "split": cases[0][2]["split"], "cases": len(cases),
                                "freeze_code": freeze["code"], "data": data_hashes(cases_dir),
                                "deployment": client.model, "settings": settings,
                                "endpoint_sha256": hashlib.sha256(client.endpoint.encode()).hexdigest(),
                                "python": platform.python_version(), "retries": 0,
                                "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    for case_id, bundle, truth in cases:
        row = {"case_id": case_id, "status": "ERROR", "usage": {}}
        started = time.perf_counter()
        try:
            diagnosis, row["usage"] = client.diagnose(bundle)
            row.update(status="OK", diagnosis=diagnosis.to_dict())
        except ModelNoAnswer as error:
            row.update(error_kind="MODEL_NO_ANSWER", no_answer_reason=error.reason)
        except ContractError:
            row["error_kind"] = "CONTRACT_ERROR"
        except ProviderError as error:
            row.update(error_kind="PROVIDER_ERROR", provider_error=error.details)
        except Exception:
            row["error_kind"] = "EXECUTION_ERROR"
        row["seconds"] = time.perf_counter() - started
        write(output / f"{case_id}.json", row)
    return {"requests": len(cases), "output": output.as_posix()}


# ---------------------------------------------------------------- gate

def sign_test(wins, losses):
    n = wins + losses
    return sum(comb(n, k) for k in range(wins, n + 1)) / 2 ** n if n else 1.0


def gate_command(cases_dir, freeze_path, model_run, development=False):
    freeze = read(freeze_path)
    verify_freeze(freeze)
    cases = load_cases(cases_dir)
    split = cases[0][2]["split"]
    confirmatory = split == "held-out" and not development
    require(split == "held-out" or development, "Development gates need --development")
    folder = Path(cases_dir)
    authors, canaries = read(folder / "authors.json"), read(folder / "canaries.json")
    ids = {case_id for case_id, _, _ in cases}
    require(set(authors) == ids and set(canaries) == ids, "authors.json/canaries.json do not match the cases")
    run = read(Path(model_run) / "run.json")
    require(run["freeze_code"] == freeze["code"], "Model run used different code")
    require(run["data"] == data_hashes(cases_dir), "Model run used different evidence")
    require(run["settings"] == MODEL_SETTINGS and run.get("retries") == 0, "Model run settings differ")
    plus = a3_plus()
    rows = []
    for case_id, bundle, truth in cases:
        model_row = read(Path(model_run) / f"{case_id}.json")
        require(model_row.get("case_id") == case_id, f"Model row mismatch for {case_id}")
        a3_pair = a3.diagnose_with_reason(bundle)
        derived = system.system_results(bundle, truth, a3_pair, model_row)
        rows.append({"case_id": case_id, **authors[case_id], "scenario": truth["scenario"],
                     "cohort": truth["cohort"], "ground_truth": truth["cause"],
                     "A3": system.script_result(a3_pair, truth),
                     "A3plus": system.script_result(plus.diagnose_with_reason(bundle), truth),
                     **derived, "usage": model_row.get("usage", {})})
    variants = ("A3", "A3plus", "H", "C1g", "C1")
    totals = {v: summarize([r[v] for r in rows]) for v in variants}
    controls = {v: sum(bool(r[v].get("cause_correct")) for r in rows if r["cohort"] == "control") for v in variants}
    per_author = {}
    for author in sorted({r["author"] for r in rows}):
        mine = [r for r in rows if r["author"] == author]
        per_author[author] = {v: sum(supported(r[v]) for r in mine) for v in variants}
        per_author[author].update(language=mine[0]["language"], preparer_model=mine[0]["preparer_model"])
    wins = sum(a["H"] > a["A3plus"] for a in per_author.values())
    losses = sum(a["H"] < a["A3plus"] for a in per_author.values())
    p = sign_test(wins, losses)
    h, plus_total, base = (totals[v]["supported_correct"] for v in ("H", "A3plus", "A3"))
    checks = {
        "design_complete": (len(per_author) == POLICY["authors"]
                            and all(sum(r["author"] == a for r in rows) == POLICY["cases_per_author"] for a in per_author)
                            and sum(r["cohort"] == "control" for r in rows) == POLICY["controls"]
                            and sum(r["cohort"] == "out-of-pattern" for r in rows) == POLICY["faults"]),
        "canaries_passed": all(c["passed"] for c in canaries.values()),
        "provider_available": totals["H"]["provider_errors"] <= POLICY["max_provider_errors"],
        "gain_over_maintained_script_at_least_12": h - plus_total >= POLICY["min_supported_gain_cases"],
        "no_extra_wrong_or_invalid_conclusions": (totals["H"]["wrong_or_invalid_conclusions"]
                                                  <= totals["A3plus"]["wrong_or_invalid_conclusions"]),
        "at_least_19_correct_controls": controls["H"] >= POLICY["min_correct_controls"],
        "author_sign_test_below_005": p < POLICY["max_sign_test_p"],
        "gain_over_unmaintained_script_at_least_12": h - base >= POLICY["min_supported_gain_cases"],
    }
    safe = checks["no_extra_wrong_or_invalid_conclusions"] and checks["at_least_19_correct_controls"]
    if not confirmatory or not checks["design_complete"]:
        verdict = "DEVELOPMENT_ONLY"
    elif not checks["canaries_passed"] or not checks["provider_available"]:
        verdict = "INCONCLUSIVE"
    elif safe and checks["gain_over_maintained_script_at_least_12"] and checks["author_sign_test_below_005"]:
        verdict = "PRACTICALLY_IRREPLACEABLE"
    elif safe and checks["gain_over_unmaintained_script_at_least_12"]:
        verdict = "REPLACEABLE_WITH_MAINTENANCE"
    else:
        verdict = "NO_PRACTICAL_ADVANTAGE"
    usage = [r["usage"] for r in rows]
    tokens_in = sum(u.get("prompt_tokens", 0) for u in usage)
    tokens_out = sum(u.get("completion_tokens", 0) for u in usage)
    net = tokens_in / 1000 * RATES_PLN_PER_1K["input"] + tokens_out / 1000 * RATES_PLN_PER_1K["output"]

    def breakdown(key):
        return {value: {v: summarize([r[v] for r in rows if r[key] == value]) for v in variants}
                for value in sorted({r[key] for r in rows})}

    return {"schema": 1, "verdict": verdict, "checks": checks, "policy": POLICY, "split": split,
            "totals": totals, "correct_controls": controls,
            "supported_gain_cases": {"H_minus_A3plus": h - plus_total, "H_minus_A3": h - base,
                                     "A3plus_minus_A3": plus_total - base},
            "author_sign_test": {"H_wins": wins, "H_losses": losses, "ties": len(per_author) - wins - losses,
                                 "one_sided_p": p},
            "per_author": per_author, "by_scenario": breakdown("scenario"), "by_language": breakdown("language"),
            "model_usage": {"requests": len(rows), "prompt_tokens": tokens_in, "completion_tokens": tokens_out,
                            "estimated_pln_net": round(net, 4),
                            "estimated_pln_with_vat": round(net * (1 + RATES_PLN_PER_1K["vat"]), 4),
                            "H_model_calls_if_run_as_cascade": totals["H"]["model_calls"]},
            "catch_up_record": freeze.get("catch_up_record"),
            "caveat": ("Cases were written by AI preparers, not people. A win concerns this frozen script, "
                       "this maintenance budget and this cohort only."),
            "rows": rows}


# ---------------------------------------------------------------- CLI

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    item = sub.add_parser("build")
    item.add_argument("--specs", required=True)
    item.add_argument("--split", required=True, choices=("dev", "held-out"))
    item.add_argument("--output", required=True)
    item = sub.add_parser("baseline")
    item.add_argument("--variant", required=True, choices=("A3", "A3plus"))
    item.add_argument("--cases", required=True)
    item.add_argument("--output", required=True)
    item = sub.add_parser("freeze")
    item.add_argument("--stage", required=True, choices=("v1", "v2"))
    item.add_argument("--output", required=True)
    item.add_argument("--dev-cases")
    item.add_argument("--catch-up-record")
    item.add_argument("--v1")
    item = sub.add_parser("model")
    item.add_argument("--cases", required=True)
    item.add_argument("--freeze", required=True)
    item.add_argument("--output", required=True)
    item.add_argument("--allow-model-calls", action="store_true")
    item = sub.add_parser("gate")
    item.add_argument("--cases", required=True)
    item.add_argument("--freeze", required=True)
    item.add_argument("--model-run", required=True)
    item.add_argument("--output", required=True)
    item.add_argument("--development", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            print(json.dumps(build_command(args.specs, args.split, args.output), indent=2))
            return 0
        if args.command == "model":
            print(json.dumps(model_command(args.cases, args.freeze, args.output, args.allow_model_calls), indent=2))
            return 0
        if args.command == "baseline":
            result = baseline_command(args.variant, args.cases)
        elif args.command == "freeze":
            result = freeze_command(args.stage, args.dev_cases, args.catch_up_record, args.v1)
        else:
            result = gate_command(args.cases, args.freeze, args.model_run, args.development)
        write(args.output, result)
        print(json.dumps({k: v for k, v in result.items() if k not in ("rows", "code", "dev_data", "per_author",
                                                                      "by_scenario", "by_language")}, indent=2))
        return 0
    except (ValueError, KeyError, TypeError, OSError) as error:
        print(f"Phase 4 stopped: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
