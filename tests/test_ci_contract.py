"""Regression contract of the Windows gate; these tests never touch live app data."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import check_source, ci_scope

ROOT = Path(__file__).resolve().parents[1]
BASE, HEAD = 'a' * 40, 'b' * 40


def change(path, modes=b'100644 100644', kind=b'M'):
    return b':' + modes + b' 0102030 abcdef0 ' + kind + b'\0' + path + b'\0'


class Scope(unittest.TestCase):
    def test_only_plain_allowlisted_docs(self):
        for raw in (change(b'README.md'), change(b'docs/how-to/CI_guide.md'),
                    change(b'docs/old.md', b'100644 000000', b'D') + change(b'docs/new.md', b'000000 100644', b'A')):
            self.assertTrue(ci_scope.docs_diff(raw))
        for raw in (b'', b'garbage', change(b'.github/notes.md'), change(b'docs/new.py'), change(b'docs/a\nb.md'),
                    change(b'docs/x.md', b'120000 120000'), change(b'README.md', b'100755 100755'),
                    change(b'docs/x.md', b'160000 160000'), change(b'core.py', b'100644 000000', b'D') +
                    change(b'docs/new.md', b'000000 100644', b'A'), change(b'docs/x.md') + change(b'unknown')):
            with self.subTest(raw=raw):
                self.assertFalse(ci_scope.docs_diff(raw))

    def test_only_exact_pr_merge_can_skip(self):
        parents = (BASE + ' ' + HEAD).encode()
        with patch.object(subprocess, 'check_output', side_effect=[parents, change(b'README.md')]) as git:
            self.assertEqual(ci_scope.choose('pull_request', BASE, HEAD), 'docs')
            self.assertIn('--no-renames', git.call_args.args[0])
        with patch.object(subprocess, 'check_output', return_value=HEAD.encode()):
            self.assertEqual(ci_scope.choose('pull_request', BASE, HEAD), 'full')
        with patch.object(subprocess, 'check_output', side_effect=OSError):
            self.assertEqual(ci_scope.choose('pull_request', BASE, HEAD), 'full')
        for event, base in [('workflow_dispatch', BASE), ('merge_group', BASE), ('pull_request', '')]:
            self.assertEqual(ci_scope.choose(event, base, HEAD), 'full')


class Coverage(unittest.TestCase):
    def test_nested_suites_and_legacy_targeted_commands_have_one_owner(self):
        py, js = check_source.test_manifest(ROOT)
        self.assertEqual(len(py), len(set(py)))
        self.assertTrue(all(path.parts[0] == 'tests' for path in py))
        self.assertEqual(len(js), len(set(js)))
        found = {p.as_posix() for p in py + js}
        required = set(('tests/relics/test_relic_requiem_integration.py', 'tests/test_resource_guide.py',
                        'tests/collection_crafting/test_adapter.py', 'tests/relic_planner_v2/test_snapshot.py',
                        'tests/collection_crafting/mastery.test.mjs', 'tests/collection_crafting/planner.test.mjs',
                        'tests/relic_planner_v2/planner.test.mjs', 'tests/farm_routes/planner.test.mjs',
                        'tests/farm_routes/test_routes.py', 'tests/farm_routes/test_relics.py',
                        'tests/farm_routes/test_transport.py', 'tests/market/test_repricing.py', 'tests/trade/test_trade_finance.py'))
        for workflow in (ROOT / '.github/workflows').glob('*.yml'):
            text = workflow.read_text(encoding='utf-8')
            for args in re.findall(r'run: python -m unittest -v ([^\r\n]+)', text):
                required.update(module.replace('.', '/') + '.py' for module in args.split())
            for args in re.findall(r'run: node --test (.*)', text):
                required.update('electron_ui/' + name for name in args.split())
        self.assertFalse(required - found, sorted(required - found))

    def test_new_nonpackage_folders_and_equal_basenames_are_not_lost(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                check_source.test_manifest(root)
            for name in ('tests/aa/test_new.py', 'tests/bb/test_new.py', 'tests/aa/cases.test.js',
                         'tests/bb/cases.test.js', 'electron_ui/src/deep/logic.test.mjs'):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
            py, js = check_source.test_manifest(root)
            self.assertEqual((len(py), len(js)), (2, 3))
            (root / 'test_accidental.py').touch()
            with self.assertRaisesRegex(ValueError, 'under tests'):
                check_source.test_manifest(root)

    def test_assets_reject_missing_pages_small_icons_and_missing_teardown(self):
        with tempfile.TemporaryDirectory() as tmp:
            ui = Path(tmp)
            for name in (*check_source.UI_FILES, 'native/main.cjs', 'dist/wukong/ui/platinum.png', 'dist/wukong/ui/ducats.png'):
                path = ui / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'x' * 100)
            main = ui / 'native/main.cjs'
            main.write_text('relic_closed hideRelicOverlay')
            check_source.check_assets(ui)
            for path, content in [(ui / 'dist/index.html', None), (ui / 'dist/wukong/ui/ducats.png', b'x' * 99),
                                  (main, b'relic_closed')]:
                saved = path.read_bytes()
                if content is None:
                    path.unlink()
                else:
                    path.write_bytes(content)
                with self.assertRaises(ValueError):
                    check_source.check_assets(ui)
                path.write_bytes(saved)
