"""AKS adapter boundaries with fake API responses; not evidence of live AKS operation."""
import base64
from dataclasses import asdict, replace
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from readiness_agent.remediation.agent import Policy, PolicyViolation
from readiness_agent.remediation.aks import AKS_CONTEXT, IDENTITY, AksLabBackend, capture_reference, connection
from readiness_agent.remediation.kube import KubeBackend
from tools import run_aks_remediation as cli

RUN = "a" * 32
IMAGE = "labregistry.azurecr.io/readiness-ops@sha256:" + "b" * 64


class AksAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        token = self.root / "agent.token"
        token.write_text("fake-expiring-token")
        self.policy, self.config = connection({"server": "https://lab.example.azmk8s.io",
            "certificate-authority-data": base64.b64encode(b"test CA").decode()}, token, RUN)
        self.policy = replace(self.policy, service_uid="approved-service")
        self.kubeconfig = self.root / "agent.json"
        self.write_config()

    def write_config(self):
        self.kubeconfig.write_text(json.dumps(self.config))

    def runner(self, command, **kwargs):
        if "whoami" in command:
            value = json.dumps({"status": {"userInfo": {"username": IDENTITY}}})
            return subprocess.CompletedProcess(command, 0, value, "")
        if "can-i" in command:
            resource = command[-1]
            allowed = resource in ("service/inventory", "pods", "endpointslices.discovery.k8s.io", "--subresource=log") and command[-2] != "create"
            return subprocess.CompletedProcess(command, 0 if allowed else 1, "yes\n" if allowed else "no\n", "")
        return subprocess.CompletedProcess(command, 0, "{}", "")

    def backend(self, **kwargs):
        return AksLabBackend("http://127.0.0.1:8080/work", self.policy, self.kubeconfig, **kwargs)

    def test_no_access_without_explicit_opt_in(self):
        with patch("subprocess.run") as run, self.assertRaises(PolicyViolation):
            self.backend()
        run.assert_not_called()

    def test_endpoint_ca_exec_and_scope_changes_fail_before_network(self):
        changes = [lambda: self.config["clusters"][0]["cluster"].update(server="https://other.example.azmk8s.io"),
                   lambda: self.config["clusters"][0]["cluster"].update({"insecure-skip-tls-verify": True}),
                   lambda: self.config["clusters"][0]["cluster"].update({"certificate-authority-data": base64.b64encode(b"other CA").decode()}),
                   lambda: self.config["users"][0]["user"].update({"exec": {"command": "do-not-run"}}),
                   lambda: self.config["users"][0]["user"].update({"as": IDENTITY}),
                   lambda: self.config["contexts"][0]["context"].update(namespace="default")]
        original = json.dumps(self.config)
        for change in changes:
            with self.subTest(change=change):
                self.config = json.loads(original)
                change()
                self.write_config()
                with patch("subprocess.run") as run, self.assertRaises(PolicyViolation):
                    self.backend(allow_aks_lab=True)
                run.assert_not_called()

    def test_real_identity_and_denied_permissions_are_mandatory(self):
        for bad in ("identity", "rbac"):
            def runner(command, **kwargs):
                if bad == "identity" and "whoami" in command:
                    return subprocess.CompletedProcess(command, 0, json.dumps({"status": {"userInfo": {"username": "admin"}}}), "")
                if bad == "rbac" and command[-2:] == ["get", "secrets"]:
                    return subprocess.CompletedProcess(command, 0, "yes\n", "")
                return self.runner(command, **kwargs)
            with self.subTest(bad=bad), patch("subprocess.run", side_effect=runner), self.assertRaises(PolicyViolation):
                self.backend(allow_aks_lab=True)

    def test_commands_use_pinned_file_scope_and_stop_after_config_change(self):
        with patch("subprocess.run", side_effect=self.runner) as run:
            backend = self.backend(allow_aks_lab=True)
            backend.command("get", "pods")
            args = run.call_args.args[0]
            self.assertTrue(self.kubeconfig.samefile(args[args.index("--kubeconfig") + 1]))
            self.assertIn(AKS_CONTEXT, args)
            self.assertNotIn("--as", args)
            self.assertTrue(any(c.args[0][-3:] == ["get", "pods", "--subresource=log"] for c in run.call_args_list))
            self.kubeconfig.write_text("{}")
            run.reset_mock()
            with self.assertRaises(PolicyViolation):
                backend.command("get", "pods")
            run.assert_not_called()

    def test_existing_kind_boundaries_are_unchanged(self):
        with self.assertRaises(PolicyViolation):
            Policy("uid", RUN, self.policy.selector, context=AKS_CONTEXT)
        with self.assertRaises(PolicyViolation):
            KubeBackend("http://127.0.0.1:8080/work", context=AKS_CONTEXT)

    def test_business_url_cannot_send_verification_to_an_external_host(self):
        for url in ("http://127.0.0.1:80@evil.example/work", "http://example.com:80/work", "http://127.0.0.1:80/other"):
            with self.subTest(url=url), patch("subprocess.run") as run, self.assertRaises(PolicyViolation):
                AksLabBackend(url, self.policy, self.kubeconfig, allow_aks_lab=True)
            run.assert_not_called()

    def test_baseline_requires_healthy_function_and_matching_run(self):
        backend = Mock()
        service = {"uid": "baseline-service", "run_id": RUN, "selector": self.policy.selector, "ready_endpoints": 1}
        workload = {"pods": [{"ready": True, "labels": self.policy.selector}]}
        backend.observe.side_effect = [service, workload]
        backend.verify.return_value = {"healthy": False}
        with self.assertRaises(PolicyViolation):
            capture_reference(backend, self.policy)
        backend.observe.side_effect = [service, workload]
        backend.verify.return_value = {"healthy": True}
        captured, _ = capture_reference(backend, self.policy)
        self.assertEqual(captured.service_uid, "baseline-service")

    def test_render_has_only_namespaced_agent_permissions_and_pinned_images(self):
        value = cli.manifest(IMAGE, RUN)
        role = next(x for x in value["items"] if x["kind"] == "Role")
        mutation = [r for r in role["rules"] if "patch" in r["verbs"]]
        self.assertEqual(mutation, [{"apiGroups": [""], "resources": ["services"], "resourceNames": ["inventory"], "verbs": ["get", "patch"]}])
        self.assertFalse(any(x["kind"].startswith("ClusterRole") for x in value["items"]))
        for item in value["items"]:
            if item["kind"] == "Deployment":
                container = item["spec"]["template"]["spec"]["containers"][0]
                self.assertEqual(container["image"], IMAGE)
                self.assertEqual(container["imagePullPolicy"], "IfNotPresent")
        with self.assertRaises(PolicyViolation):
            cli.manifest("labregistry.azurecr.io/readiness-ops:latest", RUN)

    def test_guard_escalation_is_nonzero_and_preserved_if_terminal_check_fails(self):
        policy_file = self.root / "policy.json"
        policy_file.write_text(json.dumps(asdict(self.policy)))
        output = self.root / "result"
        backend = Mock(api_calls=4, rbac={})
        backend.verify.side_effect = RuntimeError("credential-do-not-print")
        result = {"status": "ESCALATED", "writes": 0, "write_attempts": 0, "escalation_source": "guard"}
        with patch.object(cli, "AksLabBackend", return_value=backend), patch.object(cli, "investigate", return_value=result):
            code = cli.main(["run", "--policy", str(policy_file), "--kubeconfig", str(self.kubeconfig),
                             "--business-url", "http://127.0.0.1:8080/work", "--allow-aks-lab", "--output", str(output)])
        self.assertEqual(code, 2)
        saved = (output / "result.json").read_text()
        self.assertNotIn("credential-do-not-print", saved)
        self.assertEqual(json.loads(saved)["final_verification_error"], "RuntimeError")

    def test_terminal_failure_cannot_pass_as_a_successful_repair(self):
        policy_file = self.root / "policy.json"
        policy_file.write_text(json.dumps(asdict(self.policy)))
        backend = Mock(api_calls=4, rbac={})
        backend.verify.return_value = {"healthy": False, "business": {"status": 503}}
        result = {"status": "REPAIRED", "writes": 1, "write_attempts": 1, "escalation_source": None}
        with patch.object(cli, "AksLabBackend", return_value=backend), patch.object(cli, "investigate", return_value=result):
            code = cli.main(["run", "--policy", str(policy_file), "--kubeconfig", str(self.kubeconfig),
                             "--business-url", "http://127.0.0.1:8080/work", "--allow-aks-lab", "--output", str(self.root / "result")])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
