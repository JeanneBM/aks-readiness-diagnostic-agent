# One ephemeral AKS session

This operator tool provisions an [isolated AKS lab](aks-remediation-lab.md).
The [first live session](../eval/2026-12-07-remediation-aks/REPORT.md) passed on 7 December 2026 with
six GPT-4.1 requests and `VERIFIED_DELETED` cleanup. All nine original artifact
hashes were checked, saved model decisions replayed offline, and reviewed
scenario/policy/business evidence published. The agreed functional PoC scope is
complete; this does not establish reliability or superiority over scripts.
It performs no mutations by default. `--execute` explicitly creates paid Azure
resources, builds the lab image, runs the three scenarios and removes its own
resource group. There is no workflow, schedule or automatic cloud execution.

## Cost envelope

Run the plan first:

```bash
python tools/run_aks_lab_session.py --budget-eur 1
```

This reads the unauthenticated Azure Retail Prices API. It does not sign in to
Azure, create a directory, provision resources or call the model. The current
example on 7 December 2026 is:

| Component | EUR before the final buffer |
| --- | ---: |
| One Standard_D4as_v4 Linux node, one hour | 0.1896 |
| Basic registry, one full day reserved | 0.1519 |
| Cloud image build, two CPUs for at most 300 seconds | 0.0600 |
| Disk reserve | 0.0300 |
| Network reserve | 0.0500 |
| Model reserve | 0.2500 |
| Estimate including 23% tax/currency buffer | **0.8997** |

VM, registry and build rates are retrieved again for each plan; the remaining
lines are planning reserves. Admission requires at least a 10% margin below
the supplied budget and refuses budgets above EUR 1. It is an estimate, **not
a hard billing cap**. Azure budgets do not stop resources, billing data lags,
and cleanup can fail. The operator must accept that uncertainty before using
`--execute`; do not execute if EUR 1 is an absolute guaranteed ceiling.

The workload window is 45 minutes from the first resource-group creation attempt,
followed by up to 15 minutes of cleanup polling. Commands and model calls are
bounded; reaching the deadline stops further work and enters cleanup. Azure
operations can finish asynchronously after a CLI timeout. The time envelope
does not guarantee deletion or a final invoice amount.

## Before execution

Use the fresh checkout with Python 3.11+, Azure CLI, kubectl and git available
in the same terminal. Commit or preserve any tracked source edits first; the
session refuses a dirty checkout and records its source commit. Install missing
tools **before** creating any cloud resources. No local Docker is needed:
`az acr build` uploads only the `lab/remediation` build context.

Select the intended Azure subscription, then verify registration of
`Microsoft.Compute`, `Microsoft.Network`, `Microsoft.ContainerService` and
`Microsoft.ContainerRegistry`. Missing registration stops before any lab creation;
the tool does not silently register subscription-wide providers.

For live model decisions, select the existing GPT-4.1 account and deployment.
The tool reads their metadata and key through Azure CLI before creating the lab.
The key is held in the process environment only; it is not printed, saved in the
evidence or passed to the image build. Previous `READINESS_*` environment values
are restored afterward. No new model resource or deployment is created.

The operator needs rights to create/delete the lab resources, read the selected
model key, and assign this lab's kubelet identity `AcrPull` on its new registry.
That scoped ACR assignment is created by `az aks create --attach-acr`.

Obtain your current public IPv4 and supply it with `--client-ip`. The new API
server is restricted to that one `/32`; application Services remain cluster-local.
The address must remain reachable for the session. A VPN or network change can
break API access and cause the session to stop and clean up.

Example execution after reviewing the plan and all cloud changes:

```bash
python tools/run_aks_lab_session.py --execute --allow-model-calls --budget-eur 1 --client-ip YOUR_PUBLIC_IPV4 --model-account EXISTING_ACCOUNT --model-deployment EXISTING_DEPLOYMENT --output .local/aks-session-001
```

Omit `--allow-model-calls` and both model options for explicitly scripted
integration only. It still creates paid Azure resources and does not establish
LLM behavior. Use a fresh output directory for each session.

