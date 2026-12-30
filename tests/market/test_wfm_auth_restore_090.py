"""Scoped regression: anonymous JWT must not create a user-visible incident."""
import io
import unittest
import urllib.error
from unittest.mock import patch
from wfm_trade import default_request, MarketAuthError


class AuthRestoreTests(unittest.TestCase):
    def test_anonymous_cookie_401_is_expected_and_not_logged(self):
        error = urllib.error.HTTPError('https://api.warframe.market/v2/me', 401, 'Unauthorized', {}, io.BytesIO(b'{}'))
        with patch('wfm_trade.urllib.request.urlopen', side_effect=error), \
             patch('wfm_trade.log_exception') as log:
            with self.assertRaises(MarketAuthError):
                default_request('GET', 'https://api.warframe.market/v2/me', {'Cookie':'JWT=fake-token'})
        log.assert_not_called()


if __name__ == '__main__':
    unittest.main()
