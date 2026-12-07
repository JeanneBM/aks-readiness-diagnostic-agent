# PoC brief: AKS remediation with human escalation

Updated 7 December 2026. Historical studies remain unchanged.

## Goal and hypothesis

**Goal:** diagnose AKS Pod-readiness incidents and execute initial repairs automatically; hand larger or uncertain work to a human.

**Hypothesis:** an LLM can resolve incidents beyond native self-healing through evidence gathering, permitted repairs, recovery verification and appropriate escalation.

## Three operating layers

| Layer | Responsibility |
| --- | --- |
| 1. Kubernetes automation | Container restarts under configured policies/probes and replacement replicas; controllers remain active throughout. |
| 2. LLM agent | Investigate persistent incidents, execute permitted repairs, verify the result and stop within fixed budgets. |
| 3. Human | Handle work outside the repair catalog, uncertainty, missing knowledge/evidence or failed bounded repairs; receive evidence and attempted actions. |

A failed readiness probe alone does not restart a container; readiness and restart decisions are different mechanisms ([Kubernetes probes](https://kubernetes.io/docs/concepts/workloads/pods/probes/)).

The executor enforces permitted targets, actions and prerequisites; the model's declared confidence does not authorize changes.

## Achieved and missing

| Capability | Status |
| --- | --- |
| Bounded collection, recording, replay and diagnostic checks | Implemented; tested on kind |
| Classifier studies | Complete: A3+ 56/60 versus guarded cascade 55/60; no practical advantage |
| Investigation loop, bounded repair executor and business verification | [Scripted integration](../eval/2026-12-02-remediation-kind/REPORT.md) and [the first live Azure trial](../eval/2026-12-07-remediation-azure/REPORT.md) passed on kind |
| Isolated AKS adapter, connection/RBAC preflight and operator runbook | Implemented; [live session passed with reviewed evidence](../eval/2026-12-07-remediation-aks/REPORT.md) |
| End-to-end AKS repair and human-escalation demonstration | Complete in the designed lab on 7 December: native recovery, one approved repair, model-chosen escalation, six GPT-4.1 requests and verified deletion; recorded evidence reviewed and published |

[Detailed status](status.md) · [Phase-4 evidence](../eval/2026-12-02-phase4/REPORT.md)

**The diagnostic CLI is read-only.** The original remediation CLI remains kind-only; the separate explicit AKS lab adapter has one live pass with reviewed incident evidence. Classifier results do not establish repair capability.

## Original broader evaluation target

1. A bounded loop gathers evidence, executes permitted initial repairs, verifies their effect and escalates when needed.
2. Predeclared AKS scenarios demonstrate native recovery, successful agent repair and human escalation.
3. Compare against Kubernetes automation plus scripted repairs under the same permissions/budgets; report recovery, wrong actions, escalation quality, time and cost.

The broader evaluation would close with **GO / NO-GO / INCONCLUSIVE**; it has not been performed. The functional demonstration below does not establish production readiness.

**Delivered functional scope: complete.** Native recovery, one verified selector-restoration repair and one schema-error escalation passed on kind and [on AKS](../eval/2026-12-07-remediation-aks/REPORT.md). Detailed AKS artifacts have been reviewed privately; derived model-decision, policy, mutation-count and business-check summaries are published. Raw logs, cloud identifiers and workload configuration are not published. The AKS session reports verified resource deletion. No additional paid run is planned.

The broader matched comparison of remediation time, cost and operator benefit was not performed. It is an optional future study, not a claim established by this functional demonstration. Completed classifier studies remain closed; their negative verdicts are unchanged.
