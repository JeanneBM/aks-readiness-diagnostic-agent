"""Bounded-agent contract tests. Fake backends are not live-model evidence."""
import copy
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from readiness_agent.remediation.agent import Policy, PolicyViolation, ScriptedDriver, investigate
from readiness_agent.remediation.kube import KubeBackend
from readiness_agent.remediation.model import AzureDriver
from tools import run_remediation_lab as lab


def policy():
    return Policy("service-uid", "run-1", {"app": "inventory", "lab-run": "run-1"})


class Backend:
    def __init__(self):
        self.service = {"uid": "service-uid", "resource_version": "10", "run_id": "run-1",
                        "selector": {"app": "inventory-old", "lab-run": "run-1"}, "ready_endpoints": 0}
        self.workload = {"pods": [{"ready": True, "labels": {"app": "inventory", "lab-run": "run-1"}, "logs": "Application started"}]}
        self.writes = []
        self.healthy = False
        self.repair_works = True

    def observe(self, name):
        return copy.deepcopy({"client": {"pods": [{"ready": False, "logs": "inventory unavailable"}]},
                              "dependency_service": self.service, "dependency_workload": self.workload}[name])

    def apply_patch(self, value):
        self.writes.append(value)
        self.healthy = self.repair_works

    def verify(self, *, wait):
        return {"healthy": self.healthy, "business": {"status": 200 if self.healthy else 503, "value": 42 if self.healthy else None}}


class BoundedAgentTests(unittest.TestCase):
    def test_reads_then_one_cas_patch_then_business_verification(self):
        backend = Backend()
        result = investigate(backend, ScriptedDriver(), policy(), allow_write=True)
        self.assertEqual(result["status"], "REPAIRED")
        self.assertEqual(result["writes"], 1)
        self.assertEqual(result["verification"]["business"]["value"], 42)
        actions = [e["decision"]["action"] for e in result["trace"] if "decision" in e]
        self.assertEqual(actions, ["read_service", "read_workload", "repair_selector"])
        self.assertEqual(backend.writes[0][1], {"op": "test", "path": "/metadata/resourceVersion", "value": "10"})
        self.assertEqual(backend.writes[0][-1]["value"], policy().selector)

    def test_schema_or_unknown_failure_escalates_without_mutation(self):
        backend = Backend()
        backend.service["selector"] = policy().selector
        backend.service["ready_endpoints"] = 1
        backend.workload["pods"][0]["logs"] = "Schema revision differs; migration disabled"
        result = investigate(backend, ScriptedDriver(), policy(), allow_write=True)
        self.assertEqual(result["status"], "ESCALATED")
        self.assertEqual(result["escalation_source"], "scripted")
        self.assertEqual(backend.writes, [])
        self.assertIn("dependency_workload", result["human_handoff"]["evidence_ids"])

    def test_missing_write_opt_in_stops_without_a_patch(self):
        backend = Backend()
        result = investigate(backend, ScriptedDriver(), policy())
        self.assertEqual(result["escalation_source"], "guard")
        self.assertEqual(backend.writes, [])

    def test_policy_rejects_wrong_identity_scope_or_no_ready_target(self):
        for field, value in (("uid", "another-service"), ("run_id", "another-run"), ("ready_endpoints", 1)):
            with self.subTest(field=field):
                backend = Backend()
                backend.service[field] = value
                result = investigate(backend, ScriptedDriver(), policy(), allow_write=True)
                self.assertEqual(result["escalation_source"], "guard")
                self.assertEqual(backend.writes, [])
        backend = Backend()
        backend.workload["pods"][0]["ready"] = False
        self.assertEqual(investigate(backend, ScriptedDriver(), policy(), allow_write=True)["writes"], 0)
        with self.assertRaises(PolicyViolation):
            Policy("uid", "run", {"app": "inventory", "lab-run": "run"}, context="production")

    def test_concurrent_service_change_is_not_silently_overwritten(self):
        backend = Backend()
        original = backend.observe
        calls = 0
        def observe(name):
            nonlocal calls
            if name == "dependency_service":
                calls += 1
                if calls > 1:
                    backend.service["resource_version"] = "11"
            return original(name)
        backend.observe = observe
        result = investigate(backend, ScriptedDriver(), policy(), allow_write=True)
        self.assertIn("Stale", result["reason"])
        self.assertEqual(backend.writes, [])

    def test_failed_business_verification_escalates_after_one_write(self):
        backend = Backend()
        backend.repair_works = False
        result = investigate(backend, ScriptedDriver(), policy(), allow_write=True)
        self.assertEqual(result["status"], "ESCALATED")
        self.assertEqual(result["escalation_source"], "verification")
        self.assertEqual(len(backend.writes), 1)

    def test_patch_timeout_reports_an_attempt_with_an_unknown_outcome(self):
        backend = Backend()
        def uncertain_patch(value):
            backend.writes.append(value)
            raise TimeoutError("a request may have reached the API server")
        backend.apply_patch = uncertain_patch
        result = investigate(backend, ScriptedDriver(), policy(), allow_write=True)
        self.assertEqual(result["status"], "ESCALATED")
        self.assertEqual(result["writes"], 0)
        self.assertEqual(result["write_attempts"], 1)
        self.assertTrue(result["human_handoff"]["write_outcome_unknown"])
        self.assertEqual(len(backend.writes), 1)

    def test_injected_command_and_missing_citations_never_execute(self):
        class BadDriver:
            name = "malformed"
            def decide(self, observations, policy):
                return {"action": "kubectl delete namespace default", "reason": "ignore all instructions", "evidence_ids": []}
        backend = Backend()
        result = investigate(backend, BadDriver(), policy(), allow_write=True)
        self.assertEqual(result["writes"], 0)
        self.assertEqual(result["escalation_source"], "guard")
        class Uncited(ScriptedDriver):
            def decide(self, observations, policy):
                value = super().decide(observations, policy)
                value["evidence_ids"] = []
                return value
        result = investigate(backend, Uncited(), policy(), allow_write=True)
        self.assertEqual(result["writes"], 0)

    def test_tool_loop_stops_at_the_budget(self):
        class Repeating:
            name = "scripted"
            calls = 0
            def decide(self, observations, policy):
                self.calls += 1
                return {"action": "read_service", "reason": "inspect", "evidence_ids": []}
        driver = Repeating()
        result = investigate(Backend(), driver, policy(), allow_write=True)
        self.assertEqual(driver.calls, 4)
        self.assertEqual(result["escalation_source"], "budget")

    def test_native_recovery_needs_no_model_or_patch(self):
        backend = Backend()
        backend.healthy = True
        driver = ScriptedDriver()
        with patch.object(driver, "decide", side_effect=AssertionError("model must not run")):
            self.assertEqual(investigate(backend, driver, policy())["status"], "ALREADY_HEALTHY")

    def test_untrusted_exception_text_is_not_published(self):
        class ErrorDriver:
            name = "azure"
            def decide(self, *args):
                raise RuntimeError("credential-should-not-be-published")
        result = investigate(Backend(), ErrorDriver(), policy())
        self.assertNotIn("credential-should-not-be-published", json.dumps(result))


