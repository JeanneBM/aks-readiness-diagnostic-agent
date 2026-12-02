"""Phase-4 offline tests. Scripted model rows here are not LLM results."""
import copy
from pathlib import Path
import tempfile
import unittest

from experiments.phase4_irreplaceability import a3, build as builder, study, system
from readiness_agent.evaluation import load_cases, score
from readiness_agent.models import Bundle, Diagnosis, RECOMMENDATIONS

ROOT = Path(__file__).resolve().parents[1]


def spec(author="T01"):
    start = ["INFO orders-api 2.4.1 starting", "INFO config loaded from env", "INFO HTTP server listening on :8080"]
    return {"author": author, "stack": "Go net/http, slog text handler", "cases": [
        {"case": "port", "listener_port": 9090,
         "startup_lines": ["INFO orders-api 2.4.1 starting", "INFO config loaded", "INFO HTTP server listening on :9090"],
         "recent_lines": ["INFO heartbeat ok"]},
        {"case": "path", "readiness_route": "/internal/ready",
         "startup_lines": ["INFO orders-api 2.4.1 starting", "INFO registered readiness handler at /internal/ready",
                           "INFO serving on :8080"],
         "recent_lines": ["INFO heartbeat ok"]},
        {"case": "dependency-1", "dependency_name": "postgres", "startup_lines": start,
         "recent_lines": ["ERROR readiness: postgres unreachable (dial tcp 10.0.0.5:5432: connect: connection refused)"]},
        {"case": "dependency-2", "dependency_name": "redis", "startup_lines": start,
         "recent_lines": ["WARN redis ping timed out after 2s, marking not ready"]},
        {"case": "K1", "startup_lines": start, "recent_lines": ["INFO not ready yet: warming up product catalogue"]},
        {"case": "K2", "startup_lines": start, "recent_lines": ["INFO tick"]},
    ]}


def built(author="T01"):
    return {k: (Bundle.parse(b), label, record, Bundle.parse(c))
            for k, (b, label, record, c) in builder.build([spec(author)], "held-out").items()}


def row(cause, ids, summary="scripted"):
    return {"case_id": "x", "status": "OK", "diagnosis": {
        "cause": cause, "summary": summary, "evidence_ids": ids,
        "recommendation": RECOMMENDATIONS[cause], "uncertainty": "scripted"}}


class A3Tests(unittest.TestCase):
    def test_known_development_fixtures_have_supported_answers(self):
        for folder in ("data/dev", "data/dev-phase2-synthetic", "data/recorded-dev/2026-11-02-kind"):
            for case_id, bundle, truth in load_cases(ROOT / folder):
                result = score(a3.diagnose(bundle), truth)
                with self.subTest(folder=folder, case=case_id):
                    self.assertTrue(result["cause_correct"])
                    self.assertFalse(result["diagnostic_risk"])

    def test_built_cases_are_read_by_the_script(self):
        for case_id, (bundle, label, _, _) in built().items():
            with self.subTest(case=case_id):
                self.assertEqual(a3.diagnose(bundle).cause, label["cause"])

    def test_reasons_route_only_unreadable_evidence(self):
        cases = built()
        self.assertEqual(a3.diagnose_with_reason(cases["T01-K2"][0])[1], "unrecognized")
        self.assertEqual(a3.diagnose_with_reason(cases["T01-K1"][0])[1], "no_supported_cause")
        self.assertEqual(a3.diagnose_with_reason(cases["T01-port"][0])[1], "concluded")
        contradictory = cases["T01-dependency-1"][0].to_dict()
        contradictory["observations"][0]["text"] = "Ready=True"
        self.assertEqual(a3.diagnose_with_reason(Bundle.parse(contradictory))[1], "contradictory")

    def test_polish_dependency_wording(self):
        text = "WARN [gotowość] Baza zamówień (orders-db) nie odpowiada od 40 s, zgłaszam brak gotowości"
        self.assertEqual(len(a3.dependency_lines(text)[0]), 1)

    def test_loopback_listener_on_probe_port_is_not_a_port_mismatch(self):
        self.assertEqual(a3.listeners("Server listening at http://127.0.0.1:8080"), {8080: True})

    def test_request_logs_are_not_route_declarations(self):
        self.assertEqual(a3.routes("GET /readiness -> 404\nNot Found: /health/readiness"), (set(), []))
        self.assertEqual(a3.routes("Readiness route registered: GET /ready")[0], {"/ready"})


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.cases = built()

    def test_conclusion_without_cited_log_is_withheld(self):
        bundle = self.cases["T01-dependency-1"][0]
        diagnosis = Diagnosis.parse(row("dependency_unavailable", ["events"])["diagnosis"], bundle)
        self.assertEqual(system.guard(diagnosis, bundle)[0].cause, "insufficient_evidence")

    def test_passing_conclusion_gets_verified_kube_ids(self):
        bundle = self.cases["T01-port"][0]
        diagnosis = Diagnosis.parse(row("probe_port_mismatch", ["startup"])["diagnosis"], bundle)
        guarded, outcome = system.guard(diagnosis, bundle)
        self.assertEqual(outcome, "passed")
        self.assertEqual(set(guarded.evidence_ids), {"startup", "probe", "events"})

    def test_cause_needs_the_matching_probe_failure(self):
        bundle = self.cases["T01-port"][0]  # connection refused, no HTTP status
        diagnosis = Diagnosis.parse(row("dependency_unavailable", ["logs"])["diagnosis"], bundle)
        self.assertEqual(system.guard(diagnosis, bundle)[1], "withheld:no_matching_probe_failure")


