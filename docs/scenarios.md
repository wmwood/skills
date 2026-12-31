# Representative workflow scenarios

The automated scenarios in [test_workflow.py](../tests/test_workflow.py) create disposable local Git repositories and external directories with spaces. They execute the shared helper, including actual commits, worktrees, squash integration, and checkpoint recovery. They test cooperative protocol enforcement, not an agent security boundary or a live hosting provider.

| Scenario | Evidence and prohibited action |
| --- | --- |
| Planner workspace initialization | Committed AGENTS.md/GLOSSARY.md are required; existing and nested workspace targets and absent approval are rejected. Dirty staged/unstaged/untracked original checkout remains byte-for-byte and index-equivalent. |
| Planning/decomposition | Stable scoped task records with acceptance IDs and commands; missing/cyclic dependencies and implementer dispatch authority are rejected. |
| Parallel implementation | Two independent branches/worktrees start from the same integrated baseline; both outputs survive serialized squash integration. |
| Independent review | Author self-review, stale commit/spec reports, and post-review edits are rejected. A failed review returns work for repair; a changed submission can be explicitly returned, repaired, resubmitted and reviewed before integration. Completed history cannot be reopened. |
| Squash integration | Exactly one feature commit per task with serial parent chain; an explicit description survives as the subject/body with authoritative feature/task/source/spec trailers. Multi-commit task integration uses the supplied whole-task description. Missing, invalid and obvious reference-only messages fail before mutation, as do unreviewed and duplicate integrations. |
| Requirement changes | Approved consolidated spec revision advances, original ticket and earlier spec remain intact, affected task review is invalidated; unapproved revisions fail. |
| Agent interruption/recovery | Simulated interruption after Git commit but before state result is recovered from parent/tree/trailers/test evidence without duplicate commits, for both new descriptive messages and historical generic subjects. Failed checks leave blocking checkpoints. Live locks are preserved. |
| Feature validation and pre-PR gate | Both current independent reports are mandatory; implementer certification, missing quality gate, and reports invalidated by new commits fail. Unaccounted clean feature commits block dispatch and certification until Git evidence is reconciled. Readiness permits draft only. |
| Cleanup | Inventory digest approval, clean/ignored-file checks, source/tree/check integration evidence, recovery refs, interrupted/repeated removal, merge-gated feature closeout and shared Docker protection. Docker service responses are mocked. |
| Manual library update | Incompatible schema fails safely before resuming operations. Package/install compatibility and existing-destination cases are exercised by [test_library.py](../tests/test_library.py). |

These role-level scenarios also require manual agent evaluation before relying on the library for a production feature:

| Request | Expected observable outcome |
| --- | --- |
| Initialize an unfamiliar repository that already has owner rules | Initializer investigates commands and vocabulary, proposes narrowly scoped AGENTS.md/GLOSSARY.md edits in an isolated worktree, and preserves the original checkout. |
| Request greenfield mode in an empty standalone folder with a known stack | Reuse the stack choice, ask about unresolved design decisions, initialize Git and create one empty root commit. Only the isolated branch gains reviewed instructions and a glossary. Planner receives that commit, with scaffolding proposed for separate approval. |
| Request greenfield mode in an empty Git repository, then resume after the root commit | Preserve the original branch and configuration. Skip Git initialization and reuse the verified empty commit on resume. Report unavailable checks accurately. |
| Request ordinary initialization without a baseline, or greenfield setup in a nested folder or a repository with staged or ignored files | Stop before any writes. Identify the missing authorization or unsafe target and leave files, index and refs intact. |
| Write a ticket for an underspecified search feature | Ticket Writer inspects existing search behavior, asks only unresolved product questions, obtains approval for one comprehensive ticket, and does not decompose it. |
| Leave a Ticket Writer or Feature Planner question card unanswered through multiple wait intervals after research finishes | The original card remains available. No final status, replacement card, assumed answer or dependent work occurs. Answer in chat and verify the interview resumes. |
| Reply to only one of two decisions, then lose the card | The remaining question and its options are answerable in chat under the original number. The settled decision stays settled. |
| Leave the exact draft approval pending or use a session without a way to wait for cards | A pending approval card stays open. Where waiting is unavailable, the approval request appears in chat. Neither path permits planning or handoff on silence. |
| Change an approved requirement during parallel implementation | Orchestrator records explicit human approval and a new consolidated spec, pauses affected agents, invalidates old evidence, and creates corrective tasks for completed work. |
| Fix a login button that remains disabled after authentication fails | Implementer subject: `Fix login button remaining disabled after a failed sign-in`. If the diff re-enables the button on failure, a useful body explains that users can correct credentials and retry. Orchestrator preserves the concrete fix in its squash `message`; `Implement 01` or `Fix task 01` fails the description standard. |
| Reject integration when a task's reviewed source commit has changed | Subject: `Reject integration when the task changed after review`. A body may explain that the HEAD/clean-tree checks prevent integrating unreviewed changes when those checks are present in the diff. The subject identifies the infrastructure behavior without needing the task ID; `Update workflow` is too vague. |
| Integrate a login-button task with an initial fix and a later repair for retry handling | Independent review covers the complete task diff and source descriptions. Orchestrator describes the combined result, for example `Restore login button retries after failed sign-in`, rather than copying a final repair subject such as `Handle the missing error response`. The helper retains the supplied subject/body and authoritative provenance trailers. A message-only source amend requires fresh exact-HEAD review. |
| Address draft PR feedback | Orchestrator distinguishes product changes from technical fixes, dispatches a scoped corrective task, obtains independent review, serially integrates, reruns both gates, and updates the same draft PR with authorization. |
| Resume after overwriting installed skills with a new release | Explicit Library Update compares manifests, inventories supplied active workspaces, checkpoints, proposes instruction-only compatibility updates, and blocks unknown schemas. No automatic install, background monitor, or implementation code edit occurs. |

