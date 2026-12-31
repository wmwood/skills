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

Use the same ten sibling skills in Codex, Claude Code and OpenCode. Follow the [installation guide](docs/installation.md) to keep shared resources together. [OpenCode](docs/installation.md#opencode) can reuse a complete Codex or Claude Code installation. Check the V1 permission setting for manual updates even if you reuse an installation.

For a new project, open an empty standalone folder or empty Git repository with the skills installed outside it.

- **Codex** — `$repository-initializer in greenfield mode in this folder.`
- **Claude Code** — `/repository-initializer in greenfield mode in this folder.`
- **OpenCode** — `Use the skill tool to load repository-initializer in greenfield mode in this folder.`

Initializer prepares Git metadata and an empty first commit as needed. It proposes `AGENTS.md` and `GLOSSARY.md` on an isolated branch. Use the reviewed commit for planning. Application scaffolding can be the first feature.

| Action | Codex | Claude Code | OpenCode V2 |
| --- | --- | --- | --- |
| Prepare an existing project with a committed baseline | `$repository-initializer` | `/repository-initializer` | `@repository-initializer` |
| Plan against the reviewed baseline | `$feature-planner` | `/feature-planner` | `@feature-planner` |
| Execute an approved plan | `$feature-orchestrator` | `/feature-orchestrator` | `@feature-orchestrator` |
| Reconcile compatibility after replacing the library | `$library-update` | `/library-update` | `@library-update` |

In OpenCode V1, ask by name, for example `Use the skill tool to load feature-planner and plan this request against the reviewed commit.` See the [shared contracts](skills/feature-workflow/references/contracts.md) and [platform limitations](docs/limitations.md).

Planner accepts an unstructured request or an approved ticket. Ticket Writer is optional. Humans approve the exact scope and authorize execution separately. Orchestrator assigns implementers, reviewers, the validator and the quality auditor. Those roles require an Orchestrator assignment. Invoke Library Update explicitly after a manual replacement.

Say **Use the current folder** to put the feature branch in your existing clean checkout. Tasks, independent checks and workflow records still use the external workspace. Pause concurrent Git operations in that checkout while Planner or Orchestrator switches branches or applies an integration. After merge, cleanup can switch you back with your approval while keeping your folder.

Draft PR creation follows passing gates and requires publication authority. Cleanup has separate authorization tied to the concrete resource inventory. The [cleanup protocol](skills/feature-workflow/references/cleanup.md) covers eligibility for worktrees and verified build output, and distinguishes publication, verified merge, cleanup pending and closure.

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

Store skills in `skills/<skill-name>/SKILL.md`. Match the folder and frontmatter name using 1–63 lowercase letters or digits with single hyphens between groups. Keep the one-line description within 1–1024 characters. Start from [the template](templates/SKILL.md.template), replace starter content, and link resources relatively. Keep activation, inputs, authority, procedure, outputs/completion and failure/recovery explicit. Preserve owner rules in [AGENTS.md](AGENTS.md). Keep installation-specific details in documentation.
