"""Activity/status and WFM-only whisper regression tests."""
import tempfile
import unittest
from pathlib import Path

from activity import ChatLogTail, parse_chat_tab, parse_wfm_whisper, desired_market_status


def wfm(name='Buyer', item='Mesa Prime Blueprint', price=20):
    return (f'1234.567 Chat [Info]: @From {name} : Hi! I want to buy: '
            f'[{item}] for {price} platinum. (warframe.market)\n')


class ChatWatcherTests(unittest.TestCase):
    def test_tab_parses_but_never_notifies(self):
        self.assertEqual(parse_chat_tab('1743.266 Script [Info]: ChatRedux::AddTab: Adding tab with channel name: FBuyer_123 to index 6'), 'Buyer_123')
        with tempfile.TemporaryDirectory() as td:
            log=Path(td)/'EE.log'; log.write_bytes(b'')
            clock=[100.]
            t=ChatLogTail(log, now=lambda:clock[0]); t.check()
            with log.open('a') as f:f.write('ChatRedux::AddTab: Adding tab with channel name: FBuyer to index 6\n')
            self.assertEqual(t.check(), [])
            clock[0]+=20
            self.assertEqual(t.check(), [])

    def test_market_incoming_detected(self):
        with tempfile.TemporaryDirectory() as td:
            log=Path(td)/'EE.log'; log.write_bytes(b'')
            t=ChatLogTail(log); t.check()
            with log.open('a') as f: f.write(wfm('Buyer_123'))
            result=t.check()
            self.assertEqual(len(result),1)
            self.assertEqual((result[0].sender,result[0].item,result[0].price),
                             ('Buyer_123','Mesa Prime Blueprint',20))
            self.assertEqual(t.check(),[])

    def test_truncation_skips_replay(self):
        with tempfile.TemporaryDirectory() as td:
            log = Path(td) / 'EE.log'; log.write_text('z'*1000)
            t = ChatLogTail(log); t.check()
            log.write_text(wfm('Old'),encoding='utf-8')
            self.assertEqual(t.check(), [])


class StatusTests(unittest.TestCase):
    def test_advice(self):
        self.assertEqual(desired_market_status(True, 50), 'ingame')
        self.assertEqual(desired_market_status(True, 601), 'invisible')
        self.assertEqual(desired_market_status(False, 2), 'invisible')
        self.assertEqual(desired_market_status(None, 2), 'unknown')
        self.assertEqual(desired_market_status(True, None), 'unknown')

if __name__ == '__main__':
    unittest.main()
