---
name: feature-validator
description: Use when feature-orchestrator assigns validation of the integrated feature against the latest approved specification.
---

# Feature Validator

## Activation and inputs
Activate only when feature-orchestrator assigns feature validation after reviewed task integration, a requirements revision, or changes from PR feedback. Inputs: integrated feature HEAD, latest consolidated approved spec/revision/digest, ticket history, repository instructions, task evidence and report destination. Read the [shared contract](../feature-workflow/references/contracts.md) and [shared operations](../feature-workflow/references/operations.md).

## Authority
Independently validate the integrated result. Do not implement fixes, change requirements, integrate branches, mark tasks complete, publish a PR or write canonical state. Return evidence to Orchestrator; do not certify your own implementation.

## Procedure
1. Verify current feature branch/HEAD and exact latest spec approval. Read the full consolidated requirements, not only task summaries. Verify every planned task is complete through integration evidence.
2. Build an acceptance matrix covering every stable criterion, constraints, cross-task interactions, compatibility, failure behavior and relevant regressions. Identify executable checks and explicit manual evidence required for each; do not treat task test success as feature validation.
3. Run repository-required and feature-level checks against the integrated HEAD in a dedicated validation worktree when checks can mutate files. Exercise integration boundaries and negative cases. Record commands, environment, results and evidence paths without private data leakage.
4. Mark each criterion pass/fail/blocked with evidence. A missing, skipped or unavailable required check blocks the gate; human-owned product acceptance must have explicit evidence where specified. Report defects as scoped findings for Orchestrator to route through implementation and independent review.
5. Produce a report containing validator identity, exact HEAD, spec revision/digest, acceptance matrix, test results, findings, limitations and overall passed status. Follow the [helper report interface](../feature-workflow/references/cli.md): required fields are `agent`, `head`, `spec_revision`, Boolean `passed`, and nonempty `evidence` containing the acceptance/check mapping and commands/results/report paths. Recheck HEAD/spec before submission; any change invalidates the report as a current gate.

## Outputs and completion
A feature-wide validation report tied to the latest approved specification and integrated HEAD. Pass only when every required criterion/check is satisfied. Orchestrator records the gate and must commission the separate pre-PR quality gate.

## Failure and recovery
If requirements are contradictory, report the investigated conflict to Orchestrator for human decision; never lower acceptance thresholds. On interruption preserve partial evidence and rerun checks needed for a reliable verdict. A new HEAD or spec requires fresh validation; do not reuse a stale pass.

## Resource handoff
Report every created worktree/branch, temporary directory and full container/network ID with owner, purpose, exact path, source HEAD and task ID immediately to Orchestrator for the feature manifest. Include resources and unrecorded creation attempts in interruption reports. Supply the completed `validation` report even if the result failed or was superseded. Include its registered resource ID, agent, exact reviewed commit and specification revision, and send any build-output evidence. Preserve the evidence outside the worktree. Only Orchestrator performs explicitly authorized cleanup under the [cleanup protocol](../feature-workflow/references/cleanup.md). Keep application/shared resource ownership explicit.
