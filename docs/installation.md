# Installation, invocation and manual releases

## Requirements

Use Python 3.10+, Git, and an agent environment supporting isolated worktrees and independent agents. Issue/PR publishing additionally needs an authenticated connector or supported CLI and user authorization. Helpers use Python's standard library only. Repository maintenance scripts and tests are not installed as skills; retain this source repository to reproduce releases.

Install all ten sibling skill directories together so their relative links resolve. Open the agent in the target project and restart the session if the new skills do not appear.

## Choose a skills root

### Codex

Use `~/.agents/skills/` for personal skills or `<project>/.agents/skills/` for an existing project. See [Codex skill discovery](https://learn.chatgpt.com/docs/build-skills).

### Claude Code

Use `~/.claude/skills/` for personal skills or `<project>/.claude/skills/` for an existing project. Install all ten sibling folders at the chosen root. Start a Claude Code session in the target project and enter `/feature-planner` with a request and a reviewed baseline. Use the invocation table below for other entry points. Implementer, Reviewer, Validator and Quality Gate load their assigned skill only after an assignment from Orchestrator. See [Claude Code skill locations and invocation](https://code.claude.com/docs/en/skills).

The feature workspace belongs under the primary checkout's sibling `<repo>-features` directory. In Claude Code, use `/add-dir` to add the absolute path of that parent for the current session, or add it to `permissions.additionalDirectories` in a Claude Code settings file for later sessions. If needed, create only the parent directory. Leave `<repo>-features/<feature-id>` absent for Planner to initialize. Directory access still follows normal permissions and trust settings. If the required path is inaccessible, Planner requests access and reports the path and stops initialization on denial. See [Claude Code commands](https://code.claude.com/docs/en/commands), [permissions](https://code.claude.com/docs/en/permissions) and [settings](https://code.claude.com/docs/en/settings).

## Install or stage the library

Run the commands from the library repository root with Python 3.10+ and Git on PATH. The example uses the personal Codex destination. For a personal Claude Code install, use `.claude/skills` in place of `.agents/skills`. For a project install, set the destination to the absolute path of that existing project's skills root. Verify the project exists first because the installer can create missing parent directories.

**Windows PowerShell 5.1+**

```powershell
& {
    $skillsDestination = Join-Path "$HOME" '.agents/skills'
    python 'scripts/install_library.py' --destination "$skillsDestination"
    if ($LASTEXITCODE -ne 0) { throw 'Installation failed. Inspect the destination before retrying.' }
}
```

**Linux Bash**

```bash
skills_destination="$HOME/.agents/skills"
python 'scripts/install_library.py' --destination "$skills_destination" || exit 1
```

The installer creates a new destination and refuses every existing destination. A failed copy may leave a partial new destination. Inspect it and move it aside before retrying.

If your chosen skills root already exists, set the installer destination to an absent staging path outside that root. Review the staged release for conflicts with installed folders and the existing `library-manifest.json`. Back up same-named folders and any existing manifest. Manually copy all ten staged skill folders and their matching `library-manifest.json` into the chosen root as a unit. Move conflicting folders to the backup before copying to avoid mixing files from two versions. Preserve unrelated skills and files.

## Invoke in chat

For a new project, keep the skills outside the empty target directory. Open the folder and enter the prompt for your platform.

- **Codex** — `$repository-initializer in greenfield mode in this folder. We're building a scheduling service in Python. Ask me about the remaining design choices.`
- **Claude Code** — `/repository-initializer in greenfield mode in this folder. We're building a scheduling service in Python. Ask me about the remaining design choices.`

[Greenfield setup](../skills/repository-initializer/SKILL.md#greenfield-setup) initializes Git in an empty standalone folder. It creates an empty first commit if needed or reuses an existing empty root commit. The original folder stays free of application files. A generic request with no baseline stops before making changes.

| Action | Codex | Claude Code |
| --- | --- | --- |
| Prepare missing instructions or glossary in an existing project | `$repository-initializer` with a committed baseline | `/repository-initializer` with a committed baseline |
| Prepare a ticket if needed | `$ticket-writer` | `/ticket-writer` |
| Plan the feature | `$feature-planner` | `/feature-planner` |
| Execute the approved plan | `$feature-orchestrator` | `/feature-orchestrator` |

Give Planner the reviewed commit containing the instructions and glossary. The empty first commit alone is insufficient. Provide an unstructured request or a prepared approved ticket. Planner investigates unresolved scope and obtains exact-scope approval before producing tasks. Existing approval applies while the scope stays the same.

Separately authorize Orchestrator to execute the plan. Orchestrator dispatches independent implementers and reviewers, serially integrates changes and runs exact-HEAD validation and quality gates. Draft PR publication requires authorization. Humans approve and merge PRs. In read-only environments, prepare reviewable artifacts and defer mutations. Dispatch requires independent agents.

Return PR feedback to Orchestrator for scoped fixes, reviewed integration and renewed gates. Product changes require an approved consolidated specification revision.

After verified PR merge, ask Orchestrator to close out the PR. Inspect the concrete inventory and digest before authorizing cleanup. The [cleanup protocol](../skills/feature-workflow/references/cleanup.md) covers attempt and build evidence, interrupted removal, recovery refs and approval for a changed inventory.

## Prepare a release manually

Working directory: repository root. Required tools as above. Choose a new archive path with an existing parent; packaging never overwrites. Update version/schema constants and shared contract together for compatibility changes. Generated releases belong outside committed source; these examples use ignored `outputs`.

**Windows PowerShell 5.1+**

```powershell
& {
    python 'scripts/validate_library.py'
    if ($LASTEXITCODE -ne 0) { throw 'Structural validation failed' }
    python -m unittest discover -s 'tests' -v
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed' }
    New-Item -ItemType Directory -Path 'outputs' -Force -ErrorAction Stop | Out-Null
    python 'scripts/package_library.py' --output 'outputs/feature-skills-1.2.0.zip'
    if ($LASTEXITCODE -ne 0) { throw 'Packaging failed; inspect archive before retrying' }
}
```

**Linux Bash**

```bash
python 'scripts/validate_library.py' &&
    python -m unittest discover -s 'tests' -v &&
    mkdir -p -- 'outputs' &&
    python 'scripts/package_library.py' --output 'outputs/feature-skills-1.2.0.zip'
```

The archive root contains all sibling skill directories and `library-manifest.json`, with library/schema version and SHA256 hashes for each skill resource. Caches/bytecode are excluded. Hashes detect accidental differences; they are not signatures. Distribute validation/platform results and limitations alongside the archive.

## Manual updates and rollback

Quiesce active workers, back up the installed sibling directories and manifest, and compare them against a complete release. Follow the staging procedure above to replace the library as a unit and preserve unrelated skills. Then explicitly invoke Library Update with the old and new manifests and known active feature paths.

- **Codex** — `$library-update` with the manifests and active workspace paths.
- **Claude Code** — `/library-update` with the manifests and active workspace paths.

Library Update checks compatibility and coordinates instruction-only changes. It requires explicit invocation on both platforms and blocks unknown schemas.

Keep feature workspaces outside all Git worktrees, including ignored directories. Preserve ticket/spec history and checkpoints. Rollback: stop affected agents, restore the complete library backup, and have the owning Orchestrator verify actual Git/state evidence before resuming. Never roll back product commits as an instruction shortcut.
