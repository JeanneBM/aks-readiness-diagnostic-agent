# PoC brief: AKS remediation with human escalation

Updated 2 December 2026. Historical studies remain unchanged.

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
| Investigation loop, repair executor and outcome verification | Missing |
| End-to-end AKS repair and human-escalation demonstration | Not validated |

[Detailed status](status.md) · [Phase-4 evidence](../eval/2026-12-02-phase4/REPORT.md)

**Current code is read-only.** Classifier results do not establish remediation capability.

## Definition of done

1. A bounded loop gathers evidence, executes permitted initial repairs, verifies their effect and escalates when needed.
2. Predeclared AKS scenarios demonstrate native recovery, successful agent repair and human escalation.
3. Compare against Kubernetes automation plus scripted repairs under the same permissions/budgets; report recovery, wrong actions, escalation quality, time and cost.

Close with **GO / NO-GO / INCONCLUSIVE**. A negative outcome is valid; this demonstration does not establish production readiness.

**Next step:** define the repair catalog, executor contract and demonstration criteria before implementation or paid calls. Completed classifier studies remain closed.
