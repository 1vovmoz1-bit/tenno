"""Cross-codepage IPC regression: Cyrillic must survive the packaged transport."""
import io
import json
import sys
import unittest
from unittest.mock import patch

from electron_bridge import send


class TestUnicodeIpc(unittest.TestCase):
    def test_ascii_json_preserves_russian_and_emoji_under_cp1251(self):
        output = io.BytesIO()
        windows_stdout = io.TextIOWrapper(output, encoding='cp1251', write_through=True)
        packet = {'event': 'world', 'name': 'Земля', 'phase': 'Ночь',
                  'other': 'Камбионский дрейф', 'emoji': '☀️', 'note': '"\\'}
        with patch.object(sys, 'stdout', windows_stdout):
            send(packet)
        wire = output.getvalue()
        self.assertTrue(wire.isascii())
        self.assertNotIn(b'?', wire)
        self.assertNotIn('�'.encode(), wire)
        self.assertEqual(json.loads(wire.decode('ascii')), packet)

    def test_ascii_unicode_input_to_python(self):
        packet = {'id': 3, 'command': 'publish', 'args': {'name': 'Долина Сфер'}}
        wire = json.dumps(packet, ensure_ascii=True).encode('ascii')
        self.assertEqual(json.loads(wire.decode('cp1251')), packet)


if __name__ == '__main__':
    unittest.main()