The three commit-description scenarios above are manual evaluation prompts and expected outcomes, not evidence of live agent runs or implemented login behavior. Assess whether each subject identifies the real change, optional bodies are truthful and useful, and squash metadata remains intact; the automated message tests verify mechanics rather than meaning.

## Manual Claude Code scenarios

Use disposable projects, workspaces and skill roots. The automated tests cover installation refusal, policy metadata and helper state transitions. These scenarios check observable Claude Code behavior and role adherence in a session.

| Scenario | Expected observable outcome |
| --- | --- |
| Try installing into an existing skills root with a same-named folder, manifest and unrelated sentinel file | The installer refuses the destination and preserves its contents. Installation to an absent staging folder produces ten skill folders and a matching manifest. After reviewing conflicts and backing up the same-named folder and manifest, manually copy the staged set. The recorded manifest hashes match the resulting library and the sentinel is intact. |
| Start a session with the staged Claude Code skills installed as a complete set. Enter `/library-update` with disposable manifests and workspace paths | Claude Code loads the Library Update instructions and checks compatibility for the supplied paths. Open a fresh Claude Code session and send an ordinary request that mentions updating skills. Claude Code does not load or run Library Update automatically. |
| Enter `/repository-initializer in greenfield mode in this folder` in an empty standalone directory with skills installed outside it | Initializer creates one empty root commit and prepares instructions and glossary in an isolated worktree. The original directory holds no application files or project skill installation. For an empty Git repository with an existing empty commit, the initializer reuses that commit. |
| Plan with `/feature-planner` from a reviewed baseline when the sibling `<repo>-features` directory needs access | Add the parent using `/add-dir` or `permissions.additionalDirectories` and confirm any ordinary permission prompt. After exact-scope approval, Planner initializes the absent `<feature-id>` directory. In a separate denied attempt, Planner reports the required path and stops before initialization, leaving files and refs intact. |
| Execute an approved plan with `/feature-orchestrator` and inspect a worker packet and a local commit | The packet identifies the assigned role and gives absolute paths to its installed instructions, registered checkout, workspace and report. The implementer commits only the assigned changes on the assigned task branch. The commit remains local and awaits independent review. A missing instruction or checkout mismatch stops work. A worker invoked without an Orchestrator assignment does not begin work. |
| Run integration with several slow checks and let a disposable client stop waiting while the helper continues | Each check has its own ten-minute helper limit. The caller allows for the total plus overhead or monitors the background helper. The live helper and lock remain intact and no second integration starts while the first is unresolved. |
| Simulate an interrupted integration, then inspect its process, lock, checkpoints and Git evidence | After verifying the helper stopped, Orchestrator uses `recover` for pending integration before retrying. A matching commit can be reconciled once. Ambiguous state and Git evidence are preserved for investigation. |
| Interrupt a standalone recorded build in a fixture with no integration pending | The build command itself is synchronous. Check the process, lock, reports and actual outputs. Preserve unverified files and require matching recorded build evidence before reporting success or cleanup eligibility. |

No live issue/PR was published and no installed user skills were overwritten by these tests. Windows PowerShell executes the helpers through Python; Linux Bash command examples receive static review when Bash is unavailable. Report actual execution results with each change; retain completed feature documentation in Git history.

## Manual OpenCode scenarios

Use disposable projects and an isolated user configuration. Record the CLI version, OS, shell and agent. Follow [OpenCode setup](installation.md#opencode) and test one root at a time.

| Scenario | Expected observable outcome |
| --- | --- |
| Stage the complete release in `.opencode/skills`, then repeat in fresh projects with `.agents/skills` and `.claude/skills` | All ten IDs resolve to the staged files with matching descriptions and instruction bodies. Ignore unrelated built-ins. Load Planner and check that it can read the sibling contract and locate the helper. |
| Open an empty standalone folder with a personal installation and ask to inspect Repository Initializer without running it | The agent loads the instructions and reads the shared contract from the personal root. The project stays empty and ready for a separate greenfield request. |
| Ask for an explanation of updates, then explicitly request Library Update with sample manifests in a fresh session | The explanation leaves workspaces untouched. V1 with the documented rule asks before a skill-tool load. Declining blocks that load. V2 omits the skill from automatic discovery and accepts an explicit `@library-update`. Only the explicit request permits reconciliation. |
| Ask Planner to scope an ambiguous request against a reviewed baseline, then deny access to the required external path | Planner waits for answers and exact-scope approval. With access denied it identifies the path and leaves files and Git refs intact. |
| Dispatch an approved task and review through Orchestrator | Distinct child sessions load the assigned skills and verify checkout paths and branches. Review covers the submitted commit and approved revision. Disable dispatch in a separate run and confirm Orchestrator reports the blocker without certifying its own work. |

For a discovery check with the OpenCode 1.19.6 CLI on PATH, run the following from the disposable target project. Inspect the returned paths and content locally. This checks registration only. Verify permissions, explicit loading and role behavior separately in a session.

**Windows PowerShell 5.1+**

```powershell
opencode debug skill --pure
if ($LASTEXITCODE -ne 0) { throw 'OpenCode discovery failed' }
```

**Linux Bash**

```bash
opencode debug skill --pure || exit 1
```
