"""Offline desktop integration. No live chat, global shortcuts, or WFM."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import Mock, patch

from activity import ChatLogTail, parse_wfm_whisper
from tests.market import test_market_stock as stock
from trade_desk import return_focus


def signed(text):
    return f'IRC in: Nova_Orion: {text} (warframe.market)\n'


def buy(name='Усиление (ранг 0)', qty=2, price=12):
    return parse_wfm_whisper(signed(f'Хочу купить: {qty}x [{name}] за {price} платины за штуку'))


class DeskTests(TestCase):
    # Exercise the actual planner, reserve book and snapshot policy with its isolated fixture.
    load = stock.MarketStockTests.load
    reserve = stock.MarketStockTests.reserve

    def setUp(self):
        stock.MarketStockTests.setUp(self)
        self.engine.trade = Mock(connected=True)
        self.engine.catalog = [dict(id='item', name_ru='Усиление', name_en='Intensify', aliases=['Power'])]
        self.order = stock.order('mine', 3, rank=0, platinum=12, visible=True)
        self.engine.orders = [self.order]

    def check(self, whisper):
        row = self.engine.desk.receive(whisper)
        return self.engine.dispatch('desk_view', {'id': row['id']})['check']

    def test_sync_and_import_notify_after_accepting_stock(self):
        row = self.engine.desk.receive(buy())
        def available():
            return self.engine.dispatch('desk_view', {'id': row['id']})['check']['available']

        source = self.directory / 'inventory.json'
        source.touch()
        with (patch('electron_bridge.ensure_helper'), patch('electron_bridge.save_last_snapshot'),
              patch.object(self.engine, '_bind_catalog'), patch('electron_bridge.send') as send):
            for command, loader, args in (
                ('sync_helper', 'acquire_with_helper', {'invalidate_only': True}),
                ('import_inventory', 'load_inventory_file', {'path': str(source)}),
            ):
                with self.subTest(command=command):
                    self.load(stock.mod('mod', 3))
                    self.assertEqual(available(), 3)
                    snapshot = deepcopy(self.engine.snapshot)
                    snapshot.items[0].quantity = 1
                    seen = []
                    send.reset_mock()
                    send.side_effect = lambda event: seen.append(available())
                    with patch('electron_bridge.' + loader, return_value=snapshot):
                        self.engine.dispatch(command, args)
                    send.assert_called_once_with({'event': 'inventory_changed', 'observations': True})
                    self.assertEqual(seen, [1])
                    send.reset_mock()
                    with patch('electron_bridge.' + loader, side_effect=ValueError):
                        with self.assertRaises(ValueError):
                            self.engine.dispatch(command, args)
                    send.assert_not_called()

    def test_only_confirmed_craft_reserve_notifies_desk(self):
        ref = '/Lotus/Items/TestPart'
        self.load(stock.mod('part', 3, rank=None, max_rank=None, source='MiscItems', game_ref=ref))
        self.order.pop('rank')
        self.assertEqual(self.check(buy('Усиление'))['available'], 3)
        with patch('electron_bridge.send') as send:
            offer = self.engine.craft_reserve_preview({'needs': {ref: 2}, 'fingerprint': 'snapshot'})
            with self.assertRaises(ValueError):
                self.engine.craft_reserve_confirm({'ticket': offer['ticket']})
            send.assert_not_called()
            self.engine.craft_reserve_confirm({'ticket': offer['ticket'], 'confirmed': True})
            send.assert_called_once_with({'event': 'inventory_changed'})
            self.assertEqual(self.check(buy('Усиление'))['available'], 1)

    def test_manual_reserve_notifies_only_on_change(self):
        self.load(stock.mod('mod', 3))
        with patch('electron_bridge.send') as send:
            self.assertEqual(self.check(buy())['available'], 3)
            self.reserve('mod', manual=2)
            self.reserve('mod', manual=2)
            self.assertEqual(self.check(buy())['available'], 1)
            send.assert_called_once_with({'event': 'inventory_changed'})

    def test_exact_name_rank_own_listing_and_reserves_charged_once(self):
        self.load(stock.mod('mod', 6))
        self.reserve('mod', manual=1)
        hidden = stock.order('reserved', 2, rank=0, visible=False, platinum=13)
        self.engine.orders.extend([hidden, dict(hidden), dict(self.order),
                                   stock.order('buy', 50, type='buy')])
        result = self.check(buy(qty=3))
        self.assertEqual((result['available'], result['order_id']), (3, 'mine'))
        self.assertTrue(self.check(buy('Intensify (R0)'))['matched'])
        self.reserve('mod', manual=1, craft=1)
        self.assertIn('Свободно 2', self.check(buy(qty=3))['reason'])
        self.engine._sales_dirty = True
        result = self.check(buy())
        self.assertIsNone(result['available'])
        self.assertIn('синхронизируй', result['reason'])

    def test_last_listed_copy_and_unknown_stock(self):
        self.load(stock.mod('mod', 1))
        self.order['quantity'] = 1
        self.assertTrue(self.check(buy(qty=1))['matched'])
        self.engine._restored_inventory = True
        self.assertFalse(self.check(buy(qty=1))['matched'])
        self.engine._restored_inventory = False
        self.engine.snapshot.synced_utc = stock.sync_time(-25)
        self.assertFalse(self.check(buy(qty=1))['matched'])

    def test_wrong_side_rank_name_and_ambiguity(self):
        for name in ['Усиление (ранг 1)', 'Усиление', 'Power (R0)', 'Усиление Прайм (R0)']:
            with self.subTest(name=name):
                self.assertFalse(self.check(buy(name))['matched'])
        seller = parse_wfm_whisper(signed('I want to sell: 1x Intensify (R0) for 12 platinum'))
        self.assertIn('продаёт', self.check(seller)['reason'])
        self.engine.orders.append(dict(self.order, id='other'))
        self.assertIn('Несколько', self.check(buy())['reason'])
        self.engine.orders[1].update(itemId='different')
        self.engine.catalog.append(dict(id='different', name_ru='Усиление'))
        self.assertIn('неоднозначно', self.check(buy())['reason'])
        self.engine.orders = [dict(self.order, type='buy')]
        self.assertFalse(self.check(buy())['matched'])

    def test_unit_price_lot_and_quantity_conflicts(self):
        self.order.update(perTrade=2, platinum=24, quantity=4)
        self.assertTrue(self.check(buy())['matched'])
        self.assertIn('Размер лота', self.check(buy(qty=3))['reason'])
        issues = self.check(buy(price=24, qty=6))['reason']
        self.assertIn('24 пл. за 2 шт.', issues)
        self.assertIn('только 4', issues)
        self.order.update(perTrade=False)
        self.assertFalse(self.check(buy())['matched'])

    def test_sender_only_template_and_ambiguous_total(self):
        unknown = parse_wfm_whisper(signed('Bonjour!'))
        self.assertIsNone(unknown.item)
        self.assertFalse(self.check(unknown)['matched'])
        plain = parse_wfm_whisper(signed('I want to buy: Intensify (Rank 0) for 12 platinum'))
        self.assertIsNone(plain.quantity)
        self.assertIn('количество', self.check(plain)['reason'])
        bulk = parse_wfm_whisper(signed('I want to buy: 2x Intensify (R0) for 24 platinum'))
        each = parse_wfm_whisper(signed('I want to buy: 2 [Intensify] (Rank 0) for 12 platinum each'))
        self.assertEqual((each.item, each.quantity, each.price, each.rank), ('Intensify', 2, 12, 0))
        self.assertIsNone(bulk.price)
        self.assertIn('цену за штуку', self.check(bulk)['reason'])
        variant = parse_wfm_whisper(signed('Хочу купить: Фэз (ранг 0) (заряды 3) за 7 платины.'))
        self.assertEqual((variant.item, variant.rank, variant.charges), ('Фэз', 0, 3))

    def test_one_poll_one_notification_and_local_status_only(self):
        log = self.directory / 'EE.log'
        log.write_bytes(b'')
        tail = self.engine.tail = ChatLogTail(log)
        tail.poll()
        line = signed('Хочу купить: 2x Усиление (ранг 0) за 12 платины за шт.')
        raw = (line + line + line.replace('2x', '1x') + line.replace('ранг 0', 'ранг 1')).encode()
        split = raw.index('Х'.encode()) + 1
        log.write_bytes(raw[:split])
        self.assertEqual(tail.poll(), ([], []))
        with log.open('ab') as stream:
            stream.write(raw[split:])
        self.engine.stopping = Mock()
        self.engine.stopping.wait.side_effect = [False, True]
        with patch('electron_bridge.send') as send:
            self.engine._watch_game()
        events = [call.args[0]['event'] for call in send.call_args_list]
        self.assertEqual(events, ['log_health'] + ['wfm_whisper'] * 3)
        rows = self.engine.desk.rows
        self.assertEqual(len(rows), 3)
        self.assertEqual(self.engine.journal.add.call_count, 3)
        self.assertEqual(self.engine.inquiries[-1]['order_id'], 'mine')
        before = deepcopy(self.engine.orders)
        for status in ['done', 'cancelled', 'waiting']:
            self.engine.dispatch('desk_status', dict(id=rows[-1]['id'], status=status))
            self.assertEqual(rows[-1]['status'], status)
            self.assertEqual(rows[0]['status'], 'waiting')
        with self.assertRaises(ValueError):
            self.engine.desk.update({'id': rows[0]['id'], 'status': 'sell'})
        self.assertEqual(self.engine.orders, before)
        self.assertEqual(self.engine.trade.method_calls, [])
        self.assertEqual([call.args[0] for call in self.engine.journal.add.call_args_list], ['inquiry'] * 3)

    def test_focus_restores_only_from_the_desk(self):
        user32 = Mock()
        user32.GetForegroundWindow.return_value = 456
        self.assertFalse(return_focus(user32, 123, 789))
        user32.SetForegroundWindow.assert_not_called()
        self.assertTrue(return_focus(user32, 456, 789))
        user32.SetForegroundWindow.assert_called_once_with(789)
