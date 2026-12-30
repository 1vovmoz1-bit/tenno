import unittest
from types import SimpleNamespace
from unittest.mock import patch
from market_analysis import evaluate, historical_reference, _weighted_median, draft_warning, fetch_history


def item(*,requiem=False,charges=None,rank=None,max_rank=None):
    ref='/Lotus/Upgrades/Mods/Immortal/ImmortalOneMod' if requiem else '/Lotus/TestItem'
    return SimpleNamespace(slug='jahu_requiem_mod' if requiem else 'test_item',
                           game_ref=ref,charges=charges,rank=rank,max_rank=max_rank)


def order(p,typ='sell',charges=None,rank=None,pt=1,user='user',top=True):
    ret={'platinum':p,'perTrade':pt,'type':typ,'quantity':1,
         'user':{'ingameName':user,'status':'online'}, 'visible':True}
    if charges is not None:ret['charges']=charges
    if rank is not None:ret['rank']=rank
    if top:ret['_top_online_verified']=True
    return ret


def history(rows,period='48hours'):
    return {'payload':{'statistics_closed':{period:rows}}}

class MarketSignalsTests(unittest.TestCase):
    def test_single_deep_discount_wont_anchor_recommended_sale(self):
        prices=[order(p,user=str(i)) for i,p in enumerate([8,15,16,16,17])]
        signal=evaluate(item(), prices, now=1_000)
        self.assertTrue(signal.suspected_dump)
        self.assertEqual(signal.suggested_price,15)
        self.assertEqual(signal.cheapest,8)
        self.assertEqual(signal.sell_count,5)
        self.assertIn('демпинг',signal.warning.lower())

    def test_normal_market_lowest_remains_anchor(self):
        prices=[order(p) for p in [10,11,12,13,14]]
        signal=evaluate(item(),prices,now=100)
        self.assertFalse(signal.suspected_dump)
        self.assertEqual(signal.suggested_price,10)

    def test_sparse_listings_are_not_automatically_dumping(self):
        signal=evaluate(item(),[order(5),order(15),order(17)],now=100)
        self.assertFalse(signal.suspected_dump)
        self.assertEqual(signal.suggested_price,5)

    def test_requiem_charges_separate(self):
        it=item(requiem=True,charges=3)
        prices=[order(p,charges=3) for p in [8,15,16,17,18]]+[order(1,charges=1)]
        insight=evaluate(it,prices,now=100)
        self.assertEqual(insight.sell_count,5)
        self.assertTrue(insight.suspected_dump)
        self.assertIsNone(insight.historical_median)

    def test_rank_filter(self):
        it=item(rank=0,max_rank=5)
        signal=evaluate(it,[order(5,rank=5),order(16,rank=0)],now=100)
        self.assertEqual(signal.cheapest,16)

    def test_history_weighted_median_of_closed_order_medians(self):
        it=item()
        sample=history([{'median':20,'volume':10},{'median':40,'volume':2},
                        {'median':22,'volume':10}])
        med,vol,hours,note=historical_reference(sample,it)
        self.assertEqual((med,vol,hours),(22,22,48))
        self.assertIn('закрытых',note)

    def test_no_requiem_history_without_proven_charges(self):
        it=item(requiem=True,charges=3)
        sample=history([{'median':4,'volume':9},{'median':5,'volume':11}])
        self.assertIsNone(historical_reference(sample,it)[0])
        self.assertEqual(historical_reference(sample,it)[1],0)

    def test_exact_requiem_history_accepted(self):
        it=item(requiem=True,charges=3)
        sample=history([{'median':19,'volume':11,'charges':3},
                        {'median':4,'volume':20,'charges':1},
                        {'median':20,'volume':9,'charges':3}])
        self.assertEqual(historical_reference(sample,it)[0],19)

    def test_rank_history_excludes_others(self):
        it=item(rank=0,max_rank=5)
        sample=history([{'median':14,'volume':8,'mod_rank':0},
                        {'median':15,'volume':9,'mod_rank':0},
                        {'median':60,'volume':22,'mod_rank':5}])
        self.assertEqual(historical_reference(sample,it)[0],15)

    def test_comparison_to_closings_warns_before_approval(self):
        it=item()
        prices=[order(22),order(23),order(24),order(25)]
        sample=history([{'median':40,'volume':10},{'median':44,'volume':10}])
        signal=evaluate(it,prices,sample,now=100)
        draft=SimpleNamespace(name='Item',platinum=25)
        self.assertIn('ниже ориентира',draft_warning(draft,signal,now=100))
        self.assertIn('нет свежей аналитики',draft_warning(draft,signal,now=100+3600))

    def test_fetch_history_uses_public_v1_stats(self):
        with patch('market_analysis.request_json',return_value={'payload':{}}) as fake:
            self.assertEqual(fetch_history(item()),{'payload':{}})
            fake.assert_called_once_with('https://api.warframe.market/v1/items/test_item/statistics')

    def test_empty_market(self):
        signal=evaluate(item(),[],now=100)
        self.assertEqual(signal.sell_count,0)
        self.assertIsNone(signal.suggested_price)
        self.assertFalse(signal.suspected_dump)

if __name__=='__main__': unittest.main()
