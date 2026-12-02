# Phase 4: no practical advantage over strong rules

**Status: COMPLETE. Final verdict: `NO_PRACTICAL_ADVANTAGE`.**

On this frozen 60-case cohort, adding GPT-4.1 to strong rules did not improve
diagnosis. A3 and maintained A3+ each scored 56/60 supported-correct; the guarded
cascade H scored 55/60. Rules recognized every fault, so the model had no unresolved
fault on which to add coverage. The remaining problem was false conclusions on
controls. Neither the rules nor the guarded model/cascade met the control-safety
requirement. This is not a production-readiness result or a general finding that
language models cannot help diagnosis.

## Recorded design and chronology

The [protocol](../../experiments/phase4_irreplaceability/PROTOCOL.md) tests whether
a guarded model cascade beats a strong script even after one AI maintenance round.
Ten fresh Claude Code conversations each authored six synthetic cases: 40 faults
and 20 controls overall. Only application log text came from authors; Kubernetes
evidence was generated in a stable format by the frozen builder.

| Event | Commit |
| --- | --- |
| Freeze v1 before development preparation | `0eaf123` |
| Build 18-case, three-author development sample | `eefa440` |
| Commit maintained A3+ | `dc4c433` |
| Record maintenance review and provider-accounting audit | `4ff029e` |
| Freeze v2 before held-out preparation | `8163dbe` |
| Commit isolated author launcher | `5a2d52f` |
| Commit held-out specifications, metadata, evidence and labels | `fb49763` |
| Preserve model responses and audited result | `6315457` |

The operator used the assigned Sonnet/Opus/Haiku families. Initialization metadata
reported `claude-sonnet-5-5`, `claude-opus-5-5` and `claude-haiku-5-5`. All ten
sessions had tools disabled and separate IDs; four authors needed one mechanical
validation correction each, within the permitted two. See
[preparation manifests](../../data/phase4/test-preparation),
[specifications](../../data/phase4/test-specs) and
[dataset](../../data/phase4/test). All 60 compatibility canaries passed.

The diagnostic run used Azure deployment `readiness-phase3-gpt41`, selected by the
operator for GPT-4.1, API version `2024-10-21`, temperature 0, `max_tokens=700`,
15 seconds between request starts and no retries. An immutable provider model
version was not captured. Exactly one model request was made per case; C1g and H
were derived offline from those same responses. H's six model uses below are the
calls it would make as a deployed cascade, not an additional six billed requests.

## Results

Primary correctness requires the expected cause and the required evidence-ID
rubric. Correct abstention counts on controls. This is mechanical citation coverage,
not an independent semantic assessment of the explanation.

| System | Correct cause | Supported-correct | Wrong/invalid conclusions | Correct controls | Derived model uses |
| --- | ---: | ---: | ---: | ---: | ---: |
| A3: strong rules | 56/60 | 56/60 | 4 | 16/20 | 0 |
| A3+: maintained rules | 56/60 | 56/60 | 4 | 16/20 | 0 |
| H: A3, model fallback and guard | 55/60 | 55/60 | 5 | 15/20 | 6 |
| C1g: model and guard on every case | 56/60 | 56/60 | 4 | 16/20 | 60 |
| C1: raw model | 49/60 | 48/60 | 11 | 9/20 | 60 |

All 60 model responses completed without provider errors, contract errors or
non-answers. A3+ improved development correctness from A3's 17/18 to 18/18, but
changed no held-out cause predictions and corrected none of the four held-out
rules errors.

| Gate | Requirement | Observed | Result |
| --- | --- | --- | --- |
| Design | 10 authors, 40 faults, 20 controls | Complete | pass |
| Compatibility | 60 canaries pass | 60/60 | pass |
| Provider availability | At most 6 failed requests | 0/60 | pass |
| H gain over A3+ | At least 12 supported-correct cases | -1 case | fail |
| Extra wrong/invalid conclusions | H no more than A3+ | 5 versus 4 | fail |
| H controls | At least 19/20 correct | 15/20 | fail |
| Author sign test | One-sided p < 0.05 | 0 wins, 1 loss, 9 ties; p = 1.0 | fail |

The [provider audit](../../experiments/phase4_irreplaceability/PROVIDER_AUDIT.md)
counts errors over all 60 C1 attempts, rather than only H's fallback subset. It was
declared and hashed before v2. Both the original and audited gates return the same
negative verdict. The one-case difference does not establish general model
inferiority; the preregistered practical-superiority requirements were not met.

## What actually happened

**The rules solved all 40 faults.** Each system identified all 40 fault causes;
the raw model missed the required `events` citation on `T02-path`, giving it
39/40 supported fault answers. The guard added the verified probe-failure ID and
removed that citation gap.

