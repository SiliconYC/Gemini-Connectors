"""使用替身核验隐私标记，不读取或改写运行测试者的桌面剪贴板。"""

import pytest

from shared.deploy.clipboard_win import CF_UNICODETEXT, Clipboard


@pytest.mark.parametrize("replaced", [False, True])
def test_windows_clipboard_flags_and_cleanup(replaced, monkeypatch):
    class User32:
        stamp = 0
        cleared = 0
        held = False

        def OpenClipboard(self, hwnd):
            assert hwnd == 9 and not self.held
            self.held = True
            return True

        def CloseClipboard(self):
            self.held = False

        def EmptyClipboard(self):
            assert self.held
            self.cleared += 1
            self.stamp += 1
            return True

        def GetClipboardSequenceNumber(self):
            return self.stamp

        def RegisterClipboardFormatW(self, name):
            return {
                "CanIncludeInClipboardHistory": 100,
                "CanUploadToCloudClipboard": 101,
            }[name]

    user = User32()
    app = Clipboard.__new__(Clipboard)
    app.hwnd = 9
    monkeypatch.setattr(app, "user", user, raising=False)
    writes = []

    def write(kind, data):
        assert user.held
        writes.append((kind, data))
        user.stamp += 1

    monkeypatch.setattr(app, "set_data", write)
    with pytest.raises(KeyboardInterrupt), app.hold("sample"):
        assert not user.held
        assert writes == [
            (100, bytes(4)),
            (101, bytes(4)),
            (CF_UNICODETEXT, "sample\0".encode("utf-16-le")),
        ]
        if replaced:
            user.stamp += 1
        raise KeyboardInterrupt
    assert not user.held and user.cleared == (1 if replaced else 2)
