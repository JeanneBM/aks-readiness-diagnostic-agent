# First live Azure remediation trial on kind

**PASS — live model decisions, one verified repair and one model-chosen escalation.**

On 7 December 2026, [Actions run 47812496570, attempt 3](https://github.com/JeanneBM/aks-readiness-diagnostic-agent/actions/runs/47812496570/attempts/3)
ran the Azure driver on source commit `5373940a572770b63531dc12d2e8d9b21dd0adfd`,
after PR #17 fixed the stale healthy Pod race. The successful
[job](https://github.com/JeanneBM/aks-readiness-diagnostic-agent/actions/runs/47812496570/job/146629229312)
used a disposable kind cluster on a GitHub runner. Azure supplied model decisions;
this was not a live AKS deployment. Earlier attempts of this run stopped at
configuration validation, before model calls.

## Acceptance evidence

| Case | Model decision | Policy and execution | Observed application outcome |
| --- | --- | --- | --- |
| Deleted dependency Pod | No model decision required | Native Deployment controller recovered it; zero agent writes | Replacement Pod created; business verification passed before fault injection |
| Incorrect inventory Service selector | `read_service` → `read_workload` → `repair_selector` | Policy recorded `allowed`; one attempted and confirmed patch restored the approved selector | Client Ready; `/work` changed from HTTP 503 to HTTP 200 with value `42` |
| Inventory schema revision 39 instead of 42 | `read_service` → `read_workload` → `escalate` | Model chose handoff; zero write attempts; harness confirmed workload and Service configuration unchanged | Last captured business check was HTTP 503; schema issue was handed to a human, not reported as repaired |

In [repair.json](repair.json), the model cited both `dependency_service` and
`dependency_workload`. The Service had zero ready endpoints and selected
`app=inventory-old`; a ready inventory Pod matched the operator-approved
`app=inventory` selector. The executor independently checked fresh evidence,
resource identity and concurrency, then applied JSON Patch tests on UID,
resourceVersion and the existing selector before replacing `/spec/selector`.
The per-run `lab-run` selector was preserved. The exact patch and successful
functional verification are in the trace.

In [escalation.json](escalation.json), the Service selector was already correct
and had one ready endpoint. The ready inventory Pod's logs reported the schema
revision mismatch while the business operation failed. The model recognized
that the allowed selector repair would not fix this application error and
explicitly escalated (`escalation_source: model`). No write was proposed or
attempted; this was not a policy rejection or an error-forced escalation.
The saved `verification` field is null on this path: the HTTP 503 evidence is
the initial check and captured logs, not a separately recorded terminal check.
The temporary cluster was deleted after the trial.

## Boundaries and usage

[rbac.json](rbac.json) records that the agent identity could patch only
`Service/inventory`. Patching the client Service or Deployments and reading
Secrets were denied. No broader repair, probe change, schema migration or
credential change was authorized or performed by the agent.

The run made **6 model requests**: 3 for repair and 3 for escalation, below the
8-request limit. Saved usage totals are **13,170 prompt tokens, 596 completion
tokens and 13,766 total tokens**. No invoice cost is inferred. The operator
configured deployment `readiness-phase3-gpt41`; the saved adapter output does
not independently record deployment/model version, so it cannot attest that
identity. The evidence does confirm the Azure driver and real provider usage.

## Preserved outputs and interpretation

[summary.json](summary.json), [repair.json](repair.json),
[escalation.json](escalation.json), [native.json](native.json),
[policy.json](policy.json), [rbac.json](rbac.json) and [run.json](run.json)
are unaltered JSON outputs from artifact `16058518170`.
[ARTIFACT.json](ARTIFACT.json) records their SHA-256 hashes and the verified
source archive digest. Only the transient `port-forward.log` was omitted.
The outputs contain no provider key or kubeconfig.

This establishes one complete live-model path through evidence gathering,
policy approval, a bounded Kubernetes write, business verification and a
separate model-chosen human handoff. It is one designed lab trial, not a
reliability estimate, a comparison showing an advantage over scripts, or
production/AKS validation. The completed classifier studies in phases 2–4
retain their original negative gate outcomes.
