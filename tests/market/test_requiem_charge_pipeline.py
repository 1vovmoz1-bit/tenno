"""Regression: derive Requiem charges once from Warframe inventory, not popups."""
import time
import unittest
from core import Item, snapshot_from_root, apply_item_detail
from planner import eligible, make_draft
from wfm_trade import order_body, requiem_candidates

REF = '/Lotus/Upgrades/Mods/Immortal/ImmortalOneMod'


def mod(source='Upgrades', rank=1, charges=2, *, index=0):
    return Item(
        key=f'{source}:{REF}:{rank}:{index}', source=source, game_ref=REF,
        quantity=4, rank=rank, charges=charges, market_id=f'wfm-id-{index}',
        slug=f'requiem_test_{index}', name=f'Requiem {index}',
        tradable=None, max_charges=3, max_rank=3,
        best_sell=8, sell_per_trade=1, price_checked=time.time()
    )


class RequiemChargeTests(unittest.TestCase):
    def test_sync_reads_remaining_uses_from_rank(self):
        records = [
            {'ItemType': REF, 'ItemCount': 1,
             'UpgradeFingerprint': '{"lvl":%d}' % rank,
             'ItemId': f'owned-{rank}'} for rank in range(4)
        ]
        records.append({'ItemType': REF, 'ItemCount': 1,
                        'UpgradeFingerprint': '{}', 'ItemId': 'unknown-rank'})
        root = {'MiscItems': [], 'Suits': [],
                'RawUpgrades': [{'ItemType': REF, 'ItemCount': 12}],
                'Upgrades': records}
        snapshot = snapshot_from_root(root)
        raw = [i for i in snapshot.items if i.source == 'RawUpgrades']
        self.assertEqual(len(raw), 1)
        self.assertEqual((raw[0].rank, raw[0].charges, raw[0].quantity), (0, 3, 12))
        used = {i.rank: i.charges for i in snapshot.items if i.source == 'Upgrades'}
        self.assertEqual(used, {0: 3, 1: 2, 2: 1, 3: 0, None: None})

    def test_real_charges_and_rank_are_posted_only_if_market_advertises_support(self):
        for rank in range(4):
            item = mod(rank=rank, charges=3-rank)
            self.assertTrue(eligible(item, manual_check=True)[0])
            draft = make_draft(item, 'snapshot', platinum=8, quantity=2,
                               manual_check=True, manual_price=True)
            body = order_body(draft, item)
            self.assertEqual(body['charges'], 3-rank)
            self.assertEqual(body['rank'], rank)
            self.assertEqual(body['quantity'], 2)
        item = mod(rank=1, charges=2)
        item.max_charges = None
        item.max_rank = None
        draft = make_draft(item, 'snapshot', platinum=8,
                           manual_check=True, manual_price=True)
        self.assertNotIn('charges', order_body(draft, item))
        self.assertNotIn('rank', order_body(draft, item))

    def test_unknown_charges_do_not_become_three_and_do_not_block_manual_button(self):
        item = mod(rank=None, charges=None)
        ok, why = eligible(item, manual_check=True)
        self.assertTrue(ok, why)
        draft = make_draft(item, 'snapshot', platinum=8, manual_check=True, manual_price=True)
        self.assertIsNone(draft.charges)
        self.assertNotIn('charges', order_body(draft, item))
        # If WFM requires a charge count, it can reject the incomplete
        # variant. Do not lie or invent 3/3 just to obtain a success.
        item.variant_unhandled = True  # Real unsupported variant still blocked.
        self.assertFalse(eligible(item, manual_check=True)[0])

    def test_catalog_capability_changes_do_not_silently_discard_requiem(self):
        item = mod(rank=2, charges=1)
        apply_item_detail(item, {'slug': item.slug, 'id': item.market_id,
                                  'maxCharges': 3, 'maxRank': 3, 'tradable': True})
        self.assertFalse(item.variant_unhandled)
        self.assertEqual(item.charges, 1)
        apply_item_detail(item, {'slug': item.slug, 'id': item.market_id,
                                  'subtypes': ['blueprint'], 'maxCharges': 3})
        self.assertTrue(item.variant_unhandled)

    def test_unknown_charges_are_skipped_without_blocking_known_twelve(self):
        items = [mod('RawUpgrades', rank=0, charges=3, index=i) for i in range(12)]
        items.append(mod('Upgrades', rank=None, charges=None, index=12))
        drafted, skipped = requiem_candidates(items, 'snapshot')
        self.assertEqual(len(drafted), 12)
        self.assertEqual(len(skipped), 1)
        self.assertIn('Заряды не удалось', skipped[0][1])
        self.assertTrue(all(d.charges == 3 for d in drafted))

    def test_one_batch_of_twelve_known_charges_needs_no_per_item_prompt(self):
        items = [mod('RawUpgrades', rank=0, charges=3, index=i) for i in range(12)]
        drafted, skipped = requiem_candidates(items, 'snapshot')
        self.assertEqual(len(drafted), 12)
        self.assertEqual(skipped, [])
        self.assertTrue(all(d.charges == 3 and d.is_manual_tradability for d in drafted))


if __name__ == '__main__':
    unittest.main()
