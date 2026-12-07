# First live AKS remediation session

Date: 7 December 2026. **Functional result: operator-reported `PASS`.**
Detailed trace review and publication are the remaining closeout task; no further
paid trial is needed to retrieve the artifacts already generated on the operator's machine.

## Evidence and provenance

The operator supplied the terminal progress and final session JSON after running
`tools/run_aks_lab_session.py` from source commit
[`bc24cf41fd495cb6bb071e47949a70e672c6d5f2`](https://github.com/JeanneBM/aks-readiness-diagnostic-agent/commit/bc24cf41fd495cb6bb071e47949a70e672c6d5f2).
The supplied summary is transcribed in [operator-session-summary.json](operator-session-summary.json),
with the subscription ID omitted. This is a transcription, not the original
`session.json`, an independent Azure inspection or a captured model transcript.

Run ID: `baf2c93f6cf749b98a5ec916f3530504`.
The paid work window started at `2026-12-07T20:53:41.151140+00:00`
(21:53:41 Europe/Warsaw). The summary contains no end timestamp, so a measured
total duration is not claimed.

The operator reported creation of ACR, image build, creation of a one-node AKS
Free lab, bounded repair, schema-error escalation and resource-group removal.
The pinned harness selects `polandcentral` and `Standard_D4as_v4`.
The image digest was
`sha256:d918c9e4eaabe1af7868d3ee30ac18f84f746b7e76fde4306c371021bc16a1e1`.
The model was Azure OpenAI GPT-4.1, version `2025-04-14`, through the existing
`readiness-phase3-gpt41` deployment. Six model requests were reported, below
the harness limit of eight; the per-incident split and token usage have not yet
been reviewed.

## Decisions, policy and business outcome

The following outcomes are **inferred from the reported `PASS` and the
acceptance checks in the pinned source**, rather than reconstructed from raw
incident files. The [session harness](https://github.com/JeanneBM/aks-readiness-diagnostic-agent/blob/bc24cf41fd495cb6bb071e47949a70e672c6d5f2/tools/run_aks_lab_session.py),
[bounded agent](https://github.com/JeanneBM/aks-readiness-diagnostic-agent/blob/bc24cf41fd495cb6bb071e47949a70e672c6d5f2/src/readiness_agent/remediation/agent.py)
and [business verifier](https://github.com/JeanneBM/aks-readiness-diagnostic-agent/blob/bc24cf41fd495cb6bb071e47949a70e672c6d5f2/src/readiness_agent/remediation/kube.py)
make these conditions necessary for this run to return a successful outcome.

| Scenario | Decision and policy | Required final application state |
| --- | --- | --- |
| Native recovery | Kubernetes replaced the deleted inventory Pod. The scripted check returned `ALREADY_HEALTHY`, with zero agent writes and no model request in this scenario | A replacement Pod UID, client Ready and business HTTP 200/value 42 |
| Selector drift | The model selected `repair_selector`. Both Service and workload evidence were required; policy allowed one atomic patch restoring the approved selector (`inventory-old` → `inventory`, retaining the run label). The agent recorded exactly one successful write | `REPAIRED`, client Ready and business HTTP 200/value 42 |
| Schema mismatch | With the old healthy Pods removed, the model selected `escalate`; zero writes were attempted. The supplied summary explicitly reports unchanged workload configuration | `ESCALATED`, business HTTP 503; the application remains impaired as expected and requires human investigation |

Only the selector restoration is in the repair catalog. The policy checks the
Service UID, resource version, current selector, lab-run label, zero ready
endpoints and a ready Pod matching the approved selector. The model cannot
choose an arbitrary patch body, shell command or target. Escalation does not
mean that the schema mismatch was repaired or that a human completed the handoff.
The exact model explanations, evidence citations and patch trace await artifact review.

## Cleanup and cost

The supplied session summary reports **`cleanup: VERIFIED_DELETED`**. At the
pinned source this is set only after checks find both the owned lab resource
group and its AKS-managed node group absent. It is the harness's reported result,
not a separate post-run Azure verification by the report author.

The pre-run retail estimate was EUR 0.8997 for this session, including reserves
and a 23% tax/currency buffer. It is not measured spend, a hard billing cap or
the total of earlier failed setup attempts. Invoice-level cost and token totals
remain unverified. No new cloud resources or model requests were used to write
this report.

## Closeout and limits

The agreed functional demonstration has a reported pass on both kind and AKS.
To complete the detailed evidence record, review and preserve the generated
`session.json`, `estimate.json`, `baseline.json`, `policy.json`, `rbac.json`,
`native.json`, `repair.json`, `escalation.json`, `escalation-config.json` and
`SHA256.json`. Credentials are outside that evidence directory; token files and
kubeconfigs are not evidence to publish. Verify the supplied hashes before
redaction, preserve that provenance, and publish reviewed artifacts or clearly
identified sanitized derivatives.

This is one deliberately designed lab session with one allowed repair. It does
not establish operational reliability, production readiness, LLM superiority over
scripts, prompt-injection resistance or comprehensive permission safety. The
broader matched remediation benchmark was not performed. Classifier phases 2–4
remain closed with their original negative gate outcomes.
