"""Fixed, kind-only Kubernetes tools with a namespace-scoped impersonated identity."""
import json
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

from readiness_agent.collector import redact
from .agent import CONTEXT, NAMESPACE, require


def ready(pod):
    return any(c.get("type") == "Ready" and c.get("status") == "True"
               for c in pod.get("status", {}).get("conditions", []))


def http_check(url):
    try:
        with urlopen(url, timeout=3) as response:
            body = json.loads(response.read(4096))
            return {"status": response.status, "value": body.get("value"), "error": body.get("error")}
    except HTTPError as error:
        return {"status": error.code, "value": None}
    except (URLError, OSError, ValueError):
        return {"status": 0, "value": None}


class KubeBackend:
    def __init__(self, business_url, *, context=CONTEXT, namespace=NAMESPACE):
        require(context == CONTEXT and namespace == NAMESPACE, "Only the disposable kind lab is permitted")
        require(business_url.startswith("http://127.0.0.1:"), "Verification requires the local lab tunnel")
        self.business_url = business_url
        self.prefix = ["kubectl", "--context", context, "--namespace", namespace,
                       "--as", f"system:serviceaccount:{namespace}:readiness-ops"]
        self.api_calls = 0

    def command(self, *args, data=None):
        self.api_calls += 1
        process = subprocess.run([*self.prefix, *args], input=data, text=True, capture_output=True, timeout=20)
        require(process.returncode == 0, "Scoped kubectl command failed")
        require(len(process.stdout.encode()) <= 128000, "Cluster response exceeded limit")
        return process.stdout

    def get(self, *args):
        return json.loads(self.command("get", *args, "-o", "json"))

    def observe(self, name):
        if name == "dependency_service":
            service = self.get("service", "inventory")
            slices = self.get("endpointslices.discovery.k8s.io", "-l", "kubernetes.io/service-name=inventory")
            endpoints = [e for s in slices["items"] for e in (s.get("endpoints") or [])
                         if (e.get("conditions") or {}).get("ready") is True]
            meta = service["metadata"]
            return {"uid": meta["uid"], "resource_version": meta["resourceVersion"],
                    "run_id": meta.get("labels", {}).get("lab-run"), "selector": service["spec"].get("selector", {}),
                    "ready_endpoints": len(endpoints)}
        require(name in ("client", "dependency_workload"), "Unknown read tool")
        role = "client" if name == "client" else "inventory"
        pods = [p for p in self.get("pods", "-l", f"app={role}")["items"]
                if not p.get("metadata", {}).get("deletionTimestamp")]
        result = []
        for pod in pods[:3]:
            meta = pod["metadata"]
            text = self.command("logs", meta["name"], "--tail=25", "--timestamps=true")
            result.append({"name": meta["name"], "uid": meta["uid"], "labels": meta.get("labels", {}),
                           "ready": ready(pod), "logs": redact(text[:5000])})
        return {"pods": result}

    def apply_patch(self, patch):
        # Only the policy-created JSON patch is accepted, never an arbitrary model body.
        require(len(patch) == 4 and [p["op"] for p in patch] == ["test", "test", "test", "replace"], "Invalid patch structure")
        require([p["path"] for p in patch] == ["/metadata/uid", "/metadata/resourceVersion", "/spec/selector", "/spec/selector"], "Forbidden patch field")
        return self.command("patch", "service", "inventory", "--type=json", "--patch", json.dumps(patch))

    def verify(self, *, wait):
        attempts = 30 if wait else 1
        last = None
        for index in range(attempts):
            pods = self.get("pods", "-l", "app=client")["items"]
            business = http_check(self.business_url)
            healthy = bool(pods) and all(ready(p) for p in pods) and business.get("status") == 200 and business.get("value") == 42
            last = {"healthy": healthy, "pods_ready": bool(pods) and all(ready(p) for p in pods), "business": business}
            if healthy:
                return last
            if index + 1 < attempts:
                time.sleep(2)
        return last
