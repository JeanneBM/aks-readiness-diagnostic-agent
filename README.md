# AKS Readiness Diagnostic Agent

**Does an LLM actually help diagnose why a Kubernetes Pod is not Ready, or is a script enough?** This repository tests that question instead of assuming the answer. Validated on kind; live AKS validation is pending.

## TL;DR

- **Question:** given the same read-only evidence (Pod status, Events, probe results, application logs), does a model diagnose readiness failures better than explicit rules, enough to justify its cost, latency and failure modes?
- **Answer so far:** the model tolerates unfamiliar log formats far better than a script, but **it draws confident conclusions from contradictory evidence**, and it failed the safety thresholds I committed to before each study.
- **Practical takeaway:** rules first, model as a fallback, and a deterministic contradiction check before any model conclusion is shown. Not production-ready.

Nothing is ever executed: the collector only reads, and recommendations are displayed as fixed, read-only text.

## Main finding: overconfidence on contradictory evidence

The same failure mode decided both model studies. When the evidence contradicts itself, for example the Pod reports `Ready=True` while HTTP probes fail and the application logs dependency errors, the correct answer is `insufficient_evidence`. The model instead picked a specific cause (`dependency_unavailable`), cited the failures and ignored the conflicting status.

- **Phase 2** (gpt-4.1-nano, kind recordings): risky conclusions on 2/4 control cases, above the allowed maximum of one, so the verdict was **`NOT_SUITABLE`**.
- **Phase 3** (GPT-4.1, laboratory corpus): two unjustified specific diagnoses on controls, both on this contradiction design, so the verdict was **`NO_STRONG_ADVANTAGE`**.

Broader coverage is easy to get from a model. Knowing when not to conclude is the hard part, and in a diagnostic tool it matters more.

## Studies at a glance

| Study | Data | Result | Preregistered verdict |
| --- | --- | --- | --- |
| [Pilot](eval/2026-11-05-kind-paired) (Nov 5) | 8 real kind cases × 3 repetitions | Rules A1 24/24; gpt-4.1-nano 9/24 with 10 provider errors; cascade H never reached the model | none, development only |
| [Phase 2](docs/phase-2-protocol.md) (Nov 30) | 13 kind cases: in-pattern, out-of-pattern, controls | majority-correct cases: A1 7/13, model C1 9/13, cascade H 10/13 | **`NOT_SUITABLE`** (control risk) |
| [Phase 3](eval/2026-11-30-phase3-lab/REPORT.md) (Nov 30) | 60 new laboratory cases, prepared after a code freeze | correct cause: GPT-4.1 58/60 vs script A2 22/60, but A2 was crippled by a corpus defect; model made 2 wrong control diagnoses, A2 none | **`NO_STRONG_ADVANTAGE`** |

Each study ends with a mechanical gate whose thresholds were committed before any recording or model request. Negative results are published with the same prominence as positive ones, and no labels, prompts, thresholds or cohorts were changed afterwards to rescue a verdict.

### Why the phase 3 headline numbers are not a win for the model

On correct cause, GPT-4.1 scored 58/60 and the frozen script A2 scored 22/60. My own audit showed that this comparison is mostly broken: the separately prepared corpus changed the status, probe and log representations A2 expects even in the cohort meant to be its known format, so A2 abstained on 58/60 cases and solved only 2/20 in-pattern cases. The numbers therefore mix genuine log-format tolerance with a corpus compatibility defect. Cases were also generated from shared templates, so they are not independent incidents and the McNemar p-value cannot be read as confirmation.

What phase 3 supports: GPT-4.1 tolerated changed representations much better than a frozen parser, at an estimated cost of PLN 0.91 including VAT for 60 calls. What it does not support: that an LLM is necessary, that a well-matched script could not do the same, or that the system is ready for production. Details: [report](eval/2026-11-30-phase3-lab/REPORT.md), [aggregate metrics](eval/2026-11-30-phase3-lab/summary.json), [frozen protocol](experiments/phase3_readiness/PROTOCOL.md).

## Architecture

Read-only collection feeds the same evidence bundle to rules (A1/A2), a single model request (C1) or a rules-first cascade (H). Replay uses recorded evidence without cluster access.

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
```

Use a new output directory each time. None of these commands makes a model request; paid calls require an explicit flag ([usage](docs/usage.md)).

What you can reproduce from this repository: the pilot recordings and A1 replay, the phase 2 offline matrix and gate, the citation rescore, and the frozen phase 3 implementation. What you cannot: raw provider responses and the phase 3 input corpus, which are retained privately. The public reports contain aggregate results and the audit of their limits.

The fixtures under `data/dev` and `data/dev-phase2-synthetic` are synthetic regression examples, not independent validation.

## Security and boundaries

- The collector reads named Pods, Events and logs only. It does not read Secret objects or mutate workloads, and no code path executes a repair.
- It uses the explicitly selected kubeconfig context; restricted RBAC requires a dedicated identity ([collector role](k8s/collector-readonly.json), [verification script](scripts/verify-collector-rbac.sh)).
- CI runs CodeQL (Python, Go), Trivy dependency and secret scanning, RBAC contract tests and allowed/denied checks in kind ([security](docs/security.md)).
- Review logs before sending them to a provider: pattern-based redaction is incomplete and prompt-injection resistance has not been established.
- The model adapter has no automatic retries; request pacing is configurable.
- Pending: Entra authentication for the model, temporally aware evidence, built-image scanning and live AKS validation. A green pipeline does not mean production readiness.

## Further reading

- [Current status and verified milestones](docs/status.md)
- [Evaluation and code freeze](docs/evaluation.md)
- [Phase 2 protocol](docs/phase-2-protocol.md) and [phase 2 notes](docs/phase-2.md)
- [Pilot provenance](eval/2026-11-05-kind-paired) and [post-hoc citation rubric review](eval/2026-11-05-kind-paired/rubric-v2)
- [Local kind lab and cleanup](docs/local-lab.md)
- [GitHub Actions recording workflow](docs/github-actions-pilot.md) and [phase 2 kind recording workflow](.github/workflows/kind-phase2.yml)

## What would make a stronger claim

An independently prepared corpus, compatibility checks against the rules' known formats before collection, separation of transport-format changes from genuine log novelty, and a citation rubric reviewed before seeing responses. No further paid run is scheduled: repeating the study until it turns positive would defeat its purpose.
