"""Windows API を呼ぶ部分。"""
import ctypes
import os
import subprocess
import threading
from ctypes import wintypes as w

from PIL import Image, ImageGrab

from geometry import Monitor

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
ole32 = ctypes.WinDLL("ole32")

LRESULT = w.LPARAM
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, w.WPARAM, w.LPARAM)
MONITORENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HMONITOR, w.HDC, ctypes.POINTER(w.RECT), w.LPARAM)


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT), ("rcWork", w.RECT),
                ("dwFlags", w.DWORD), ("szDevice", w.WCHAR * 32)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", w.POINT), ("mouseData", w.DWORD), ("flags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class SHFILEOPSTRUCTW(ctypes.Structure):
    if ctypes.sizeof(ctypes.c_void_p) == 4:
        _pack_ = 1
    _fields_ = [("hwnd", w.HWND), ("wFunc", w.UINT), ("pFrom", ctypes.c_void_p),
                ("pTo", ctypes.c_void_p), ("fFlags", ctypes.c_ushort),
                ("fAnyOperationsAborted", w.BOOL), ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", w.LPCWSTR)]


user32.SetWindowsHookExW.restype = w.HHOOK
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, w.HINSTANCE, w.DWORD]
user32.CallNextHookEx.restype = LRESULT
user32.CallNextHookEx.argtypes = [w.HHOOK, ctypes.c_int, w.WPARAM, w.LPARAM]
user32.GetAncestor.restype = w.HWND
user32.GetAncestor.argtypes = [w.HWND, w.UINT]
user32.SetWindowPos.argtypes = [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, w.UINT]
user32.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [w.HWND, ctypes.c_int, w.LONG]
user32.SetForegroundWindow.argtypes = [w.HWND]
user32.GetMonitorInfoW.argtypes = [w.HMONITOR, ctypes.POINTER(MONITORINFOEXW)]
kernel32.GetModuleHandleW.restype = w.HMODULE
kernel32.GetModuleHandleW.argtypes = [w.LPCWSTR]
kernel32.CreateMutexW.restype = w.HANDLE
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, w.BOOL, w.LPCWSTR]


def set_dpi_aware():
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except AttributeError:
        user32.SetProcessDPIAware()


_mutex = None


def already_running():
    global _mutex
    _mutex = kernel32.CreateMutexW(None, False, "Local\\EdgeTrashApp")
    return ctypes.get_last_error() == 183


def monitors():
    found = []

    def cb(handle, _dc, _rect, _data):
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(info)
        if user32.GetMonitorInfoW(handle, ctypes.byref(info)):
            r = info.rcMonitor
            found.append(Monitor(info.szDevice, r.left, r.top, r.right - r.left,
                                 r.bottom - r.top, bool(info.dwFlags & 1)))
        return True

    user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(cb), 0)
    return sorted(found, key=lambda m: m.name)


def cursor():
    p = w.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def _swapped():
    return bool(user32.GetSystemMetrics(23))


def buttons():
    """(主ボタン, 副ボタン) が押されているか。左右入れ替え設定に対応。"""
    a = bool(user32.GetAsyncKeyState(0x01) & 0x8000)
    b = bool(user32.GetAsyncKeyState(0x02) & 0x8000)
    return (b, a) if _swapped() else (a, b)


def _hwnd(win):
    return user32.GetAncestor(win.winfo_id(), 2)


def style_window(win):
    """フォーカスを奪わず、タスクバーに出ない窓にする。"""
    h = _hwnd(win)
    ex = user32.GetWindowLongW(h, -20)
    ex |= 0x08000000 | 0x00000080          # NOACTIVATE | TOOLWINDOW
    user32.SetWindowLongW(h, -20, ex)


def place(win, x, y, width, height):
    """タスクバーより手前に、指定の位置と大きさで置く。"""
    user32.SetWindowPos(_hwnd(win), w.HWND(-1), x, y, width, height, 0x0010)


