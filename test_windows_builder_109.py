"""Mocked structural checks of Windows builder. Does not claim a Windows build."""
from __future__ import annotations
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import tenno_windows_builder as builder

class TestBuilder(unittest.TestCase):
    def roots(self, root):
        return [patch.object(builder, 'ROOT', root), patch.object(builder, 'UI', root/'electron_ui'),
                patch.object(builder, 'RELEASE', root/'electron_ui'/'release'),
                patch.object(builder, 'STAGING', root/'electron_ui'/'release_stage')]

    def run_case(self, fail_package):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ui=root/'electron_ui'
            for part in ['electron/dist/electron.exe','.bin/vite.cmd','.bin/electron-builder.cmd','svelte']:
                p=ui/'node_modules'/part
                p.parent.mkdir(parents=True,exist_ok=True)
                if part == 'svelte': p.mkdir(exist_ok=True)
                else: p.write_bytes(b'installed')
            previous=ui/'release'/'TENNO_TRADE_PORTABLE.exe'
            previous.parent.mkdir(parents=True)
            previous.write_bytes(b'previous-working-executable')
            (root/'requirements.txt').write_text('',encoding='utf-8')
            cmd=[]
            def fake_run(self, command, *, cwd=builder.ROOT, required=True, env=None):
                cmd.append((tuple(str(x) for x in command),str(cwd),env))
                cmdstr=' '.join(str(x) for x in command)
                if 'backend_build_cache.py check' in cmdstr: return False
                if '-m PyInstaller' in cmdstr:
                    exe=ui/'backend_dist'/'tenno_engine'/'tenno_engine.exe'
                    exe.parent.mkdir(parents=True,exist_ok=True);exe.write_bytes(b'engine')
                if 'build_native_webview2.py' in cmdstr: return False
                if 'frontend_build_cache.py check' in cmdstr: return False
                if 'run build' in cmdstr:
                    dist=ui/'dist'/'index.html'
                    dist.parent.mkdir(parents=True,exist_ok=True);dist.write_text('compiled')
                if 'run pack:portable' in cmdstr:
                    if fail_package:
                        raise builder.BuildError('simulated packaging failure')
                    out=ui/'release_stage'/'TENNO_TRADE_PORTABLE.exe'
                    out.parent.mkdir(parents=True,exist_ok=True)
                    out.write_bytes(b'mockexe'*200000)
                return True
            patches=self.roots(root)
            for p in patches:p.start()
            try:
                with patch.object(builder.Build,'run',fake_run),patch.object(builder.shutil,'which',return_value='npm.cmd'):
                    build=builder.Build('portable')
                    if fail_package:
                        with self.assertRaises(builder.BuildError):build.build()
                        self.assertEqual(previous.read_bytes(),b'previous-working-executable')
                    else:
                        build.build()
                        self.assertEqual(previous.read_bytes(),b'mockexe'*200000)
                        self.assertFalse((ui/'release_stage').exists())
                        self.assertEqual(len(build.warnings),1)
                        self.assertIn('WebView2',build.warnings[0])
                        self.assertTrue(any('pack:portable' in ' '.join(row[0]) for row in cmd))
                        env=[row[2] for row in cmd if 'pack:portable' in ' '.join(row[0])][0]
                        self.assertEqual(env['TENNO_BUILD_OUTPUT'],str(ui/'release_stage'))
            finally:
                for p in reversed(patches):p.stop()

    def test_success_replaces_old_exe_after_package_only(self):
        self.run_case(False)

    def test_failure_preserves_old_exe(self):
        self.run_case(True)

if __name__=='__main__':unittest.main()