Keep the process and computer running. Ctrl+C and SIGTERM enter cleanup, but
power loss, forced termination or loss of Azure access cannot guarantee it.

## What executes

1. Preflight pins the current subscription, checks tools, providers, SKU
   restrictions and both regional and DASv4 vCPU quotas. Both proposed resource
   group names must be absent. Model metadata/key validation is read-only.
   The SKU lookup is limited to VM resources and has a separate 600-second
   read timeout; this preflight time does not consume the paid work window.
   A successful operator lookup took 162.662 seconds, too close to the previous
   180-second limit. A timeout still stops before creating any lab resources.
   Quota counters can be JSON integers or decimal strings. Missing, malformed
   or ambiguous required counters stop preflight rather than assume capacity.
2. The tool creates a uniquely named, ownership-tagged resource group and a
   Basic ACR with admin credentials disabled. It builds the existing lab app
   with a server-side build timeout and captures its immutable image digest.
   Quick builds use the service's default CPU allocation; the estimate reserves
   two CPUs. The task-create-only `--cpu` option is not passed to `az acr build`.
3. It creates a one-node `Standard_D4as_v4` **Free-tier, base-SKU** AKS development
   cluster: managed 32 GiB OS disk, Azure CNI Overlay, Standard outbound load
   balancer, no operator SSH key and one authorized client IP. The tool uses
   `--no-ssh-key` and omits the `--ssh-access` option unsupported by the operator's
   Azure CLI 2.91. It does not claim that the node SSH service is disabled.
   No monitoring add-on,
   separate user pool, autoscaler or application LoadBalancer is requested.
   The one-node choice follows the development quickstart; if Azure rejects
   this configuration, the session fails and cleans up instead of adding nodes.
4. It obtains a temporary operator kubeconfig, normalizes its actual downloaded
   admin context to the fixed lab name, then deploys the digest-pinned lab,
   and obtains a short-lived token for the restricted agent ServiceAccount.
   The [AKS adapter](aks-remediation-lab.md) checks endpoint, CA, actual identity
   and RBAC, then captures a business-verified baseline.
5. The operator harness deletes an inventory Pod and records native recovery,
   injects selector drift for one verified repair, then injects schema mismatch
   and requires model-chosen escalation with zero attempted writes. Old healthy
   Pods must be deleted before the schema case. Before/after workload specs are
   retained to verify that escalation did not mutate configuration.
6. Cleanup checks the ownership tag before requesting deletion of its resource
   group, then checks that **both** the lab and AKS-managed node groups disappear.
   It never deletes a pre-existing group or a group with a mismatched tag.

There are at most eight model requests, each with a 700-token output limit and
an input-size guard. Model-visible Pod logs retain their most recent 2,000
characters per Pod. No model decision can create a resource, change the target
cluster, widen RBAC or change the allowed repair catalog.

## Results and incomplete cleanup

The ignored output directory contains the estimate, session/source/model
metadata, verified baseline and policy, RBAC checks, native recovery, repair and
escalation traces, final business checks, before/after specs and JSON file hashes.
Credentials are kept in a separate temporary directory and removed on normal
exit. Review evidence before publishing it; do not upload credential directories.

A run returns zero only when all three scenario checks passed **and** cleanup
was confirmed as `VERIFIED_DELETED`. Earlier incident results survive subsequent
failures. An `UNCONFIRMED` cleanup requires immediate operator inspection of the
two recorded group names in the recorded subscription; resources may still bill.
Use `az group show` to inspect ownership before any manual cleanup. Do not retry
provisioning until the previous session's resources have been accounted for.

Sources: [Retail Prices API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices),
[AKS development quickstart](https://learn.microsoft.com/en-us/azure/aks/learn/quick-kubernetes-deploy-cli),
[Free-tier pricing](https://learn.microsoft.com/en-us/azure/aks/free-standard-pricing-tiers),
[Azure budgets](https://learn.microsoft.com/en-us/azure/cost-management-billing/costs/tutorial-acm-create-budgets),
[ACR build command](https://learn.microsoft.com/en-us/cli/azure/acr#az-acr-build).