# ---- 見た目の窓:画素ごとの透明度を持ち、クリックは素通りする ----
class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", w.DWORD), ("biWidth", w.LONG), ("biHeight", w.LONG),
                ("biPlanes", w.WORD), ("biBitCount", w.WORD), ("biCompression", w.DWORD),
                ("biSizeImage", w.DWORD), ("biXPelsPerMeter", w.LONG),
                ("biYPelsPerMeter", w.LONG), ("biClrUsed", w.DWORD), ("biClrImportant", w.DWORD)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("op", ctypes.c_ubyte), ("flags", ctypes.c_ubyte),
                ("alpha", ctypes.c_ubyte), ("format", ctypes.c_ubyte)]


gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
user32.CreateWindowExW.restype = w.HWND
user32.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND,
                                   w.HMENU, w.HINSTANCE, ctypes.c_void_p]
user32.DestroyWindow.argtypes = [w.HWND]
user32.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
user32.GetDC.restype = w.HDC
user32.GetDC.argtypes = [w.HWND]
user32.ReleaseDC.argtypes = [w.HWND, w.HDC]
user32.UpdateLayeredWindow.argtypes = [
    w.HWND, w.HDC, ctypes.POINTER(w.POINT), ctypes.POINTER(w.SIZE), w.HDC,
    ctypes.POINTER(w.POINT), w.COLORREF, ctypes.POINTER(BLENDFUNCTION), w.DWORD]
gdi32.CreateCompatibleDC.restype = w.HDC
gdi32.CreateCompatibleDC.argtypes = [w.HDC]
gdi32.CreateDIBSection.restype = w.HBITMAP
gdi32.CreateDIBSection.argtypes = [w.HDC, ctypes.c_void_p, w.UINT,
                                   ctypes.POINTER(ctypes.c_void_p), w.HANDLE, w.DWORD]
gdi32.SelectObject.restype = w.HGDIOBJ
gdi32.SelectObject.argtypes = [w.HDC, w.HGDIOBJ]
gdi32.DeleteObject.argtypes = [w.HGDIOBJ]
gdi32.DeleteDC.argtypes = [w.HDC]


def create_layer():
    # LAYERED | TRANSPARENT | TOPMOST | TOOLWINDOW | NOACTIVATE
    ex = 0x00080000 | 0x00000020 | 0x00000008 | 0x00000080 | 0x08000000
    h = user32.CreateWindowExW(ex, "STATIC", None, 0x80000000, 0, 0, 1, 1, None, None,
                               kernel32.GetModuleHandleW(None), None)
    if not h:
        raise ctypes.WinError(ctypes.get_last_error())
    return h


def update_layer(hwnd, image, x, y):
    """RGBA画像をそのまま窓の見た目にして表示する。"""
    width, height = image.size
    # 透明度を掛けた値にして、Windowsの並び(B,G,R,A)にする
    r, g, b, a = (Image.frombytes("L", image.size, c.tobytes())
                  for c in image.convert("RGBa").split())
    data = Image.merge("RGBA", (b, g, r, a)).tobytes()
    screen = user32.GetDC(None)
    memory = gdi32.CreateCompatibleDC(screen)
    head = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), width, -height, 1, 32)
    bits = ctypes.c_void_p()
    bitmap = gdi32.CreateDIBSection(screen, ctypes.byref(head), 0, ctypes.byref(bits), None, 0)
    try:
        if not bitmap:
            return
        ctypes.memmove(bits, data, len(data))
        old = gdi32.SelectObject(memory, bitmap)
        user32.UpdateLayeredWindow(
            hwnd, screen, ctypes.byref(w.POINT(x, y)), ctypes.byref(w.SIZE(width, height)),
            memory, ctypes.byref(w.POINT(0, 0)), 0,
            ctypes.byref(BLENDFUNCTION(0, 0, 255, 1)), 2)
        gdi32.SelectObject(memory, old)
        user32.ShowWindow(hwnd, 4)                  # フォーカスを奪わずに表示
        raise_layer(hwnd)
    finally:
        if bitmap:
            gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory)
        user32.ReleaseDC(None, screen)