class SystemTests(unittest.TestCase):
    def setUp(self):
        self.cases = built()

    def test_cascade_uses_the_model_only_for_unrecognized_evidence(self):
        bundle, label, _, _ = self.cases["T01-K2"]
        model = row("dependency_unavailable", ["events", "logs"])
        result = system.system_results(bundle, label, a3.diagnose_with_reason(bundle), model)
        self.assertTrue(result["H"]["model_used"])
        self.assertTrue(result["H"]["cause_mismatch"])  # the guard cannot rescue a wrong reading
        bundle, label, _, _ = self.cases["T01-K1"]
        result = system.system_results(bundle, label, a3.diagnose_with_reason(bundle), model)
        self.assertFalse(result["H"]["model_used"])
        self.assertTrue(result["H"]["cause_correct"])
        self.assertTrue(result["C1g"]["cause_mismatch"])

    def test_errors_never_count_as_correct(self):
        bundle, label, _, _ = self.cases["T01-K2"]
        failed = {"case_id": "x", "status": "ERROR", "error_kind": "PROVIDER_ERROR"}
        result = system.system_results(bundle, label, a3.diagnose_with_reason(bundle), failed)
        self.assertFalse(result["H"]["cause_correct"])
        self.assertEqual(result["H"]["error_kind"], "PROVIDER_ERROR")


class BuildTests(unittest.TestCase):
    def test_spec_validation_is_mechanical(self):
        broken = copy.deepcopy(spec())
        broken["cases"][0]["listener_port"] = 8080
        with self.assertRaisesRegex(ValueError, "must differ"):
            builder.build([broken], "held-out")
        broken = copy.deepcopy(spec())
        broken["cases"].pop()
        with self.assertRaisesRegex(ValueError, "cases must be exactly"):
            builder.build([broken], "held-out")
        with self.assertRaisesRegex(ValueError, "distinct Txx"):
            builder.build([spec("D01")], "held-out")

    def test_dataset_round_trip_and_canaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            specs, out = Path(tmp) / "specs", Path(tmp) / "out"
            specs.mkdir()
            study.write(specs / "T01.json", spec())
            summary = study.build_command(specs, "held-out", out)
            self.assertEqual((summary["cases"], summary["canaries_passed"]), (6, 6))
            self.assertEqual(len(load_cases(out)), 6)
            with self.assertRaisesRegex(ValueError, "never overwritten"):
                study.build_command(specs, "held-out", out)


class GateTests(unittest.TestCase):
    def test_sign_test(self):
        self.assertAlmostEqual(study.sign_test(9, 1), 11 / 1024)
        self.assertAlmostEqual(study.sign_test(8, 2), 56 / 1024)
        self.assertEqual(study.sign_test(0, 0), 1.0)


if __name__ == "__main__":
    unittest.main()
