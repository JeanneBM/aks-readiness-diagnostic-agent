# Bounded remediation: real kind integration

**PASS — scripted integration, not live LLM validation.**

[GitHub Actions run](https://github.com/JeanneBM/aks-readiness-diagnostic-agent/actions/runs/46931881414)
executed the product path on a disposable kind cluster on 2 December 2026.
Source commit: `f5921ff5c6bb45eff19c8022a0429812a6da77cc`.

| Case | Observed outcome | Agent writes |
| --- | --- | --- |
| Deleted dependency Pod | Kubernetes created a replacement; business operation recovered | 0 |
| Incorrect Service selector | One approved atomic patch restored routing; client Ready and business HTTP 200 with value 42 | 1 |
| Dependency schema mismatch | Captured dependency logs and handed the incident to a human; workload configuration unchanged | 0 attempts |

The impersonated ServiceAccount could patch only the inventory Service. Checks
confirmed that patching the client Service or Deployments and reading Secrets
were denied. No AKS resource was provisioned and no model request was made.

This establishes that the bounded executor, additional reads, functional
verification and human handoff work together on Kubernetes. Decisions came from
the explicitly scripted driver. Azure decisions, broader repairs, production
safety and advantage over scripted repairs remain unproven.

The first integration attempt exposed an unhandled `endpoints: null` response;
the fix and a regression check preceded this successful full run.

[summary.json](summary.json), [repair.json](repair.json),
[escalation.json](escalation.json), [native.json](native.json) and
[rbac.json](rbac.json) preserve the actual outputs.
[ARTIFACT.json](ARTIFACT.json) identifies the source archive and hashes of the
unaltered JSON files; only the transient port-forward log was omitted.

Next acceptance step: run the same cases with the Azure decision adapter in
GitHub Actions, using repository secrets and explicit model-call opt-in.
