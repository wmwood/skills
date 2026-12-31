"""Release and installation safety tests with disposable paths only."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import sys
import unittest
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from install_library import install
from package_library import package
from validate_library import REQUIRED, validate


class LibraryTests(unittest.TestCase):
    def setUp(self):
        temporary_root = ROOT / 'tmp'
        temporary_root.mkdir(exist_ok=True)
        # Python 3.14's private tempfile ACLs can prevent sandbox child access
        # on Windows. Use an ordinary unique directory with inherited ACLs.
        self.directory = temporary_root / ('skill library test ' + uuid.uuid4().hex)
        self.directory.mkdir()
        self.addCleanup(shutil.rmtree, self.directory)

    def test_repository_structure(self):
        self.assertEqual([], validate(ROOT))

    def test_package_manifest_and_no_overwrite(self):
        destination = self.directory / 'release with spaces.zip'
        package(ROOT, destination)
        before = destination.read_bytes()
        with zipfile.ZipFile(destination) as archive:
            manifest = json.loads(archive.read('library-manifest.json'))
            self.assertEqual(('1.2.0', 3), (manifest['library_version'], manifest['schema_version']))
            self.assertEqual(REQUIRED, {name.split('/')[0] for name in manifest['files']})
            for name, digest in manifest['files'].items():
                self.assertEqual(digest, hashlib.sha256(archive.read(name)).hexdigest())
        with self.assertRaises(FileExistsError):
            package(ROOT, destination)
        self.assertEqual(before, destination.read_bytes())

    def test_install_complete_and_existing_destination(self):
        destination = self.directory / 'installed skills with spaces'
        install(ROOT, destination)
        manifest = json.loads((destination / 'library-manifest.json').read_text())
        for name, digest in manifest['files'].items():
            self.assertEqual(digest, hashlib.sha256((destination / name).read_bytes()).hexdigest())
        sentinel = destination / 'owner file.txt'
        sentinel.write_text('preserve me')
        with self.assertRaises(FileExistsError):
            install(ROOT, destination)
        self.assertEqual('preserve me', sentinel.read_text())

    def test_structural_negative_cases(self):
        fixture = self.directory / 'invalid library'
        shutil.copytree(ROOT / 'skills', fixture / 'skills', ignore=shutil.ignore_patterns('__pycache__'))
        skill = fixture / 'skills' / 'ticket-writer' / 'SKILL.md'
        skill.write_text(skill.read_text(encoding='utf-8').replace('name: ticket-writer', 'name: wrong-name') + '\n[missing](missing.md)\nREPLACE: unfinished\n', encoding='utf-8')
        errors = validate(fixture)
        self.assertTrue(any('mismatched name' in error for error in errors))
        self.assertTrue(any('broken link' in error for error in errors))
        self.assertTrue(any('unfinished placeholder' in error for error in errors))
        destination = self.directory / 'must not exist'
        with self.assertRaises(ValueError):
            install(fixture, destination)
        self.assertFalse(destination.exists())

    def test_portable_skill_names_and_descriptions(self):
        fixture = self.directory / 'portable skills'
        shutil.copytree(ROOT / 'skills', fixture / 'skills', ignore=shutil.ignore_patterns('__pycache__'))
        template = (fixture / 'skills' / 'ticket-writer' / 'SKILL.md').read_text(encoding='utf-8')
        body = template.split('---', 2)[2]
        for name, length, error in (
            ('a-2', 1024, None),
            ('a' * 63, 1, None),
            ('a' * 64, 1, 'invalid or mismatched name'),
            ('-leading', 1, 'invalid or mismatched name'),
            ('trailing-', 1, 'invalid or mismatched name'),
            ('double--dash', 1, 'invalid or mismatched name'),
            ('empty', 0, 'missing description'),
            ('too-long', 1025, 'description exceeds 1024 characters'),
        ):
            with self.subTest(name=name, length=length):
                path = fixture / 'skills' / name / 'SKILL.md'
                path.parent.mkdir()
                path.write_text(f'---\nname: {name}\ndescription: {"x" * length}\n---{body}', encoding='utf-8')
                self.assertEqual([f'{path}: {error}'] if error else [], validate(fixture))
                path.unlink()

        lowercase = fixture / 'skills' / 'extra' / 'skill.md'
        lowercase.parent.mkdir()
        lowercase.write_text(template.replace('name: ticket-writer', 'name: extra'), encoding='utf-8')
        self.assertTrue(any('exact filename' in error for error in validate(fixture)))

    def test_library_update_requires_explicit_invocation(self):
        fixture = self.directory / 'invocation metadata'
        shutil.copytree(ROOT / 'skills', fixture / 'skills', ignore=shutil.ignore_patterns('__pycache__'))
        skill = fixture / 'skills' / 'library-update' / 'SKILL.md'
        policy = skill.parent / 'agents' / 'openai.yaml'
        valid_skill = skill.read_text(encoding='utf-8')
        claude_key = 'disable-model-invocation: true'
        valid_policy = 'policy:\n  allow_implicit_invocation: false\n'
        cases = (
            ('both present', claude_key, '', valid_policy, []),
            ('both with comments', claude_key + ' # manual only', '',
             'policy: # Codex\n    allow_implicit_invocation: false # manual only\n', []),
            ('both with indented comments', claude_key + '\n  # comment', '',
             valid_policy + '    # comment\n', []),
            ('Claude key missing', '', '', valid_policy, ['Claude']),
            ('Claude boolean reversed', 'disable-model-invocation: false', '', valid_policy, ['Claude']),
            ('Claude quoted string', 'disable-model-invocation: "true"', '', valid_policy, ['Claude']),
            ('Claude missing colon separator', 'disable-model-invocation:true', '', valid_policy, ['Claude']),
            ('Claude multiline string', claude_key + '\n  continued', '', valid_policy, ['Claude']),
            ('Claude key commented', '# ' + claude_key, '', valid_policy, ['Claude']),
            ('Claude key nested', 'unrelated:\n  ' + claude_key, '', valid_policy, ['Claude']),
            ('Claude key in an example', '', '\n' + claude_key + '\n', valid_policy, ['Claude']),
            ('OpenCode override', claude_key + '\nmetadata:\n  opencode/autoinvoke: true', '',
             valid_policy, ['OpenCode']),
            ('OpenCode inline override', claude_key + '\nmetadata: {"opencode/autoinvoke": true}', '',
             valid_policy, ['OpenCode']),
            ('OpenCode example in body', claude_key, '\nmetadata:\n  opencode/autoinvoke: true\n',
             valid_policy, []),
            ('OpenCode comment', claude_key + '\n# opencode/autoinvoke: true', '', valid_policy, []),
            ('Codex file missing', claude_key, '', None, ['Codex']),
            ('Codex policy missing', claude_key, '', 'interface: {}\n', ['Codex']),
            ('Codex boolean reversed', claude_key, '', valid_policy.replace('false', 'true'), ['Codex']),
            ('Codex quoted string', claude_key, '', valid_policy.replace('false', '"false"'), ['Codex']),
            ('Codex missing colon separator', claude_key, '',
             'policy:\n  allow_implicit_invocation:false\n', ['Codex']),
            ('Codex multiline string', claude_key, '',
             valid_policy + '    continued\n', ['Codex']),
            ('Codex key commented', claude_key, '', 'policy:\n  # allow_implicit_invocation: false\n', ['Codex']),
            ('Codex key at root', claude_key, '', 'allow_implicit_invocation: false\n', ['Codex']),
            ('Codex key under another section', claude_key, '',
             valid_policy.replace('policy:', 'interface:'), ['Codex']),
            ('Codex key nested deeper', claude_key, '',
             'policy:\n  unrelated:\n    allow_implicit_invocation: false\n', ['Codex']),
            ('both missing', '', '', 'interface: {}\n', ['Claude', 'Codex']),
        )
        diagnostics = {
            'Claude': 'library-update SKILL.md frontmatter requires disable-model-invocation: true',
            'OpenCode': 'library-update must omit the opencode/autoinvoke override',
            'Codex': 'library-update agents/openai.yaml requires policy.allow_implicit_invocation: false',
        }
        for label, frontmatter_value, body_suffix, policy_data, rejected in cases:
            with self.subTest(label=label):
                data = valid_skill.replace(claude_key, frontmatter_value, 1) + body_suffix
                skill.write_text(data, encoding='utf-8')
                if policy_data is None:
                    policy.unlink()
                else:
                    policy.write_text(policy_data, encoding='utf-8')
                self.assertEqual([diagnostics[platform] for platform in rejected], validate(fixture))

    def test_single_platform_commands_rejected(self):
        fixture = self.directory / 'shell coverage'
        fixture.mkdir()
        (fixture / 'README.md').write_text('```bash\npython "check.py"\n```\n', encoding='utf-8')
        self.assertTrue(any('shell examples need paired' in error for error in validate(fixture)))

    def test_dangling_destination_symlink_rejected(self):
        link = self.directory / 'already reserved link'
        missing_target = self.directory / 'must stay absent'
        try:
            link.symlink_to(missing_target)
        except OSError as error:
            self.skipTest(f'OS does not permit symbolic links: {error}')
        for operation in (install, package):
            with self.assertRaises(FileExistsError):
                operation(ROOT, link)
        self.assertFalse(missing_target.exists())


if __name__ == '__main__':
    unittest.main()