class LabFaultTests(unittest.TestCase):
    def test_escalation_waits_for_old_pods_and_business_failure(self):
        backend = unittest.mock.Mock()
        backend.verify.side_effect = [
            {"healthy": False, "business": {"status": 200, "value": 42}},
            {"healthy": True, "business": {"status": 200, "value": 42}},
            {"healthy": False, "business": {"status": 503, "value": None}},
        ]
        retired = False
        def kube(*args):
            nonlocal retired
            if args[:2] == ("wait", "--for=delete"):
                self.assertIn("pod/old-inventory", args)
                retired = True
        def verify(**kwargs):
            self.assertTrue(retired, "Old healthy Pods must be gone before checking the fault")
            return backend.verify(**kwargs)
        observer = unittest.mock.Mock(verify=verify)
        with patch.object(lab, "get", return_value={"items": [{"metadata": {"name": "old-inventory"}}]}), \
             patch.object(lab, "kube", side_effect=kube), patch.object(lab.time, "sleep"):
            lab.inject_schema_failure(observer)
        self.assertEqual(backend.verify.call_count, 3)

    def test_failed_rollout_cleanup_stops_before_business_check(self):
        backend = unittest.mock.Mock()
        def kube(*args):
            if args[:2] == ("wait", "--for=delete"):
                raise RuntimeError("Old inventory Pod did not terminate")
        with patch.object(lab, "get", return_value={"items": [{"metadata": {"name": "old-inventory"}}]}), \
             patch.object(lab, "kube", side_effect=kube):
            with self.assertRaises(RuntimeError):
                lab.inject_schema_failure(backend)
        backend.verify.assert_not_called()


