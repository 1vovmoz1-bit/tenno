from unittest import TestCase

from activity import ChatLogTail, MarketWhisper, parse_wfm_whisper
from trade_center import TradeDetector, compatible_order, parse_trade_dialog
from tests.trade import test_trade_desk as desk

DIALOG = ('Dialog::CreateOkCancel - You are offering: Prime Part x 2 '
          'and will receive from Buyer the following: Platinum x 10, title=trade')
SUCCESS = 'The trade was successful'
ORDER = dict(type='sell', quantity=2, platinum=5)


class ConfirmedCards(TestCase):
    load = desk.DeskTests.load

    def test_expired_id_never_selects_another_player(self):
        desk.DeskTests.setUp(self)
        self.engine.desk.receive(MarketWhisper('Other'))
        view = self.engine.desk.view({'id': 'expired', 'order_id': 'mine'})
        self.assertIsNone(view['id'])
        self.assertFalse(view['selected'])
        self.assertTrue(view['reason'])

    def test_incoming_does_not_inherit_tab_or_quoted_sender(self):
        tail = ChatLogTail()
        tail._find_whisper('@From Buyer: hello')
        self.assertIsNone(tail._find_whisper('ChatRedux::AddTab: (warframe.market)'))
        for text in ['IRC in: Region: @From Buyer: hello', '@From Alex: @From Buyer: hello',
                     'ChatRedux::AddTab: @From Buyer: hello']:
            self.assertIsNone(parse_wfm_whisper(text + ' (warframe.market)'))

    def test_cancelled_or_chat_success_is_not_a_trade(self):
        detector = TradeDetector()
        detector.feed(DIALOG)
        self.assertIsNone(detector.feed('@From Friend: ' + SUCCESS))
        self.assertIsNone(detector.feed('[Chat]: ' + SUCCESS))
        self.assertIsNone(detector.feed('The trade was successfully cancelled'))
        detector.feed('The trade was cancelled')
        self.assertIsNone(detector.feed(SUCCESS))
        detector.feed(DIALOG)
        self.assertEqual(detector.feed(SUCCESS).offered, (('Prime Part', 2),))

    def test_mixed_barter_never_matches_an_order(self):
        mixed = parse_trade_dialog(DIALOG.replace('Platinum', 'Extra Part\nPlatinum'))
        self.assertEqual(mixed.received, (('Extra Part', 1),))
        self.assertIsNone(compatible_order(mixed, ORDER, ['Prime Part']))

    def test_lot_and_both_sides(self):
        sale = parse_trade_dialog(DIALOG)
        self.assertEqual(compatible_order(sale, ORDER, ['Prime Part']), 2)
        self.assertIsNone(compatible_order(sale, dict(ORDER, perTrade=0), ['Prime Part']))
        buy = parse_trade_dialog(DIALOG.replace('Prime Part x 2', 'Platinum x 10', 1)
                                 .replace('following: Platinum x 10', 'following: Prime Part x2'))
        self.assertEqual((buy.received, buy.offered_platinum), ((('Prime Part', 2),), 10))
        self.assertEqual(compatible_order(buy, dict(ORDER, type='buy'), ['Prime Part']), 2)
