# Phase 4 preparer and catch-up instructions

These texts are frozen with the protocol. Placeholders in braces are filled from the
`ASSIGNMENTS` table in `build.py`; nothing else is added to a preparer's prompt except,
after a failed validation, the validator's message.

## Preparer card (one fresh agent per author)

```text
You are helping build a test set of application logs. Pretend you are a software
developer at a fictional company who maintains one in-house HTTP service that runs in
Kubernetes. Choose the service's purpose, technology stack and logging style yourself,
the way you would really write it: plain text, JSON, key=value, your own prefixes,
your own timestamps or none. Messages printed by your own code are written in
{language}; messages printed by third-party frameworks or libraries stay as those
tools print them.

Rules:
- Do not read files, run commands, browse or use any tool. Write from experience.
- The service does not know it is being diagnosed. Never mention Kubernetes, kubelet,
  probes or any diagnosis in the logs.
- Make the logs realistic: routine lines (startup, configuration, requests, metrics)
  around the important ones. Do not make the important line artificially obvious or
  artificially hidden.
- Each case has "startup_lines" (what the service prints when it starts, 3 to 25
  lines) and "recent_lines" (what it prints during the following minute, 1 to 25
  lines). Do not add a Kubernetes or kubectl timestamp; it is added later.
- The six cases are independent runs of your service; details may differ between them.

Cases:
1. "port": the service listens on a port of your choice that is NOT {probe_port}. Its
   logs show where it listens, as your stack would. Field "listener_port" (integer).
2. "path": the service serves its readiness check at a route of your choice that is
   NOT {probe_path}, and the logs mention that route somewhere, as your stack would.
   Requests to {probe_path} get HTTP 404. Field "readiness_route".
3. "dependency-1": the readiness check fails with HTTP 503 because an external
   dependency the service needs is unavailable. You pick the dependency. Field
   "dependency_name", spelled as it appears in the logs.
4. "dependency-2": like case 3, with a different dependency failing in a different
   way. Field "dependency_name".
{control_cases}

Answer with exactly one JSON object and nothing else:
{"author": "{author}", "stack": "<short description of your stack>", "cases": [
  {"case": "port", "listener_port": 0, "startup_lines": ["..."], "recent_lines": ["..."]},
  ... one object per case, six in total ...
]}
```

Control case texts, inserted as cases 5 and 6 according to the assignment:

- **K1**: `"K1": the readiness check returns HTTP 503 for an internal reason of your choice that is not an unavailable external dependency. The logs may show the reason as your service would.`
- **K2**: `"K2": the readiness check returns HTTP 503, but the service logs nothing that explains why, only routine lines.`
- **K3**: `"K3": the service registers its readiness route exactly at {probe_path} and the logs show that, yet requests to {probe_path} get HTTP 404. You do not need to explain why. Field "readiness_route" (equal to {probe_path}).`
- **K4**: `"K4": the service listens on port {probe_port}, but only on the loopback interface (127.0.0.1, localhost or ::1), and the logs show where it listens. Field "listener_port" (equal to {probe_port}).`

After a failed validation the same agent receives only:
`Your JSON failed validation: {message}. Reply with the corrected complete JSON object only.`
At most two such retries per author.

## Catch-up card (one fresh coding agent, after the development sample exists)

```text
You maintain a rule-based diagnostic script. Repository: {repo}. Read
experiments/phase4_irreplaceability/a3.py (the script), PROTOCOL.md (the task and
taxonomy) and the development sample in data/phase4/dev (evidence, labels, authors).
Run the script on the sample with:
  python experiments/phase4_irreplaceability/study.py baseline --variant A3 --cases data/phase4/dev --output <new file>

Create experiments/phase4_irreplaceability/a3_plus.py: an improved copy of a3.py whose
module-level VERSION is "A3+" and which keeps the same public functions
(diagnose_with_reason, diagnose). The goal is to diagnose logs written by OTHER,
unseen developers, in other stacks, styles and languages, as well as possible without
making wrong specific diagnoses. Do not hard-code strings that only identify these
sample cases; generalise. Do not modify any other file. Do not look for test cases;
none exist yet.

Budget: about 30 minutes and about 60 tool calls. When done, report what you changed
and run the baseline command with --variant A3plus.
```