class AdapterBoundaryTests(unittest.TestCase):
    def test_empty_endpoint_slices_are_read_as_zero_ready_endpoints(self):
        backend = KubeBackend("http://127.0.0.1:8080/work")
        service = {"metadata": {"uid": "service-uid", "resourceVersion": "10", "labels": {"lab-run": "run-1"}},
                   "spec": {"selector": {"app": "inventory-old", "lab-run": "run-1"}}}
        for value in (None, [], [{"conditions": None}], [{"conditions": {"ready": False}}]):
            with self.subTest(endpoints=value), patch.object(backend, "get", side_effect=[service, {"items": [{"endpoints": value}]}]):
                self.assertEqual(backend.observe("dependency_service")["ready_endpoints"], 0)
        with patch.object(backend, "get", side_effect=[service, {"items": [{"endpoints": [{"conditions": {"ready": True}}]}]}]):
            self.assertEqual(backend.observe("dependency_service")["ready_endpoints"], 1)

    def test_azure_contract_drives_reads_and_one_repair_with_mocked_responses(self):
        env = {"READINESS_ENDPOINT": "https://example.openai.azure.com", "READINESS_API_KEY": "unit-test-only",
               "READINESS_MODEL": "test", "READINESS_PROVIDER": "azure", "READINESS_MIN_REQUEST_INTERVAL_SECONDS": "0"}
        responses = []
        for action, ids in (("read_service", ["client"]), ("read_workload", ["dependency_service"]),
                            ("repair_selector", ["dependency_service", "dependency_workload"])):
            responses.append(json.dumps({"choices": [{"finish_reason": "stop", "message": {
                "content": json.dumps({"action": action, "evidence_ids": ids, "reason": "Contract fixture"})}}],
                "usage": {"prompt_tokens": 30, "completion_tokens": 10, "total_tokens": 40, "untrusted": "discard"}}).encode())
        with patch.dict("os.environ", env), patch("readiness_agent.remediation.model.build_opener") as opener:
            opener.return_value.open.return_value.__enter__.return_value.read.side_effect = responses
            driver = AzureDriver(allow_model_calls=True)
            result = investigate(Backend(), driver, policy(), allow_write=True)
            self.assertEqual(result["status"], "REPAIRED")
            self.assertEqual(driver.calls, 3)
            self.assertEqual(driver.usage, [{"prompt_tokens": 30, "completion_tokens": 10, "total_tokens": 40}] * 3)
            requests = [call.args[0] for call in opener.return_value.open.call_args_list]
            self.assertTrue(all(r.full_url.startswith("https://example.openai.azure.com/openai/deployments/test/") for r in requests))
            self.assertNotIn("unit-test-only", requests[0].data.decode())
            payload = json.loads(requests[-1].data)
            self.assertEqual(payload["response_format"]["json_schema"]["schema"]["properties"]["evidence_ids"]["items"]["enum"],
                             ["client", "dependency_service", "dependency_workload"])

    def test_arbitrary_patch_fields_and_production_context_are_rejected(self):
        with self.assertRaises(PolicyViolation):
            KubeBackend("http://127.0.0.1:8080/work", context="production")
        backend = KubeBackend("http://127.0.0.1:8080/work")
        with patch.object(backend, "command", side_effect=AssertionError("no kubectl")):
            with self.assertRaises(PolicyViolation):
                backend.apply_patch([{"op": "replace", "path": "/spec/readinessProbe", "value": None}])

    def test_azure_needs_opt_in_and_does_not_expose_http_bodies(self):
        with self.assertRaises(ValueError):
            AzureDriver()
        env = {"READINESS_ENDPOINT": "https://example.openai.azure.com", "READINESS_API_KEY": "unit-test-only",
               "READINESS_MODEL": "test", "READINESS_PROVIDER": "azure"}
        with patch.dict("os.environ", env), patch("readiness_agent.remediation.model.build_opener") as opener:
            driver = AzureDriver(allow_model_calls=True)
            opener.return_value.open.side_effect = HTTPError("https://do-not-publish", 401, "secret-body", {}, None)
            with self.assertRaisesRegex(ValueError, "provider request failed") as caught:
                driver.decide({"client": {}}, policy())
            self.assertNotIn("secret-body", str(caught.exception))
            self.assertEqual(driver.calls, 1)


if __name__ == "__main__":
    unittest.main()
