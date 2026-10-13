"""Unit tests for the optional WFM status connection (all networking mocked)."""
import unittest
import json
from wfm_presence import WFMStatusClient, normalize_token, WFMStatusError

class TestWFM(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(normalize_token('JWT aa.bb.cc'),'aa.bb.cc')
        self.assertEqual(normalize_token('Bearer x.y.z'),'x.y.z')
        with self.assertRaises(WFMStatusError):normalize_token('a b c')
    def test_bad_api_token(self):
        with self.assertRaises(WFMStatusError):normalize_token('')
        with self.assertRaises(WFMStatusError):normalize_token('a b c')

    def test_wait_for_server_status(self):
        events=[]
        c=WFMStatusClient(lambda *args:events.append(args))
        c._running=True
        self.assertFalse(c.ready)
        self.assertFalse(c.set_status('ingame'))
        c._on_message({'route':'@wfm|cmd/auth/signIn:ok'})
        self.assertFalse(c.ready)
        c._on_message({'route':'@wfm|event/status/set','payload':{'status':'invisible'}})
        self.assertTrue(c.ready)
        self.assertEqual(c.server_status,'invisible')
        self.assertTrue(c.set_status('ingame'))
        self.assertEqual(c._commands.get_nowait(),'ingame')
        self.assertIn(('ready','invisible'),events)
    def test_authoritative_update(self):
        events=[]
        c=WFMStatusClient(lambda *args:events.append(args))
        c._running=True;c._authenticated=True;c._ready=True
        c._on_message({'route':'@wfm|cmd/status/set:ok','payload':{'status':'online'},'id':'someid'})
        self.assertEqual(c.server_status,'online')
        self.assertIn(('confirmed','online'),events)
        c._on_message({'route':'@wfm|event/status/set','payload':{'status':'invisible'}})
        self.assertIn(('confirmed','invisible'),events)
    def test_rejected_update(self):
        events=[]
        c=WFMStatusClient(lambda *args:events.append(args))
        c._on_message({'route':'@wfm|cmd/status/set:error','payload':{},'id':'someid'})
        self.assertTrue(any(e[0]=='error' for e in events))
    def test_auth_error(self):
        c=WFMStatusClient(lambda *args:None)
        with self.assertRaises(WFMStatusError):
            c._on_message({'route':'@wfm|cmd/auth/signIn:error'})
    def test_reject_unsupported_status(self):
        c=WFMStatusClient(lambda *args:None)
        with self.assertRaises(ValueError):c.set_status('offline')
if __name__=='__main__':unittest.main()
