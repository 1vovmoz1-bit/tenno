"""Offline checks for the engine's read-only relic planner source."""
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

import relic_contents
from core import Item
from electron_bridge import Engine
from relic_planner_v2.bridge import relic_snapshot


REF = "/Lotus/Types/Game/Projections/T1VoidProjectionCitrinePrimeA"


def item(suffix, quantity=1):
    return Item("key:" + suffix, "MiscItems", REF + suffix, quantity,
                game_name="Lith C3 Relic", name_ru="Реликвия Лит С3")


def entry(slug, english, russian, ducats):
    return {"id": "public:" + slug, "slug": slug, "ducats": ducats,
            "i18n": {"en": {"name": english}, "ru": {"name": russian}}}


class RelicBridgeTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(relic_contents, "CACHE_DIR", self.directory))
        self.enterContext(patch.object(relic_contents, "urlopen", side_effect=AssertionError("network")))
        self.enterContext(patch("relic_planner_v2.time.time", return_value=1000))
        self.path = self.directory / "Lith_C3.json"
        self.engine = SimpleNamespace(
            lock=threading.RLock(), items=[item("Bronze", 3)], snapshot=SimpleNamespace(void_traces=0),
            catalog=[entry("lex_prime_barrel", "Lex Prime Barrel", "Лекс Прайм: Ствол", 15),
                     entry("ash_prime_systems_blueprint", "Ash Prime Systems Blueprint",
                           "Эш Прайм: Чертёж системы", 100)],
            relic_prices=SimpleNamespace(ttl=100, snapshot=Mock(return_value={"status": "not_cached"})),
            price_cache=SimpleNamespace(get=Mock(return_value=None)),
        )

    def save(self, data):
        self.path.write_text(json.dumps(data), encoding="utf-8")

    def test_revision_and_only_comparable_inventory_events_can_patch_rewards(self):
        self.save({"state": "Intact", "rewards": [{"itemName": "Lex Prime Barrel", "chance": 100}]})
        engine = Engine.__new__(Engine)
        vars(engine).update(vars(self.engine))
        engine.market_by_slug = {row["slug"]: row for row in engine.catalog}
        engine._relic_lock, engine._relic_slugs = threading.RLock(), set()
        slug = "lex_prime_barrel"
        row = Item("reward", "MiscItems", "", 1, slug=slug, market_id="public:" + slug, best_sell=8, price_checked=999)
        engine.items.append(row)
        data = engine.relic_snapshot({})
        version = data["revision"]
        with patch("relic_planner_v2.bridge._cached_tables", side_effect=AssertionError("reloaded")), \
                patch("electron_bridge.send") as send:
            self.assertEqual(engine.relic_snapshot({"known_revision": version}),
                             {"revision": version, "unchanged": True})
            engine._on_relic_price(slug, {"sell": 9, "checked": 1000, "status": "fresh"})
            self.assertEqual(send.call_args.args[0]["relic_revision"], version)
            engine._emit_quote(row)
            self.assertEqual(send.call_args.args[0]["relic_slug"], slug)
            self.assertEqual(send.call_args.args[0]["relic_revision"], version)
            for field, invalid in (("rank", 0), ("charges", 3), ("variant_unhandled", True),
                                   ("price_scope", "visible"), ("sell_per_trade", 2),
                                   ("market_id", ""), ("market_id", "other"), ("slug", "another_part")):
                with self.subTest(field=field), patch.object(row, field, invalid, create=True):
                    engine._emit_quote(row)
                    self.assertNotIn("relic_slug", send.call_args.args[0])
        engine.items = []
        engine._bind_catalog()
        fresh = engine.relic_snapshot({"known_revision": version})
        self.assertGreater(fresh["revision"], version)
        self.assertEqual(fresh["tables"], [])
        self.assertFalse(engine._relic_rewards)

    def test_guide_cache_update_invalidates_planner_only_on_changed_tables(self):
        import io
        engine = Engine.__new__(Engine)
        vars(engine).update(vars(self.engine))
        engine.market_by_slug = {row["slug"]: row for row in engine.catalog}
        before = engine.relic_snapshot({})
        self.assertIn("Lith C3", before["missing"])
        payload = {"tier":"Lith", "relicName":"C3", "rewards":{
            "Intact":[{"itemName":"Lex Prime Barrel", "chance":100}]}}
        with patch("relic_contents.urlopen", return_value=io.BytesIO(json.dumps(payload).encode())), \
                patch("electron_bridge.send") as send:
            engine.item_database({"guide_only":True, "guide_relic":"Lith C3"})
            self.assertEqual(send.call_args.args[0]["event"], "relic_tables_changed")
        newer = engine.relic_snapshot({"known_revision":before["revision"]})
        self.assertGreater(newer["revision"], before["revision"])
        self.assertEqual(newer["tables"][0]["rewards"][0]["id"], "lex_prime_barrel")
        with patch("electron_bridge.send") as send:
            engine.item_database({"guide_only":True, "guide_relic":"Lith C3", "local_only":True})
            send.assert_not_called()
        self.assertTrue(engine.relic_snapshot({"known_revision":newer["revision"]})["unchanged"])

    def test_all_refinements_share_one_cache_read_and_one_quote_per_slug(self):
        self.engine.items.extend([item("Bronze"), item("Silver"), item("Gold"), item("Platinum"), item("")])
        self.engine.snapshot.void_traces = 75
        self.save({"tier": "Lith", "relicName": "C3", "rewards": {
            state: [{"itemName": "Lex Prime Barrel", "chance": 100 - chance},
                    {"itemName": "Ash Prime Systems Blueprint", "chance": chance}]
            for state, chance in zip(relic_contents.STATES, (2, 4, 6, 10))}})
        prices = self.engine.relic_prices.snapshot
        prices.side_effect = [{"sell": 4, "buy": 2, "checked": 900}, {"status": "not_cached"}]
        original = Path.open
        with patch.object(Path, "open", autospec=True, side_effect=original) as opened:
            result = relic_snapshot(self.engine)
            self.assertEqual(opened.call_count, 1)
        self.assertEqual(prices.call_args_list, [call("lex_prime_barrel"), call("ash_prime_systems_blueprint")])
        self.assertEqual(self.engine.price_cache.get.call_count, 2)
        self.assertEqual(result["traces"], 75)
        self.assertEqual(result["missing"], {})
        self.assertIn(result["keys"]["Lith C3"], {"key:Bronze", "key:Silver", "key:Gold", "key:Platinum"})
        self.assertEqual([(i["state"], i["quantity"]) for i in result["inventory"]],
                         [("Intact", 4), ("Exceptional", 1), ("Flawless", 1), ("Radiant", 1), (None, 1)])
        self.assertEqual(result["inventory"][0]["name_ru"], "Лит C3")
        self.assertIn("Реликвия Лит С3", result["inventory"][0]["aliases"])
        self.assertEqual([r["state"] for r in result["tables"]], list(relic_contents.STATES))
        self.assertEqual([r["rewards"][1]["chance"] for r in result["tables"]], [2, 4, 6, 10])
        reward = result["tables"][0]["rewards"][1]
        self.assertEqual((reward["id"], reward["name_ru"], reward["name_en"], reward["ducats"]),
                         ("ash_prime_systems_blueprint", "Эш Прайм: Чертёж системы", "Ash Prime Systems Blueprint", 100))
        self.assertEqual(result["price_ttl"], 100)
        self.assertEqual(result["prices"]["lex_prime_barrel"],
                         {"platinum": 4, "checked": 900, "source": "Warframe.market · продажа", "stale": True})
        self.assertIsNone(result["prices"]["ash_prime_systems_blueprint"]["platinum"])
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)

    def test_missing_corrupt_and_mismatched_caches_keep_stock(self):
        for value in (None, "{", '{"tier":"Neo"}', '{"relicName":"C4","rewards":{"Intact":[{"itemName":"Wrong"}]}}'):
            with self.subTest(data=value):
                if value:
                    self.path.write_text(value, encoding="utf-8")
                result = relic_snapshot(self.engine)
                self.assertEqual(result["traces"], 0)
                self.assertEqual(result["tables"], [])
                self.assertEqual(result["keys"], {"Lith C3": "key:Bronze"})
                self.assertEqual(result["missing"], {"Lith C3": list(relic_contents.STATES)})
        self.engine.items = []
        self.engine.snapshot = None
        empty = relic_snapshot(self.engine)
        self.assertEqual(empty["inventory"], [])
        self.assertIsNone(empty["traces"])
        self.engine.relic_prices.snapshot.assert_not_called()

    def test_partial_legacy_file_does_not_guess_matching_names_or_grades(self):
        self.engine.catalog.append(entry("another_part", "Lex Prime Barrel", "Другое", 45))
        self.save({"state": "Radiant", "rewards": [
            {"itemName": "Lex Prime Barrel", "chance": 90},
            {"itemName": "Ash Prime System Blueprint", "chance": 10}]})
        result = relic_snapshot(self.engine)
        self.assertEqual(result["missing"], {"Lith C3": ["Intact", "Exceptional", "Flawless"]})
        self.assertEqual([r["state"] for r in result["tables"]], ["Radiant"])
        self.assertEqual([r["id"] for r in result["tables"][0]["rewards"]],
                         ["drop:lex prime barrel", "drop:ash prime system blueprint"])
        self.assertEqual(result["prices"], {})

    def test_latest_verified_single_unit_quote_wins_including_no_offer(self):
        self.save({"state": "Intact", "rewards": [{"itemName": "Lex Prime Barrel", "chance": 100}]})
        self.engine.relic_prices.snapshot.return_value = {"sell": 3, "checked": 921}
        cache = self.engine.price_cache.get
        for changes, expected in (({}, 7), ({"sell": None}, None), ({"sell_per_trade": 2}, 3),
                                  ({"scope": "offline"}, 3), ({"timestamp": 900}, 3), ({"timestamp": 1001}, 3)):
            with self.subTest(changes=changes):
                cache.return_value = {"sell": 7, "timestamp": 940, **changes}
                quote = relic_snapshot(self.engine)["prices"]["lex_prime_barrel"]
                self.assertEqual(quote["platinum"], expected)
                self.assertEqual(quote["checked"], 921 if expected == 3 else 940)
        lookup = cache.call_args.args[0]
        self.assertEqual((lookup.slug, lookup.market_id), ("lex_prime_barrel", "public:lex_prime_barrel"))
