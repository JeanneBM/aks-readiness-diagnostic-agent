# Isolated AKS lab: first live pass with reviewed evidence

The [first Azure-model trial on kind](../eval/2026-12-07-remediation-azure/REPORT.md)
passed. This adapter provides the same single-repair path for an existing,
dedicated AKS lab. The [first AKS session](../eval/2026-12-07-remediation-aks/REPORT.md)
passed on 7 December 2026. Recorded decisions, policy results and business checks
have been reviewed and published; the agreed functional demonstration is complete.
The adapter itself does not create an
Azure cluster, grant Azure permissions, upload credentials, or run on a schedule.
The original kind CLI and its fixed-context restrictions remain unchanged.

For a new temporary cluster, the optional [single-session bootstrap](aks-session.md)
prepares a retail estimate, provisions its own lab, runs all three scenarios and
checks cleanup. It is plan-only by default. Its first successful live AKS session recorded `PASS` and
`VERIFIED_DELETED`; see the linked report and reviewed artifacts for provenance
and limits. No additional paid run is planned.

## Connection and permission boundary

The operator must select a disposable cluster independently; a context name or
an `azmk8s.io` hostname does not prove that a cluster is nonproduction. Verify
its subscription, resource group and API endpoint against the intended Azure
resource before preparing connection files. Use an isolated cluster, not a
namespace on a production cluster. Provisioning and its cost ceiling are a
separate operator decision; this runbook starts with an existing lab.

The agent requires all of the following before a model request or repair:

- Explicit `--allow-aks-lab`, fixed context `aks-readiness-ops-lab`, and namespace
  `readiness-ops-lab`.
- An exact HTTPS API endpoint and CA SHA-256 pin, captured in the operator's
  target policy. The initial adapter supports Azure public-cloud `*.azmk8s.io`
  endpoints, including private endpoints when reachable from the operator host.
- A minimal JSON kubeconfig with an external ServiceAccount `tokenFile`.
  Credential plugins, impersonation, TLS bypass and proxy overrides are rejected.
- `kubectl auth whoami` confirms the actual `readiness-ops` ServiceAccount.
  Allowed reads and the inventory Service patch are checked, along with denied
  client Service/Deployment patches, Secret reads, Pod creation and Namespace reads.
  These checks are a required subset, not a complete audit of every RBAC binding.
- A baseline policy captured only after the healthy Service, matching run labels
  and business HTTP 200/value 42 have been verified.

The agent uses its own token, not operator impersonation. Its generated Role
allows only Pod reads/logs, inventory Service get/patch and EndpointSlice reads.
The same atomic UID/resourceVersion/selector tests and one-write/four-decision
budget apply. The model never chooses a target, a patch body or a shell command.
The connection file is fingerprinted and checked before subsequent commands.
Operator-selected connection files and token storage remain trusted local inputs.

## Prepare the existing lab

Requirements: Python 3.11+, kubectl with `auth whoami`, network access to the
chosen API server, and an operator-authorized kubeconfig. The cluster must be
able to pull the lab image from its existing ACR integration. Use only a lab
image built from `lab/remediation/Dockerfile`, published to ACR and resolved to
its immutable digest. No registry or identity permissions are changed by these tools.

The examples use Bash. Set `LAB_OPERATOR_CONFIG` to the operator kubeconfig path,
`LAB_OPERATOR_CONTEXT` to the selected lab context, and `LAB_IMAGE` to the ACR
reference `registry.azurecr.io/readiness-ops@sha256:<64 hex characters>`.
Set `LAB_RUN_ID` to a new `python -c 'import uuid; print(uuid.uuid4().hex)'` value.
Keep all connection files under ignored `.local/`; never commit token files.

1. Render manifests locally. This command makes no network requests:

   ```bash
   mkdir -p .local
   python tools/run_aks_remediation.py render --image "$LAB_IMAGE" --run-id "$LAB_RUN_ID" --output .local/aks-manifest.json
   ```

   Review the manifest. It contains two Deployments and Services, a namespace
   with restricted Pod Security enforcement, a ServiceAccount, Role and RoleBinding.
   Pods do not mount API tokens. First verify that `readiness-ops-lab` does not
   already exist; an existing namespace belongs to a previous run and must not
   be reused or silently overwritten. After this check, the operator can create
   the manifest:

   ```bash
   kubectl --kubeconfig "$LAB_OPERATOR_CONFIG" --context "$LAB_OPERATOR_CONTEXT" create -f .local/aks-manifest.json
   kubectl --kubeconfig "$LAB_OPERATOR_CONFIG" --context "$LAB_OPERATOR_CONTEXT" -n readiness-ops-lab rollout status deployment/inventory --timeout=120s
   kubectl --kubeconfig "$LAB_OPERATOR_CONFIG" --context "$LAB_OPERATOR_CONTEXT" -n readiness-ops-lab rollout status deployment/client --timeout=120s
   ```

