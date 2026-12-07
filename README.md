# AKS Readiness Diagnostic Agent

**Does an LLM actually help diagnose why a Kubernetes Pod is not Ready, or is a script enough?** This repository tests that question instead of assuming the answer. Bounded remediation has passed on kind and in one live AKS lab session, with [reviewed decision traces, policy results and business checks](eval/2026-12-07-remediation-aks/REPORT.md). The functional PoC scope is complete.

**Target PoC:** Kubernetes self-healing, LLM initial repairs and human escalation. [Goal, scope and progress](docs/poc.md).

## TL;DR

- **Question:** given the same read-only evidence (Pod status, Events, probe results, application logs), does a model diagnose readiness failures better than explicit rules, enough to justify its cost, latency and failure modes?
- **Final study:** on 60 held-out, AI-authored cases, strong rules A3 and maintained rules A3+ each scored **56/60 supported-correct**, the guarded cascade H scored **55/60**, and the raw model scored **48/60**. Verdict: **`NO_PRACTICAL_ADVANTAGE`**. [Report and public replay data](eval/2026-12-02-phase4/REPORT.md).
- **What decided it:** rules recognized all 40 faults. Their four mistakes, and the cascade's five, were specific diagnoses on controls requiring abstention. All six H fallbacks were controls; this cohort provided no unresolved fault where the model could add coverage.
- **Practical takeaway:** establish a strong rules baseline before adding a model. Deterministic checks improved the model's results, but neither rules nor the guarded cascade met the study's control-safety requirement. Not production-ready.

The diagnostic CLI remains read-only. A separate [bounded remediation module](docs/remediation.md) implements one permitted repair and human escalation in a disposable kind lab. [Scripted integration](eval/2026-12-02-remediation-kind/REPORT.md) and [the first live Azure trial](eval/2026-12-07-remediation-azure/REPORT.md) passed on real kind: the model selected one policy-approved repair restoring business value 42 and one escalation with zero write attempts (6 model requests). The separate [isolated AKS lab adapter](docs/aks-remediation-lab.md) passed its [first live AKS session](eval/2026-12-07-remediation-aks/REPORT.md): native recovery, one policy-approved selector repair, model-chosen schema-error escalation, six GPT-4.1 requests and `VERIFIED_DELETED` cleanup. Uploaded incident files were checked against all nine original hashes and the saved decisions replayed offline. This completes the functional PoC; it does not establish a model advantage over scripts.

## Final finding: strong rules covered the faults; controls remained unsafe

Phase 4 kept Kubernetes evidence formats stable, used independent AI preparer sessions after a code freeze, and gave a coding assistant a development sample to improve the competing script. A3+ improved from A3's 17/18 to 18/18 on that development sample, but changed no held-out cause predictions. Both scripts diagnosed all 40 faults and correctly abstained on 16/20 controls. H retained their four errors and introduced one more, scoring 15/20 controls against the required 19/20.

The raw model identified the right cause on all 40 faults, with one missing required citation, but correctly abstained on only 9/20 controls. The deterministic guard raised its supported score from 48/60 to 56/60. That matched the scripts and still failed the control requirement. All 60 requests completed without provider, contract or no-answer errors.

This is a result about this cohort and taxonomy. Eight of ten preparer stack descriptions named FastAPI/Uvicorn, and all fault cases were readable by the rules. Some control explanations correctly described an out-of-taxonomy issue, such as loopback binding or an old database schema, while choosing the wrong allowed cause. Explanation usefulness was not independently rated. [Full results, failure analysis and limitations](eval/2026-12-02-phase4/REPORT.md).

## Earlier finding: overconfidence on contradictory evidence

The same failure mode decided both model studies. When the evidence contradicts itself, for example the Pod reports `Ready=True` while HTTP probes fail and the application logs dependency errors, the correct answer is `insufficient_evidence`. The model instead picked a specific cause (`dependency_unavailable`), cited the failures and ignored the conflicting status.

- **Phase 2** (gpt-4.1-nano, kind recordings): risky conclusions on 2/4 control cases, above the allowed maximum of one, so the verdict was **`NOT_SUITABLE`**.
- **Phase 3** (GPT-4.1, laboratory corpus): two unjustified specific diagnoses on controls, both on this contradiction design, so the verdict was **`NO_STRONG_ADVANTAGE`**.

