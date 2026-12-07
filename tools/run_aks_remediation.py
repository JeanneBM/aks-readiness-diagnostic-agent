"""Render, configure and run one bounded incident in an existing isolated AKS lab."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from readiness_agent.remediation.agent import PolicyViolation, ScriptedDriver, investigate, require
from readiness_agent.remediation.aks import AksLabBackend, AksLabPolicy, capture_reference, connection
from readiness_agent.remediation.model import AzureDriver
from tools.run_remediation_lab import resources


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(value, indent=2) + "\n")


def manifest(image, run_id):
    require(bool(re.fullmatch(r"[a-z0-9]+\.azurecr\.io/[a-z0-9._/-]+@sha256:[0-9a-f]{64}", image)), "Use a digest-pinned lab image in ACR")
    require(bool(re.fullmatch(r"[0-9a-f]{32}", run_id)), "Use a fresh UUID hex lab run ID")
    value = resources(run_id)
    for item in value["items"]:
        if item["kind"] == "Namespace":
            item["metadata"]["labels"]["pod-security.kubernetes.io/enforce"] = "restricted"
        if item["kind"] == "Deployment":
            for container in item["spec"]["template"]["spec"]["containers"]:
                container.update(image=image, imagePullPolicy="IfNotPresent")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    render = commands.add_parser("render")
    render.add_argument("--image", required=True)
    render.add_argument("--run-id", required=True)
    configure = commands.add_parser("configure")
    configure.add_argument("--cluster-json", required=True)
    configure.add_argument("--token-file", required=True)
    configure.add_argument("--run-id", required=True)
    for name in ("prepare", "run"):
        p = commands.add_parser(name)
        p.add_argument("--policy", required=True)
        p.add_argument("--kubeconfig", required=True)
        p.add_argument("--business-url", required=True)
        p.add_argument("--allow-aks-lab", action="store_true")
        if name == "run":
            p.add_argument("--driver", choices=("scripted", "azure"), default="scripted")
            p.add_argument("--allow-lab-write", action="store_true")
            p.add_argument("--allow-model-calls", action="store_true")
    for p in (render, configure, *[commands.choices[x] for x in ("prepare", "run")]):
        p.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    output = Path(args.output)
    try:
        require(not output.exists(), "Use a fresh output directory or file")
        if args.operation == "render":
            save(output, manifest(args.image, args.run_id))
        elif args.operation == "configure":
            target, config = connection(json.loads(Path(args.cluster_json).read_text()), args.token_file, args.run_id)
            output.mkdir(parents=True)
            save(output / "target.json", asdict(target))
            save(output / "agent.json", config)
        else:
            policy = AksLabPolicy(**json.loads(Path(args.policy).read_text()))
            if args.operation == "run":
                require(policy.service_uid != "pending-baseline", "Capture a healthy baseline with prepare first")
                require(args.driver != "azure" or args.allow_model_calls, "Azure requires --allow-model-calls")
            backend = AksLabBackend(args.business_url, policy, args.kubeconfig, allow_aks_lab=args.allow_aks_lab)
            if args.operation == "prepare":
                reference, verification = capture_reference(backend, policy)
                save(output / "policy.json", asdict(reference))
                save(output / "baseline.json", verification)
                save(output / "rbac.json", backend.rbac)
            else:
                driver = AzureDriver(allow_model_calls=args.allow_model_calls) if args.driver == "azure" else ScriptedDriver()
                result = investigate(backend, driver, policy, allow_write=args.allow_lab_write)
                # Preserve a terminal business check even for model-chosen escalation.
                try:
                    result["final_verification"] = backend.verify(wait=False)
                except Exception as error:
                    result["final_verification"] = None
                    result["final_verification_error"] = type(error).__name__
                result.update(api_calls=backend.api_calls, model_requests=getattr(driver, "calls", 0),
                              model_usage=getattr(driver, "usage", []), policy=asdict(policy), rbac=backend.rbac)
                save(output / "result.json", result)
                print(json.dumps({k: result[k] for k in ("status", "writes", "write_attempts", "model_requests")}, indent=2))
                accepted = result["status"] in ("REPAIRED", "ALREADY_HEALTHY") or (
                    result["status"] == "ESCALATED" and result["escalation_source"] in ("model", "scripted"))
                if result["status"] in ("REPAIRED", "ALREADY_HEALTHY"):
                    accepted = accepted and bool((result.get("final_verification") or {}).get("healthy"))
                return 0 if accepted and "final_verification_error" not in result else 2
        return 0
    except PolicyViolation as error:
        print(f"AKS lab stopped: {error}", file=sys.stderr)
        return 2
    except Exception as error:
        # No raw kubectl, credential-file or provider exception text in public logs.
        print(f"AKS lab stopped: {type(error).__name__}; check the local configuration and scoped access", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
