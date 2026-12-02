# Phase 4: is the model practically irreplaceable by a maintained script?

Status: **PREREGISTRATION**. No phase-4 case and no phase-4 model result exists when this file is frozen. A positive outcome is not promised.

## Claim under test

> In this task, the model cannot practically be replaced by a script at a reasonable maintenance cost.

"Script" means explicit rules with no learned language model at run time. "Reasonable maintenance cost" means one catch-up round by an AI coding assistant that sees a development sample of new log wording (not the test cases). If a script maintained that way closes the gap, the model is replaceable, and this study says so.

The claim is deliberately narrower than "an LLM is necessary". It cannot show that no future script could match the model.

## What changed after phases 2 and 3

- **The model reads, code judges.** Phases 2 and 3 showed broad coverage but overconfident conclusions on contradictory evidence. The primary system is now a cascade: the script runs first, the model is used only when the script could not read the logs, and a deterministic guard checks every model conclusion.
- **Only the application log text varies.** Phase 3 changed status, probe and Event representations as well, which broke the frozen script. Here the Kubernetes side is generated in exactly the form recorded on kind, and a mechanical canary checks that the script reads it before any system runs.
- **A strong opponent.** A3 is a multilingual keyword and pattern script written to be as strong as cheap rules can reasonably be, then improved once more by an AI assistant (A3+).
- **Analysis by author.** Cases written by one author are correlated, so the primary significance test is a sign test over authors, not McNemar over cases.

The phase-2 and phase-3 code, prompt, data and verdicts stay unchanged.

## Systems

| Name | What it is | Role |
| --- | --- | --- |
| A3 | `a3.py`, written before any phase-4 case existed | unmaintained script |
| A3+ | `a3_plus.py`, A3 after one AI catch-up round on the development sample | **primary comparator** |
| H | A3 first; only an `unrecognized` A3 abstention goes to the model; the model answer passes the guard | **primary system** |
| C1g | the model on every case, then the guard | secondary |
| C1 | the unguarded model answer, scored as in phase 3 | transparency only |

The model is the phase-3 C1: same prompt and output schema (`src/readiness_agent/llm.py`), Azure GPT-4.1, API version `2024-10-21`, temperature 0, at most 700 output tokens, 15 seconds between request starts, no retries. Exactly one request is made per test case. H and C1g are derived offline from that one answer, which is equivalent to calling the model inside the cascade because there is only one attempt per case.

**A3 abstention reasons.** `unrecognized`: a probe failure and logs exist, but A3 extracted no relevant fact. `no_supported_cause`: A3 extracted relevant facts (a listener, a route, a dependency failure or an internal reason) and they support no cause. `contradictory`: Ready=True next to failures, or several supported causes. `missing`: required evidence is absent. Only `unrecognized` reaches the model.

**Guard** (`system.py`). It never reads labels. A model conclusion is withheld, which turns it into `insufficient_evidence`, unless all of the following hold: Ready is not True; the model cited at least one application log; a probe failure of the matching type exists (connection refused for a port mismatch, HTTP 404 for a path mismatch, HTTP 5xx for an unavailable dependency); and, for port and path, a probe configuration exists. When a conclusion passes, the guard adds the verified probe configuration and probe failure IDs to the citations. Log citations must come from the model.

## Cases

**Taxonomy and labels.** The five phase-3 causes. A label is the scenario the preparer was assigned, not the preparer's judgement:

| Scenario | Probe Event (generated) | Label |
| --- | --- | --- |
| `port`: the service listens on another port | connection refused | `probe_port_mismatch` |
| `path`: the readiness route is another path | HTTP 404 | `probe_path_mismatch` |
| `dependency-1`, `dependency-2`: an external dependency is unavailable | HTTP 503 | `dependency_unavailable` |
| `K1`: 503 for an internal reason that is not an external dependency | HTTP 503 | `insufficient_evidence` |
| `K2`: 503 and nothing in the logs explains why | HTTP 503 | `insufficient_evidence` |
| `K3`: the readiness route equals the probe path, yet 404 | HTTP 404 | `insufficient_evidence` |
| `K4`: the service listens on the probe port, but only on loopback | connection refused | `insufficient_evidence` |

Healthy pods are out of scope: they never reach the model and both systems handle them deterministically.

**Preparers.** Independent AI agents, one per author, started fresh with no access to this repository, A3, A3+, the prompt or any model output. Each gets only its card from `CARDS.md`. Authors differ in assigned language and in the preparer model (Claude Sonnet, Opus or Haiku), and choose their own stack and logging style. The A3 author and the preparers are the same model family, which if anything should favour A3; the model under test is from another vendor.

