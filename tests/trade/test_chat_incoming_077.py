"""FrameForge-style WFM signed-trade notification tests (not tab notifications)."""
import tempfile
import unittest
from pathlib import Path
from activity import ChatLogTail, parse_wfm_whisper


def wfm(player='Buyer', item='Requiem Mod', price=10):
    return (f'123.4 Chat [Info]: @From {player} : Hi! I want to buy: '
            f'"{item}" for {price} platinum. (warframe.market)\n')


def tab(player):
    return f'123.4 ChatRedux::AddTab: Adding tab with channel name: F{player} to index 6\n'


class Clock:
    def __init__(self): self.t=100.0
    def __call__(self):return self.t
    def step(self,secs):self.t+=secs


class IncomingWhisperTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.log=Path(self.temp.name)/'EE.log';self.log.write_bytes(b'')
        self.clock=Clock();self.watcher=ChatLogTail(self.log,now=self.clock)
        self.assertEqual(self.watcher.check(),[])

    def add(self,*lines):
        with self.log.open('ab') as fh:fh.write(''.join(lines).encode('utf-8'))

    def test_trade_sender_and_price(self):
        parsed=parse_wfm_whisper(wfm('Buyer_123','Mesa Prime Blueprint',20))
        self.assertEqual((parsed.sender,parsed.item,parsed.price),('Buyer_123','Mesa Prime Blueprint',20))

    def test_friend_normal_dm_and_manual_tabs_silent(self):
        self.add(tab('Friend'), '100 Chat [Info]: @From Friend : Привет, пойдём в миссию?\n', tab('Stranger'))
        self.assertEqual(self.watcher.check(), [])
        self.clock.step(4)
        self.assertEqual(self.watcher.check(), [])

    def test_friend_with_wfm_trade_still_notifies(self):
        self.add(wfm('Friend'))
        self.assertEqual([m.sender for m in self.watcher.check(ignored_users=['Friend'])],['Friend'])

    def test_incoming_wfm_with_existing_tab_notifies(self):
        self.add(tab('Buyer'))
        self.assertEqual(self.watcher.check(),[])
        self.add(wfm('Buyer'))
        self.assertEqual([m.sender for m in self.watcher.check()],['Buyer'])

    def test_self_sent_trade_ignored(self):
        self.add('99 Net [Info]: IRC out: PRIVMSG Buyer : Hi! I want to buy: Requiem Mod for 10 platinum. (warframe.market)\n',
                 tab('Buyer'))
        self.assertEqual(self.watcher.check(),[])
        self.clock.step(15)
        self.assertEqual(self.watcher.check(),[])

    def test_signature_without_incoming_sender_ignored(self):
        self.add('123 Chat [Info]: some telemetry (warframe.market)\n',
                 '@To Friend : Hi! I want to buy: foo for 10 platinum. (warframe.market)\n',
                 'IRC out: PRIVMSG Friend : @From Buyer : foo (warframe.market)\n')
        self.assertEqual(self.watcher.check(),[])

    def test_signed_wfm_without_template_still_notifies(self):
        self.add('123 @From Buyer : Bonjour! (warframe.market)\n')
        result=self.watcher.check()
        self.assertEqual([(v.sender,v.item,v.price) for v in result],[('Buyer',None,None)])

    def test_multiple_offers_same_player_different_item(self):
        self.add(wfm('Buyer','Frost Prime Blueprint',10),wfm('Buyer','Mesa Prime Blueprint',20))
        self.assertEqual(len(self.watcher.check()),2)

    def test_identical_immediate_repeats_suppressed_but_later_allowed(self):
        self.add(wfm())
        self.assertEqual(len(self.watcher.check()),1)
        self.add(wfm());self.assertEqual(self.watcher.check(),[])
        self.clock.step(12)
        self.add(wfm());self.assertEqual(len(self.watcher.check()),1)

    def test_disabled_period_not_replayed(self):
        self.add(wfm())
        self.assertEqual(self.watcher.check(enabled=False),[])
        self.assertEqual(self.watcher.check(enabled=True),[])

    def test_new_log_tail_does_not_replay(self):
        self.add(wfm('Old'))
        other=ChatLogTail(self.log,now=self.clock)
        self.assertEqual(other.check(),[])

    def test_partial_line_only_triggers_on_newline(self):
        line=wfm().encode('utf-8')
        with self.log.open('ab') as fh:fh.write(line[:20])
        self.assertEqual(self.watcher.check(),[])
        with self.log.open('ab') as fh:fh.write(line[20:-1])
        self.assertEqual(self.watcher.check(),[])
        with self.log.open('ab') as fh:fh.write(b'\n')
        self.assertEqual(len(self.watcher.check()),1)

    def test_disappearing_log_resets_pending(self):
        self.log.unlink()
        self.assertEqual(self.watcher.check(),[])
        self.log.write_text(wfm('Old'),encoding='utf-8')
        self.assertEqual(self.watcher.check(),[])
        self.add(wfm('New'))
        self.assertEqual([m.sender for m in self.watcher.check()],['New'])

if __name__=='__main__':unittest.main()
