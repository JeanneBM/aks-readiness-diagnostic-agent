"""Budget and cleanup contracts; fake cloud commands never create Azure resources."""
import argparse
import base64
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools import run_aks_lab_session as lab
from readiness_agent.remediation.agent import PolicyViolation


def rates():
    def row(product, meter, price, unit):
        return {"productName": product, "meterName": meter, "retailPrice": price,
                "unitOfMeasure": unit, "currencyCode": "EUR"}
    return ([row("Virtual Machines Dasv4 Series", "D4as v4", 0.1896, "1 Hour")],
            [row("Container Registry", "Basic Registry Unit", 0.1519, "1/Day"),
             row("Container Registry", "Task vCPU Duration", 0.0001, "1 Second")])


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.args = argparse.Namespace(output=str(self.root / "evidence"), allow_model_calls=False,
                                       model_account=None, model_deployment=None, client_ip="8.8.8.8")
        self.plan = lab.quote(*rates())
        self.session = lab.Session(self.args, self.plan)

    def test_quote_has_margin_and_rejects_missing_or_ambiguous_prices(self):
        self.assertAlmostEqual(self.plan["estimated_total"], 0.8997)
        self.assertFalse(self.plan["hard_billing_cap"])
        lab.admit(self.plan, 1)
        with self.assertRaises(PolicyViolation):
            lab.admit(self.plan, 0.9)
        with self.assertRaises(PolicyViolation):
            lab.quote([], rates()[1])
        vm, acr = rates()
        vm[0]["retailPrice"] = -1
        with self.assertRaises(PolicyViolation):
            lab.quote(vm, acr)

    def test_default_is_a_plan_with_no_azure_or_session_execution(self):
        with patch.object(lab, "prices", side_effect=rates()), patch.object(lab.Session, "run") as run:
            self.assertEqual(lab.main([]), 0)
        run.assert_not_called()

    def test_over_budget_stops_even_with_execute(self):
        with patch.object(lab, "prices", side_effect=rates()), patch.object(lab.Session, "run") as run:
            self.assertEqual(lab.main(["--execute", "--budget-eur", "0.5"]), 2)
        run.assert_not_called()

    def test_quota_counter_formats_and_insufficient_headroom(self):
        for used, limit in ((0, 10), ("0", "10"), ("0", 10), (0, "10")):
            with self.subTest(used=used, limit=limit):
                rows = [{"name": {"value": "standardDASv4Family"}, "currentValue": used, "limit": limit}]
                self.assertEqual(lab.quota_headroom(rows, "standarddasv4family"), 10)
        rows = [{"name": {"value": "cores"}, "currentValue": "7", "limit": "10"}]
        self.assertEqual(lab.quota_headroom(rows, "cores"), 3)
        rows[0]["currentValue"] = "11"
        self.assertEqual(lab.quota_headroom(rows, "cores"), -1)

    def test_unknown_quota_values_are_rejected_without_assuming_available_capacity(self):
        for value in (None, True, 0.0, -1, "-1", "1.5", "1e2", "", " 10", "unlimited", "١٠", "9" * 13):
            for field in ("currentValue", "limit"):
                with self.subTest(value=value, field=field):
                    row = {"name": {"value": "cores"}, "currentValue": 0, "limit": 10}
                    row[field] = value
                    with self.assertRaises(PolicyViolation):
                        lab.quota_headroom([row], "cores")
        for rows in (None, {}, [], [{"name": "cores"}],
                     [{"name": {"value": "cores"}, "limit": 10, "currentValue": 0}] * 2):
            with self.subTest(rows=rows), self.assertRaises(PolicyViolation):
                lab.quota_headroom(rows, "cores")

    def test_cleanup_refuses_a_resource_group_without_our_ownership_tag(self):
        self.session.created = True
        calls = []
        def az(label, *args, **kwargs):
            calls.append(args)
            return "true" if args[1] == "exists" else json.dumps({"readiness-lab-run": "another-run"})
        with patch.object(self.session, "az", side_effect=az):
            self.session.cleanup()
        self.assertEqual(self.session.state["cleanup"], "UNCONFIRMED")
        self.assertFalse(any(c[:2] == ("group", "delete") for c in calls))

    def test_cleanup_works_after_the_work_deadline_and_verifies_both_groups(self):
        self.session.created = True
        self.session.deadline = 0
        calls = []
        exists = iter(["true", "false", "false"])
        def az(label, *args, **kwargs):
            self.assertTrue(kwargs["cleanup"])
            calls.append(args)
            if args[1] == "exists":
                return next(exists)
            if args[1] == "show":
                return json.dumps({"readiness-lab-run": self.session.run_id})
            return ""
        with patch.object(self.session, "az", side_effect=az):
            self.session.cleanup()
        self.assertEqual(self.session.state["cleanup"], "VERIFIED_DELETED")
        deletes = [c for c in calls if c[:2] == ("group", "delete")]
        self.assertEqual(len(deletes), 1)
        self.assertIn(self.session.group, deletes[0])
        self.assertTrue(any(self.session.node_group in c for c in calls))

    def test_preflight_failure_preserves_cause_and_restores_model_environment(self):
        def fail():
            self.session.task = "model resource lookup"
            os.environ["READINESS_API_KEY"] = "temporary-do-not-publish"
            raise PolicyViolation("No matching deployment")
        with patch.dict(os.environ, {"READINESS_API_KEY": "previous-do-not-publish"}), \
             patch.object(self.session, "preflight", side_effect=fail), patch.object(self.session, "provision") as provision:
            self.assertEqual(self.session.run(), 2)
            self.assertEqual(os.environ["READINESS_API_KEY"], "previous-do-not-publish")
        provision.assert_not_called()
        text = (self.session.output / "session.json").read_text()
        self.assertNotIn("do-not-publish", text)
        saved = json.loads(text)
        self.assertEqual(saved["failed_task"], "model resource lookup")
        self.assertEqual(saved["cleanup"], "NOT_NEEDED")

    def test_slow_sku_read_has_a_separate_budget_and_never_starts_provisioning_on_timeout(self):
        # The operator measured 162.662 seconds; a previous 180-second cap was unreliable.
        for duration in (163, 240, 601):
            calls = []
            def execute(command, **kwargs):
                calls.append(command)
                if "status" in command:
                    value = ""
                elif "rev-parse" in command:
                    value = "a" * 40
                elif "provider" in command:
                    value = "Registered"
                elif "list-skus" in command:
                    if duration > kwargs["timeout"]:
                        raise subprocess.TimeoutExpired(command, kwargs["timeout"])
                    self.assertIn("--resource-type", command)
                    self.assertEqual(command[command.index("--resource-type") + 1], "virtualMachines")
                    value = json.dumps([{"name": lab.VM, "restrictions": []}])
                elif "list-usage" in command:
                    value = json.dumps([{"name": {"value": family}, "limit": "10", "currentValue": "0"}
                                        for family in ("cores", "standardDASv4Family")])
                elif "exists" in command:
                    value = "false"
                elif "account" in command:
                    value = "selected-subscription"
                else:
                    self.fail("Unexpected command during read-only preflight")
                return subprocess.CompletedProcess(command, 0, value, "")
            with self.subTest(duration=duration), patch.object(lab.shutil, "which", return_value="test-binary"), \
                 patch.object(lab.subprocess, "run", side_effect=execute), patch.object(self.session, "provision") as provision:
                if duration < 600:
                    self.session.preflight()
                    self.assertIsNone(self.session.deadline, "Paid work clock starts only at provisioning")
                else:
                    self.assertEqual(self.session.run(), 2)
                    saved = json.loads((self.session.output / "session.json").read_text())
                    self.assertEqual(saved["failed_task"], "VM availability")
                    self.assertEqual(saved["cleanup"], "NOT_NEEDED")
                provision.assert_not_called()
                self.assertFalse(self.session.created)

    def test_provision_is_fixed_to_one_node_free_tier_and_digest_pinned_image(self):
        self.session.output.mkdir()
        self.session.operator_config = self.root / "operator.json"
        calls = []
        context = [lab.AKS_CONTEXT + "-admin"]
        def az(label, *args, **kwargs):
            if args[:2] == ("acr", "build"):
                self.assertNotIn("--cpu", args, "Quick builds do not accept this task-create option")
                self.assertEqual(args[args.index("--timeout") + 1], "300")
            if args[:2] == ("aks", "create"):
                self.assertNotIn("--ssh-access", args, "Keep compatibility with the operator's Azure CLI")
                self.assertIn("--no-ssh-key", args)
            calls.append(args)
            return "sha256:" + "a" * 64 if label == "image digest" else ""
        def config_command(label, command, **kwargs):
            if command[-2:] == ["-o", "name"] or command[-1] == "current-context":
                return context[0]
            self.assertEqual(command[-3:], ["rename-context", lab.AKS_CONTEXT + "-admin", lab.AKS_CONTEXT])
            context[0] = command[-1]
            return "renamed"
        def apply(*args, **kwargs):
            self.assertEqual(context[0], lab.AKS_CONTEXT, "Normalize admin credentials before creating Kubernetes resources")
        with patch.object(self.session, "az", side_effect=az), patch.object(self.session, "command", side_effect=config_command), \
             patch.object(self.session, "kube", side_effect=apply) as kube:
            self.session.provision()
        create = next(c for c in calls if c[:2] == ("aks", "create"))
        self.assertEqual(create[create.index("--tier") + 1], "free")
        self.assertEqual(create[create.index("--node-count") + 1], "1")
        self.assertIn("--api-server-authorized-ip-ranges", create)
        resources = json.loads(kube.call_args.kwargs["data"])
        deployments = [i for i in resources["items"] if i["kind"] == "Deployment"]
        self.assertTrue(all("@sha256:" in i["spec"]["template"]["spec"]["containers"][0]["image"] for i in deployments))

    def test_operator_context_rejects_ambiguous_download_without_renaming(self):
        self.session.operator_config = self.root / "operator.json"
        with patch.object(self.session, "command", side_effect=["first\nsecond", "first"]) as command:
            with self.assertRaises(PolicyViolation):
                self.session.normalize_operator_context()
        self.assertEqual(command.call_count, 2)

    @unittest.skipUnless(shutil.which("kubectl"), "requires kubectl for local-only config normalization")
    def test_admin_context_normalization_with_real_kubectl_without_network(self):
        self.session.operator_config = self.root / "operator.json"
        name = lab.AKS_CONTEXT + "-admin"
        self.session.operator_config.write_text(json.dumps({"apiVersion": "v1", "kind": "Config", "current-context": name,
            "contexts": [{"name": name, "context": {"cluster": "test", "user": "test"}}],
            "clusters": [{"name": "test", "cluster": {"server": "https://no-network.invalid"}}],
            "users": [{"name": "test", "user": {}}]}))
        self.session.normalize_operator_context()
        self.session.normalize_operator_context()  # already-normalized files remain valid
        name = self.session.command("check context", [shutil.which("kubectl"), "--kubeconfig", str(self.session.operator_config),
                                                      "config", "current-context"])
        self.assertEqual(name, lab.AKS_CONTEXT)

    def test_three_scenarios_preserve_expected_results_with_fake_cluster(self):
        s = self.session
        s.output.mkdir()
        s.credentials = self.root
        s.operator_config = self.root / "operator.json"
        state = {"pod": "old", "selector_bad": False, "schema_bad": False}
        cluster = {"server": "https://lab.example.azmk8s.io", "certificate-authority-data": base64.b64encode(b"test CA").decode()}
        def kube(*args, **kwargs):
            if args[:2] == ("config", "view"):
                return json.dumps({"clusters": [{"cluster": cluster}]})
            if args[:2] == ("create", "token"):
                return "fake-short-lived-token"
            if args[:2] == ("delete", "pod"):
                state["pod"] = "replacement"
            if args[:2] == ("patch", "service"):
                state["selector_bad"] = True
            if args[:2] == ("set", "env"):
                state["schema_bad"] = True
            return ""
        def get(kind, *args):
            if kind == "pods":
                return {"items": [{"metadata": {"name": state["pod"], "uid": state["pod"]}}]}
            return {"spec": {"schema_bad": state["schema_bad"], "selector_bad": state["selector_bad"]}}
        class Backend:
            rbac = {"patch service/inventory": "yes", "get secrets": "no"}
            def __init__(self, *args, **kwargs):
                pass
            def observe(self, name):
                if name == "dependency_service":
                    return {"uid": "service", "resource_version": "10", "run_id": s.run_id,
                            "selector": {"app": "inventory-old" if state["selector_bad"] else "inventory", "lab-run": s.run_id},
                            "ready_endpoints": 0 if state["selector_bad"] else 1}
                return {"pods": [{"ready": True, "labels": {"app": "inventory", "lab-run": s.run_id}, "logs": "lab"}]}
            def verify(self, *, wait):
                healthy = not (state["selector_bad"] or state["schema_bad"])
                return {"healthy": healthy, "business": {"status": 200 if healthy else 503, "value": 42 if healthy else None}}
            def apply_patch(self, patch):
                self.assert_patch = patch
                state["selector_bad"] = False
        @contextmanager
        def tunnel():
            yield "http://127.0.0.1:8080/work"
        with patch.object(s, "kube", side_effect=kube), patch.object(s, "get", side_effect=get), \
             patch.object(s, "tunnel", side_effect=tunnel), patch.object(lab, "AksLabBackend", Backend):
            s.scenarios()
        self.assertEqual(s.state["status"], "PASS")
        self.assertEqual(s.state["model_requests"], 0)
        self.assertFalse(s.state["model_validated"])
        self.assertEqual(json.loads((s.output / "repair.json").read_text())["writes"], 1)
        self.assertEqual(json.loads((s.output / "escalation.json").read_text())["write_attempts"], 0)


if __name__ == "__main__":
    unittest.main()