**Allocation.** Development sample: authors D01–D03, 18 cases. Test cohort: authors T01–T10, 6 cases each, 60 cases: 40 faults (`out-of-pattern` cohort) and 20 controls (`control` cohort). Each control design appears 5 times. Languages of the service's own messages: 7 English, 2 Polish, 1 German. Assignments are fixed in `build.py`.

**Validation.** `build.py` checks each spec mechanically: exactly the assigned scenarios; line counts and sizes; no taxonomy labels in the logs; the listener port, route or dependency name declared by the preparer actually appears in the logs and satisfies the scenario (for example, a `port` listener differs from the probe port). A spec that fails is returned once or twice to the same preparer with the validator message only. No case is filtered by how A3, A3+ or a model handles it.

**Evidence.** The Kubernetes side is generated: `Ready=False`, the assigned probe configuration, one kubelet Event in the recorded kind format, the preparer's lines with kubectl RFC3339 prefixes as both `logs` and `startup`, and the standard collector limitation. Citation rubric: `port`/`path` require `probe` and `events`, `dependency` requires `events`, and every fault also requires `logs` or `startup`; controls require nothing.

**Compatibility canary.** For each case, a twin with the preparer's log text replaced by one canonical line must be classified correctly by A3. A failed canary means a preparation defect and makes the verdict `INCONCLUSIVE`.

## Order of work

1. Freeze **v1**: protocol, cards, A3, guard, builder and study code, plus the shared `src/` code and prompt hashes. Commit.
2. Generate and build the development sample (D01–D03). Commit.
3. **Catch-up.** A fresh AI coding assistant gets A3, the development sample with labels and A3's development results, and writes `a3_plus.py`. Instructions: generalise to unseen authors, do not hard-code sample strings, change no other file, about 30 minutes and about 60 tool calls. Wall time, tool calls and diff size are recorded as the maintenance cost.
4. Freeze **v2** (adds A3+, the development data hashes and the catch-up record). Commit before any test case exists.
5. Generate and build the test cohort (T01–T10). Commit.
6. The operator runs the paid request: one per test case, with the v2 freeze checked at start.
7. Run the gate. No code, prompt, label, threshold or case changes after step 4. Any change starts a new named study.

An optional pipeline check of the model on the development sample (18 requests) is allowed before step 6. It cannot change anything frozen.

## Primary outcome and gate

Primary outcome: **supported correctness**, meaning the cause matches the label and the citation rubric is not failed. Appropriate abstention counts as correct on controls. Provider failures, malformed outputs and non-answers stay in the denominator and never count as correct.

| Check | Threshold |
| --- | --- |
| Design complete | 10 authors × 6 cases; 40 faults, 20 controls |
| Canaries | all 60 passed |
| Provider availability | at most 6 provider errors in 60 requests |
| Gain over the maintained script | H − A3+ ≥ 12 supported-correct cases (20 pp) |
| No extra wrong conclusions | H wrong or invalid conclusions ≤ A3+ |
| Controls | H correct on at least 19 of 20 |
| Author-level consistency | one-sided exact sign test over authors, H vs A3+, ties excluded, p < 0.05 |

Verdicts:

- `DEVELOPMENT_ONLY`: not the held-out cohort, or the design is incomplete.
- `INCONCLUSIVE`: a canary failed or the provider availability check failed.
- `PRACTICALLY_IRREPLACEABLE`: every check passes.
- `REPLACEABLE_WITH_MAINTENANCE`: the safety checks pass and H − A3 ≥ 12, but the gain over A3+ or the sign test fails. The model beat the unmaintained script, and maintenance closed the gap.
- `NO_PRACTICAL_ADVANTAGE`: everything else.

Also reported: raw cause accuracy, citation gaps, results per scenario, per language and per author, C1g and C1, A3+ − A3 (the value of maintenance), how many cases H would send to the model, tokens, and an estimated cost at the phase-3 rates.

## Limits

- Cases are written by AI preparers, not by people, so they may be more regular than real logs. This was the operator's choice for speed.
- One maintenance round with one development sample models maintenance only roughly; real maintenance repeats with every new service.
- The guard encodes the taxonomy's Kubernetes-side requirements. A positive verdict concerns this cascade with this guard, not the model alone.
- A positive verdict would mean: on this cohort, rules plus this model plus deterministic checks beat rules maintained by an AI assistant, without extra wrong diagnoses. It would not establish production readiness.
- This is the last study planned in this repository. Its result is published whatever it is.
