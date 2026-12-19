---
name: repository-initializer
description: Prepare reviewed instructions and a glossary for an existing repository or an explicitly requested greenfield project, or manually prepare and validate a skill library release.
---

# Repository Initializer

## Activation and inputs
Identify the target path, applicable owner instructions and requested scope. Read the [shared contract](../feature-workflow/references/contracts.md) and [operations](../feature-workflow/references/operations.md). Git is required. Manual release helpers also require Python 3.10+.

## Authority and procedure

### Choose the starting point

By default, inspect the existing repository and an explicit committed baseline. Check instructions, architecture, glossary, tests, commands and actual Git status. If the baseline is missing, stop and offer greenfield mode. A generic initialization request or a referral from Planner does not authorize Git setup.

Use **greenfield** only when the owner explicitly requests it or asks to initialize a new project from scratch at the target. Explain which Git changes are needed, then follow the steps below.

### Greenfield setup

1. Verify the exact existing directory and inspect all entries, including hidden and ignored files and empty subdirectories. Reject nested targets, redirected Git paths, bare or linked checkouts, other worktrees, in-progress Git operations and ambiguous Git errors. Require an empty directory apart from the repository's own Git metadata. In a repository, require an empty index even if the folder looks empty. Stop before writing if any check fails.
2. Record the starting state. For an existing Git root, require an attached branch with either no commits or a single empty root commit. Check all refs and history to rule out an orphan branch in an established repository. For other history, offer the existing-repository procedure. Preserve the existing branch name and configuration.
3. Reuse supplied decisions. Ask only about unresolved project purpose and vocabulary, intended stack, architecture and boundaries, coding conventions, ownership and testing expectations. Offer choices where useful. Resolve decisions needed for the instructions before writing and leave other questions explicitly open.
4. Recheck the target before each change. Initialize Git locally only for the standalone folder. On a branch with no commits, reconfirm the empty index and working directory and create exactly one empty root commit without staging anything. Reuse an existing empty baseline. Never change Git identity or signing settings. Record Git changes, branch and commit ID. Verify HEAD is the expected parentless commit with an empty tree and that the index and working directory remain empty.

### Instructions and review for both modes

1. Create a uniquely named branch and a new external worktree at an absent path from the verified baseline. Preserve the original checkout and all uncommitted work. Never switch, stash, reset or clean it.
2. In that worktree, create or narrowly extend AGENTS.md with setup and checks, architecture constraints, conventions, ownership and feature-workflow boundaries. Create or extend GLOSSARY.md following the [shared glossary rules](../feature-workflow/references/operations.md#glossary-and-instructions). Preserve owner rules and surface conflicting terms for resolution. Investigate technical facts and verify setup and check commands safely.
3. For greenfield projects, record the agreed purpose and design decisions in AGENTS.md and label intended architecture and tooling as planned. Identify checks unavailable until scaffolding exists. Attribute agreed terms to owner decisions. If there are no terms yet, include a brief glossary inclusion rule. Never invent commands, passing results, code aliases or source files.
4. Have a different agent review the instruction diff, decisions and command evidence. Resolve findings, have any changes re-reviewed and commit only the reviewed instructions and glossary on the initializer branch. Return the worktree path, branch, commit ID, checks and outstanding decisions. Do not merge, scaffold an application or implement product code.
5. Hand off to Planner only from a committed baseline containing the reviewed files. For a new project, suggest scaffolding and verification of setup and test commands as part of the first feature. Leave scope approval and execution authorization to the normal workflow.

### Manual release

For manual release preparation of this library, inspect the intended diff, version/schema compatibility and all required sibling skills. Run structural validation and the full test suite, then use the repository's packaging helper to create a new archive with content hashes. Follow repository installation documentation; these repository-only helpers are not dependencies of installed skills. Record version, commit, checks, platform coverage, archive path and limitations. Do not publish, install, overwrite a release archive or synchronize skills automatically.

## Outputs and completion
Initialization: isolated branch/worktree, reviewed AGENTS.md and GLOSSARY.md, command evidence and next-step instructions. Release: validated archive and embedded manifest, compatibility summary and test evidence. Approval and merge authority remain with the human or the authorized owning workflow.

## Failure and recovery
Outside explicit greenfield setup, a missing baseline blocks initialization. Contradictory owner rules, failed required checks or unavailable required tools block the affected operation. On interruption, report the exact path and changes already made. Inspect Git metadata, HEAD, refs, index, files and worktrees before retrying. Resume only from a verified matching step. Preserve partial work and never repeat successful Git setup or commits. Do not reuse an existing path for creation.

Release failures leave installation untouched; remove only a newly created incomplete archive that this attempt owns, or preserve it for inspection.
