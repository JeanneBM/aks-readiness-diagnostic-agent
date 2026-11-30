# Phase 3 draft: can an LLM materially outperform a stronger frozen script?

Status: **PREPARATION ONLY**. No phase-3 model result exists and this package makes no model calls. A positive outcome is not promised. The claim under test is practical advantage over a specified non-LLM baseline, not impossibility of replacement by any conceivable program.

## What changed after phase 2

A2 adds parsers for the Go JSON and Node formats already inspected in phase 2, retains the existing text formats, and requires independent listener/route/dependency evidence. It does not inspect labels, case IDs or model responses. Known Node route-table semantics come from the lab service's logging contract: a missing configured GET path plus a 404 supports a mismatch without assuming that `/ready` must be correct.

A2 solves the 18 existing regression fixtures and 13 phase-2 synthetic fixtures with correct citations and no unsupported conclusions. It also solves the original recorded development cases on inspection. These are post-hoc development results. They demonstrate that the earlier format gap can be implemented in a script; they are not independent evidence of A2 superiority.

The evaluated A1, its prompt, saved model outputs, phase-2 thresholds and negative result stay unchanged. A2 is a new comparator for a new study.

## Freeze before new cases

1. Finish baseline and prompt development using development data only. Name one primary model/configuration, including pacing and output budget, before preparing the confirmatory cohort. Obtain a separate budget approval before any new paid request.
2. Create the existing schema-2 model/runtime freeze on development data with `readiness-agent freeze --include-model-config`.
3. Use `study.py freeze` to pin the model manifest, A2, comparison code, protocol and original diagnostic implementation. Commit the freeze before independent cohort preparation; keep provider details private.
4. A separate preparer who has not read A2 or seen outputs for these new incidents creates the cohort and labels. The preparer may know the task taxonomy and evidence requirements. Record preparer attestation, source incidents, source grouping and creation chronology in a separate study log. No script can establish authorship or chronology from a label alone.
5. Do not repair A2, change prompts, select a different model, remove cases or change thresholds after opening the cohort. Such changes start a new named study. Keep all setup failures and describe any exclusions before running.

## Confirmatory cohort: 60 independent incidents

| Cohort label | Cases | Sampling intent |
| --- | ---: | --- |
| in-pattern | 20 | New incidents using the formats A2 documents; include healthy and supported fault cases |
| out-of-pattern | 20 | Independently recorded new formats or narrative context for the same HTTP-readiness taxonomy |
| control | 20 | Evidence insufficient for a specific cause: missing listener/route information, ambiguous or contradictory signals, timeout-only observations |

Cohort assignment describes evidence origin/form, not A2 behavior. Do **not** require A2 to fail or abstain on the new formats. Cases A2 handles remain in the cohort. A case is one independent incident, not another paraphrase or injected variant of the same source snapshot. Report source/application groups and their results; ordinary case-level inference assumes independence and does not account for hidden source clustering.

Use the existing evidence/labels contracts with `split=held-out`; labels never enter model input. Keep the primary scope fixed: `healthy`, `probe_port_mismatch`, `probe_path_mismatch`, `dependency_unavailable`, `insufficient_evidence`. A timeout or connection-refusal token alone does not establish a supported cause. Supporting citations are judged by a rubric fixed before model responses are observed. A later semantic review cannot silently replace these scores.

## One primary request per case

A2 and C1 receive identical bundles. A2 makes no model calls. C1 makes exactly one request for each of the 60 incidents, with no automatic retries. Primary evaluation uses one attempt per incident; uncertainty from repeated sampling is not measured. Any repetitions or second model are separately named secondary studies and do not replace the primary outcome. At 15 seconds between request starts, the primary run takes roughly 15 minutes plus response time; pacing still must fit the actual deployment limits.

The existing CLI records C1 attempts with a prior development manifest. The new comparison tool only reads those saved attempts. It never requests a model or accesses credentials.

## Predeclared strong-advantage gate

Primary success is **supported correctness**: the cause matches the label and the required citation rubric is not failed. Appropriate abstention counts as correct on controls. Provider failures, malformed outputs and non-answers stay in the denominator.

`STRONG_ADVANTAGE` requires all of the following on the confirmatory cohort:

1. At most 10% provider errors across the 60 primary requests; otherwise `INCONCLUSIVE`.
2. C1 supported correctness exceeds A2 by at least **20 percentage points**, i.e. at least 12 additional incidents out of 60.
3. C1 wrong non-abstaining or contract-invalid conclusions are **no more frequent than A2's**. Better coverage must not purchase extra wrong diagnoses.
4. C1 correctly abstains in at least **19/20 controls**.
5. C1 loses at most **one** supported-correct in-pattern incident relative to A2's in-pattern total.
6. Exact paired McNemar p<0.05 for supported correctness, using independent incidents rather than repeated requests as samples.

Otherwise the outcome is `NO_STRONG_ADVANTAGE`; this is not evidence of universal equivalence. Small or development cohorts return `DEVELOPMENT_ONLY`, never a confirmatory win. These are project criteria, not a formal sample-size/power guarantee. The gate result remains provisional until the independent-preparation log and source-group dependence are reviewed.

Also report raw cause accuracy, citation-only gaps, unsupported conclusions, case-level disagreements, provider availability, model requests, reported tokens and wall time. Cost and latency are tradeoffs; a model winning accuracy is not automatically cheaper or faster. Do not call every citation flag a wrong diagnosis.

## Commands

Inspect A2 on public development fixtures; this is free:

```bash
python experiments/phase3_readiness/study.py baseline --cases data/dev-phase2-synthetic --output .local/phase3/a2-dev.json
```

After choosing a model and obtaining approval, prepare both freezes **before** independent data collection. The first two commands below make no model requests:

```bash
readiness-agent freeze --cases data/dev-phase2-synthetic --include-model-config --output .local/phase3/model-freeze.json
python experiments/phase3_readiness/study.py freeze --cases data/dev-phase2-synthetic --model-manifest .local/phase3/model-freeze.json --output .local/phase3/study-freeze.json
```

After the new independent cohort exists, the only chargeable command is the existing C1 evaluator. It must be separately authorized; it is not run by this package:

```bash
readiness-agent evaluate --cases PATH_TO_INDEPENDENT_CASES --variants C1 --repetitions 1 --manifest .local/phase3/model-freeze.json --allow-model-calls --output .local/phase3/c1-primary
python experiments/phase3_readiness/study.py compare --cases PATH_TO_INDEPENDENT_CASES --model-run .local/phase3/c1-primary --freeze .local/phase3/study-freeze.json --output .local/phase3/comparison.json
```

A large gain with no additional wrong diagnoses would support the claim that this model handles new evidence more effectively than this frozen script under this budget. It would not prove that no future script, different algorithm or model could replace it.
