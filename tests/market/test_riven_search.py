import unittest
from unittest.mock import patch
from electron_bridge import Engine


class Listings(unittest.TestCase):
    def test_unavailable_is_not_an_empty_market_or_legacy_request(self):
        engine = Engine.__new__(Engine)
        with patch('core.request_json') as get:
            with self.assertRaisesRegex(ValueError, 'вручную'):
                engine.dispatch('riven_search', dict(slug='torid', weapon='Торид'))
            with self.assertRaisesRegex(ValueError, 'идентификатор'):
                engine.dispatch('riven_search', dict(slug='../me', weapon='Торид'))
            get.assert_not_called()
