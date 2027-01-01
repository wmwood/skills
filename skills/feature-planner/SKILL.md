---
name: feature-planner
description: Use when turning a feature request or approved ticket into a scoped implementation plan and external workspace.
---

# Feature Planner

## Activation and inputs
Use to prepare a feature for implementation. Inputs: an unstructured request, draft or prepared ticket; any existing approval evidence; repository and explicit committed baseline. Ticket Writer is optional. Read the [shared contract](../feature-workflow/references/contracts.md) and [shared operations](../feature-workflow/references/operations.md). Requires Git and Python 3.10+ for deterministic helpers; no mode switch is required.

## Authority
Investigate and interview to define scope, obtain human approval, then set up the feature branch in the selected checkout, initial external state, specification and task plan. Humans approve product behavior. A request or invocation of Planner is not scope approval. Do not implement tasks, integrate branches, mark tasks complete, approve product changes, or modify the original checkout beyond the explicitly selected Current folder setup. Planning authorization does not authorize dispatch or PR publishing.

## Procedure
1. Inspect instructions and Git state. Verify the committed baseline contains reviewed AGENTS.md and GLOSSARY.md covering commands, architecture, ownership and terminology. Route missing initialization to Repository Initializer before implementation planning. For a [greenfield project](../repository-initializer/SKILL.md#greenfield-setup), accept documented plans and explicit gaps for checks awaiting scaffolding. When proposing scaffolding, include verification and documentation of the resulting commands in the scope for approval. Capture original branch, HEAD, status and index evidence without stashing, cleaning or changing them.
2. Resolve scope before decomposition. Read the [shared frontier interview procedure](../feature-workflow/references/frontier-interview.md) before interviewing or assessing approved-ticket reuse. For an unstructured, incomplete or unapproved request, follow its full design-tree interview and completion gate, then present one comprehensive scope draft with stable acceptance IDs, constraints and failure cases. Keep drafts, questions and investigation evidence outside repository worktrees. Obtain explicit human approval of the exact scope and record its artifact digest/date/session evidence; this approval also confirms shared understanding without a separate confirmation step. Reuse a valid prepared approved ticket without repeating interview or approval; when new evidence exposes a gap or contradiction, reopen only affected branches and obtain approval of the affected consolidated scope before planning. Keep the turn open while an interview or approval card awaits a reply. Unanswered questions never imply approval. Do not produce task tickets or initialize canonical feature state/worktrees until scope approval is established.
3. Derive the required `<repo-parent>/<repo-name>-features/<feature-id>` from the primary checkout as specified in the shared contract. Record the user's checkout choice in the handoff. Use Separate worktree when no preference is given. Use Current folder only when the user explicitly chooses it, and record the exact supplied checkout, original branch and commit. Check that the workspace path and `feature/<feature-id>` branch are available. A dirty or detached checkout or an in-progress Git operation blocks a current-folder switch. Explain the blocker and keep the selected mode pending. Coordinate the initial switch with the user so concurrent Git operations and file writes are paused. If the path is outside the session's writable roots or permitted directories, request access to that exact directory before init. Report any denial with the path and stop initialization. Keep earlier private drafts and handoff inputs in a separate external location. Disclose that the committed baseline excludes uncommitted changes.
4. Prepare approved ticket/specification inputs in the separate external handoff location. Reuse the exact approved ticket content for the initial full specification unless a different full specification already has matching explicit approval evidence. Read the [helper request interface](../feature-workflow/references/cli.md) and CLI help, then invoke init once to preserve immutable `ticket.md` and `specs/0001.md`, initialize `state.json` and set up the feature checkout. Pass `checkout_mode: current-folder` for the explicit selection. Do not precreate its reserved workspace/path/branch. Record partial creation in a checkpoint rather than overwriting it. For interrupted Current folder setup, inspect the recorded intent and use `recover-init` to reconcile the switch.
5. Decompose the approved scope into independently implementable task tickets and canonical task entries. Each records acceptance IDs, scope and excluded work, file/component ownership, interface contracts, dependencies, test commands as argument arrays, expected deliverables and baseline requirements. Validate unique IDs, present dependencies and an acyclic graph. Serialize overlapping ownership or redesign boundaries; do not dispatch competing edits. New task branches use `task/<feature-id>/<task-id>`.
6. Cover every acceptance criterion with tasks and a feature-wide validation strategy; identify review, integration, quality gate and PR prerequisites. Keep tasks pending and runtime ownership/review/integration evidence unset.
7. Prepare the plan and resource/context handoff. Transfer sole canonical ownership to Orchestrator only when execution is authorized. Planner stops canonical writes after handoff; planning does not authorize implementation dispatch.

## Outputs and completion
An approved exact-scope ticket and approval evidence; feature branch and selected integration checkout; approved initial consolidated specification; initialized external state; complete dependency-safe task tickets/acceptance coverage; and a prepared dispatch handoff. Report the selected checkout, starting branch and any unresolved blockers. Planning completion is neither task completion nor execution/PR authorization.

### Fresh chat handoff
When planning is complete, tell the user “When you're ready to implement, copy and paste this prompt into a new chat in the same repository.” End the reply with one concise prompt in a fenced text block. Use `$feature-orchestrator` in Codex or `/feature-orchestrator` in Claude Code. Include the actual feature ID and the quoted absolute path to the external workspace's `state.json` so the prompt works without chat history.

Example for Codex with a sample workspace

```text
$feature-orchestrator Implement the approved plan for saved-searches using "C:\My Projects\shop-features\saved-searches\state.json".
```

End the planning turn without dispatch. Sending the prompt authorizes implementation only. Omit the prompt if planning is blocked or incomplete.

## Failure and recovery
Missing scope approval keeps the draft and interview private and prevents decomposition/initialization. Reject unsafe paths, pre-existing creation targets, cycles or unexplained ownership collisions. Preserve partial artifacts and inspect actual worktrees/branches/state before retry; never delete or reset the original checkout. If execution authorization is missing, return the prepared plan without dispatch.

## Resource handoff
Transfer the resource manifest and creation checkpoints with checkout mode, exact feature checkout path, branch, owner and original checkout identity. Reconcile interrupted creation before dispatch. Register additional resources under the [cleanup protocol](../feature-workflow/references/cleanup.md); planning and publication do not authorize deletion.
