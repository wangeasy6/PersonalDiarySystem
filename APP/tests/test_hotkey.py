from __future__ import annotations

import unittest

from diary.hotkey import parse_global_hotkey


class GlobalHotkeyTests(unittest.TestCase):
    def test_parses_default_shift_r_shortcut(self) -> None:
        self.assertEqual(parse_global_hotkey("Ctrl+Shift+D"), ("Ctrl+Shift+D", ord("R"), 0x0004))

    def test_parses_control_alt_function_key(self) -> None:
        self.assertEqual(
            parse_global_hotkey("Ctrl+Alt+F2"),
            ("Ctrl+Alt+F2", 0x71, 0x0003),
        )

    def test_rejects_shortcuts_without_modifier_or_with_multiple_chords(self) -> None:
        with self.assertRaisesRegex(ValueError, "必须包含"):
            parse_global_hotkey("R")
        with self.assertRaisesRegex(ValueError, "一个按键组合"):
            parse_global_hotkey("Ctrl+R, Ctrl+S")


if __name__ == "__main__":
    unittest.main()
