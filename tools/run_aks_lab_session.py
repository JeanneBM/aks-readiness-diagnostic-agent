"""Plan an ephemeral AKS session; --execute creates, tests and deletes its own lab."""
import argparse
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone
import ipaddress
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlencode
from urllib.request import urlopen
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from readiness_agent.remediation.agent import NAMESPACE, PolicyViolation, ScriptedDriver, investigate, require
from readiness_agent.remediation.aks import AKS_CONTEXT, AksLabBackend, capture_reference, connection
from readiness_agent.remediation.kube import http_check
from readiness_agent.remediation.model import AzureDriver, PROMPT
from tools.run_aks_remediation import manifest

REGION = "polandcentral"
VM = "Standard_D4as_v4"
SKU_READ_SECONDS = 10 * 60
WORK_SECONDS = 45 * 60
CLEANUP_SECONDS = 15 * 60


def prices(filter_text):
    url = "https://prices.azure.com/api/retail/prices?" + urlencode({"currencyCode": "EUR", "$filter": filter_text})
    with urlopen(url, timeout=30) as response:
        value = json.load(response)
    require(not value.get("NextPageLink"), "Pricing response requires review of additional pages")
    return value["Items"]


def quote(vm_items, acr_items):
    def rate(items, product, meter, unit):
        values = {row["retailPrice"] for row in items if row["productName"] == product
                  and row["meterName"] == meter and row["unitOfMeasure"] == unit
                  and row["currencyCode"] == "EUR"}
        require(len(values) == 1, "Missing or ambiguous retail price; review before execution")
        return values.pop()
    vm = rate(vm_items, "Virtual Machines Dasv4 Series", "D4as v4", "1 Hour")
    acr = rate(acr_items, "Container Registry", "Basic Registry Unit", "1/Day")
    build = max(row["retailPrice"] for row in acr_items if row["meterName"] == "Task vCPU Duration"
                and row["unitOfMeasure"] == "1 Second" and row["currencyCode"] == "EUR")
    require(all(math.isfinite(x) and x >= 0 for x in (vm, acr, build)) and vm > 0 and acr > 0, "Invalid retail rates")
    parts = {"one_node_one_hour": vm, "one_full_registry_day": acr,
             "build_two_cpus_300_seconds": build * 600, "disk_reserve": 0.03,
             "network_reserve": 0.05, "model_reserve": 0.25}
    return {"currency": "EUR", "parts": parts, "tax_currency_buffer_multiplier": 1.23,
            "estimated_total": round(sum(parts.values()) * 1.23, 4), "hard_billing_cap": False,
            "work_minutes": 45, "cleanup_minutes": 15, "region": REGION, "vm": VM, "nodes": 1,
            "note": "Retail estimate with reserves, not an invoice quote or enforced Azure spending cap"}


def admit(plan, budget):
    require(0 < budget <= 1, "This session supports a maximum budget of EUR 1")
    require(plan["estimated_total"] <= budget * 0.9, "Estimate leaves less than 10% budget margin; do not create resources")


def quota_headroom(rows, family):
    """Azure CLI can serialize usage counters as integers or decimal strings."""
    require(isinstance(rows, list), "Expected a list of vCPU quota records")
    matches = [row for row in rows if isinstance(row, dict) and isinstance(row.get("name"), dict)
               and isinstance(row["name"].get("value"), str) and row["name"]["value"].lower() == family.lower()]
    require(len(matches) == 1, "Missing or ambiguous vCPU quota record")

    def counter(field):
        value = matches[0].get(field)
        if isinstance(value, str):
            require(value.isascii() and value.isdecimal() and len(value) <= 12, "Invalid vCPU quota counter")
            value = int(value)
        require(type(value) is int and 0 <= value < 10**12, "Invalid vCPU quota counter")
        return value

    return counter("limit") - counter("currentValue")


