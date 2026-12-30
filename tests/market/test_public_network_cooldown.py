import unittest

import core


class PublicNetworkCooldownTests(unittest.TestCase):
    def test_isolated_disconnect_does_not_block_independent_market_reads(self):
        cooldown = core._PublicNetworkCooldown()
        cooldown.failed(100)
        self.assertEqual(cooldown.remaining(101), 0)
        cooldown.succeeded()
        cooldown.failed(102)
        self.assertEqual(cooldown.remaining(103), 0)
        cooldown.failed(200)
        self.assertEqual(cooldown.remaining(201), 0)

    def test_repeated_disconnects_pause_the_queue_and_allow_recovery(self):
        cooldown = core._PublicNetworkCooldown()
        cooldown.failed(100)
        cooldown.failed(101)
        self.assertEqual(cooldown.remaining(101), 15)
        self.assertEqual(cooldown.remaining(115.5), 1)
        self.assertEqual(cooldown.remaining(116), 0)
        cooldown.failed(117)
        self.assertEqual(cooldown.remaining(117), 15)
        cooldown.succeeded()
        self.assertEqual(cooldown.remaining(118), 0)