Those earlier studies exposed failures to abstain. Phase 4 tested a stronger comparator and a deterministic guard; it did not establish an incremental model benefit.

## Studies at a glance

**Legend:** A1/A2 are historical rules, A3 is the stronger phase-4 script, A3+ is its maintained version, C1 is the raw model, C1g adds a deterministic guard, and H is the study-specific rules-first cascade. Phase-4 H calls the model only for A3's `unrecognized` reason.

| Study | Data | Result | Preregistered verdict |
| --- | --- | --- | --- |
| [Pilot](eval/2026-11-05-kind-paired) (Nov 5) | 8 real kind cases × 3 repetitions | Rules A1 24/24; gpt-4.1-nano 9/24 with 10 provider errors; cascade H never reached the model | none, development only |
| [Phase 2](docs/phase-2-protocol.md) (Nov 30) | 13 kind cases: in-pattern, out-of-pattern, controls | majority-correct cases: A1 7/13, model C1 9/13, cascade H 10/13 | **`NOT_SUITABLE`** (control risk) |
| [Phase 3](eval/2026-11-30-phase3-lab/REPORT.md) (Nov 30) | 60 new laboratory cases, prepared after a code freeze | correct cause: GPT-4.1 58/60 vs script A2 22/60, but A2 was crippled by a corpus defect; model made 2 wrong control diagnoses, A2 none | **`NO_STRONG_ADVANTAGE`** |
| [Phase 4](eval/2026-12-02-phase4/REPORT.md) (Dec 2) | 60 held-out AI-authored cases: 40 faults, 20 controls; compatible Kubernetes formats and a maintained script | supported-correct: A3/A3+ 56/60, H 55/60, C1g 56/60, C1 48/60; zero provider errors | **`NO_PRACTICAL_ADVANTAGE`** |

The model-study gates were committed before their evaluation requests. Negative results are published with the same prominence as positive ones; labels, diagnostic prompts, thresholds and cohorts were not changed after inspection to rescue a verdict. A [phase-4 provider-accounting audit](experiments/phase4_irreplaceability/PROVIDER_AUDIT.md), declared and hashed before v2, enforces the original limit across all 60 requests. It leaves the final verdict unchanged.

### Why the phase 3 headline numbers are not a win for the model

On correct cause, GPT-4.1 scored 58/60 and the frozen script A2 scored 22/60. My own audit showed that this comparison is mostly broken: the separately prepared corpus changed the status, probe and log representations A2 expects even in the cohort meant to be its known format, so A2 abstained on 58/60 cases and solved only 2/20 in-pattern cases. The numbers therefore mix genuine log-format tolerance with a corpus compatibility defect. Cases were also generated from shared templates, so they are not independent incidents and the McNemar p-value cannot be read as confirmation.

What phase 3 supports: GPT-4.1 tolerated changed representations much better than a frozen parser, at an estimated cost of PLN 0.91 including VAT for 60 calls. What it does not support: that an LLM is necessary, that a well-matched script could not do the same, or that the system is ready for production. Details: [report](eval/2026-11-30-phase3-lab/REPORT.md), [aggregate metrics](eval/2026-11-30-phase3-lab/summary.json), [frozen protocol](experiments/phase3_readiness/PROTOCOL.md).

## Architecture

The CLI feeds a read-only evidence bundle to A1, a single model request C1 or its original rules-first cascade H. Replay uses recorded evidence without cluster access. The diagram below describes that CLI. The separately frozen phase-4 research systems use A3/A3+, reason-based routing and a guard in `experiments/phase4_irreplaceability`; they do not replace the CLI's existing behavior.

```mermaid
flowchart TD
  K8S[("Kubernetes API")] -->|"read-only kubectl"| COL["Evidence collector"]
  COL --> B[("Recorded evidence bundle")]
  subgraph LOCAL["Local diagnosis and evaluation"]
    B --> R["A1 rules or H rules-first"]
    B --> C["C1 model diagnosis"]
    R -->|"H abstains"| C
    R --> V["Validate contract and score against labels"]
    C --> V
    V --> OUT["Diagnosis, cited evidence and fixed advice"]
    V --> REPORT["Per-run evaluation report"]
  end
  C --> MODEL["Optional Azure OpenAI or OpenAI"]
  MODEL --> C
```

