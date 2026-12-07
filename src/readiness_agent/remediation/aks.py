"""Explicit adapter for one operator-prepared AKS lab; never provisions resources."""
import base64
from dataclasses import dataclass, replace
import hashlib
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

from .agent import NAMESPACE, Policy, require
from .kube import KubeBackend

AKS_CONTEXT = "aks-readiness-ops-lab"
IDENTITY = f"system:serviceaccount:{NAMESPACE}:readiness-ops"


@dataclass(frozen=True)
class AksLabPolicy(Policy):
    context: str = AKS_CONTEXT
    server: str = ""
    ca_sha256: str = ""

    def __post_init__(self):
        require(self.context == AKS_CONTEXT and self.namespace == NAMESPACE, "Only the dedicated AKS lab scope is permitted")
        endpoint = urlsplit(self.server)
        require(endpoint.scheme == "https" and bool(endpoint.hostname)
                and endpoint.hostname.endswith(".azmk8s.io") and endpoint.port in (None, 443)
                and not (endpoint.username or endpoint.password or endpoint.query or endpoint.fragment)
                and endpoint.path in ("", "/"), "Pin an Azure public-cloud AKS HTTPS API endpoint")
        require(bool(re.fullmatch(r"[0-9a-f]{64}", self.ca_sha256)), "Pin the cluster CA SHA-256")
        require(bool(self.service_uid) and bool(re.fullmatch(r"[0-9a-f]{32}", self.run_id)), "Missing lab resource identity")
        require(self.selector == {"app": "inventory", "lab-run": self.run_id}, "Unexpected approved selector")


def connection(cluster, token_file, run_id):
    """Build local connection files from operator-selected cluster data, without credentials in policy."""
    require(set(cluster) == {"server", "certificate-authority-data"}, "Use only server and embedded cluster CA")
    ca = base64.b64decode(cluster["certificate-authority-data"], validate=True)
    require(bool(ca), "Missing cluster CA")
    target = AksLabPolicy("pending-baseline", run_id, {"app": "inventory", "lab-run": run_id},
                          server=cluster["server"], ca_sha256=hashlib.sha256(ca).hexdigest())
    config = {"apiVersion": "v1", "kind": "Config", "current-context": AKS_CONTEXT,
              "clusters": [{"name": "lab", "cluster": cluster}],
              "contexts": [{"name": AKS_CONTEXT, "context": {"cluster": "lab", "user": "agent", "namespace": NAMESPACE}}],
              "users": [{"name": "agent", "user": {"tokenFile": str(Path(token_file).resolve())}}]}
    return target, config


class AksLabBackend(KubeBackend):
    """Reuse fixed tools and CAS patching with a real, scoped ServiceAccount identity."""
    def __init__(self, business_url, policy, kubeconfig, *, allow_aks_lab=False):
        require(allow_aks_lab, "AKS access requires --allow-aks-lab")
        require(isinstance(policy, AksLabPolicy), "An explicit AKS lab policy is required")
        url = urlsplit(business_url)
        require(url.scheme == "http" and url.hostname == "127.0.0.1" and bool(url.port)
                and not (url.username or url.password or url.query or url.fragment)
                and url.path == "/work", "Use the local lab tunnel /work URL")
        self.kubeconfig = Path(kubeconfig).resolve()
        raw = self.kubeconfig.read_bytes()
        config = json.loads(raw)
        require(set(config) == {"apiVersion", "kind", "current-context", "clusters", "contexts", "users"}
                and config["apiVersion"] == "v1" and config["kind"] == "Config", "Use the generated minimal JSON kubeconfig")
        require(config["current-context"] == AKS_CONTEXT and len(config["clusters"]) == len(config["contexts"]) == len(config["users"]) == 1,
                "Unexpected kubeconfig scope")
        cluster, context, user = config["clusters"][0], config["contexts"][0], config["users"][0]
        require(context == {"name": AKS_CONTEXT, "context": {"cluster": cluster["name"], "user": user["name"], "namespace": NAMESPACE}},
                "Unexpected context or namespace")
        settings = cluster["cluster"]
        require(set(settings) == {"server", "certificate-authority-data"} and settings["server"] == policy.server,
                "Cluster endpoint changed or TLS/proxy override was supplied")
        ca = base64.b64decode(settings["certificate-authority-data"], validate=True)
        require(hashlib.sha256(ca).hexdigest() == policy.ca_sha256, "Cluster CA changed")
        require(set(user["user"]) == {"tokenFile"} and Path(user["user"]["tokenFile"]).is_absolute()
                and Path(user["user"]["tokenFile"]).is_file(), "Use a dedicated ServiceAccount token file; no exec or impersonation")
        self.config_digest = hashlib.sha256(raw).digest()
        self.business_url = business_url
        self.prefix = ["kubectl", "--kubeconfig", str(self.kubeconfig), "--context", AKS_CONTEXT,
                       "--namespace", NAMESPACE, "--request-timeout=20s"]
        self.api_calls = 0
        identity = json.loads(self.command("auth", "whoami", "-o", "json"))
        require(identity.get("status", {}).get("userInfo", {}).get("username") == IDENTITY, "Expected the dedicated ServiceAccount identity")
        self.rbac = {}
        for verb, resource, expected in (("patch", "service/inventory", "yes"), ("get", "pods", "yes"),
                                         ("list", "pods", "yes"), ("get", "pods --subresource=log", "yes"),
                                         ("get", "service/inventory", "yes"),
                                         ("list", "endpointslices.discovery.k8s.io", "yes"),
                                         ("patch", "service/client", "no"), ("get", "secrets", "no"),
                                         ("patch", "deployments", "no"), ("create", "pods", "no"),
                                         ("get", "namespaces", "no")):
            self._check_config()
            self.api_calls += 1
            resource_args = ["pods", "--subresource=log"] if resource == "pods --subresource=log" else [resource]
            result = subprocess.run([*self.prefix, "auth", "can-i", verb, *resource_args], capture_output=True, text=True, timeout=20)
            require(result.returncode in (0, 1) and result.stdout.strip() == expected, "AKS lab RBAC boundary check failed")
            self.rbac[f"{verb} {resource}"] = expected

    def _check_config(self):
        require(hashlib.sha256(self.kubeconfig.read_bytes()).digest() == self.config_digest, "Kubeconfig changed during the investigation")

    def command(self, *args, data=None):
        self._check_config()
        return super().command(*args, data=data)


def capture_reference(backend, target):
    """No approved selector is inferred from an already broken application."""
    service = backend.observe("dependency_service")
    workload = backend.observe("dependency_workload")
    require(service["run_id"] == target.run_id and service["selector"] == target.selector
            and service["ready_endpoints"] > 0, "Expected the operator-prepared lab Service")
    require(any(p["ready"] and all(p["labels"].get(k) == v for k, v in target.selector.items())
                for p in workload["pods"]), "No ready Pod matches the lab reference")
    verification = backend.verify(wait=True)
    require(verification["healthy"], "Business baseline failed; do not capture an approved repair")
    return replace(target, service_uid=service["uid"]), verification
