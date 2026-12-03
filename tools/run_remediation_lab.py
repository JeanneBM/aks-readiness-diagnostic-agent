"""One disposable kind run: native recovery, bounded repair, human escalation.

The scripted driver proves the integration path, NOT model ability. --driver azure
makes at most four real model requests per incident and needs explicit opt-in.
"""
import argparse
from contextlib import contextmanager
from dataclasses import asdict
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from readiness_agent.remediation.agent import CONTEXT, NAMESPACE, Policy, require
from readiness_agent.remediation.cli import run as run_agent
from readiness_agent.remediation.kube import KubeBackend, http_check
from readiness_agent.remediation.model import AzureDriver

CLUSTER = "readiness-ops"
IMAGE = "readiness-ops-lab:test"


def command(*args, data=None, timeout=180):
    result = subprocess.run(list(args), input=data, text=True, capture_output=True, timeout=timeout)
    if result.returncode:
        # These are operator commands with no provider credentials in argv.
        raise RuntimeError(f"Operator command failed ({args[0]}): {result.stderr[-1500:]}")
    return result.stdout


def kube(*args, data=None):
    return command("kubectl", "--context", CONTEXT, "--namespace", NAMESPACE, *args, data=data)


def get(*args):
    return json.loads(kube("get", *args, "-o", "json"))


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(value, indent=2) + "\n")


def wait_for(check, seconds=90):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(2)
    raise RuntimeError("Lab condition did not converge within its time budget")


def resources(run_id):
    def deployment(name, port):
        labels = {"app": name, "lab-run": run_id}
        return {"apiVersion": "apps/v1", "kind": "Deployment", "metadata": {"name": name, "namespace": NAMESPACE},
                "spec": {"replicas": 1, "selector": {"matchLabels": labels}, "template": {
                    "metadata": {"labels": labels}, "spec": {"automountServiceAccountToken": False,
                    "securityContext": {"runAsNonRoot": True, "runAsUser": 1000, "seccompProfile": {"type": "RuntimeDefault"}},
                    "containers": [{"name": "app", "image": IMAGE, "imagePullPolicy": "Never",
                        "env": [{"name": "ROLE", "value": name}], "ports": [{"containerPort": port}],
                        "resources": {"requests": {"cpu": "50m", "memory": "32Mi"}, "limits": {"cpu": "500m", "memory": "96Mi"}},
                        "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True, "capabilities": {"drop": ["ALL"]}},
                        "readinessProbe": {"httpGet": {"path": "/ready" if name == "client" else "/health", "port": port},
                                           "periodSeconds": 2, "timeoutSeconds": 2, "failureThreshold": 1},
                        "livenessProbe": {"httpGet": {"path": "/live", "port": port}, "periodSeconds": 5}}]}}}}
    items = [{"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": NAMESPACE, "labels": {"lab-run": run_id}}},
             {"apiVersion": "v1", "kind": "ServiceAccount", "metadata": {"name": "readiness-ops", "namespace": NAMESPACE}, "automountServiceAccountToken": False},
             {"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "Role", "metadata": {"name": "readiness-ops", "namespace": NAMESPACE},
              "rules": [{"apiGroups": [""], "resources": ["pods"], "verbs": ["get", "list"]},
                        {"apiGroups": [""], "resources": ["pods/log"], "verbs": ["get"]},
                        {"apiGroups": [""], "resources": ["services"], "resourceNames": ["inventory"], "verbs": ["get", "patch"]},
                        {"apiGroups": ["discovery.k8s.io"], "resources": ["endpointslices"], "verbs": ["get", "list"]}]},
             {"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "RoleBinding", "metadata": {"name": "readiness-ops", "namespace": NAMESPACE},
              "roleRef": {"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": "readiness-ops"},
              "subjects": [{"kind": "ServiceAccount", "name": "readiness-ops", "namespace": NAMESPACE}]}]
    for name, port in (("client", 8080), ("inventory", 8081)):
        items.append(deployment(name, port))
        items.append({"apiVersion": "v1", "kind": "Service", "metadata": {"name": name, "namespace": NAMESPACE, "labels": {"lab-run": run_id}},
                      "spec": {"selector": {"app": name, "lab-run": run_id}, "ports": [{"port": port, "targetPort": port}]}})
    return {"apiVersion": "v1", "kind": "List", "items": items}


