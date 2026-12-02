"""Run the bounded agent against an operator-prepared disposable lab."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from .agent import Policy, ScriptedDriver, investigate
from .kube import KubeBackend
from .model import AzureDriver


def run(policy, business_url, driver_name, *, allow_write, allow_model_calls):
    driver = AzureDriver(allow_model_calls=allow_model_calls) if driver_name == "azure" else ScriptedDriver()
    backend = KubeBackend(business_url, context=policy.context, namespace=policy.namespace)
    result = investigate(backend, driver, policy, allow_write=allow_write)
    result["api_calls"] = backend.api_calls
    result["model_requests"] = getattr(driver, "calls", 0)
    result["model_usage"] = getattr(driver, "usage", [])
    result["policy"] = asdict(policy)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", required=True)
    parser.add_argument("--business-url", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--driver", choices=("scripted", "azure"), default="scripted")
    parser.add_argument("--allow-lab-write", action="store_true")
    parser.add_argument("--allow-model-calls", action="store_true")
    args = parser.parse_args(argv)
    output = Path(args.output)
    if output.exists():
        parser.error("Preserve the previous result; use a new output file")
    policy = Policy(**json.loads(Path(args.policy).read_text(encoding="utf-8")))
    result = run(policy, args.business_url, args.driver, allow_write=args.allow_lab_write,
                 allow_model_calls=args.allow_model_calls)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: result[k] for k in ("status", "driver", "writes", "model_requests", "escalation_source")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
