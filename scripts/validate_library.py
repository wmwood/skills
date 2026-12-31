"""Structural validation for this repository's deliberately small skill dialect."""
from __future__ import annotations

import argparse
import re
from pathlib import Path

REQUIRED = {
    'ticket-writer', 'feature-planner', 'feature-orchestrator',
    'feature-implementer', 'independent-code-reviewer', 'feature-validator',
    'pre-pr-quality-gate', 'repository-initializer', 'library-update',
    'feature-workflow',
}
VERSION = '1.2.0'
SCHEMA = 3


def block_values(metadata: str, key: str) -> list[str]:
    """Read direct keys in a block mapping in the supported metadata dialect."""
    lines = [line for line in metadata.splitlines()
             if line.strip() and not line.lstrip().startswith('#')]
    indent = min((len(line) - len(line.lstrip(' ')) for line in lines), default=0)
    pattern = re.compile(rf'^ {{{indent}}}{re.escape(key)}[ \t]*:(?=$|[ \t])(.*)$')
    child_prefix = ' ' * (indent + 1)
    values = []
    for index, line in enumerate(lines):
        match = pattern.fullmatch(line)
        if not match:
            continue
        value = re.split(r'[ \t]+#', match[1], maxsplit=1)[0].strip()
        following = lines[index + 1] if index + 1 < len(lines) else ''
        if value and following.startswith(child_prefix):
            # An indented continuation makes a plain inline scalar non-boolean.
            value += ' ' + following.strip()
        values.append(value)
    return values


def has_explicit_codex_policy(path: Path) -> bool:
    if not path.is_file():
        return False
    metadata = path.read_text(encoding='utf-8-sig')
    policy = re.findall(r'^policy[ \t]*:[ \t]*(?:#[^\n]*)?\n'
                        r'((?:[ \t][^\n]*\n?|#[^\n]*\n?|\n)*)', metadata, re.M)
    return (block_values(metadata, 'policy') == ['']
            and len(policy) == 1
            and block_values(policy[0], 'allow_implicit_invocation') == ['false'])


def validate(root: Path) -> list[str]:
    root = root.resolve()
    errors = []
    skills = root / 'skills'
    entries = sorted(p for p in skills.glob('*/*') if p.name.lower() == 'skill.md')
    actual = {p.parent.name for p in entries}
    if REQUIRED - actual:
        errors.append('Missing skills: ' + ', '.join(sorted(REQUIRED - actual)))
    for skill in entries:
        if skill.name != 'SKILL.md':
            errors.append(f'{skill.relative_to(root)}: use exact filename SKILL.md')
        data = skill.read_text(encoding='utf-8-sig')
        match = re.match(r'\A---\r?\n(.*?)\r?\n---\r?\n', data, re.S)
        if not match:
            errors.append(f'{skill.relative_to(root)}: missing frontmatter')
            continue
        if skill.parent.name == 'library-update':
            if block_values(match[1], 'disable-model-invocation') != ['true']:
                errors.append('library-update SKILL.md frontmatter requires disable-model-invocation: true')
            # V2 gives this metadata key precedence over disable-model-invocation.
            # Use just the shared flag so the two policies cannot drift.
            if re.search(r"""(?:^|[{,])[ \t]*["']?opencode/autoinvoke["']?[ \t]*:""", match[1], re.M):
                errors.append('library-update must omit the opencode/autoinvoke override')
        fields = {}
        for line in match[1].splitlines():
            if ':' in line and not line.startswith(' '):
                key, value = line.split(':', 1)
                fields[key] = value.strip().strip('"\'')
        name = fields.get('name', '')
        # Keep the library's stricter length limit and OpenCode's single separators.
        if (name != skill.parent.name or len(name) >= 64
                or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', name)):
            errors.append(f'{skill}: invalid or mismatched name')
        if not fields.get('description'):
            errors.append(f'{skill}: missing description')
        elif len(fields['description']) > 1024:
            errors.append(f'{skill}: description exceeds 1024 characters')
        body = data[match.end():].lower()
        for required in ('activation', 'inputs', 'authority', 'procedure', 'outputs', 'completion', 'failure', 'recovery'):
            if required not in body:
                errors.append(f'{skill}: missing interface concept {required}')
        if 'references/contracts.md' not in data:
            errors.append(f'{skill}: missing shared contract link')
    for path in sorted(root.rglob('*.md')):
        relative = path.relative_to(root)
        if any(part.startswith('.') for part in relative.parts) or relative.parts[0] in ('tmp', 'outputs', 'scratch'):
            continue
        data = path.read_text(encoding='utf-8-sig')
        if path.name != 'SKILL.md.template' and re.search(r'REPLACE:|replace-with-skill-name|\bTODO\b|\bTBD\b', data):
            errors.append(f'{path.relative_to(root)}: unfinished placeholder')
        # This is structural coverage, not a shell parser. Execution evidence
        # and equivalent failure handling remain part of release review.
        fences = re.findall(r'^```([a-zA-Z0-9+-]*)\s*\n(.*?)^```', data, re.M | re.S)
        shell_fences = {language.lower() for language, _ in fences
                        if language.lower() in ('powershell', 'bash', 'sh', 'shell', 'console')}
        paired = 'powershell' in shell_fences and 'bash' in shell_fences
        shared = '**PowerShell and Bash**' in data
        commands = any(re.search(r'^\s*(?:python|git|gh|rtk|mkdir|cp)\s', content, re.M)
                       for language, content in fences if language.lower() != 'json')
        if (shell_fences or commands) and not (paired or shared):
            errors.append(f'{path.relative_to(root)}: shell examples need paired powershell/bash blocks or shared PowerShell and Bash label')
        for target in re.findall(r'\[[^\]]*\]\(([^)]+)\)', data):
            target = target.split('#', 1)[0].strip('<>')
            if not target or re.match(r'[a-zA-Z][a-zA-Z0-9+.-]*:', target):
                continue
            if not (path.parent / target).exists():
                errors.append(f'{path.relative_to(root)}: broken link {target}')
    policy = skills / 'library-update' / 'agents' / 'openai.yaml'
    if not has_explicit_codex_policy(policy):
        errors.append('library-update agents/openai.yaml requires policy.allow_implicit_invocation: false')
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    errors = validate(args.root)
    for error in errors:
        print(error)
    print(f'Library validation: {len(errors)} error(s)')
    return bool(errors)


if __name__ == '__main__':
    raise SystemExit(main())