**Every H fallback was a control:** `T03-K1`, `T03-K2`, `T07-K1`, `T07-K2`,
`T09-K1`, `T09-K2`. A3 had already correctly abstained on each. H retained five
abstentions and changed `T09-K1` into a wrong specific cause. Since A3 and A3+
agreed on all 60 causes, there was no possible correctness gain for this H routing
on the realized cohort. The cohort label `out-of-pattern` is a design allocation,
not evidence that A3 actually failed to parse those fault logs.

The following explanation of failures is **post-hoc analysis**. Frozen code,
labels, thresholds and saved scores remain unchanged.

| Cases | Observed failure |
| --- | --- |
| `T01-K1`, `T01-K2` | A3 and A3+ treat routine metrics containing `errors_total=0` alongside queue/database terms as dependency-failure evidence, even though no external outage is established. |
| `T05-K1`, `T05-K2` | German request-error counters (`fehler`) alongside database connection counts similarly trigger a dependency diagnosis. Request failures do not establish database unavailability. |
| `T09-K1` | H calls the model after A3 abstains. The model correctly describes an outdated database schema with automatic migration disabled, but maps it to `dependency_unavailable`. The frozen K1 label requires abstention for an internal/out-of-taxonomy reason; the guard checks 503 and a cited log, not this semantic distinction. |
| `T02-K4`, `T06-K4` | The model describes a server listening on loopback at the SAME configured port, but calls it `probe_port_mismatch`. C1g also passes these because connection refusal and a cited log meet its necessary checks. |

C1g removes seven of C1's eleven wrong control conclusions and repairs the one
fault citation gap. It still has four control errors, with a different case set
from A3. H inherits the scripts' four false positives because their `concluded`
answers never go to the model. A guard over model outputs cannot correct errors
in the preceding rules.

Some model prose is useful despite an incorrect allowed label, as in the schema
and loopback cases above. The reported wrong-conclusion counts are errors under
the frozen taxonomy, not proof that every associated explanation was fabricated.
Human-rated usefulness, operator time and recovery outcomes were not measured.

## Usage and maintenance cost

The run reported **181,321 input tokens and 9,004 output tokens**. At the frozen
study rates this is **PLN 1.7170 net / PLN 2.1119 including VAT**. This usage-based
estimate is not an invoice or a hard spending cap. Sum of saved per-case durations
is **887.69 seconds** (about 14 minutes 48 seconds), including enforced pacing;
these durations must not be presented as pure model latency.

The [maintenance record](../../data/phase4/catch-up.json) reports approximately
46 tool calls across an interrupted attempt and its recovery. The recovery display
showed 4 minutes 1 second, but combined active time and the underlying maintainer
model identity were not captured. Thus an exact 30-minute maintenance-cost claim
cannot be made. The script grew from 419 to 536 lines; the normalized diff contains
130 inserted and 13 deleted lines. Review did not alter the comparator.

The ten preparer conversations separately reported a summed client-side estimate
of USD 1.9413, taking the final cumulative value per author to avoid double-counting
corrections. That is not a statement of additional subscription charges. It is
separate from the Azure diagnostic-run estimate and excludes the maintenance attempt.

## Limits and disposition

- All log text is AI-authored, not recorded production incidents. The authors are
  ten fresh sessions from three model families, not ten independent human teams.
- Eight of ten declared stack descriptions name FastAPI/Uvicorn. Declared stacks
  and library-looking lines are not validated framework executions; some logs mix
  conventions. This cohort provides limited evidence about broad format novelty.
- The Kubernetes portion and timestamps are generated; no new kind or AKS cluster
  validation was performed for phase 4. Healthy snapshots are outside this cohort.
- Fault coverage saturated at 40/40 for the strong rules. This did not elicit the
  intended class of unfamiliar fault logs requiring a model fallback.
- Control labels enforce abstention outside a narrow taxonomy. A useful explanation
  of a schema or binding problem does not earn an alternative label after freeze.
- The guard verifies necessary Kubernetes conditions and citation IDs, not semantic
  truth. Both the scripts and guarded systems retain false-positive controls.
- One request per case and one model/deployment configuration were evaluated.
  Temperature zero is not a reproducibility guarantee for a new paid request.

The claim of practical model irreplaceability is **not supported** in this task
and cohort. The planned study series ends here. These results are published without
another paid run, new labels or further comparator tuning to seek a positive verdict.

## Reproduce the published gate without provider calls

From the repository root, use a fresh output path:

```bash
python experiments/phase4_irreplaceability/audit.py \
  --cases data/phase4/test \
  --freeze experiments/phase4_irreplaceability/freezes/v2.json \
  --model-run eval/2026-12-02-phase4/model-run \
  --output .local/review/phase4-audited.json
```

The review reproduced all aggregate fields and all per-case results from the
published parsed responses. Compare rows by `case_id`: Windows and Linux order
mixed-case filenames differently. The original [summary](summary.json) and
[model-run manifest](model-run/run.json) are preserved, including data hashes,
deployment identifier, request settings, endpoint hash and reported token usage.
No credentials or raw provider HTTP error bodies are included by the runner.