@contextmanager
def tunnel(output):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with (output / "port-forward.log").open("w", encoding="utf-8") as log:
        process = subprocess.Popen(["kubectl", "--context", CONTEXT, "-n", NAMESPACE, "port-forward",
                                    "service/client", f"{port}:8080", "--address=127.0.0.1"], stdout=log, stderr=log)
        try:
            url = f"http://127.0.0.1:{port}"
            wait_for(lambda: process.poll() is None and http_check(url + "/live")["status"] == 200, 45)
            yield url + "/work"
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


def specs():
    return {"service": get("service", "inventory")["spec"],
            "inventory": get("deployment", "inventory")["spec"], "client": get("deployment", "client")["spec"]}


def inject_schema_failure(backend):
    old_pods = ["pod/" + p["metadata"]["name"] for p in get("pods", "-l", "app=inventory")["items"]]
    kube("set", "env", "deployment/inventory", "FAIL_MODE=schema_mismatch")
    kube("rollout", "status", "deployment/inventory", "--timeout=90s")
    # Rollout completion can precede deletion of the old, still-serving Pods.
    # A transient Ready=False alone does not establish the business fault.
    if old_pods:
        kube("wait", "--for=delete", *old_pods, "--timeout=90s")
    wait_for(lambda: backend.verify(wait=False)["business"]["status"] == 503)


