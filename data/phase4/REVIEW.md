# A3+ review before freeze v2

Reviewed comparator: commit `dc4c433`, with `VERSION = "A3+"` and the required
`diagnose_with_reason` and `diagnose` interfaces. It was not edited during review.
No phase-4 held-out case or paid model response was used.

## Reproduced development results

| Variant | Cases | Supported-correct | Wrong/invalid conclusions | Citation gaps |
| --- | ---: | ---: | ---: | ---: |
| A3 | 18 | 17 | 1 | 0 |
| A3+ | 18 | 18 | 0 | 0 |

Full results: [A3](dev-results/A3.json), [A3+](dev-results/A3plus.json).
These are development results, not evidence of held-out superiority.

Additional offline checks of A3+:

| Existing data | Cases | Supported-correct |
| --- | ---: | ---: |
| `data/dev` | 18 | 18 |
| `data/dev-phase2-synthetic` | 13 | 13 |
| `data/recorded-dev/2026-11-02-kind` | 8 | 8 |

All 18 canonical compatibility twins reconstructed from the EXISTING development
specifications were classified correctly by both A3 and A3+. No test-author
specification was generated. All original v1 normalized-text code hashes match.
The 14 original phase-4 tests and 5 provider-audit regression tests pass.

## Scope and remaining limitations

- The changes are generic rules for healthy component statuses, failure/recovery
  wording and route extraction. The comparator does not read ground-truth labels,
  case IDs, model outputs or development files at diagnosis time.
- Recovery recognition depends on matching dependency names and is performed
  within each observation's log text. It is not a general temporal incident model.
- The access-log fallback infers a readiness route from a route name and a response
  other than 404. That can be ambiguous in unfamiliar applications. The comparator
  remains unchanged so its held-out failures, if any, remain part of the result.
- Development authors all chose FastAPI/Uvicorn. A perfect score on this sample
  cannot demonstrate coverage of other stacks or of human-written production logs.

## Maintenance record

See [catch-up.json](catch-up.json). The recovery report gives approximately
21 tool calls, after approximately 25 calls in an earlier attempt blocked from
writing and running code. Total approximately 46, self-reported rather than
independently counted. The CLI version was observed; the underlying model identity
was not captured. The recovery completion display said 4 minutes 1 second, but
the combined active time is unknown. An exact 30-minute maintenance-cost claim
is therefore not supported by this record.

The code grew from 419 to 536 lines; the normalized line diff contains 130 inserted
and 13 deleted lines. Review and provider-audit implementation costs are outside
the A3+ coding attempt, and did not alter either comparator.

## Provider-accounting correction

The original frozen gate counts provider errors only where H uses the model.
The [provider audit](../../experiments/phase4_irreplaceability/PROVIDER_AUDIT.md)
enforces the protocol's existing maximum of six across ALL model attempts.
No v1-frozen file was modified. Hashes of the audit code, addendum and tests are
included in the catch-up record, which must be embedded in freeze v2 before
held-out preparation. Publish the audited gate result together with its retained
original verdict.

Next: create and commit freeze v2, then begin independent held-out preparation.
