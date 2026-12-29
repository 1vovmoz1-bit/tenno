"""OCR self-test checks: no live WFM or game access."""
import unittest
from unittest.mock import patch


class TestOcrCheck(unittest.TestCase):
    def test_source_probe_reports_missing_model_without_starting_engine(self):
        import electron_bridge
        with patch('electron_bridge.Engine', side_effect=AssertionError('unexpected Engine initialisation')), \
             patch('relic_scanner.verify_ocr_runtime', side_effect=RuntimeError('rus.traineddata missing')), \
             patch('electron_bridge.send') as send:
            self.assertEqual(electron_bridge.check_ocr(), 1)
            self.assertEqual(send.call_args.args[0], {
                'check':'relic_ocr', 'ok':False, 'error':'rus.traineddata missing'})

    def test_self_test_rejects_system_ocr_in_packaged_engine(self):
        import electron_bridge
        with patch.object(electron_bridge.sys, 'frozen', True, create=True), \
             patch('relic_scanner.verify_ocr_runtime', return_value='/system/tesseract.exe'), \
             patch('electron_bridge.send') as send:
            self.assertEqual(electron_bridge.check_ocr(), 1)
            self.assertFalse(send.call_args.args[0]['ok'])


if __name__ == "__main__":
    unittest.main()
