# Personal Agent Skill Library

A working MVP for agent-driven feature development. Agents investigate technical questions, implement isolated tasks and review one another. Humans approve product requirements and pull requests. The workflow uses a separate feature worktree by default and protects uncommitted changes.

## Skills

| Skill | Responsibility |
| --- | --- |
| [ticket-writer](skills/ticket-writer/SKILL.md) | Optional utility: investigate/interview and produce one approved ticket. |
| [feature-planner](skills/feature-planner/SKILL.md) | Interview unstructured scope or reuse an approved ticket; initialize and plan. |
| [feature-orchestrator](skills/feature-orchestrator/SKILL.md) | Dispatch, recover, serialize reviewed squash integrations and own state. |
| [feature-implementer](skills/feature-implementer/SKILL.md) | Implement and test one scoped task in its own worktree. |
| [independent-code-reviewer](skills/independent-code-reviewer/SKILL.md) | Review actual commits independently of the author. |
| [feature-validator](skills/feature-validator/SKILL.md) | Check the integrated feature against the approved specification. |
| [pre-pr-quality-gate](skills/pre-pr-quality-gate/SKILL.md) | Audit completeness, architecture, maintainability and tests. |
| [repository-initializer](skills/repository-initializer/SKILL.md) | Prepare instructions and a glossary for existing or greenfield projects, or prepare manual releases. |
| [library-update](skills/library-update/SKILL.md) | Explicitly reconcile compatibility after manual replacement. |
| [feature-workflow](skills/feature-workflow/SKILL.md) | Shared contracts, operations and deterministic helpers. |

## Start here

Read [installation and invocation](docs/installation.md), [shared contracts](skills/feature-workflow/references/contracts.md), and [MVP limitations](docs/limitations.md). Install the entire sibling library; individual process skills depend on shared resources. This repository remains the source of truth; nothing installs or updates automatically.

For a new project in an empty folder or empty Git repository, say **“Use $repository-initializer in greenfield mode in this folder.”** It asks about the project and creates Git metadata and an empty first commit only if needed. It prepares `AGENTS.md` and `GLOSSARY.md` in a separate worktree for review. Use the reviewed commit for planning. Application scaffolding can be the first feature.

For an existing project, use `$repository-initializer` with a committed baseline, then `$feature-planner` and `$feature-orchestrator`. Say **Use the current folder** to put the feature branch in your existing clean checkout. Tasks, independent checks and workflow records still use the external workspace. Pause concurrent Git operations in that checkout while Planner or Orchestrator switches branches or applies an integration. After merge, cleanup can switch you back with your approval, while keeping your folder. Planner accepts an unstructured request: it investigates, interviews and obtains explicit scope approval before producing tasks. `$ticket-writer` is an optional utility for preparing a comprehensive approved ticket; Planner reuses valid approved scope without a redundant interview. The Orchestrator dispatches independent implementers/reviewers and runs mandatory validation and quality gates. Initial ticket and subsequent consolidated specifications require human approval. Draft PR creation follows passing gates; cleanup requires separate explicit authorization bound to a concrete resource inventory. Publication, verified merge, cleanup pending and closed are distinct states. Reviewed task and review worktrees can be released after integration. Eligible validation and quality worktrees can be released once their attempt evidence is preserved. Exact verified build output can be included in an approved cleanup inventory. Feature worktree and branch removal requires verified PR merge. See the [cleanup protocol](skills/feature-workflow/references/cleanup.md).

## Validate

Working directory: repository root. Required: Python 3.10+ and Git on PATH. No Python packages are required. Tests use disposable local repositories, without remote service access. Prefer `rtk proxy python` instead of `python` when rtk is available.

**Windows PowerShell 5.1+**

```powershell
& {
    python 'scripts/validate_library.py'
    if ($LASTEXITCODE -ne 0) { throw 'Structural validation failed' }
    python -m unittest discover -s 'tests' -v
    if ($LASTEXITCODE -ne 0) { throw 'Workflow tests failed' }
}
```

**Linux Bash**

```bash
python 'scripts/validate_library.py' &&
    python -m unittest discover -s 'tests' -v
```

Tests verify protocol and Git safety. They complement independent agent review; they do not establish product correctness for future features.

See [representative scenarios](docs/scenarios.md) and the [verification results](docs/verification.md) for coverage and remaining manual checks.

## Maintain

Store skills in `skills/<skill-name>/SKILL.md`. Start from [the template](templates/SKILL.md.template), replace starter content, and link resources relatively. Keep activation, inputs, authority, procedure, outputs/completion and failure/recovery explicit. Preserve owner rules in [AGENTS.md](AGENTS.md). Keep installation-specific details in documentation.
