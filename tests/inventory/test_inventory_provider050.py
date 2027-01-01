"""Integration-free tests for helper acquisition, secure cleanup, shape and UI."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
import inventory_provider as provider


def full_root():
    return {
        'PlayerLevel':14,'RegularCredits':20000,'LastInventorySync':{'$oid':'66a9f832aaaaaa0000000000'},
        'Suits':[{'ItemType':'/Lotus/Powersuits/Test'}],
        'MiscItems':[{'ItemType':'/Lotus/Types/Items/MiscItems/Test','ItemCount':12}],
        'Recipes':[], 'RawUpgrades':[], 'Upgrades': [],
    }


class Provider050Tests(unittest.TestCase):
    def test_full_inventory_with_ownership(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'inventory.json'
            p.write_text(json.dumps(full_root()),encoding='utf-8')
            sn=provider.load_inventory_file(p)
        self.assertTrue(sn.verified_for_trading)
        self.assertEqual(sn.mastery_rank,14)
        self.assertEqual(sn.items[0].quantity,12)

    def test_missing_mods_requires_preview_only(self):
        root=full_root()
        del root['Upgrades']
        root['Recipes']=[{'ItemType':'/Lotus/Types/Recipes/Test','ItemCount':1}]
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'inventory.json'
            p.write_text(json.dumps(root))
            sn=provider.load_inventory_file(p)
        self.assertFalse(sn.verified_for_trading)

    def test_account_payload_wrapper(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'inventory.json'
            p.write_text(json.dumps({'InventoryJson':json.dumps(full_root())}))
            sn=provider.load_inventory_file(p)
        self.assertTrue(sn.verified_for_trading)

    def test_rejects_unverified_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'inventory.json'
            p.write_text('{"inventoryChanges": [], "token":"secret"}')
            with self.assertRaises(provider.InventorySourceError) as caught:
                provider.load_inventory_file(p)
        self.assertNotIn('secret',str(caught.exception))

    def test_invalid_json_doesnt_echo_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'inventory.json'
            p.write_text('{"token":"PRIVATE",')
            with self.assertRaises(provider.InventorySourceError) as caught:
                provider.load_inventory_file(p)
        self.assertNotIn('PRIVATE',str(caught.exception))

    def test_helper_uses_isolated_directory_and_never_captures_stdout(self):
        class Process:
            def __init__(self): self.pid=12; self.alive=True
            def poll(self): return None if self.alive else 0
            def terminate(self): self.alive=False
            def wait(self,timeout=None): return 0
        fake=Process()
        with tempfile.TemporaryDirectory() as tmp:
            exe=Path(tmp)/'warframe-api-helper.exe'
            exe.write_bytes(b'MZ\0')
            def launch(args,**kwargs):
                self.assertEqual(kwargs['stdout'], provider.subprocess.DEVNULL)
                self.assertEqual(kwargs['stderr'], provider.subprocess.DEVNULL)
                self.assertEqual(kwargs['stdin'], provider.subprocess.DEVNULL)
                self.assertNotEqual(Path(kwargs['cwd']),exe.parent)
                (Path(kwargs['cwd'])/'inventory.json').write_text(json.dumps(full_root()))
                (Path(kwargs['cwd'])/'lastData.dat').write_bytes(b'PRIVATE')
                return fake
            with patch.object(provider,'HELPER_DIGEST',provider.hashlib.sha256(exe.read_bytes()).hexdigest()), patch.object(provider.sys,'platform','win32'), patch.object(provider.subprocess,'Popen',side_effect=launch):
                snap=provider.acquire_with_helper(exe)
        self.assertTrue(snap.verified_for_trading)
        self.assertFalse(fake.alive)

    def test_unknown_binary_cannot_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe=Path(tmp)/provider.HELPER_FILENAME
            exe.write_bytes(b'MZ'+bytes(25000))
            with patch.object(provider.sys,'platform','win32'), patch.object(provider.subprocess,'Popen') as launch:
                with self.assertRaisesRegex(provider.InventorySourceError, 'Импортируй JSON'):
                    provider.acquire_with_helper(exe)
                launch.assert_not_called()

    def test_equipped_instance_is_not_sellable(self):
        root=full_root()
        uid="aaaaaaaaaaaaaaaaaaaaaaaa"
        root["Upgrades"]=[{"ItemId":{"$oid":uid},"ItemType":"/Lotus/Upgrades/Mods/Test", "ItemCount":1}]
        root["Suits"][0]["Configs"]=[{"Upgrades":[{"$oid":uid}]}]
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"inventory.json"
            p.write_text(json.dumps(root))
            sn=provider.load_inventory_file(p)
        mod=next(it for it in sn.items if it.source=="Upgrades")
        self.assertEqual(mod.quantity,0)
        self.assertEqual(mod.equipped_quantity,1)

    def test_zero_quantity_not_promoted_to_one(self):
        root=full_root()
        root["MiscItems"][0]["ItemCount"]=0
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"inventory.json"
            p.write_text(json.dumps(root))
            sn=provider.load_inventory_file(p)
        self.assertEqual(len(sn.items),0)

    def test_official_download_stays_in_local_tools(self):
        class Response:
            def __init__(self): self.data=b'MZ'+b'x'*25000;self.read_calls=0
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def geturl(self): return 'https://release-assets.githubusercontent.com/test'
            def read(self,n):
                self.read_calls += 1
                if self.read_calls == 1: return self.data
                return b''
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(provider,'HELPER_DIGEST',provider.hashlib.sha256(Response().data).hexdigest()), patch.object(provider.urllib.request, 'urlopen', return_value=Response()):
                exe=provider.install_official_helper(Path(tmp)/'tools')
            self.assertEqual(exe.name,'warframe-api-helper.exe')
            self.assertEqual(exe.read_bytes()[:2],b'MZ')
            self.assertFalse(exe.with_name(exe.name+'.download').exists())

    def test_untrusted_redirect_cannot_install_executable(self):
        class Response:
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def geturl(self): return 'http://attacker.example/asset.exe'
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(provider.urllib.request,'urlopen',return_value=Response()):
                with self.assertRaises(provider.InventorySourceError):
                    provider.install_official_helper(tmp)
            self.assertFalse((Path(tmp)/'warframe-api-helper.exe').exists())

    def test_no_embedded_memory_scanner(self):
        src=(Path(__file__).resolve().parents[2] / 'electron_bridge.py').read_text(encoding='utf8')
        self.assertNotIn('scan_process_memory',src)
        self.assertNotIn('memory_inventory',src)
        self.assertNotIn('askyesno(\'Снимок памяти',src)


if __name__=='__main__': unittest.main()
