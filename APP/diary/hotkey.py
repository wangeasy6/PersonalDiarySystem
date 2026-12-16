from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from typing import Callable

from PySide6.QtCore import QAbstractNativeEventFilter, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QApplication

DEFAULT_WAKE_SHORTCUT = "Ctrl+Shift+D"
WM_HOTKEY = 0x0312
HOTKEY_ID = 0xA731

_MODIFIERS = {
    Qt.KeyboardModifier.ShiftModifier: 0x0004,
    Qt.KeyboardModifier.ControlModifier: 0x0002,
    Qt.KeyboardModifier.AltModifier: 0x0001,
    Qt.KeyboardModifier.MetaModifier: 0x0008,
}

_SPECIAL_KEYS = {
    Qt.Key.Key_Backspace: 0x08,
    Qt.Key.Key_Tab: 0x09,
    Qt.Key.Key_Return: 0x0D,
    Qt.Key.Key_Enter: 0x0D,
    Qt.Key.Key_Escape: 0x1B,
    Qt.Key.Key_Space: 0x20,
    Qt.Key.Key_PageUp: 0x21,
    Qt.Key.Key_PageDown: 0x22,
    Qt.Key.Key_End: 0x23,
    Qt.Key.Key_Home: 0x24,
    Qt.Key.Key_Left: 0x25,
    Qt.Key.Key_Up: 0x26,
    Qt.Key.Key_Right: 0x27,
    Qt.Key.Key_Down: 0x28,
    Qt.Key.Key_Insert: 0x2D,
    Qt.Key.Key_Delete: 0x2E,
}


def parse_global_hotkey(shortcut: str | QKeySequence) -> tuple[str, int, int]:
    sequence = (
        shortcut
        if isinstance(shortcut, QKeySequence)
        else QKeySequence(shortcut, QKeySequence.SequenceFormat.PortableText)
    )
    if sequence.count() != 1:
        raise ValueError("快捷键必须由一个按键组合构成")

    combination = sequence[0]
    key = int(combination.key())
    modifiers = combination.keyboardModifiers()
    modifier_flags = 0
    for modifier, flag in _MODIFIERS.items():
        if modifiers & modifier:
            modifier_flags |= flag
    if modifier_flags == 0:
        raise ValueError("全局快捷键必须包含 Shift、Ctrl、Alt 或 Win 修饰键")

    if int(Qt.Key.Key_A) <= key <= int(Qt.Key.Key_Z):
        virtual_key = key
    elif int(Qt.Key.Key_0) <= key <= int(Qt.Key.Key_9):
        virtual_key = key
    elif int(Qt.Key.Key_F1) <= key <= int(Qt.Key.Key_F24):
        virtual_key = 0x70 + key - int(Qt.Key.Key_F1)
    else:
        virtual_key = next(
            (value for qt_key, value in _SPECIAL_KEYS.items() if int(qt_key) == key),
            None,
        )
        if virtual_key is None:
            raise ValueError("该按键暂不支持，请选择字母、数字、功能键或常用导航键")

    portable_text = sequence.toString(QKeySequence.SequenceFormat.PortableText)
    return portable_text, virtual_key, modifier_flags


class GlobalHotkeyManager(QAbstractNativeEventFilter):
    def __init__(self, app: QApplication, callback: Callable[[], None]):
        super().__init__()
        if sys.platform != "win32":
            raise OSError("全局唤醒快捷键仅支持 Windows")
        self._app = app
        self._callback = callback
        self._registered = False
        self._shortcut: str | None = None
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._user32.RegisterHotKey.argtypes = (
            wintypes.HWND,
            ctypes.c_int,
            wintypes.UINT,
            wintypes.UINT,
        )
        self._user32.RegisterHotKey.restype = wintypes.BOOL
        self._user32.UnregisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int)
        self._user32.UnregisterHotKey.restype = wintypes.BOOL
        self._app.installNativeEventFilter(self)

    @property
    def shortcut(self) -> str | None:
        return self._shortcut

    def set_shortcut(self, shortcut: str | QKeySequence) -> str:
        canonical, virtual_key, modifier_flags = parse_global_hotkey(shortcut)
        previous_shortcut = self._shortcut
        was_registered = self._registered
        if was_registered:
            self._unregister()
        try:
            self._register(modifier_flags, virtual_key)
        except OSError as error:
            if was_registered and previous_shortcut is not None:
                try:
                    _, previous_key, previous_modifiers = parse_global_hotkey(
                        previous_shortcut
                    )
                    self._register(previous_modifiers, previous_key)
                except OSError as restore_error:
                    raise RuntimeError(
                        f"{error}；恢复原快捷键失败：{restore_error}"
                    ) from restore_error
            raise
        self._shortcut = canonical
        return canonical

    def _register(self, modifiers: int, virtual_key: int) -> None:
        ctypes.set_last_error(0)
        if not self._user32.RegisterHotKey(
            None, HOTKEY_ID, modifiers | 0x4000, virtual_key
        ):
            error = ctypes.get_last_error()
            raise OSError(error, "注册全局快捷键失败，快捷键可能已被其他程序占用")
        self._registered = True

    def _unregister(self) -> None:
        ctypes.set_last_error(0)
        if not self._user32.UnregisterHotKey(None, HOTKEY_ID):
            error = ctypes.get_last_error()
            raise OSError(error, "注销当前全局快捷键失败")
        self._registered = False

    def clear(self) -> None:
        if self._registered:
            self._unregister()
        self._shortcut = None

    def nativeEventFilter(self, event_type, message):
        if event_type in (b"windows_dispatcher_MSG", b"windows_generic_MSG"):
            native_message = wintypes.MSG.from_address(int(message))
            if (
                self._registered
                and native_message.message == WM_HOTKEY
                and native_message.wParam == HOTKEY_ID
            ):
                self._callback()
                return True, 0
        return False, 0

    def close(self) -> None:
        try:
            if self._registered:
                self._unregister()
        finally:
            self._app.removeNativeEventFilter(self)