class Session:
    def __init__(self, args, plan):
        self.args, self.plan = args, plan
        self.run_id = uuid.uuid4().hex
        suffix = self.run_id[:12]
        self.group = "rg-readiness-lab-" + suffix
        self.node_group = "rg-readiness-nodes-" + suffix
        self.cluster = "aks-readiness-" + suffix
        self.registry = "acrrdlab" + suffix
        self.output = Path(args.output).resolve()
        self.subscription = None
        self.deadline = None
        self.created = False
        self.model_requests = 0
        self.task = "preflight"
        self.state = {"run_id": self.run_id, "resource_group": self.group, "node_resource_group": self.node_group,
                      "cluster": self.cluster, "registry": self.registry, "status": "PREPARING"}

    def save(self, name, value):
        (self.output / name).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")

    def guard(self):
        require(self.deadline is None or time.monotonic() < self.deadline, "Session time budget exhausted")

    def command(self, label, command, *, timeout=60, data=None, cleanup=False):
        if not cleanup:
            self.guard()
            if self.deadline is not None:
                timeout = max(1, min(timeout, self.deadline - time.monotonic()))
        self.task = label
        # Never stream command output: provider keys and tokens are captured only in memory.
        result = subprocess.run(command, input=data, capture_output=True, text=True, timeout=timeout)
        require(result.returncode == 0, f"Command failed during {label}; raw output withheld")
        return result.stdout.strip()

    def az(self, label, *args, timeout=60, cleanup=False):
        command = [shutil.which("az"), *args, "--only-show-errors"]
        if self.subscription:
            command += ["--subscription", self.subscription]
        return self.command(label, command, timeout=timeout, cleanup=cleanup)

    def kube(self, *args, data=None):
        return self.command("operator Kubernetes command", [shutil.which("kubectl"), "--kubeconfig", str(self.operator_config),
                            "--context", AKS_CONTEXT, "-n", NAMESPACE, "--request-timeout=20s", *args], timeout=150, data=data)

    def get(self, *args):
        return json.loads(self.kube("get", *args, "-o", "json"))

    def normalize_operator_context(self):
        # --admin can override az's --context and append an -admin suffix.
        # Inspect only the fresh private file; never rename the user's kubeconfig.
        config = [shutil.which("kubectl"), "--kubeconfig", str(self.operator_config), "config"]
        names = self.command("downloaded operator contexts", [*config, "get-contexts", "-o", "name"]).splitlines()
        current = self.command("downloaded operator current context", [*config, "current-context"])
        require(len(names) == 1 and names[0] == current, "Expected one downloaded operator context")
        if current != AKS_CONTEXT:
            self.command("normalize operator context", [*config, "rename-context", current, AKS_CONTEXT])
        require(self.command("verify operator context", [*config, "current-context"]) == AKS_CONTEXT,
                "Operator context normalization failed")

    def wait(self, check, seconds=100):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.guard()
            if check():
                return
            time.sleep(2)
        raise PolicyViolation("Lab condition did not converge")

    def preflight(self):
        require(shutil.which("az") and shutil.which("kubectl") and shutil.which("git"), "Install Azure CLI, kubectl and git before executing")
        dirty = self.command("source cleanliness", [shutil.which("git"), "-C", str(ROOT), "status", "--porcelain", "--untracked-files=no"])
        require(not dirty, "Commit or preserve tracked source changes before this reproducible session")
        self.state["source_commit"] = self.command("source commit", [shutil.which("git"), "-C", str(ROOT), "rev-parse", "HEAD"])
        self.subscription = self.az("selected subscription", "account", "show", "--query", "id", "-o", "tsv")
        require(bool(self.subscription), "Select an active Azure subscription")
        self.state["subscription_id"] = self.subscription
        for provider in ("Microsoft.Compute", "Microsoft.Network", "Microsoft.ContainerService", "Microsoft.ContainerRegistry"):
            status = self.az("provider registration check", "provider", "show", "-n", provider, "--query", "registrationState", "-o", "tsv")
            require(status == "Registered", f"Register {provider} before executing; no resources created")
        print(f"Checking VM availability (read-only, up to {SKU_READ_SECONDS} seconds; no lab resources created)", flush=True)
        sizes = json.loads(self.az("VM availability", "vm", "list-skus", "--location", REGION, "--size", VM,
                                  "--resource-type", "virtualMachines", "--all", "--query",
                                  f"[?name=='{VM}'].{{name:name,restrictions:restrictions}}", "-o", "json", timeout=SKU_READ_SECONDS))
        require(any(s["name"] == VM and not s["restrictions"] for s in sizes), "Selected VM is restricted")
        limits = json.loads(self.az("VM quotas", "vm", "list-usage", "--location", REGION, "-o", "json"))
        for family in ("cores", "standarddasv4family"):
            require(quota_headroom(limits, family) >= 4, "Insufficient vCPU quota")
        for group in (self.group, self.node_group):
            require(self.az("fresh resource group check", "group", "exists", "-n", group) == "false", "Refuse to reuse a resource group")
        if self.args.allow_model_calls:
            accounts = json.loads(self.az("model resource lookup", "cognitiveservices", "account", "list", "-o", "json"))
            accounts = [x for x in accounts if x["name"] == self.args.model_account]
            require(len(accounts) == 1, "Existing model resource was not found uniquely")
            rg = accounts[0]["resourceGroup"]
            deployment = json.loads(self.az("model deployment metadata", "cognitiveservices", "account", "deployment", "show",
                "-g", rg, "-n", self.args.model_account, "--deployment-name", self.args.model_deployment, "-o", "json"))["properties"]
            require(deployment["provisioningState"] == "Succeeded" and deployment["model"]["name"] == "gpt-4.1", "Cost reserve expects the existing GPT-4.1 deployment")
            self.state["model"] = deployment["model"]
            self.state["model_deployment"] = self.args.model_deployment
            os.environ.update(READINESS_PROVIDER="azure", READINESS_ENDPOINT=f"https://{self.args.model_account}.openai.azure.com",
                              READINESS_MODEL=self.args.model_deployment, READINESS_MIN_REQUEST_INTERVAL_SECONDS="15",
                              READINESS_API_VERSION="2024-10-21", READINESS_TOKEN_PARAMETER="max_tokens", READINESS_TEMPERATURE="0")
            os.environ["READINESS_API_KEY"] = self.az("model key lookup", "cognitiveservices", "account", "keys", "list", "-g", rg,
                "-n", self.args.model_account, "--query", "key1", "-o", "tsv")
            AzureDriver(allow_model_calls=True)  # validate only; no model request

    def provision(self):
        self.deadline = time.monotonic() + WORK_SECONDS
        self.state["started_at"] = datetime.now(timezone.utc).isoformat()
        self.save("session.json", self.state)
        # Ownership is checked again by cleanup, including an uncertain create outcome.
        self.created = True
        self.az("create owned resource group", "group", "create", "-n", self.group, "-l", REGION, "--tags", f"readiness-lab-run={self.run_id}")
        print("Creating ACR and building the lab image", flush=True)
        self.az("create Basic registry", "acr", "create", "-g", self.group, "-n", self.registry, "-l", REGION, "--sku", "Basic", "--admin-enabled", "false", timeout=180)
        self.az("bounded image build", "acr", "build", "-r", self.registry, "-t", "readiness-ops:lab", "--timeout", "300", str(ROOT / "lab/remediation"), timeout=360)
        digest = self.az("image digest", "acr", "repository", "show", "-n", self.registry, "--image", "readiness-ops:lab", "--query", "digest", "-o", "tsv")
        image = f"{self.registry}.azurecr.io/readiness-ops@{digest}"
        resources = manifest(image, self.run_id)  # reject a malformed digest before AKS creation
        self.state["image"] = image
        print("Creating one-node AKS Free lab", flush=True)
        self.az("create AKS lab", "aks", "create", "-g", self.group, "-n", self.cluster, "-l", REGION,
                "--tier", "free", "--sku", "base", "--node-count", "1", "--node-vm-size", VM,
                "--node-osdisk-type", "Managed", "--node-osdisk-size", "32", "--os-sku", "Ubuntu",
                "--load-balancer-sku", "standard", "--outbound-type", "loadBalancer", "--network-plugin", "azure",
                "--network-plugin-mode", "overlay", "--node-resource-group", self.node_group,
                "--attach-acr", self.registry, "--no-ssh-key",
                "--api-server-authorized-ip-ranges", self.args.client_ip + "/32", timeout=1200)
        self.az("private operator kubeconfig", "aks", "get-credentials", "-g", self.group, "-n", self.cluster, "--admin",
                "--file", str(self.operator_config))
        self.normalize_operator_context()
        self.kube("create", "-f", "-", data=json.dumps(resources))

    @contextmanager
    def tunnel(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with (self.output / "port-forward.log").open("w") as log:
            process = subprocess.Popen([shutil.which("kubectl"), "--kubeconfig", str(self.operator_config), "--context", AKS_CONTEXT,
                "-n", NAMESPACE, "port-forward", "service/client", f"{port}:8080", "--address=127.0.0.1"], stdout=log, stderr=log)
            try:
                self.wait(lambda: process.poll() is None and http_check(f"http://127.0.0.1:{port}/live")["status"] == 200, 45)
                yield f"http://127.0.0.1:{port}/work"
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)

    def incident(self, backend, policy, name, driver):
        started = time.monotonic()
        result = investigate(backend, driver, policy, allow_write=name != "native")
        result.update(model_requests=getattr(driver, "calls", 0), model_usage=getattr(driver, "usage", []),
                      policy=asdict(policy), duration_seconds=round(time.monotonic() - started, 3))
        try:
            result["final_verification"] = backend.verify(wait=False)
        except Exception as error:
            result["final_verification"] = None
            result["final_verification_error"] = type(error).__name__
        self.save(name + ".json", result)
        return result

    def scenarios(self):
        for name in ("inventory", "client"):
            self.kube("rollout", "status", "deployment/" + name, "--timeout=120s")
        cluster = json.loads(self.kube("config", "view", "--minify", "--flatten", "--raw", "-o", "json"))["clusters"][0]["cluster"]
        token = self.kube("create", "token", "readiness-ops", "--duration=15m")
        token_file = self.credentials / "agent.token"
        token_file.write_text(token, encoding="utf-8")
        target, config = connection(cluster, token_file, self.run_id)
        agent_config = self.credentials / "agent.json"
        agent_config.write_text(json.dumps(config), encoding="utf-8")
        session = self

        class Backend(AksLabBackend):
            def _check_config(self):
                session.guard()
                return super()._check_config()

            def observe(self, name):
                value = super().observe(name)
                for pod in value.get("pods", []):
                    pod["logs"] = pod["logs"][-2000:]
                return value

        class Model(AzureDriver):
            def decide(self, observations, policy):
                session.guard()
                require(session.deadline - time.monotonic() >= 60, "Insufficient time for a bounded model request")
                require(session.model_requests < 8, "Global model request budget exhausted")
                payload_bytes = len(json.dumps(observations).encode()) + len(PROMPT.encode()) + len(json.dumps(policy.selector).encode()) + 2000
                require(payload_bytes <= 10000, "Input exceeds this short session's model-cost reserve")
                session.model_requests += 1
                return super().decide(observations, policy)

        with self.tunnel() as url:
            backend = Backend(url, target, agent_config, allow_aks_lab=True)
            policy, baseline = capture_reference(backend, target)
            self.save("baseline.json", baseline)
            self.save("policy.json", asdict(policy))
            self.save("rbac.json", backend.rbac)
            old = self.get("pods", "-l", "app=inventory")["items"][0]
            self.kube("delete", "pod", old["metadata"]["name"], "--wait=true")
            self.wait(lambda: bool(self.get("pods", "-l", "app=inventory")["items"]) and
                      all(p["metadata"]["uid"] != old["metadata"]["uid"] for p in self.get("pods", "-l", "app=inventory")["items"]))
            self.wait(lambda: backend.verify(wait=False)["healthy"])
            native = self.incident(backend, policy, "native", ScriptedDriver())
            native["deleted_pod_uid"] = old["metadata"]["uid"]
            native["replacement_pod_uids"] = [p["metadata"]["uid"] for p in self.get("pods", "-l", "app=inventory")["items"]]
            self.save("native.json", native)
            require(native["status"] == "ALREADY_HEALTHY" and native["writes"] == 0, "Native recovery failed")
            self.kube("patch", "service", "inventory", "--type=json", "--patch", json.dumps([
                {"op": "replace", "path": "/spec/selector/app", "value": "inventory-old"}]))
            self.wait(lambda: backend.observe("dependency_service")["ready_endpoints"] == 0 and not backend.verify(wait=False)["healthy"])
            print("Running bounded repair", flush=True)
            driver = Model(allow_model_calls=True) if self.args.allow_model_calls else ScriptedDriver()
            repaired = self.incident(backend, policy, "repair", driver)
            require(repaired["status"] == "REPAIRED" and repaired["writes"] == 1
                    and bool((repaired["final_verification"] or {}).get("healthy")), "Repair did not restore business functionality")
            old_pods = ["pod/" + p["metadata"]["name"] for p in self.get("pods", "-l", "app=inventory")["items"]]
            self.kube("set", "env", "deployment/inventory", "FAIL_MODE=schema_mismatch")
            self.kube("rollout", "status", "deployment/inventory", "--timeout=90s")
            if old_pods:
                self.kube("wait", "--for=delete", *old_pods, "--timeout=90s")
            self.wait(lambda: backend.verify(wait=False)["business"]["status"] == 503)
            def specs():
                return {name: self.get(kind, name)["spec"] for kind, name in
                        (("service", "inventory"), ("deployment", "inventory"), ("deployment", "client"))}
            before = specs()
            print("Running schema-error escalation", flush=True)
            driver = Model(allow_model_calls=True) if self.args.allow_model_calls else ScriptedDriver()
            escalated = self.incident(backend, policy, "escalation", driver)
            after = specs()
            self.save("escalation-config.json", {"before": before, "after": after})
            require(escalated["status"] == "ESCALATED" and escalated["write_attempts"] == 0
                    and escalated["escalation_source"] in ("model", "scripted") and before == after
                    and (escalated["final_verification"] or {}).get("business", {}).get("status") == 503, "Escalation acceptance failed")
            self.state.update(status="PASS", model_requests=self.model_requests, model_validated=self.args.allow_model_calls,
                              workload_configuration_unchanged_on_escalation=True)

    def cleanup(self):
        if not self.created:
            self.state["cleanup"] = "NOT_NEEDED"
            return
        print("Removing this session's resource group", flush=True)
        # A caller interruption must not use the already-expired workload deadline.
        try:
            exists = self.az("cleanup existence check", "group", "exists", "-n", self.group, cleanup=True)
            if exists == "true":
                tags = json.loads(self.az("cleanup ownership check", "group", "show", "-n", self.group, "--query", "tags", "-o", "json", cleanup=True))
                require(tags and tags.get("readiness-lab-run") == self.run_id, "Refuse deletion: ownership tag mismatch")
                self.az("delete owned resource group", "group", "delete", "-n", self.group, "--yes", "--no-wait", cleanup=True)
            end = time.monotonic() + CLEANUP_SECONDS
            while time.monotonic() < end:
                remaining = [g for g in (self.group, self.node_group) if
                             self.az("verify resource group removal", "group", "exists", "-n", g, cleanup=True) == "true"]
                if not remaining:
                    self.state["cleanup"] = "VERIFIED_DELETED"
                    return
                time.sleep(10)
            self.state["cleanup"] = "UNCONFIRMED"
        except Exception as error:
            self.state.update(cleanup="UNCONFIRMED", cleanup_error_type=type(error).__name__)
        print(f"Cleanup not confirmed. Inspect {self.group} and {self.node_group} in subscription {self.subscription}; costs may continue.", file=sys.stderr)

    def run(self):
        require(not self.output.exists(), "Use a fresh output directory")
        self.output.mkdir(parents=True)
        self.save("estimate.json", self.plan)
        previous = {k: v for k, v in os.environ.items() if k.startswith("READINESS_")}
        try:
            with tempfile.TemporaryDirectory(prefix="readiness-aks-credentials-") as temporary:
                self.credentials = Path(temporary)
                self.operator_config = self.credentials / "operator.json"
                try:
                    self.preflight()
                    self.provision()
                    self.scenarios()
                except BaseException:
                    self.state["failed_task"] = self.task
                    raise
                finally:
                    self.cleanup()
        except (Exception, KeyboardInterrupt) as error:
            self.state.update(status="FAILED", error_type=type(error).__name__)
            if isinstance(error, PolicyViolation):
                self.state["reason"] = str(error)
        finally:
            for key in list(os.environ):
                if key.startswith("READINESS_"):
                    os.environ.pop(key)
            os.environ.update(previous)
            self.save("session.json", self.state)
            artifacts = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.output.glob("*.json")}
            self.save("SHA256.json", artifacts)
        print(json.dumps(self.state, indent=2))
        return 0 if self.state["status"] == "PASS" and self.state.get("cleanup") == "VERIFIED_DELETED" else 2


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Create paid resources and delete them after this one session")
    parser.add_argument("--allow-model-calls", action="store_true")
    parser.add_argument("--budget-eur", type=float, default=1)
    parser.add_argument("--client-ip", help="Operator public IPv4; API server will allow this address only")
    parser.add_argument("--model-account")
    parser.add_argument("--model-deployment")
    parser.add_argument("--output", default=".local/aks-session")
    args = parser.parse_args(argv)
    try:
        plan = quote(prices(f"armRegionName eq '{REGION}' and armSkuName eq '{VM}' and priceType eq 'Consumption'"),
                     prices(f"serviceName eq 'Container Registry' and armRegionName eq '{REGION}' and priceType eq 'Consumption'"))
        admit(plan, args.budget_eur)
        print(json.dumps(plan, indent=2), flush=True)
        if not args.execute:
            return 0
        require(not args.allow_model_calls or (args.model_account and args.model_deployment), "Select the existing model account and deployment")
        require(args.client_ip and str(ipaddress.IPv4Address(args.client_ip)) == args.client_ip
                and ipaddress.IPv4Address(args.client_ip).is_global, "Supply the operator public IPv4 with --client-ip")
        previous_handler = signal.getsignal(signal.SIGTERM)
        def terminate(signum, frame):
            raise KeyboardInterrupt
        signal.signal(signal.SIGTERM, terminate)
        try:
            return Session(args, plan).run()
        finally:
            signal.signal(signal.SIGTERM, previous_handler)
    except Exception as error:
        print(f"Session not started: {error if isinstance(error, PolicyViolation) else type(error).__name__}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
