"""Review regressions at the session command boundary, with the bridge's wire encoding."""
import json
from unittest import TestCase

from tests.sessions_events import test_loot as fixtures


def wire(result):
    return len(json.dumps(dict(id=1, ok=True, data=result), ensure_ascii=True,
                          separators=(',', ':'))) + 1


class Review(TestCase):
    def setUp(self):
        self.f = fixtures.Loot()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def test_4000_openings_are_not_sent_with_aggregates(self):
        f = self.f
        label = 'Вуконг Прайм: Чертёж нейрооптики'
        slots = [dict(fixtures.OWN, name=label, name_ru=label, name_en='Wukong Prime Neuroptics Blueprint',
                      rare_chance=None) for _ in range(4)]
        drops = f.book.data['drops'] = {}
        for i in range(4000):
            key = str(i)
            drops[key] = dict(event_id=key, at=f.now, session_id=f.sid, slots=slots, manual=False,
                              method='Выживание', selected=1, own=0, quantity=1, sold=0, sold_price=0, sales=[])
        result = f.snapshot()
        self.assertLess(wire(result), 8_000_000)
        self.assertNotIn('rewards', result['current'])
        self.assertEqual(result['current']['stats']['count'], 4000)
        self.assertEqual(result['current']['stats']['potential'], 20000)
        seen = []
        for offset in range(0, 4000, 10):
            page = f.call('journal_page', offset=offset, pending_offset=0)
            self.assertLess(wire(page), 8_000_000)
            self.assertEqual(len(page['rewards']), 10)
            seen.extend(r['event_id'] for r in page['rewards'])
        self.assertEqual(seen, list(reversed(drops)))
        for row in drops.values():
            del row['selected']
        self.assertLess(wire(f.snapshot()), 8_000_000)
        page = f.call('journal_page', offset=0, pending_offset=3990)
        self.assertEqual([r['event_id'] for r in page['pending']], seen[-10:])
        for invalid in (-1, True, 2.5):
            with self.assertRaises(ValueError):
                f.call('journal_page', offset=invalid, pending_offset=0)

    def test_old_stock_and_partial_sales_do_not_inflate_rate(self):
        f = self.f
        f.manual('new', 3)
        f.now += 1800
        f.trade('unrelated', 200, name='Другой предмет')
        f.trade('old-stock', 90)
        stats = f.snapshot()['current']['stats']
        self.assertEqual(stats['unsold'], 15)
        self.assertEqual(stats['actual_per_hour'], 0)
        def resolve(origin):
            page = f.call('journal_page', offset=0, pending_offset=0)
            return f.call('attribute', event_id='new', revision=page['rewards'][0]['revision'], origin=origin)
        resolve('stock')
        f.trade('new-sale', 12)
        response = resolve('loot')
        self.assertEqual(response['current']['stats']['actual_per_hour'], 24)
        self.assertEqual(response['current']['stats']['per_hour'], 30)
        self.assertEqual(response['methods'][0]['actual_per_hour'], 24)
        f.trade('other-stock', 30)
        resolve('stock')
        f.reload()
        stats = f.snapshot()['current']['stats']
        self.assertEqual((stats['confirmed_revenue'], stats['unsold']), (12, 10))
        self.assertEqual(f.snapshot()['current']['revenue'], 332)

    def test_mixed_method_minutes_and_stale_attribution(self):
        f = self.f
        f.manual('new', 2)
        f.call('manual', event_id='other', item=fixtures.ALLY, method='Захват', quantity=1)
        f.now += 1200
        f.trade('one', 5)
        revision = f.call('journal_page', offset=0, pending_offset=0)['rewards'][1]['revision']
        f.trade('two', 8)
        with self.assertRaises(ValueError):
            f.call('attribute', event_id='new', revision=revision, origin='loot')
        for method in f.snapshot()['methods']:
            self.assertIsNone(method['actual_per_hour'])


    def test_mixed_old_new_per_exchange_partial_and_replay(self):
        f = self.f
        f.manual('new', 3)
        f.now += 3600
        f.trade('prior-stock', 90)
        f.trade('new-sale', 12)
        def pending():
            return f.call('journal_page', offset=0, pending_offset=0)['rewards'][0]
        row = pending()
        self.assertEqual([(p['sale_id'], p['quantity'], p['payout']) for p in row['pending_sales']],
                         [('prior-stock', 1, 90), ('new-sale', 1, 12)])
        args = dict(event_id='new', revision=row['revision'], origin='stock', sale_id='prior-stock', quantity=0)
        f.call('attribute', **args)
        with self.assertRaises(ValueError):
            f.call('attribute', **args)
        row = pending()
        f.call('attribute', event_id='new', revision=row['revision'], origin='loot', sale_id='new-sale', quantity=1)
        f.trade('mixed-batch', 50, qty=2)
        row = pending()
        self.assertEqual(row['pending_sales'][0]['quantity'], 2)
        f.call('attribute', event_id='new', revision=row['revision'], origin='loot', sale_id='mixed-batch', quantity=1)
        self.assertIsNone(f.trade('mixed-batch', 50, qty=2))
        f.reload()
        row = pending()
        self.assertEqual(row['pending_sales'], [])
        s = f.snapshot()['current']['stats']
        self.assertEqual((s['confirmed_sold'], s['confirmed_revenue'], s['unsold'], s['actual_per_hour']), (2, 37, 5, 37))


    def test_deferred_sale_survives_reserved_capacity_and_restart(self):
        f = self.f
        f.manual('one', 1)
        f.trade('prior-stock', 90)
        f.trade('real-new', 12)
        f.reload()
        row = f.call('journal_page', offset=0, pending_offset=0)['rewards'][0]
        self.assertEqual([p['sale_id'] for p in row['pending_sales']], ['prior-stock'])
        f.call('attribute', event_id='one', revision=row['revision'], origin='stock', sale_id='prior-stock')
        row = f.call('journal_page', offset=0, pending_offset=0)['rewards'][0]
        self.assertEqual([p['sale_id'] for p in row['pending_sales']], ['real-new'])
        f.call('attribute', event_id='one', revision=row['revision'], origin='loot', sale_id='real-new')
        f.reload()
        s = f.snapshot()['current']['stats']
        self.assertEqual((s['confirmed_sold'], s['confirmed_revenue'], s['unsold']), (1, 12, 0))
