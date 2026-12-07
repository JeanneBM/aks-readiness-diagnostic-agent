# Status

## Current scope

The [target PoC](poc.md) has three layers: native Kubernetes recovery, autonomous initial repairs by an LLM agent, and human escalation for larger or uncertain work. The diagnostic system remains read-only. A separate [kind-only remediation module](remediation.md) now implements a bounded investigation loop, one approved Service-selector repair, business verification and human handoff; scripted integration and live Azure decisions are explicitly distinguished.

[Scripted integration passed on real kind](../eval/2026-12-02-remediation-kind/REPORT.md). On 7 December, [the first live Azure trial also passed](../eval/2026-12-07-remediation-azure/REPORT.md): native recovery, one model-selected and policy-approved selector repair (client Ready, business HTTP 200/value 42), and one model-chosen schema-mismatch escalation with zero write attempts. Six real model requests were made. This validates one designed kind lab path, not reliability or superiority over scripts. Later the same day, the [first live AKS session](../eval/2026-12-07-remediation-aks/REPORT.md) passed: six GPT-4.1 requests, one policy-approved repair restoring HTTP 200/value 42, model-chosen schema-error escalation with zero attempted writes, and harness-verified deletion of both resource groups. All nine original artifact hashes matched; offline replay of the saved decisions reproduced the traces and outcomes. Derived evidence summaries are published with explicit provenance and redactions; raw logs, cloud identifiers and workload configuration remain private. **The agreed functional PoC scope is complete.**

I have implemented a read-only diagnostic experiment: explicit rules, one-call model diagnosis, a rules-first cascade, evidence recording and replay. The runtime has no third-party dependencies. The diagnostic experiment has no mutation executor; the default remediation executor remains kind-only. A separate [isolated AKS lab adapter](aks-remediation-lab.md) has a live pass with reviewed recorded evidence in the designed lab. A human-authored held-out benchmark and broader live AKS validation remain absent. Phase 4 completed a held-out cohort from fresh AI preparers after a code freeze. Its final verdict is **`NO_PRACTICAL_ADVANTAGE`**: A3/A3+ 56/60 supported-correct, guarded cascade H 55/60, guarded model C1g 56/60, raw model C1 48/60. The study series supports neither production readiness nor practical LLM irreplaceability.

## Verified milestones

