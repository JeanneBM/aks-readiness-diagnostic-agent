# Running the frozen held-out author cards

`prepare_authors.py` is an operational launcher added AFTER v2 was committed and
BEFORE any held-out author was called. It does not change frozen study code,
prompts, allocation, scoring or thresholds. It uses the operator's installed and
authenticated Claude Code CLI, preserving the protocol's Sonnet/Opus/Haiku
assignments. No Azure GPT-4.1 diagnostic calls are made by this launcher.

```bash
python experiments/phase4_irreplaceability/prepare_authors.py --check
python experiments/phase4_irreplaceability/prepare_authors.py --allow-preparer-calls --workers 3
```

The second command uses Claude Code access/quota for the ten preparer conversations
and at most two mechanical validation corrections each. This is separate from the
later 60-request Azure evaluation. Backend-reported usage and client-side estimated
costs are recorded where exposed by the CLI; they are not invoice amounts.

## Independence and provenance

- Verify frozen code, development data, audit hashes and committed v2 before calls.
- Fill only the named placeholders in the frozen preparer card and its assigned
  control texts. Send no script, corpus, model output or advice to an author.
- Start each author with a new UUID and a separate empty temporary working directory
  outside the repository. Use a neutral system prompt, safe mode and empty setting
  sources to avoid repository snapshots, customizations and remembered project context.
- Remove every built-in/MCP tool. Reject a response if its initialization announces
  tools/MCP servers, if any tool-use block occurs, if its model family differs from
  the assignment, or if its session ID changes. No permission bypass flag is used.
- Validate only through the frozen `build.validate`. A failed spec gets exactly the
  frozen validator-message reply, in the same resumed conversation, at most twice.
  A session/provider failure is preserved and stops preparation; authors are not rerolled.
- Save first-returned text and every attempt's stream locally, then serialize accepted
  JSON without changing its values. Record requested and observed model names, session
  IDs, prompt/spec hashes, validation errors, timing and available usage metadata.
- After all ten pass, the original builder produces 60 evidence/label pairs and tests
  canonical compatibility twins. It never scores A3/A3+ on authored held-out log text.

The launcher is tested with mocked protocol streams and invalid empty JSON only.
Those are operational unit fixtures, not study cases. The root assistant cannot run
the operator's authenticated Claude Code conversations in its own environment;
live CLI compatibility is established when the operator runs the command.

## Output and interruptions

Public study data: `data/phase4/test-specs`, `data/phase4/test-preparation` and
`data/phase4/test`. Raw CLI streams/returned text stay under `.local/phase4-preparation`.
The initial and final preparation manifests preserve chronology and failures.
The output directories must be new: the launcher refuses to overwrite an existing
attempt or generate a replacement cohort. If it stops, retain every output and
report the error before taking further action. A request can take several minutes;
progress is printed as authors start, validate or stop.

Commit the completed preparation data before the diagnostic model run. Keep all
frozen files unchanged, and publish the final result through the audited gate.
