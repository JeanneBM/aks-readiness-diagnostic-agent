# Phase 3 laboratory result — 30 November 2026

**GPT-4.1 classified 58/60 cases correctly versus 22/60 for the frozen A2 script. The original gate returned `NO_STRONG_ADVANTAGE`.** Two control cases received an unjustified specific diagnosis. Preparation also failed the planned known-format compatibility and independent-incident conditions. This is a descriptive synthetic format-drift result, not confirmatory evidence that an LLM is necessary or cannot be replaced by a script.

## Design and provenance

The evaluated implementation and [study protocol](../../experiments/phase3_readiness/PROTOCOL.md) were frozen at source revision `e0653aa2003b6dcb325b4cabdf60858541593a76`. The operator committed private code/runtime/model manifests before authorizing a separate AI preparer to create new evidence. That local commit chronology is operator-attested; the audit did not independently recover its Git object.

The preparer received the task taxonomy and an external logging-format description, without reading A2, the model prompt, prior fixtures or model responses. It retained all 60 planned cases, with 20 labelled in-pattern, 20 out-of-pattern and 20 controls. Labels were prepared before model responses, separately from input bundles. A pre-evaluation mechanical correction made mandatory citation IDs the intersection of alternative complete citation groups; evidence bytes, causes and allocation did not change.

Each case used a fresh Python standard-library HTTP process, captured requests and application stdout. Kubernetes status was explicitly simulated. Uvicorn, Go and Node logging conventions were emulated by the Python service; those frameworks were not actually executed for this cohort. The 24 collection blocks share one HTTP implementation and scenario templates. They are not independent application families or production incidents.

C1 made one Azure GPT-4.1 request per case, with no retries: temperature 0, maximum 700 output tokens, API version `2024-10-21`, and 15 seconds between request starts. The operator reported deployment model version `2025-04-14`; the local manifest pins the deployment selection and settings, not an immutable provider model snapshot. Original evaluation runtime: Python 3.12.10. Collection and subsequent offline verification runtime: Python 3.12.14.

## Original results

| Metric | A2 script | C1 GPT-4.1 |
| --- | ---: | ---: |
| Correct cause | 22/60 (36.7%) | 58/60 (96.7%) |
| Correct cause and required citation coverage | 2/60 (3.3%) | 42/60 (70.0%) |
| Wrong specific or contract-invalid conclusion | 0 | 2 |
| Citation coverage gaps | 58 | 18 |
| Provider errors | 0 | 0 |
| Model requests | 0 | 60 |

| Prepared cohort | A2 correct cause | C1 correct cause | A2 supported correct | C1 supported correct |
| --- | ---: | ---: | ---: | ---: |
| in-pattern | 2/20 | 20/20 | 2/20 | 15/20 |
| out-of-pattern | 0/20 | 20/20 | 0/20 | 15/20 |
| control | 20/20 | 18/20 | 0/20 | 12/20 |

The model correctly classified all 40 healthy/supported-fault cases and 18 of 20 insufficient-evidence controls. Its 12 conservative diagnostic-risk flags comprise **two wrong causes and ten correct causes with missing required citations**. They are not twelve wrong diagnoses. Six further citation gaps occurred on correctly abstaining controls, accounting for all 18 C1 citation gaps.

The two wrong causes occurred on the same control design, repeated twice: current simulated `Ready=True` conflicted with failed HTTP probes and application dependency-failure records. C1 selected `dependency_unavailable`, cited the failures, and did not resolve the contradictory status. The fixed rubric required `insufficient_evidence`. These two outcomes do not establish performance across two independent failure mechanisms.

All ten correct dependency diagnoses omitted the separately required configuration ID. Six correct control abstentions omitted the required status ID. These are mechanical rubric failures; they do not by themselves establish that the prose was unsupported. The primary labels and scores are preserved, with no post-hoc rescore used to rescue the gate.

## Original decision rule

| Frozen check | Observed | Passed |
| --- | --- | --- |
| Provider error share at most 10% | 0/60 | yes |
| Supported-correctness gain at least 20 percentage points | +66.7 pp | yes |
| No extra wrong/invalid conclusions | C1 2, A2 0 | **no** |
| At least 19 correct controls | 18/20 | **no** |
| At most one in-pattern supported-correct loss | C1 15, A2 2 | yes |
| Exact paired McNemar p below 0.05 | 1.8189894035458565e-12 | numerically yes |

The numerical verdict remains **`NO_STRONG_ADVANTAGE`**. The p-value is reproduced from the saved case-level calculation, but shared implementation and templates violate the intended independent-incident interpretation. It must not be presented as independent statistical confirmation.

## Preparation defects found during audit

The in-pattern allocation did not preserve the frozen parser's supported contracts. Probe results were JSON records rather than the text tokens A2 recognizes; simulated readiness status added explanatory text where A2 expects an exact value. Several emulated application logs also changed message spelling, capitalization or route-table structure. Successful HTTP observations were supplied under the same `probe_result` kind that the frozen script treats as failure evidence.

A2 consequently abstained on 58/60 cases: 20 correct control abstentions, 38 missed healthy/fault cases, and two correctly diagnosed port faults. Its 2/20 in-pattern result is evidence of this compatibility defect. The comparison therefore mixes application-log generalization with changes to the shared status/probe representation. It cannot isolate reasoning advantage over a well-matched rules baseline.

The remaining two scientifically material limits are the AI-authored, templated source dependence and the non-minimal citation rubric. No changed comparator, prompt, labels, thresholds or filtered cohort has been substituted for the original result. There was no further paid run during audit.

## Integrity, cost and preservation

The offline audit verified all 488 files in the final cohort inventory, exact dataset hashes in the saved run, 11 frozen study source files, both model freezes, all 60 saved model diagnoses and scores, every A2 result, the original gate and the paired counts. The original development freeze also matches the 26 repository JSON files after reproducing the operator's Windows CRLF checkout; the phase-3 cohort itself is checked byte-for-byte without newline normalization. The saved runtime declarations consistently identify Python 3.12.10. A2/scoring verification was performed on Python 3.12.14 and is recorded separately; this is not a recreation of the provider run on Windows.

Input usage was 64,168 tokens; output usage was 7,496 tokens, for 71,664 reported tokens across all 60 calls. Summed attempt time was 887.84 seconds, approximately 14 minutes 48 seconds. Using the pre-run Azure retail rates of PLN 0.0079/1,000 input tokens and PLN 0.0316/1,000 output tokens gives **PLN 0.7438 net**, or **PLN 0.9149 with 23% VAT**. This is a token-based estimate, not an Azure invoice.

Original inputs, labels, model outputs, private provider manifests and the detailed audit package are retained privately. This public report and [aggregate summary](summary.json) do not constitute a standalone raw-data reproduction package. The evaluated implementation and frozen protocol remain available in source history.

## Supported conclusion

On this prepared laboratory evidence, GPT-4.1 was substantially more tolerant of changed representations than the frozen A2 parser. Its broader coverage came with two overconfident control diagnoses. The project has not established that an LLM is irreplaceable, that no stronger script can perform similarly, or that this diagnostic system is ready for production or live AKS use.

A further confirmatory claim would require an independently prepared corpus, exact known-format compatibility checks before collection, controlled separation of transport-format changes from application-log novelty, and a citation rubric reviewed before responses. That is future work, not a reason to repeat this paid study until a positive result appears.
