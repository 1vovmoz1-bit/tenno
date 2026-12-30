"""Focused regression: Electron engine imports even when tkinter is absent.

Prevents a packaged EXE from crashing with ``No module named tkinter``
through a display-only PIL.ImageTk dependency.
"""
import subprocess
import sys
import unittest


class NoTkBridgeTests(unittest.TestCase):
    def test_import_bridge_without_tkinter(self):
        code = '''
import builtins,sys
original = builtins.__import__
def guard(name, *args, **kwargs):
    if name == 'tkinter' or name.startswith('tkinter.') or name == 'PIL.ImageTk' or name.startswith('PIL.ImageTk.'):
        raise ImportError('Display-only dependency forbidden in bridge: '+name)
    return original(name,*args,**kwargs)
builtins.__import__ = guard
import electron_bridge
assert 'tkinter' not in sys.modules
assert 'PIL.ImageTk' not in sys.modules
print('bridge-import-ok')
'''
        result=subprocess.run([sys.executable,'-c',code],capture_output=True,text=True,timeout=18)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('bridge-import-ok',result.stdout)


if __name__ == '__main__':
    unittest.main()