| Date | Evidence | What it establishes |
| --- | --- | --- |
| 7 December 2026 | [First live AKS session](../eval/2026-12-07-remediation-aks/REPORT.md), reviewed artifact summary | `PASS`; nine original file hashes checked, saved decisions replayed offline. Repair: one policy-approved write, HTTP 200/value 42. Schema escalation: zero attempted writes and unchanged Deployment specs. Six GPT-4.1 requests; `VERIFIED_DELETED` |
| 7 December 2026 | [First live Azure remediation trial](../eval/2026-12-07-remediation-azure/REPORT.md), Actions run 47812496570 attempt 3 | Six real model decisions: one policy-approved selector patch restored HTTP 200/value 42; schema mismatch was explicitly escalated with zero write attempts. One designed kind trial only |
| 26 October 2026 | Offline contract, collector and scoring tests | Implementation consistency on development fixtures; not generalization |
| October 2026 | [CI run 40381715977](https://github.com/JeanneBM/aks-readiness-diagnostic-agent/actions/runs/40381715977) and preserved Go output | Native Go compilation, HTTP behavior and log contract |
| 2 November 2026 | [Kind recording run 41471820620](https://github.com/JeanneBM/aks-readiness-diagnostic-agent/actions/runs/41471820620), `data/recorded-dev/2026-11-02-kind` | Eight real, instrumented development cases and A1 24/24 attempts |
| 5 November 2026 | `eval/2026-11-05-kind-paired` | A1 24/24, C1 9/24 with ten provider errors, H 24/24 using only rules |
| 5 November 2026 | [Security run 42099987269](https://github.com/JeanneBM/aks-readiness-diagnostic-agent/actions/runs/42099987269) | CodeQL Python/Go, Trivy dependency/secret gates, RBAC contracts and allowed/denied kind checks |
| 5 November 2026 | `eval/2026-11-05-kind-paired/rubric-v2` | Post-hoc citation rescore: C1 conservative risk flags 6 → 3; accuracy and errors unchanged |
| 16 November 2026 | `docs/phase-2-protocol.md`, `tools/phase2_gate.py`, `data/dev-phase2-synthetic` | Preregistered 13-case LLM-suitability design; offline: A1 3/3 in-pattern, 0/6 out-of-pattern, 4/4 control; H fallback wiring and gate verified with scripted models. Preparation milestone; subsequently executed on 30 November |
| 30 November 2026 | [Kind phase-2 recording](https://github.com/JeanneBM/aks-readiness-diagnostic-agent/actions/runs/46390901884) and privately retained local replay | A1 7/13, C1 9/13, H 10/13 majority-correct cases; final run had no provider errors but failed the control-risk gate: `NOT_SUITABLE`. An earlier run was `INCONCLUSIVE` due to HTTP 429 errors |
| 30 November 2026 | [Phase-3 result and audit](../eval/2026-11-30-phase3-lab/REPORT.md) | GPT-4.1 58/60 versus frozen A2 22/60 correct causes; original gate `NO_STRONG_ADVANTAGE`. Two model control errors, in-pattern representation drift and shared synthetic templates prevent a confirmatory superiority claim |
| 2 December 2026 | [Phase-4 report and saved replay](../eval/2026-12-02-phase4/REPORT.md) | 60 held-out AI-authored cases, 60/60 compatibility canaries, zero provider errors. A3/A3+ solve all 40 faults but falsely diagnose 4 controls; H adds one control error. Verdict `NO_PRACTICAL_ADVANTAGE`; all saved scores reproduced offline |

## Latest offline changes

Phase 4 adds frozen A3/A3+, a guard, a reason-based cascade, author preparation and a provider-accounting audit. These are research modules under `experiments/phase4_irreplaceability`, not a replacement of the original CLI routing. The audit was declared and hashed before v2; it enforces the existing six-error limit over all requests without editing any v1-frozen file. Final documentation and failure analysis leave the frozen implementation, inputs, labels and saved results unchanged.

Provider errors preserve safe HTTP/transport metadata. Request pacing is configurable, with no automatic retries. Python code fingerprints normalize LF/CRLF; exact dataset hashes and Python patch-version checks remain strict. Old freezes must be regenerated after these implementation changes.

Lab applications gained production-style variants without changing behaviour: Go `LOG_FORMAT=json`, Uvicorn `--log-level warning`, a plain Node service, and `READY_DELAY_SECONDS` for probe-timeout controls. Labels and replay rows carry a `cohort` field; `summary.json` reports `by_cohort`.

Model citation schemas use only current bundle IDs. Displayed model recommendations come from fixed read-only templates; model-controlled summaries and uncertainty are still untrusted. Original pilot files remain unchanged. The revised rubric is a separately versioned development review.

## Research outcome and optional future work

The planned study series is complete with negative gate outcomes. Phase 4 publishes its synthetic inputs, labels, author metadata, parsed model responses, run manifest, full metrics and offline replay command. Earlier private provider artifacts and the phase-3 input corpus remain private. The study source, diagnostic prompt, labels and scores have not been retroactively changed to obtain a positive verdict.

The phase-4 model run used 181,321 input and 9,004 output tokens, estimated at PLN 2.1119 including VAT using the frozen study rates. This is a usage-based estimate, not an invoice amount. Maintenance cost remains approximate because the interrupted Claude Code attempt did not capture total active time or the underlying model identity.

Phase 4 addressed compatibility but did not elicit a fault the stronger script could not read: all six model fallbacks were controls. Human-authored incidents, greater stack diversity and independent assessment of explanation usefulness would be needed for broader claims. No further paid run is scheduled by this repository.

Temporal evidence handling, Entra authentication and broader AKS validation remain separate optional engineering work. The agreed functional AKS demonstration and its evidence closeout are complete. No additional paid trial is planned. Actual billed spend remains unverified and is not a functional acceptance claim. The historical ten pilot provider errors have no HTTP status and cannot be retrospectively diagnosed. The later phase-2 HTTP 429 failures are separately recorded and must not be used to explain those historical errors.