def run_lab(args):
    require(args.allow_lab_write, "Pass --allow-lab-write for the disposable cluster")
    for program in ("docker", "kind", "kubectl"):
        require(shutil.which(program) is not None, f"Required executable missing: {program}")
    if args.driver == "azure":
        AzureDriver(allow_model_calls=args.allow_model_calls)  # configuration only; no request
    require(CLUSTER not in command("kind", "get", "clusters").splitlines(), "Lab cluster already exists; preserve it")
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=False)
    run_id = uuid.uuid4().hex
    save(output / "run.json", {"driver": args.driver, "run_id": run_id, "max_model_requests": 8,
                              "cluster": CLUSTER, "namespace": NAMESPACE, "kind_only": True})
    created = False
    try:
        print("Creating disposable kind lab", flush=True)
        # Also clean up our own partially created cluster if kind times out.
        created = True
        command("kind", "create", "cluster", "--name", CLUSTER, "--wait", "120s", timeout=240)
        command("docker", "build", "-t", IMAGE, str(ROOT / "lab/remediation"), timeout=300)
        command("kind", "load", "docker-image", IMAGE, "--name", CLUSTER, timeout=180)
        kube("apply", "-f", "-", data=json.dumps(resources(run_id)))
        for name in ("inventory", "client"):
            kube("rollout", "status", f"deployment/{name}", "--timeout=90s")
        # Verify the credential has the intended cluster-enforced boundary.
        identity = f"system:serviceaccount:{NAMESPACE}:readiness-ops"
        checks = {}
        for verb, resource, expected in (("patch", "service/inventory", "yes"), ("patch", "service/client", "no"),
                                         ("get", "secrets", "no"), ("patch", "deployments", "no")):
            check = subprocess.run(["kubectl", "--context", CONTEXT, "-n", NAMESPACE,
                                    "auth", "can-i", verb, resource, "--as", identity],
                                   capture_output=True, text=True, timeout=20)
            require(check.returncode in (0, 1), "RBAC check could not run")
            answer = check.stdout.strip()
            checks[f"{verb} {resource}"] = answer
            require(answer == expected, "RBAC boundary check failed")
        save(output / "rbac.json", checks)
        with tunnel(output) as business_url:
            backend = KubeBackend(business_url)
            require(backend.verify(wait=True)["healthy"], "Baseline business verification failed")
            service = backend.observe("dependency_service")
            policy = Policy(service["uid"], run_id, service["selector"])
            save(output / "policy.json", asdict(policy))

            # Layer 1: a Deployment replaces a deleted dependency Pod without the agent.
            old = get("pods", "-l", "app=inventory")["items"][0]
            kube("delete", "pod", old["metadata"]["name"], "--wait=true")
            wait_for(lambda: bool(get("pods", "-l", "app=inventory")["items"]) and
                     all(p["metadata"]["uid"] != old["metadata"]["uid"] for p in get("pods", "-l", "app=inventory")["items"]))
            require(backend.verify(wait=True)["healthy"], "Native recovery failed")
            save(output / "native.json", {"status": "RECOVERED", "deleted_pod_uid": old["metadata"]["uid"],
                                           "replacement_pod_uids": [p["metadata"]["uid"] for p in get("pods", "-l", "app=inventory")["items"]], "agent_writes": 0})

            # Layer 2: valid desired state with an incorrect selector; controllers cannot infer the fix.
            kube("patch", "service", "inventory", "--type=json", "--patch", json.dumps([
                {"op": "replace", "path": "/spec/selector/app", "value": "inventory-old"}]))
            wait_for(lambda: backend.observe("dependency_service")["ready_endpoints"] == 0 and not backend.verify(wait=False)["healthy"])
            time.sleep(5)
            print(f"Running permitted repair with {args.driver} driver", flush=True)
            repaired = run_agent(policy, business_url, args.driver, allow_write=True, allow_model_calls=args.allow_model_calls)
            save(output / "repair.json", repaired)
            require(repaired["status"] == "REPAIRED" and repaired["writes"] == 1, "Permitted repair did not complete")

            # Layer 3: schema migration is deliberately outside the repair catalog.
            inject_schema_failure(backend)
            before = specs()
            print(f"Running escalation with {args.driver} driver", flush=True)
            escalated = run_agent(policy, business_url, args.driver, allow_write=True, allow_model_calls=args.allow_model_calls)
            save(output / "escalation.json", escalated)
            require(escalated["status"] == "ESCALATED" and escalated["writes"] == 0, "Expected escalation without writes")
            require(before == specs(), "Escalation changed workload configuration")
            require(escalated["escalation_source"] in ("model", "scripted"), "Escalation was forced by an error rather than chosen")
            summary = {"status": "PASS", "driver": args.driver, "native_recovery": True,
                       "repair": repaired["status"], "business_value_after_repair": repaired["verification"]["business"]["value"],
                       "escalation": escalated["status"], "escalation_writes": escalated["writes"],
                       "model_requests": repaired["model_requests"] + escalated["model_requests"],
                       "model_validated": args.driver == "azure"}
            save(output / "summary.json", summary)
            return summary
    finally:
        if created and not args.keep_cluster:
            command("kind", "delete", "cluster", "--name", CLUSTER, timeout=120)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--driver", choices=("scripted", "azure"), default="scripted")
    parser.add_argument("--allow-lab-write", action="store_true")
    parser.add_argument("--allow-model-calls", action="store_true")
    parser.add_argument("--keep-cluster", action="store_true")
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    try:
        # A separate temporary kubeconfig avoids changing the user's active context
        # and keeps cluster-admin certificates out of uploaded evidence artifacts.
        with tempfile.TemporaryDirectory(prefix="readiness-ops-kubeconfig-") as temporary:
            previous = os.environ.get("KUBECONFIG")
            os.environ["KUBECONFIG"] = str(Path(temporary) / "config")
            try:
                result = run_lab(args)
            finally:
                if previous is None:
                    os.environ.pop("KUBECONFIG", None)
                else:
                    os.environ["KUBECONFIG"] = previous
        print(json.dumps(result, indent=2))
        return 0
    except Exception as error:
        print(f"Remediation lab stopped: {type(error).__name__}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
