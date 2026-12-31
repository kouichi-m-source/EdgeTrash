"""PCに入っているフォントの一覧。設定に保存するのは名前だけで、ファイルの場所は毎回調べる。"""
import os
import struct
import threading
from collections import namedtuple

from PIL import ImageFont

Face = namedtuple("Face", "key label path index japanese")
_lock = threading.Lock()
_faces = None


def folders():
    windir = os.environ.get("WINDIR", r"C:\Windows")
    local = os.environ.get("LOCALAPPDATA", "")
    return [os.path.join(windir, "Fonts"),
            os.path.join(local, "Microsoft", "Windows", "Fonts"),
            "/usr/share/fonts"]


def registry_files():
    """Windowsに登録されているフォントのうち、上のフォルダの外にあるものも拾う。"""
    try:
        import winreg
    except ImportError:
        return []
    found = []
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts") as key:
                for i in range(winreg.QueryInfoKey(key)[1]):
                    value = winreg.EnumValue(key, i)[1]
                    if isinstance(value, str):
                        found.append(value if os.path.isabs(value)
                                     else os.path.join(folders()[0], value))
        except OSError:
            pass
    return found


def font_files():
    paths = registry_files()
    for folder in folders():
        for base, _dirs, names in os.walk(folder):
            paths += [os.path.join(base, n) for n in names]
    unique = {os.path.normcase(p): p for p in paths
              if p.lower().endswith((".ttf", ".ttc", ".otf"))}
    return sorted(unique.values())


def japanese_name(path, index):
    """フォントファイル内の日本語の名前。なければ None。"""
    try:
        with open(path, "rb") as f:
            start = 0
            if f.read(4) == b"ttcf":
                f.seek(12 + 4 * index)
                start = struct.unpack(">I", f.read(4))[0]
            f.seek(start + 4)
            count = struct.unpack(">H", f.read(2))[0]
            f.seek(start + 12)
            tables = f.read(16 * count)
            for i in range(count):
                tag, _sum, offset, size = struct.unpack_from(">4sIII", tables, 16 * i)
                if tag != b"name":
                    continue
                f.seek(offset)
                data = f.read(min(size, 1_000_000))
                _format, records, strings = struct.unpack_from(">HHH", data)
                for r in range(records):
                    platform, _enc, language, name_id, length, at = struct.unpack_from(
                        ">HHHHHH", data, 6 + 12 * r)
                    if platform == 3 and language == 0x411 and name_id == 1:
                        return data[strings + at:strings + at + length].decode("utf-16-be")
    except (OSError, struct.error, UnicodeError):
        pass
    return None


def has_japanese(f):
    """文字がないと出る代わりの記号(□など)と違う形なら、日本語を持っているとみなす。"""
    missing = bytes(f.getmask("\U0010FFFD"))
    return all(f.getbbox(c) and bytes(f.getmask(c)) != missing for c in "あご箱")


def _scan():
    faces = {}
    for path in font_files():
        for index in range(32):
            try:
                f = ImageFont.truetype(path, 24, index=index)
                family, style = f.getname()
                japanese = has_japanese(f)
            except Exception:      # 壊れたフォントや特殊な形式は一覧に出さない
                break
            if family and not family.startswith("@"):
                key = f"{family} {style}"
                name = japanese_name(path, index) or family
                faces.setdefault(key, Face(key, f"{name}  {style}", path, index, japanese))
            if not path.lower().endswith(".ttc"):
                break
    return dict(sorted(faces.items(), key=lambda kv: kv[1].label.lower()))


def scan():
    """名前 -> Face。最初の1回だけ調べる。"""
    global _faces
    with _lock:
        if _faces is None:
            _faces = _scan()
        return _faces


def load(key, size):
    """選んだフォント。見つからないときは None。"""
    face = scan().get(key) if key else None
    if face:
        try:
            return ImageFont.truetype(face.path, size, index=face.index)
        except OSError:
            pass
    return None
