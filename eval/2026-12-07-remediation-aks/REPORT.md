# First live AKS remediation session

Date: 7 December 2026. **PASS — the agreed functional PoC scope is complete.**
Native recovery, one permitted repair and model-chosen escalation passed on an
isolated AKS lab. The operator supplied the generated archive; all nine original
file hashes matched. Offline replay of saved decisions reproduced the incident
traces and outcomes. No additional cloud or model requests were made for review.

## Evidence provenance and publication scope

Executed source: [`bc24cf41fd495cb6bb071e47949a70e672c6d5f2`](https://github.com/JeanneBM/aks-readiness-diagnostic-agent/commit/bc24cf41fd495cb6bb071e47949a70e672c6d5f2).
The lab used one `Standard_D4as_v4` node, AKS Free tier, `polandcentral`, and the
existing Azure OpenAI GPT-4.1 deployment, model version `2025-04-14`.
The paid work window started at 21:53:41 Europe/Warsaw on 7 December.
No end timestamp was recorded.

[summary.json](summary.json) publishes derived decisions, policy results,
mutation counts, final business checks, RBAC checks, durations and provider usage.
Model decision text is preserved except generated Pod names and run-label values,
which are replaced with explicit placeholders. Cloud endpoints, subscription and
resource identifiers, raw application logs, full observations and full workload
configuration are excluded. The complete archive is not published.

[provenance.json](provenance.json) records the source ZIP hash, the privately
verified original manifest and these publication limits.
[SOURCE-SHA256.json](SOURCE-SHA256.json) preserves the nine original hash values;
[SHA256.json](SHA256.json) hashes the four derived public JSON files. Local
[.gitattributes](.gitattributes) pins their checkout to LF so hashes also verify
on Windows. These public files are derived extracts, not originals with the
original hashes. Full replay inputs remain private.

This review checks integrity and consistency of operator-produced records. It
is not independent cloud attestation: the reviewer did not sign in to Azure,
repeat model requests or independently inspect the deleted cluster.

## Decisions, policy and business outcome

| Scenario | Recorded decision and policy | Final application state | Agent writes | Model requests |
| --- | --- | --- | ---: | ---: |
| Native recovery | Kubernetes replaced the deleted inventory Pod; scripted check returned `ALREADY_HEALTHY` | Client Ready; HTTP 200/value 42 | 0 | 0 |
| Selector drift | `read_service` → `read_workload` → `repair_selector`; policy `allowed`; one applied atomic patch | `REPAIRED`; client Ready; HTTP 200/value 42 | 1 | 3 |
| Schema mismatch | `read_service` → `read_workload` → `escalate`; source `model`; zero attempted writes | `ESCALATED`; client not Ready; HTTP 503, expected for an unresolved schema problem | 0 | 3 |

### Native recovery

The deleted and replacement inventory Pod UIDs differ. After Kubernetes
controller recovery, the client was Ready and the business check returned
200/value 42. A scripted check ran after recovery; this scenario made no model
request or agent mutation.

### Model-selected and policy-approved repair

The repair began with HTTP 503. The model requested Service evidence, then
workload evidence. It identified a Service selector `app=inventory-old` while a
ready dependency Pod had `app=inventory`, leaving zero ready endpoints.

The model selected `repair_selector` and cited both required evidence IDs:
`dependency_service` and `dependency_workload`. Deterministic policy re-read
state and checked Service identity, resource version, current selector, lab-run
label, zero ready endpoints and a ready Pod matching the approved selector.
An atomic patch tested UID, resource version and current selector, then restored
`app=inventory` while preserving the approved run label.

Exactly one write was attempted and recorded as applied. Immediate and final
checks reported client Ready and business HTTP 200/value 42. The model chose a
catalog action; policy constructed the patch body.

### Model-chosen escalation

The schema case had a matching Service selector and one ready inventory
endpoint. Its inventory Pod UID differed from the earlier healthy Pod, avoiding
the old-Pod masking problem. Logs reported schema revision 39 instead of required
42 and disabled automatic migration. The model recognized that another selector
change would not fix this application/schema issue and explicitly escalated.

There were zero attempted writes, a structured human handoff was generated, and
final HTTP 503 correctly remained unresolved. The two Deployment specs were
unchanged before/after escalation. The original snapshot file retains only those
two Deployments: the harness keyed the inventory Service and Deployment by the
same name, overwriting the Service snapshot. It is not a separate full Service
before/after comparison. The incident record still shows the matching selector
and zero agent write attempts. No migration, delivered notification or completed
human repair is claimed.

## Permissions, usage and time

The recorded policy pins the lab scope, run label, Service UID, approved
selector, API endpoint and CA fingerprint. All 11 required RBAC checks passed:
the scoped inventory Service patch and evidence reads were allowed; client
Service and Deployment patches, Secret reads, Pod creation and Namespace reads
were denied. This required subset is not a comprehensive RBAC audit.

| Incident | Harness duration | Requests | Input tokens | Output tokens |
| --- | ---: | ---: | ---: | ---: |
| Native post-recovery check | 1.234 s | 0 | 0 | 0 |
| Selector repair | 39.703 s | 3 | 6,068 | 342 |
| Schema escalation | 33.375 s | 3 | 5,374 | 271 |
| Total | 74.312 s | 6 | 11,442 | 613 |

Provider-reported usage totals 12,055 tokens. Incident durations include the
agent loop and verification, but exclude provisioning, fault injection, external
recovery waits and cleanup. The native duration measures the post-recovery
check, not controller recovery. The total is not an end-to-end session duration
or a comparative recovery-time benchmark.

The pre-run retail estimate was EUR 0.8997, including reserves and a 23%
tax/currency buffer. It is not measured spend, a hard billing cap, or the total
of earlier failed setup attempts. Actual billed cost remains unverified.

## Cleanup and artifact review

The original session records `PASS`, `model_validated: true`, six model requests,
unchanged escalation workload configuration and `cleanup: VERIFIED_DELETED`.
The pinned harness sets that cleanup state only after both the owned lab group
and AKS-managed node group are absent. This is the recorded harness result;
no independent post-run Azure check was made during review.

[review.json](review.json) records nine matching original hashes, 11 RBAC checks,
different inventory Pod UIDs for the schema case, unchanged Deployment specs,
token arithmetic, and exact offline replay of status, reason, trace, mutations,
observations and human handoff. Replay supplied recorded observations/decisions
to the same policy and patch logic. It did not resample the model or remeasure
HTTP on a live cluster. The full original observations and logs remain private;
public extracts alone are not complete replay inputs.

Verify the derived public JSON hashes without Azure or a model:

```bash
python - <<'PY'
import hashlib, json
from pathlib import Path
root = Path("eval/2026-12-07-remediation-aks")
manifest = json.loads((root / "SHA256.json").read_text())
assert all(hashlib.sha256((root / name).read_bytes()).hexdigest() == digest
           for name, digest in manifest.items())
print("Published JSON hashes verified")
PY
```

## Conclusion and limits

The agreed functional PoC is complete: real model evidence gathering, one
policy-approved repair with business recovery, appropriate escalation outside
the repair catalog, and harness-verified resource deletion on AKS. No further
paid run is planned for this scope.

This is one deliberately designed lab session with one allowed repair. It does
not establish operational reliability, production readiness, prompt-injection
resistance, comprehensive permission safety or an LLM advantage over scripts.
The broader matched remediation benchmark was not performed. Classifier phases
2–4 remain closed with their original negative gate outcomes.
