"""Regression: commands allowed by Electron must dispatch to Python correctly.

No WFM session or network required; real dispatch is used with read-only mocks.
"""
import unittest
from unittest.mock import patch
from electron_bridge import Engine


class IpcBridgeContractTests(unittest.TestCase):
    def test_urgent_mod_price_and_translation_reach_python_dispatch(self):
        engine = Engine.__new__(Engine)
        for command, method in (
            ('price_urgent', 'price_urgent'),
            ('mod_localization_item', 'mod_localization_item'),
            ('mod_localization_start', 'mod_localization_start'),
            ('mod_localization_log', 'mod_localization_log'),
            ('prices_start', 'prices_start'),
            ('order_market', 'order_market'),
            ('relic_contents', 'relic_contents'),
        ):
            args = {'key': 'item-id'}
            with self.subTest(command=command), patch.object(Engine, method, return_value={'ok_from': method}) as handler:
                self.assertEqual(engine.dispatch(command, args), {'ok_from': method})
                handler.assert_called_once_with(args)

    def test_unknown_commands_remain_rejected(self):
        engine = Engine.__new__(Engine)
        with self.assertRaisesRegex(ValueError, 'Неизвестная команда'):
            engine.dispatch('__arbitrary_call__', {})


if __name__ == '__main__':
    unittest.main()
