# Provider availability audit, declared before freeze v2

This addendum is recorded after the development sample and A3+ exist, but before
freeze v2, any held-out preparer or any phase-4 paid run. The original v1 protocol,
study code and freeze remain unchanged. No case is selected or discarded by this audit.

## Discrepancy

The protocol requires at most six provider errors across the 60 model requests.
The frozen `study.py` gate uses `totals["H"]["provider_errors"]`. H does not expose a
provider error if A3 answered that case without the model, so that count can be
smaller than the number of failed requests in the study.

## Binding additional check

Use `audit.py` for the published gate. It runs the original gate and all its
integrity checks, then applies the SAME limit to `totals["C1"]["provider_errors"]`.
C1 includes all saved model attempts. More than six makes a complete held-out
study **INCONCLUSIVE**, even if the original gate would declare a positive result.
Development and incomplete designs retain **DEVELOPMENT_ONLY**. The report retains
the original gate verdict, both error counts, and the audit result.

No other outcome, safety criterion, comparator, case allocation, prompt or threshold
changes. This only enforces an existing protocol requirement which the original
implementation undercounted. Both the original and audited results remain visible.

`data/phase4/catch-up.json` records normalized-text SHA-256 hashes of `audit.py`,
this addendum and its regression tests. The original v2 freeze embeds that record.
The audit verifies those hashes before evaluating a model run, so the additional
check cannot silently change after v2. These checks must be frozen before held-out
preparation begins.

Example, using fresh output paths for each run:

```bash
python experiments/phase4_irreplaceability/audit.py \
  --cases data/phase4/test \
  --freeze experiments/phase4_irreplaceability/freezes/v2.json \
  --model-run .local/phase4-model \
  --output .local/phase4-audited-result.json
```

The paths above are illustrative. No model request is made by the audit.
