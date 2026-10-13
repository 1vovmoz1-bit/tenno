"""Offline regression coverage for installed-app worldstate diagnostics."""
import io
import json
import tempfile
import urllib.error
import unittest
from pathlib import Path
from unittest.mock import patch

import worldstate_diagnostics as diag
from world_events import fetch_worldstate

class Response(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self,*args): self.close()

class DiagnosticsTests(unittest.TestCase):
    def test_http_404_field_failures_and_missing_deadlines_are_logged(self):
        now=1234567890.0
        def opener(request,timeout):
            endpoint=request.full_url.rsplit('/',1)[-1]
            if endpoint=='pc':
                return Response(json.dumps({'earthCycle':{'isDay':True,'expiry':now+900},
                                            'cetusCycle':{'isDay':False,'expiry':None}}).encode())
            raise urllib.error.HTTPError(request.full_url,404,'NOT FOUND',None,None)
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(diag,'WORLDSTATE_LOG',Path(folder)/'worldstate.txt'):
                cycles,_=fetch_worldstate(opener=opener,now=now,refresh_expired=True)
                text=diag.WORLDSTATE_LOG.read_text(encoding='utf-8')
        self.assertEqual(len(cycles),2)
        for value in ['http_status=404','field=cetusCycle','field=vallisCycle',
                      'repair_result','cycle_result','result=unavailable','fetch_summary']:
            self.assertIn(value,text)
        self.assertNotIn('https://',text)

    def test_logging_cannot_include_raw_secret_bodies_or_headers(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(diag,'WORLDSTATE_LOG',Path(folder)/'worldstate.txt'):
                diag.log_world('check', token='SENSITIVE123', cookie='session',
                               reason='missing', endpoint='root',
                               error_type='HTTPError', payload='SENSITIVE987')
                text=diag.WORLDSTATE_LOG.read_text(encoding='utf-8')
        self.assertIn('reason=missing',text)
        self.assertNotIn('SENSITIVE',text)
        self.assertNotIn('cookie=',text)

    def test_datetime_has_only_one_utc_designator(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(diag,'WORLDSTATE_LOG',Path(folder)/'worldstate.txt'):
                diag.log_world('test')
                text=diag.WORLDSTATE_LOG.read_text(encoding='utf-8')
        self.assertRegex(text,r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ \| test')
        self.assertNotIn('+00:00Z',text)

if __name__=='__main__':unittest.main()
