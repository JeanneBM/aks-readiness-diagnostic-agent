# Bounded remediation: one working path

This module implements a small product slice: native Kubernetes recovery, one
permitted agent repair, business verification, and escalation to a human.
It is restricted to the disposable `kind-readiness-ops` context and
`readiness-ops-lab` namespace. The original CLI remains kind-only. A separate [isolated AKS lab adapter](aks-remediation-lab.md) is prepared and tested offline; no live AKS run has been performed.

## The three cases

| Layer | Lab incident | Required outcome |
| --- | --- | --- |
| Kubernetes | An operator deletes an inventory Pod | Deployment replaces it; business request succeeds without an agent write |
| Agent | Inventory Service selector no longer matches healthy dependency Pods | Read Service/EndpointSlices and dependency workload; restore the previously verified selector; client becomes Ready and `/work` returns value 42 |
| Human | Inventory schema revision differs from the application requirement | Explicit escalation with evidence; no agent write and no change to workload configuration |

The operator first establishes a working application and saves its Service UID
and selector as the approved reference. The agent cannot invent a new target or
selector. It chooses from two additional read tools, the single repair and escalation.
There are at most four decisions and one write per incident. A refused write,
provider/contract failure, exhausted budget or failed business verification stops
the loop and creates a human handoff.
If a patch request fails without a confirmed response, the handoff records a write
attempt with an unknown outcome; it never promises that nothing changed.

The executor independently checks identity, current resourceVersion, empty ready
endpoints and ready Pods matching the approved reference. It applies a JSON Patch
with atomic UID/resourceVersion/selector tests. It cannot change probes, images,
Deployments, database schemas or credentials. A namespace-scoped ServiceAccount
can patch only `Service/inventory`; the lab verifies allowed and denied RBAC calls.
Historical collectors and frozen study files are unchanged.

## Run

Requirements: Docker daemon, kind, kubectl and Python 3.11+. From the repo root:

```bash
python tools/run_remediation_lab.py --driver scripted --allow-lab-write --output .local/remediation-scripted-001
```

This creates and deletes its own cluster and uses a temporary private kubeconfig,
leaving the user's active kubeconfig untouched. An existing cluster with this name
is rejected. Use a fresh output directory; `--keep-cluster` retains this lab for inspection.

**The scripted driver tests the real integration and executor, not LLM ability.**
To run the same product path with the Azure decision adapter, set the existing
`READINESS_ENDPOINT`, `READINESS_API_KEY` and `READINESS_MODEL` variables locally:

```bash
python tools/run_remediation_lab.py --driver azure --allow-lab-write --allow-model-calls --output .local/remediation-azure-001
```

This makes up to eight chargeable requests across both agent incidents, with no
automatic retries. The model sees only the current bounded observations and the
approved repair reference. All observation text remains untrusted. A live model
run is separate from scripted integration evidence; neither is a superiority benchmark.

## Evidence and CI

`native.json`, `repair.json`, `escalation.json`, `policy.json`, `rbac.json` and
`summary.json` preserve observations, decisions, the exact policy-approved patch,
verification and handoff. `model_validated` is true only for the Azure driver.
No kubeconfig, provider key or raw provider error body is included in evidence.

[The CI workflow](../.github/workflows/remediation-kind.yml) runs the scripted
cases on a real disposable kind cluster for relevant pull requests. Its manual
Azure mode requires explicit `allow_model_calls` and configured provider secrets.

For GitHub-only execution, configure repository Actions secrets `READINESS_ENDPOINT`
(the HTTPS Azure OpenAI resource root), `READINESS_API_KEY` and `READINESS_MODEL`
(deployment name). After the workflow is on the default branch, open **Actions →
Bounded remediation kind PoC → Run workflow**, select `azure` and enable
`allow_model_calls`. Kubernetes runs in kind on the GitHub runner; Azure is used
only for model requests. Scripted CI receives no provider secrets.

Current validation: [scripted integration passed on real kind](../eval/2026-12-02-remediation-kind/REPORT.md), followed by [a successful live Azure trial on 7 December](../eval/2026-12-07-remediation-azure/REPORT.md).
The model made six requests: it read Service and workload evidence, selected the
approved selector repair, and separately chose a schema-mismatch escalation.
Policy permitted one patch; the client became Ready and `/work` returned HTTP 200
with value 42. The escalation made zero write attempts and left workload
configuration unchanged. Unaltered outputs, decisions, patch and artifact hashes
are preserved with the report. This is one designed live-model trial, not a
reliability benchmark or live AKS validation.

The expected successful result has native recovery, one verified repair and one
chosen escalation with zero writes. Failed functional verification never counts
as a repaired incident, even if a readiness signal alone is positive.