How results are scored:

- Evidence and ground-truth labels are stored separately.
- Scoring separates correct cause from correct cause with the required evidence citations; a valid evidence ID alone does not prove support.
- Provider failures stay in the denominator.
- Repetitions measure consistency; paired comparisons count cases, not attempts.
- Model citations are restricted by a strict schema to IDs in the current bundle. Model summary and uncertainty text are treated as untrusted output.

## Try it without a cluster or a model

Python 3.11+, no third-party runtime dependencies. From the repository root:

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
python tools/run_local_lab.py pilot --cases data/recorded-dev/2026-11-02-kind --output .local/runs/a1-replay --variants A1 --repetitions 3
readiness-agent evaluate --cases data/dev-phase2-synthetic --variants A1 --output .local/runs/phase2-a1-offline
python tools/rescore_recorded_pilot.py --output .local/review/rubric-v2.json
python experiments/phase4_irreplaceability/audit.py --cases data/phase4/test --freeze experiments/phase4_irreplaceability/freezes/v2.json --model-run eval/2026-12-02-phase4/model-run --output .local/review/phase4-audited.json
```

Use a new output directory each time. None of these commands makes a model request; paid calls require an explicit flag ([usage](docs/usage.md)).

The public phase-4 inputs, labels, preparer metadata, saved parsed model responses, run manifest and full gate result support complete offline replay. Review reproduced every per-case score and aggregate field; match rows by `case_id`, since Windows and Linux sort filename case differently. The earlier pilot recordings, phase-2 offline matrix/gate and citation rescore are also reproducible. The phase-3 input corpus and earlier private provider artifacts remain outside this repository.

The fixtures under `data/dev` and `data/dev-phase2-synthetic` are synthetic regression examples, not independent validation.

## Security and boundaries

- The collector reads named Pods, Events and logs only. It does not read Secret objects or mutate workloads, and no code path executes a repair.
- It uses the explicitly selected kubeconfig context; restricted RBAC requires a dedicated identity ([collector role](k8s/collector-readonly.json), [verification script](scripts/verify-collector-rbac.sh)).
- CI runs CodeQL (Python, Go), Trivy dependency and secret scanning, RBAC contract tests and allowed/denied checks in kind ([security](docs/security.md)).
- Review logs before sending them to a provider: pattern-based redaction is incomplete and prompt-injection resistance has not been established.
- The model adapter has no automatic retries; request pacing is configurable.
- Pending: Entra authentication for the model, temporally aware evidence, built-image scanning and broader AKS validation beyond the single designed lab session. A green pipeline does not mean production readiness.

## Further reading

- [Current status and verified milestones](docs/status.md)
- [Evaluation and code freeze](docs/evaluation.md)
- [Phase 2 protocol](docs/phase-2-protocol.md) and [phase 2 notes](docs/phase-2.md)
- [Phase 4 report](eval/2026-12-02-phase4/REPORT.md), [frozen protocol](experiments/phase4_irreplaceability/PROTOCOL.md), [provider audit](experiments/phase4_irreplaceability/PROVIDER_AUDIT.md) and [maintenance review](data/phase4/REVIEW.md)
- [Pilot provenance](eval/2026-11-05-kind-paired) and [post-hoc citation rubric review](eval/2026-11-05-kind-paired/rubric-v2)
- [Local kind lab and cleanup](docs/local-lab.md)
- [GitHub Actions recording workflow](docs/github-actions-pilot.md) and [phase 2 kind recording workflow](.github/workflows/kind-phase2.yml)

## What would make a stronger claim

Phase 4 added fresh AI preparers, compatibility checks and a maintained comparator. It still lacked human-authored incidents, broad stack diversity and faults that required the model fallback. A claim about operator benefit would also need blinded assessment of explanation usefulness and operator time. The planned study series ends with its negative results; no further paid run is scheduled to seek a positive verdict.
