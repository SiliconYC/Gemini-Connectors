"""在同一次打开剪贴板期间设置隐私标记和文本，防止系统先收录明文。"""

import ctypes
import time
from collections.abc import Iterator
from contextlib import contextmanager
from ctypes import wintypes

from .paths import SetupError

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 2


class Clipboard:
    def __init__(self, hwnd: int):
        self.hwnd = hwnd
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.mem = ctypes.WinDLL("kernel32", use_last_error=True)
        self.user.OpenClipboard.argtypes = [wintypes.HWND]
        self.user.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
        self.user.SetClipboardData.restype = wintypes.HANDLE
        self.user.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
        self.user.GetClipboardSequenceNumber.restype = wintypes.DWORD
        self.mem.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        self.mem.GlobalAlloc.restype = wintypes.HANDLE
        self.mem.GlobalLock.argtypes = [wintypes.HANDLE]
        self.mem.GlobalLock.restype = ctypes.c_void_p
        self.mem.GlobalUnlock.argtypes = [wintypes.HANDLE]
        self.mem.GlobalFree.argtypes = [wintypes.HANDLE]
        self.mem.GlobalFree.restype = wintypes.HANDLE

    @contextmanager
    def opened(self) -> Iterator[None]:
        for _ in range(25):
            if self.user.OpenClipboard(self.hwnd):
                try:
                    yield
                finally:
                    self.user.CloseClipboard()
                return
            time.sleep(0.04)
        raise SetupError("剪贴板被其他程序占用，请检查并手动清除残留内容。")

    def set_data(self, kind: int, value: bytes) -> None:
        handle = self.mem.GlobalAlloc(GMEM_MOVEABLE, len(value))
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            ptr = self.mem.GlobalLock(handle)
            if not ptr:
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                ctypes.memmove(ptr, value, len(value))
            finally:
                self.mem.GlobalUnlock(handle)
            if not self.user.SetClipboardData(kind, handle):
                raise ctypes.WinError(ctypes.get_last_error())
        except BaseException:
            self.mem.GlobalFree(handle)
            raise
        # 写入成功后内存归系统所有。

    @contextmanager
    def hold(self, text: str) -> Iterator[None]:
        with self.opened():
            if not self.user.EmptyClipboard():
                raise SetupError("无法清除旧剪贴板内容。")
            for name in ("CanIncludeInClipboardHistory", "CanUploadToCloudClipboard"):
                kind = self.user.RegisterClipboardFormatW(name)
                if not kind:
                    raise SetupError("无法设置 Windows 剪贴板隐私标记。")
                self.set_data(kind, bytes(4))
            self.set_data(CF_UNICODETEXT, (text + "\0").encode("utf-16-le"))
            stamp = self.user.GetClipboardSequenceNumber()
        try:
            yield
        finally:
            with self.opened():
                if (
                    self.user.GetClipboardSequenceNumber() == stamp
                    and not self.user.EmptyClipboard()
                ):
                    raise SetupError("请手动清除剪贴板中的私密内容。")
