import copy
import json
import unittest
from unittest.mock import patch

from core import Item
from relic_planner_v2 import build_snapshot


def relic_table(state, rewards):
    return {"tier": "Lith", "code": "C3", "name": "Lith C3", "state": state,
            "available_states": ["Intact", "Radiant"], "rewards": rewards}


class SnapshotTests(unittest.TestCase):
    def test_names_and_aliases_survive_snapshot_in_both_languages(self):
        item = {"category": "relics", "quantity": 2, "name_ru": "Реликвия Лит C3",
                "name_en": "Lith C3 Relic (Intact)", "search_alias": "Моя реликвия"}
        reward = {"slug": "forma_blueprint", "name": "Forma Blueprint", "name_en": "Forma Blueprint",
                  "name_ru": "Чертёж Формы", "search_aliases": ["Схема Формы"], "aliases": ["Forma BP"],
                  "chance": 100}
        table = dict(relic_table("Intact", [reward]), name_ru="Лит C3", search_alias="Избранная реликвия")
        result = build_snapshot(items=[item], contents=[table])
        row = result["tables"][0]["rewards"][0]
        self.assertEqual((row["name"], row["name_ru"], row["name_en"]),
                         ("Чертёж Формы", "Чертёж Формы", "Forma Blueprint"))
        self.assertTrue({"Схема Формы", "Forma BP"}.issubset(row["aliases"]))
        self.assertIn("Избранная реликвия", result["tables"][0]["aliases"])
        self.assertIn("Моя реликвия", result["inventory"][0]["aliases"])
        self.assertEqual(result["inventory"][0]["state"], "Intact")
        only_ru = dict(item, name_en="", name_ru="Реликвия Лит С3 (Нетронутая)")
        self.assertEqual(build_snapshot([only_ru])["inventory"][0]["id"], "Lith C3")

    def test_inventory_uses_actual_ref_and_game_name_and_keeps_each_refinement(self):
        ref = "/Lotus/Types/Game/Projections/T1VoidProjectionCitrinePrimeA"
        intact = Item("key1", "MiscItems", ref + "Bronze", 2, name="Реликвия",
                      game_name="Lith C3 Relic (Intact)", equipped_quantity=8)
        radiant = {"game_ref": ref + "Platinum", "quantity": 1, "name": "Lith C3 Relic"}
        unknown = {"game_ref": ref, "quantity": 4, "name": "Lith C3 Relic (качество не определено)"}
        other = {"game_ref": "/Lotus/Upgrades/Parts/Example", "quantity": 99, "name": "Lith C3 Intact"}
        localized = dict(unknown, quantity=1, name="Lith C3 Сияющая", game_name="Lith C3 Relic")
        items = [intact, radiant, unknown, other, dict(radiant, quantity=3), localized]
        self.assertEqual([{k: row[k] for k in ("id", "state", "quantity")}
                          for row in build_snapshot(items)["inventory"]], [
            {"id": "Lith C3", "state": "Intact", "quantity": 2},
            {"id": "Lith C3", "state": "Radiant", "quantity": 5},
            {"id": "Lith C3", "state": None, "quantity": 4},
        ])

    def test_separate_tables_only_for_explicit_states(self):
        common = {"name": "Чертёж Формы", "name_en": "Forma Blueprint", "slug": "forma_blueprint",
                  "ducats": 0, "chance": 25.33,
                  "market": {"sell": 4, "buy": 2, "checked": 120.5, "status": "stale"}}
        payloads = [relic_table("Intact", [common]), relic_table("Radiant", [dict(common, chance=16.67)])]
        inputs_before = copy.deepcopy(payloads)
        with patch("relic_contents.get_relic_contents", side_effect=AssertionError("unexpected lookup")):
            snapshot = build_snapshot(contents=payloads, traces=0, vaulted={"Lith C3": False},
                                      wanted=["forma_blueprint", "Forma Blueprint", "forma_blueprint"])
        self.assertEqual(payloads, inputs_before)
        self.assertEqual(snapshot["wanted"], ["forma_blueprint"])
        self.assertEqual(snapshot["traces"], 0)
        self.assertEqual([(t["id"], t["state"], t["vaulted"]) for t in snapshot["tables"]],
                         [("Lith C3", "Intact", False), ("Lith C3", "Radiant", False)])
        self.assertEqual(snapshot["tables"][0]["rewards"], [
            {"id": "forma_blueprint", "name": "Чертёж Формы", "name_ru": "Чертёж Формы",
             "name_en": "Forma Blueprint", "aliases": ["Чертёж Формы"], "chance": 25.33, "ducats": 0}])
        self.assertEqual(snapshot["tables"][1]["rewards"][0]["chance"], 16.67)
        self.assertEqual(snapshot["prices"], {"forma_blueprint": {
            "platinum": 4, "source": "Warframe.market · продажа", "checked": 120.5, "stale": True}})
        self.assertEqual(snapshot, json.loads(json.dumps(snapshot, allow_nan=False)))

    def test_unmatched_and_unidentified_rewards_keep_their_slots_and_chances(self):
        rows = [{"name": "Награда", "name_en": "Example", "chance": 0, "market": {"sell": 100}},
                {"name": "Another", "chance": None}, {"chance": 32, "ducats": 5}, None]
        snapshot = build_snapshot(contents=[relic_table("Radiant", rows)])
        table = snapshot["tables"][0]
        self.assertIsNone(table["vaulted"])
        rewards = table["rewards"]
        self.assertEqual([r["chance"] for r in rewards], [0, None, 32, None])
        self.assertEqual(rewards[0]["id"], "drop:example")
        self.assertEqual(rewards[0]["name"], "Награда")
        self.assertIsNone(rewards[0]["ducats"])
        self.assertEqual(rewards[2]["ducats"], 5)
        self.assertEqual(len({r["id"] for r in rewards}), 4)
        self.assertEqual(snapshot["prices"], {})
        self.assertEqual(snapshot, build_snapshot(contents=[relic_table("Radiant", rows)]))

    def test_quotes_keep_most_recent_sell_only_and_preserve_missing_offers(self):
        def row(sell, buy, checked, status):
            return {"sell": sell, "buy": buy, "checked": checked, "status": status}
        reward = {"slug": "some_item", "name": "Предмет", "chance": 100, "market": row(2, 1, 200, "stale")}
        payload = relic_table("Intact", [reward])
        for market, sell, checked, stale in [
            (row(9, 3, 100, "fresh"), 2, 200, True),
            (row(None, 3, 201, "fresh"), None, 201, False),
            (row(0, 3, 200, "fresh"), 0, 200, False),
            (row(None, None, None, "not_cached"), 2, 200, True),
        ]:
            with self.subTest(market=market):
                quote = build_snapshot(contents=[payload], market={"some_item": market}, now=201)["prices"]["some_item"]
                self.assertEqual((quote["platinum"], quote["checked"], quote["stale"]), (sell, checked, stale))

    def test_expiry_uses_checked_and_cache_ttl_without_promoting_explicitly_stale_prices(self):
        quotes = {
            "expired": {"checked": 900, "sell": 12, "status": "fresh"},
            "recent": {"checked": 900.1, "sell": 0},
            "early": {"checked": 999, "sell": 2, "status": "stale"},
            "missing": {"checked": 999, "buy": 7},
        }
        snapshot = build_snapshot(market=quotes, now=1000, price_ttl=100)
        self.assertEqual(snapshot["price_ttl"], 100)
        prices = snapshot["prices"]
        self.assertTrue(prices["expired"]["stale"])
        self.assertFalse(prices["recent"]["stale"])
        self.assertTrue(prices["early"]["stale"])
        self.assertEqual(prices["recent"]["platinum"], 0)
        self.assertIsNone(prices["missing"]["platinum"])
        self.assertEqual(build_snapshot(market=quotes)["price_ttl"], 1200)

    def test_bad_dates_cannot_displace_dated_offers(self):
        valid = {"checked": 999, "sell": 4}
        for checked in [None, 0, True, float("nan"), 1_750_000_000_000, 1000.01]:
            with self.subTest(checked=checked):
                bad = {"checked": checked, "sell": 88, "status": "fresh"}
                quote = build_snapshot(market={"item": bad}, now=1000)["prices"]["item"]
                self.assertNotIn("stale", quote)
                if checked == 1000.01:
                    self.assertTrue(quote["future"])
                else:
                    self.assertIsNone(quote["checked"])
                for embedded, explicit in [(bad, valid), (valid, bad)]:
                    table = relic_table("Intact", [{"slug": "item", "chance": 100, "market": embedded}])
                    result = build_snapshot(contents=[table], market={"item": explicit}, now=1000)
                    self.assertEqual(result["prices"]["item"]["platinum"], 4)

    def test_missing_and_invalid_records_do_not_turn_into_valid_zeros(self):
        items = [{"category": "relics", "name": "Неопознанная реликвия", "quantity": 5},
                 {"category": "relics", "name": "Lith C3", "quantity": True}]
        bad = {"name": "X", "chance": float("nan"), "ducats": -1}
        tables = [relic_table(None, [bad]), relic_table("Exceptional", []), relic_table("Flawless", [bad])]
        snapshot = build_snapshot(items, tables, traces=True, vaulted={"Lith C3": "false"})
        self.assertEqual(snapshot["inventory"], [])
        self.assertIsNone(snapshot["traces"])
        self.assertTrue(snapshot["issues"])
        self.assertEqual(len(snapshot["tables"]), 1)
        table = snapshot["tables"][0]
        self.assertIsNone(table["vaulted"])
        self.assertIsNone(table["rewards"][0]["chance"])
        self.assertIsNone(table["rewards"][0]["ducats"])
        self.assertEqual(build_snapshot(), {"inventory": [], "traces": None, "tables": [], "prices": {}, "wanted": []})


if __name__ == "__main__":
    unittest.main()