def raise_layer(hwnd):
    user32.SetWindowPos(hwnd, w.HWND(-1), 0, 0, 0, 0, 0x0013)   # NOSIZE|NOMOVE|NOACTIVATE


def hide_layer(hwnd):
    user32.ShowWindow(hwnd, 0)


def destroy_layer(hwnd):
    user32.DestroyWindow(hwnd)


def capture(rect):
    """帯の後ろの画面を取り込む。メモリ上だけで使う。失敗したら None。"""
    x, y, width, height = rect
    try:
        return ImageGrab.grab(bbox=(x, y, x + width, y + height), all_screens=True)
    except OSError:
        return None


def focus(win):
    user32.SetForegroundWindow(_hwnd(win))


class MouseHook(threading.Thread):
    """帯の上の右クリックだけを受け取る。位置の記録や送信はしない。"""

    def __init__(self, hit_test, on_menu):
        super().__init__(daemon=True)
        self.hit_test = hit_test      # (x, y) -> bool
        self.on_menu = on_menu        # (x, y) -> None
        self.eat_up = False

    def run(self):
        def proc(code, wparam, lparam):
            try:
                if code == 0 and self._handle(wparam, lparam):
                    return 1
            except Exception:
                pass
            return user32.CallNextHookEx(None, code, wparam, lparam)

        self._proc = HOOKPROC(proc)
        user32.SetWindowsHookExW(14, self._proc, kernel32.GetModuleHandleW(None), 0)
        msg = w.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass

    def _handle(self, message, lparam):
        down, up = (0x0201, 0x0202) if _swapped() else (0x0204, 0x0205)
        if message == down:
            x_y = MSLLHOOKSTRUCT.from_address(lparam).pt
            if not self.hit_test(x_y.x, x_y.y):
                self.eat_up = False
                return False
            self.eat_up = True
            if buttons()[0]:
                return False  # ドラッグ中は通して、Windows側で取り消させる
            self.on_menu(x_y.x, x_y.y)
            return True
        if message == up and self.eat_up:
            self.eat_up = False
            return True
        return False


def refusal_reason(path):
    """ごみ箱に入らず消えるおそれがある場所なら、その理由。"""
    if path.startswith("\\\\"):
        return "ネットワーク上の場所"
    root = ctypes.create_unicode_buffer(1024)
    if not kernel32.GetVolumePathNameW(path, root, len(root)):
        return "ドライブを確認できない"
    if os.path.normcase(path.rstrip("\\")) == os.path.normcase(root.value.rstrip("\\")):
        return "ドライブそのもの"
    if kernel32.GetDriveTypeW(root.value) != 3:  # 3 = 内蔵などの固定ドライブ
        return "USBメモリやネットワークドライブ"
    return None


def recycle(paths):
    """ごみ箱へ移す。戻り値は (捨てなかったものの一覧, エラー番号)。"""
    ok, refused = [], []
    for p in paths:
        p = os.path.normpath(p)
        if not os.path.isabs(p) or not os.path.lexists(p):
            continue
        reason = refusal_reason(p)
        if reason:
            refused.append(f"{os.path.basename(p) or p}({reason})")
        else:
            ok.append(p)
    if not ok:
        return refused, 0
    ole32.CoInitializeEx(None, 2)
    try:
        buf = ctypes.create_unicode_buffer("\0".join(ok) + "\0")
        op = SHFILEOPSTRUCTW()
        op.wFunc = 3                             # FO_DELETE
        op.pFrom = ctypes.addressof(buf)
        op.fFlags = 0x0040 | 0x0010 | 0x4000     # ALLOWUNDO | NOCONFIRMATION | WANTNUKEWARNING
        code = shell32.SHFileOperationW(ctypes.byref(op))
    finally:
        ole32.CoUninitialize()
    return refused, code


def empty_recycle_bin():
    """確認画面はWindows標準のものが出る。"""
    ole32.CoInitializeEx(None, 2)
    try:
        shell32.SHEmptyRecycleBinW(None, None, 0)
    finally:
        ole32.CoUninitialize()


def open_recycle_bin():
    subprocess.Popen(["explorer.exe", "shell:RecycleBinFolder"])
