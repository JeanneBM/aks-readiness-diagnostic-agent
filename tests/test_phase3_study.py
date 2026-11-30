"""Regression and study-logic tests. Scripted replies here are not LLM results."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from experiments.phase3_readiness import study
from experiments.phase3_readiness.baseline_v2 import diagnose, log_facts
from readiness_agent.evaluation import evaluate, fingerprint, load_cases, model_configuration, score
from readiness_agent.models import Bundle

ROOT = Path(__file__).resolve().parents[1]
DEV = ROOT / "data/dev-phase2-synthetic"


class A2Tests(unittest.TestCase):
    def test_known_development_fixtures_have_correct_supported_answers(self):
        for folder in ("data/dev", "data/dev-phase2-synthetic"):
            for case_id, bundle, truth in load_cases(ROOT / folder):
                result = score(diagnose(bundle), truth)
                with self.subTest(folder=folder, case=case_id):
                    self.assertTrue(result["cause_correct"])
                    self.assertFalse(result["diagnostic_risk"])

    def test_dependency_connection_error_is_not_listener_evidence(self):
        text = json.dumps({"msg": "dependency check failed", "dependency": "inventory",
                           "err": 'Get "http://dependency:9000/health": connection refused'})
        ports, routes, tables, dependency = log_facts(text)
        self.assertEqual((ports, routes, tables), (set(), set(), []))
        self.assertTrue(dependency)
        self.assertEqual(log_facts("Listening on 0.0.0.0:" + "9" * 5000)[0], set())

    def test_route_table_adapter_does_not_assume_a_conventional_ready_path(self):
        bundle = Bundle.parse({"schema": 1, "target": "test", "observations": [
            {"id": "status", "kind": "pod_status", "source": "s", "text": "Ready=False"},
            {"id": "probe", "kind": "probe_config", "source": "s", "text": '{"port":19001,"path":"/old-health"}'},
            {"id": "events", "kind": "probe_result", "source": "s", "text": "Readiness probe failed: HTTP probe failed with statuscode: 404"},
            {"id": "logs", "kind": "app_log", "source": "s", "text": "routes mounted: GET /alive, GET /custom-check"}]})
        self.assertEqual(diagnose(bundle).cause, "probe_path_mismatch")
        value = bundle.to_dict()
        value["observations"][-1]["text"] = "GET /old-health -> 404"
        self.assertEqual(diagnose(Bundle.parse(value)).cause, "insufficient_evidence")

    def test_competing_supported_causes_require_abstention(self):
        value = load_cases(DEV)[1][1].to_dict()
        for observation in value["observations"]:
            if observation["id"] == "events":
                observation["text"] += "\nReadiness probe failed: HTTP probe failed with statuscode: 503"
            if observation["kind"] == "app_log":
                observation["text"] += '\n{"msg":"dependency check failed","dependency":"inventory"}'
        self.assertEqual(diagnose(Bundle.parse(value)).cause, "insufficient_evidence")


def paired_examples():
    rows = []
    for cohort in ("in-pattern", "out-of-pattern", "control"):
        for i in range(20):
            good = {"status": "OK", "cause_correct": True, "rubric_evidence_covered": True,
                    "cause_mismatch": False, "citation_coverage_gap": False}
            baseline = {**good, "cause_correct": False} if cohort == "out-of-pattern" else good
            rows.append({"case_id": f"{cohort}-{i}", "cohort": cohort,
                         "A2": copy.deepcopy(baseline), "C1": copy.deepcopy(good)})
    return rows


class StudyTests(unittest.TestCase):
    def test_gate_can_find_large_supported_advantage_but_not_on_development_data(self):
        rows = paired_examples()
        result = study.gate(rows, True)
        self.assertEqual(result["verdict"], "STRONG_ADVANTAGE")
        self.assertGreater(result["supported_accuracy_gain_pp"], 30)
        self.assertEqual(study.gate(rows, False)["verdict"], "DEVELOPMENT_ONLY")
        self.assertEqual(study.gate(rows[:13], True)["verdict"], "DEVELOPMENT_ONLY")

    def test_extra_wrong_controls_block_a_high_accuracy_result(self):
        rows = paired_examples()
        for row in rows[-2:]:
            row["C1"].update(cause_correct=False, cause_mismatch=True)
        result = study.gate(rows, True)
        self.assertEqual(result["verdict"], "NO_STRONG_ADVANTAGE")
        self.assertFalse(result["checks"]["no_extra_wrong_or_invalid_conclusions"])
        self.assertFalse(result["checks"]["at_least_19_correct_controls"])

    def test_cause_accuracy_without_required_citations_is_not_enough(self):
        rows = paired_examples()
        for row in rows[20:29]:
            row["C1"].update(rubric_evidence_covered=False, citation_coverage_gap=True)
        result = study.gate(rows, True)
        self.assertEqual(result["variants"]["C1"]["cause_correct"], 60)
        self.assertEqual(result["verdict"], "NO_STRONG_ADVANTAGE")

    def test_provider_failures_remain_in_the_denominator(self):
        rows = paired_examples()
        for row in rows[20:27]:
            row["C1"] = {"status": "ERROR", "error_kind": "PROVIDER_ERROR"}
        result = study.gate(rows, True)
        self.assertEqual(result["variants"]["C1"]["cases"], 60)
        self.assertEqual(result["verdict"], "INCONCLUSIVE")

    def test_frozen_saved_comparison_runs_offline_and_detects_drift(self):
        class Scripted:
            provider, model, endpoint, api_version = "azure", "scripted", "https://example.openai.azure.com", "test"
            request_settings = {"temperature": 0, "max_tokens": 700}
            def diagnose(self, bundle):
                return diagnose(bundle), {"total_tokens": 1}
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            client = Scripted()
            model_manifest = temp / "model.json"
            model_manifest.write_text(json.dumps(fingerprint(DEV, model_configuration(client))))
            frozen = study.freeze(DEV, model_manifest)
            freeze_path = temp / "study.json"
            freeze_path.write_text(json.dumps(frozen))
            evaluate(DEV, temp / "model-run", ["C1"], client, manifest=model_manifest)
            result = study.compare(DEV, temp / "model-run", freeze_path, development=True)
            self.assertEqual(result["verdict"], "DEVELOPMENT_ONLY")
            self.assertEqual(result["variants"]["A2"]["supported_correct"], 13)
            self.assertEqual(result["model_requests_made_by_comparison"], 0)
            with self.assertRaisesRegex(ValueError, "Development comparisons"):
                study.compare(DEV, temp / "model-run", freeze_path)
            frozen["source_hashes"]["experiments/phase3_readiness/baseline_v2.py"] = "drift"
            freeze_path.write_text(json.dumps(frozen))
            with self.assertRaisesRegex(ValueError, "Frozen study code"):
                study.compare(DEV, temp / "model-run", freeze_path, development=True)


if __name__ == "__main__":
    unittest.main()
