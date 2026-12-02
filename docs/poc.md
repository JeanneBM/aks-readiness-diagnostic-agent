# PoC brief: LLM as second-line AKS support

Consolidated on 2 December 2026; historical protocols and results remain unchanged.

## Goal and hypothesis

Help an engineer investigate unresolved AKS Pod-readiness incidents.

**Hypothesis:** an LLM adds value beyond rules by selecting additional evidence, connecting observations and handing over a supported diagnosis—or an explicit lack of evidence.

## Scope

Startup, configuration and dependency incidents; read-only tools, fixed call budgets and human handoff. Automatic repairs are outside scope.

## Achieved and missing

| Capability | Status |
| --- | --- |
| Bounded collection, recording and replay | Implemented; validated on kind |
| Rules, model comparison and deterministic checks | Implemented and evaluated |
| Strong-comparator study | Complete: A3+ 56/60, guarded cascade 55/60; no practical advantage |
| Model-directed investigation across multiple reads | Missing |
| End-to-end investigation on AKS | Not validated |

[Detailed status](status.md) · [Phase-4 results](../eval/2026-12-02-phase4/REPORT.md)

Phase 4 found no classifier benefit: rules already recognized all 40 faults. It did not test the wider investigation hypothesis.

## Definition of done

1. A bounded loop gathers permitted evidence and returns a suspected cause, citations, uncertainty and next verification step.
2. A predeclared AKS demonstration covers an incident requiring additional evidence, a rules-solvable control and a case requiring abstention.
3. Comparison with a scripted investigation uses identical access and budgets, reporting correctness, unsupported claims, operator usefulness, time and cost.

Finish with an evidence-based **GO / NO-GO / INCONCLUSIVE** decision. A negative decision completes the PoC evaluation; this small demonstration does not establish production readiness.

**Next step:** specify the loop, three cases and decision criteria before implementation or further paid calls. The classifier studies remain closed.