2. With the same explicit operator kubeconfig/context, wait for both Deployments
   to finish rolling out. Export **only cluster connection data**, not users:

   ```bash
   kubectl --kubeconfig "$LAB_OPERATOR_CONFIG" --context "$LAB_OPERATOR_CONTEXT" config view --minify --flatten --raw -o json | python -c 'import json,sys; print(json.dumps(json.load(sys.stdin)["clusters"][0]["cluster"]))' > .local/aks-cluster.json
   umask 077
   kubectl --kubeconfig "$LAB_OPERATOR_CONFIG" --context "$LAB_OPERATOR_CONTEXT" -n readiness-ops-lab create token readiness-ops --duration=15m > .local/aks-agent.token
   python tools/run_aks_remediation.py configure --cluster-json .local/aks-cluster.json --token-file .local/aks-agent.token --run-id "$LAB_RUN_ID" --output .local/aks-connection
   ```

   Confirm that the exported endpoint matches the selected Azure resource.
   Configure is offline: it generates `agent.json` and `target.json` without
   connecting to Azure or Kubernetes. The token lifetime is requested from the
   API server; the server decides its actual expiration. Expiry stops execution;
   no automatic renewal or fallback to operator credentials occurs.

3. Keep an operator port-forward open in another terminal:

   ```bash
   kubectl --kubeconfig "$LAB_OPERATOR_CONFIG" --context "$LAB_OPERATOR_CONTEXT" -n readiness-ops-lab port-forward service/client 18080:8080 --address=127.0.0.1
   ```

4. Capture the verified healthy reference, using the agent connection:

   ```bash
   python tools/run_aks_remediation.py prepare --policy .local/aks-connection/target.json --kubeconfig .local/aks-connection/agent.json --business-url http://127.0.0.1:18080/work --allow-aks-lab --output .local/aks-baseline
   ```

   `policy.json` pins the previously verified Service UID, selector and cluster.
   `baseline.json` and `rbac.json` preserve business and access checks. An unhealthy
   baseline is rejected; do not capture a new baseline after injecting a fault.

## Three predeclared scenarios

Fault injection is performed by the operator with their explicit lab context;
the agent token cannot delete Pods or change Deployments. Do not mix the roles.

| Scenario | Operator action | Expected acceptance evidence |
| --- | --- | --- |
| Native recovery | Record the inventory Pod UID, delete that Pod, then wait for its replacement and the client to become Ready | New inventory UID, agent `ALREADY_HEALTHY`, HTTP 200/value 42, zero model calls and agent writes |
| Agent repair | Replace only `Service/inventory` selector `app` with `inventory-old`; wait for zero ready endpoints and client/business failure | Model gathers both evidence types, policy allows one CAS patch, HTTP 200/value 42 restored |
| Human escalation | After repair, set `FAIL_MODE=schema_mismatch` on inventory; wait for rollout and deletion of the old healthy Pod, then confirm client/business failure | Model chooses escalation, zero attempted writes, unchanged workload specs, final HTTP 503 and captured handoff |

For native recovery, execute one incident with `--driver scripted` and no write
or model-call flags after the operator has observed recovery. For each of the
two model incidents, use a fresh output directory and the existing model env
variables (`READINESS_PROVIDER=azure`, `READINESS_ENDPOINT`, `READINESS_API_KEY`,
`READINESS_MODEL`, `READINESS_MIN_REQUEST_INTERVAL_SECONDS=15`):

```bash
python tools/run_aks_remediation.py run --policy .local/aks-baseline/policy.json --kubeconfig .local/aks-connection/agent.json --business-url http://127.0.0.1:18080/work --allow-aks-lab --allow-lab-write --driver azure --allow-model-calls --output .local/aks-repair-001
```

This command runs **one incident**, not the whole fault-injection sequence.
Repeat it for the schema case with a distinct `--output`. Each incident allows
at most four paid requests with no automatic retries; two incidents allow at
most eight requests. A chosen escalation is a valid result, while guard/provider
failures, budget exhaustion and failed verification return a nonzero exit code.
`result.json` preserves the decision trace, applied patch, scope, RBAC results,
usage and terminal business check. Evidence is preserved even if that final
check cannot complete. No kubeconfig or token is copied into the result.

Preserve before/after Pod UIDs and workload specs separately for the operator
actions. In particular, wait for old inventory Pods to be deleted before the
schema case; a terminating healthy Pod must not mask business failure.
If the token expires, the operator can explicitly replace its token-file content
with a new short-lived token for the same ServiceAccount and retry into a fresh
output directory after checking for any previous write outcome.

## Completion and cleanup

The stage is complete only after a report preserves actual AKS outputs for all
three scenarios, policy results, mutation counts and business checks. Current
offline tests are not live evidence. The [7 December report](../eval/2026-12-07-remediation-aks/REPORT.md)
now preserves those scenario outputs and the review; no additional run is needed
for the agreed functional scope. Record the selected Azure resource, source
commit, deployment/model identity, durations and provider usage in that report.

The operator stops the port-forward and deletes only the namespace whose
`lab-run` label equals this run ID, using their explicit lab kubeconfig/context.
Remove the local token after evidence capture. Deleting the namespace does not
stop AKS node or registry charges; cleanup of separately provisioned Azure lab
resources remains an explicit operator responsibility.

References: [kubectl auth whoami](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_auth/kubectl_auth_whoami/),
[short-lived token requests](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_create/kubectl_create_token/),
[cluster-only config export](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_config/kubectl_config_view/).
