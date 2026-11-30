# Status

## Current scope

I have implemented a read-only diagnostic experiment: explicit rules, one-call model diagnosis, a rules-first cascade, evidence recording and replay. The runtime has no third-party dependencies. The project has no mutation executor and no independent held-out or live AKS validation. Phase 2 and a phase-3 laboratory study are complete; neither supports a production-readiness or LLM-irreplaceability claim.

## Verified milestones

| Date | Evidence | What it establishes |
| --- | --- | --- |
| 26 October 2026 | Offline contract, collector and scoring tests | Implementation consistency on development fixtures; not generalization |
| October 2026 | [CI run 40381715977](https://github.com/JeanneBM/aks-readiness-diagnostic-agent/actions/runs/40381715977) and preserved Go output | Native Go compilation, HTTP behavior and log contract |
| 2 November 2026 | [Kind recording run 41471820620](https://github.com/JeanneBM/aks-readiness-diagnostic-agent/actions/runs/41471820620), `data/recorded-dev/2026-11-02-kind` | Eight real, instrumented development cases and A1 24/24 attempts |
| 5 November 2026 | `eval/2026-11-05-kind-paired` | A1 24/24, C1 9/24 with ten provider errors, H 24/24 using only rules |
| 5 November 2026 | [Security run 42099987269](https://github.com/JeanneBM/aks-readiness-diagnostic-agent/actions/runs/42099987269) | CodeQL Python/Go, Trivy dependency/secret gates, RBAC contracts and allowed/denied kind checks |
| 5 November 2026 | `eval/2026-11-05-kind-paired/rubric-v2` | Post-hoc citation rescore: C1 conservative risk flags 6 → 3; accuracy and errors unchanged |
| 16 November 2026 | `docs/phase-2-protocol.md`, `tools/phase2_gate.py`, `data/dev-phase2-synthetic` | Preregistered 13-case LLM-suitability design; offline: A1 3/3 in-pattern, 0/6 out-of-pattern, 4/4 control; H fallback wiring and gate verified with scripted models. Preparation milestone; subsequently executed on 30 November |
| 30 November 2026 | [Kind phase-2 recording](https://github.com/JeanneBM/aks-readiness-diagnostic-agent/actions/runs/46390901884) and privately retained local replay | A1 7/13, C1 9/13, H 10/13 majority-correct cases; final run had no provider errors but failed the control-risk gate: `NOT_SUITABLE`. An earlier run was `INCONCLUSIVE` due to HTTP 429 errors |
| 30 November 2026 | [Phase-3 result and audit](../eval/2026-11-30-phase3-lab/REPORT.md) | GPT-4.1 58/60 versus frozen A2 22/60 correct causes; original gate `NO_STRONG_ADVANTAGE`. Two model control errors, in-pattern representation drift and shared synthetic templates prevent a confirmatory superiority claim |

## Latest offline changes

Provider errors preserve safe HTTP/transport metadata. Request pacing is configurable, with no automatic retries. Python code fingerprints normalize LF/CRLF; exact dataset hashes and Python patch-version checks remain strict. Old freezes must be regenerated after these implementation changes.

Lab applications gained production-style variants without changing behaviour: Go `LOG_FORMAT=json`, Uvicorn `--log-level warning`, a plain Node service, and `READY_DELAY_SECONDS` for probe-timeout controls. Labels and replay rows carry a `cohort` field; `summary.json` reports `by_cohort`.

Model citation schemas use only current bundle IDs. Displayed model recommendations come from fixed read-only templates; model-controlled summaries and uncertainty are still untrusted. Original pilot files remain unchanged. The revised rubric is a separately versioned development review.

## Research outcome and optional future work

The current study series is complete with mixed/negative gate outcomes. Raw provider responses and provider manifests for the latest studies are retained privately; the public phase-3 report contains aggregate results and methodological limits. The original study source, prompt, protocols, labels and scores have not been retroactively changed to obtain a positive verdict.

Further independent validation would need a genuinely independent corpus, exact known-format compatibility checks, source-cluster-aware analysis, and a citation rubric reviewed before responses. No further paid run is scheduled by this repository.

Temporal evidence handling, Entra authentication and live AKS validation remain separate optional engineering work. The historical ten pilot provider errors have no HTTP status and cannot be retrospectively diagnosed. The later phase-2 HTTP 429 failures are separately recorded and must not be used to explain those historical errors.
