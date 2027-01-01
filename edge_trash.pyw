"""EdgeTrash: 画面の端へドラッグするとごみ箱に移る常駐アプリ (Windows)。"""
import os
import queue
import sys
import threading
import time
import tkinter as tk
import traceback
from tkinter import messagebox

import geometry as g
import render

DATA_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "EdgeTrash")
CONFIG = os.path.join(DATA_DIR, "config.json")
LOG = os.path.join(DATA_DIR, "error.log")

HOVER_SECONDS = 0.3      # 何も持っていないときに光りきる時間
DRAG_START = 6           # これ以上動いたらドラッグとみなす(px)
STEPS = 30               # 点灯の段階数


class Band:
    """反応する区間1つ分。受け口の窓と、見た目の窓を持つ。"""

    def __init__(self, app, index, segment):
        self.app, self.index = app, index
        m, self.edge, lo, hi = segment
        cfg = app.cfg
        self.rect = g.rect_on_edge(m, self.edge, lo, hi, cfg["width"])
        self.length = hi - lo
        self.vrect = g.rect_on_edge(m, self.edge, lo, hi, render.DEPTH)
        self.renderer = render.Renderer(
            self.edge, hi - lo, cfg["styles"], cfg["color"], cfg["text"], cfg["strength"],
            cfg["hole_size"], cfg["hole_follow"], cfg["font"], cfg["font_size"],
            cfg["glow_follow"], cfg["text_color"], cfg["outline"])
        self.background = None
        self.hit = self.layer = None
        self.hit_shown = self.visual_shown = False
        self.drawn = None
        self._build()

    def _build(self):
        x, y, w, h = self.rect
        hit = self.hit = tk.Toplevel(self.app.root)
        hit.withdraw()
        hit.overrideredirect(True)
        hit.attributes("-topmost", True)
        hit.geometry(f"{w}x{h}+{x}+{y}")
        hit.configure(bg="black")
        hit.attributes("-alpha", 0.01)
        self.app.register_drop(hit, self.index)
        self.layer = self.app.api.create_layer()      # 見た目の窓(クリックは素通り)

    def show_hit(self, on):
        if on != self.hit_shown:
            self.hit_shown = on
            if on:
                self.hit.deiconify()
                self.hit.update_idletasks()      # 外枠の窓は表示して初めてできる
                self.app.api.style_window(self.hit)
                self.app.api.place(self.hit, *self.rect)
            else:
                self.hit.withdraw()

    def show_visual(self, progress, cursor=(0, 0)):
        if progress is None:
            if self.visual_shown:
                self.visual_shown = False
                self.app.api.hide_layer(self.layer)
                self.background = self.drawn = None      # 取り込んだ画像は残さない
            return
        if not self.visual_shown and "hole" in self.app.cfg["styles"]:
            self.background = self.app.api.capture(self.vrect)
        step = int(progress * STEPS)
        axis = 1 if self.edge in ("left", "right") else 0
        pos = max(0, min(self.length, cursor[axis] - self.vrect[axis])) // 4 * 4
        if not (self.renderer.follow or self.renderer.glow_follow):
            pos = 0                              # 追従しないなら描き直さない
        if (step, pos) != self.drawn:
            self.drawn = (step, pos)
            image = self.renderer.frame(step / STEPS, self.background, pos)
            self.app.api.update_layer(self.layer, image, self.vrect[0], self.vrect[1])
        self.visual_shown = True

    def raise_(self):
        if self.hit_shown:
            self.app.api.place(self.hit, *self.rect)
        if self.visual_shown:
            self.app.api.raise_layer(self.layer)

    def destroy(self):
        self.hit.destroy()
        self.app.api.destroy_layer(self.layer)


class App:
    def __init__(self, root, api, config_path=CONFIG):
        self.root, self.api, self.config_path = root, api, config_path
        self.events = queue.Queue()
        self.monitors = api.monitors()
        self.cfg = g.load_config(config_path, self.monitors)
        self.bands, self.hit_rects = [], ()
        self.paused = False
        self.settings = self.menu = None
        self.dragging = False
        self.press_pos = None
        self.prev = (False, False)
        self.released_at = 0.0
        self.dnd_over, self.dnd_since, self.dnd_last = None, 0.0, 0.0
        self.hover, self.hover_since = None, 0.0
        self.menu_pending = None
        self.last_raise = self.last_scan = 0.0
        self.rebuild()

    # ---- ドラッグの受け口 ----
    def register_drop(self, win, index):
        from tkinterdnd2 import DND_FILES
        win.drop_target_register(DND_FILES)
        win.dnd_bind("<<DropEnter>>", lambda e: self.on_enter(index))
        win.dnd_bind("<<DropPosition>>", lambda e: self.on_position(index))
        win.dnd_bind("<<DropLeave>>", lambda e: self.on_leave(index))
        win.dnd_bind("<<Drop>>", lambda e: self.on_drop(index, e.data))

    def ready(self, index):
        return (self.dnd_over == index and not self.menu_pending
                and time.monotonic() - self.dnd_since >= self.cfg["dwell"])

    # 戻り値を "move" にすると、ドラッグ元がファイルを直接消すことがある。必ず "copy" を返す。
    def on_enter(self, index):
        self.dnd_over, self.dnd_since = index, time.monotonic()
        self.dnd_last = self.dnd_since
        return "refuse_drop"

    def on_position(self, index):
        if self.dnd_over != index:
            self.on_enter(index)
        self.dnd_last = time.monotonic()
        return "copy" if self.ready(index) else "refuse_drop"

    def on_leave(self, index):
        self.dnd_over = None
        self.dnd_last = time.monotonic()

    def on_drop(self, index, data):
        ok = self.ready(index)
        self.dnd_over = None
        if not ok:
            return "refuse_drop"
        paths = list(self.root.tk.splitlist(data))
        # ドラッグ元の処理が終わってから移す
        self.root.after(80, lambda: self.background(self.do_recycle, paths))
        return "copy"

    # ---- ごみ箱の操作 ----
    def background(self, func, *args):
        threading.Thread(target=func, args=args, daemon=True).start()

    def do_recycle(self, paths):
        try:
            refused, code = self.api.recycle(paths)
        except Exception:
            self.log(traceback.format_exc())
            self.events.put(("message", "ごみ箱へ移せませんでした。"))
            return
        lines = []
        if refused:
            lines.append("次のものは、完全に消えるおそれがあるので捨てませんでした。")
            lines += refused[:10]
        if code:
            lines.append(f"ごみ箱へ移せないものがありました(エラー {code})。")
        if lines:
            self.events.put(("message", "\n".join(lines)))

    # ---- 毎フレームの処理 ----
    def rebuild(self):
        for b in self.bands:
            b.destroy()
        segments = g.active_segments(self.monitors, self.cfg["zones"])
        self.dnd_over = self.hover = None
        self.bands = [Band(self, i, s) for i, s in enumerate(segments)]
        self.hit_rects = tuple(b.rect for b in self.bands)

    def band_at(self, x, y):
        return next((i for i, r in enumerate(self.hit_rects) if g.contains(r, x, y)), None)

    def active(self):
        return not (self.paused or self.settings or self.menu)

    def hook_hit(self, x, y):
        """右クリック監視の別スレッドから呼ばれる。"""
        return self.active() and self.band_at(x, y) is not None

    def tick(self):
        try:
            self.step()
        finally:
            self.root.after(16, self.tick)

    def step(self):
        now = time.monotonic()
        self.handle_events()
        x, y = self.api.cursor()
        primary, secondary = self.api.buttons()
        pressed_p = primary and not self.prev[0]
        pressed_s = secondary and not self.prev[1]
        if self.prev[0] and not primary:
            self.released_at = now
        self.prev = (primary, secondary)

        if self.menu:
            if (pressed_p or pressed_s) and not self.inside(self.menu, x, y):
                self.close_menu()

        if pressed_p:
            self.press_pos = (x, y)
        if primary and self.press_pos and not self.dragging:
            if max(abs(x - self.press_pos[0]), abs(y - self.press_pos[1])) > DRAG_START:
                self.dragging = True
        if not primary:
            self.dragging, self.press_pos = False, None

        at = self.band_at(x, y) if self.active() else None

        # ドラッグ中に光った帯で右クリック:捨てずにメニュー
        if pressed_s and primary and at is not None and (self.dnd_over == at or now - self.dnd_last < 0.5):
            self.menu_pending = (x, y)
        if self.menu_pending and not primary and not secondary:
            pos, self.menu_pending = self.menu_pending, None
            self.open_menu(*pos)
            at = None

        # 放した直後に受け口を消すと Drop が届かないので、少し残す
        catching = self.active() and (self.dragging or now - self.released_at < 0.3
                                      or bool(self.menu_pending))
        progress = {}
        if catching:
            if self.dnd_over is not None and at == self.dnd_over:
                progress[at] = min(1.0, (now - self.dnd_since) / self.cfg["dwell"])
            self.hover = None
        elif at is not None and not primary and not secondary:
            if self.hover != at:
                self.hover, self.hover_since = at, now
            progress[at] = min(1.0, (now - self.hover_since) / HOVER_SECONDS)
        else:
            self.hover = None

        for i, band in enumerate(self.bands):
            band.show_hit(catching)
            band.show_visual(progress.get(i), (x, y))

        if now - self.last_raise > 0.2:
            self.last_raise = now
            for band in self.bands:
                band.raise_()
        if now - self.last_scan > 2 and not primary and not self.settings:
            self.last_scan = now
            found = self.api.monitors()
            if found and found != self.monitors:
                self.monitors = found
                self.rebuild()

    def handle_events(self):
        while True:
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                return
            if kind == "menu" and self.active():
                self.open_menu(*value)
            elif kind == "message":
                self.root.after(0, lambda v=value: messagebox.showwarning("EdgeTrash", v))
            elif kind == "command":
                self.command(value)

    # ---- メニュー ----
    @staticmethod
    def inside(win, x, y):
        return g.contains((win.winfo_rootx(), win.winfo_rooty(),
                           win.winfo_width(), win.winfo_height()), x, y)

    def open_menu(self, x, y):
        self.close_menu()
        menu = tk.Toplevel(self.root)
        menu.overrideredirect(True)
        menu.attributes("-topmost", True)
        menu.configure(bg="#8a8a8a", padx=1, pady=1)
        for label, name in (("ごみ箱を空にする…", "empty"), ("中身を見る・元に戻す", "open"),
                            ("設定", "settings"), ("一時停止(再開はトレイから)", "pause"),
                            ("メニューを閉じる", "close"), (None, None), ("終了", "quit")):
            if label is None:                  # 区切り線
                tk.Frame(menu, height=1, bg="#c8c8c8").pack(fill="x")
                continue
            item = tk.Label(menu, text=label, anchor="w", bg="#ffffff", fg="#1a1a1a",
                            padx=16, pady=6, font=("Yu Gothic UI", 10))
            item.pack(fill="x")
            item.bind("<Enter>", lambda e: e.widget.configure(bg="#dbeafe"))
            item.bind("<Leave>", lambda e: e.widget.configure(bg="#ffffff"))
            item.bind("<ButtonRelease-1>", lambda e, n=name: self.command(n))
        menu.update_idletasks()
        w, h = menu.winfo_reqwidth(), menu.winfo_reqheight()
        m = next((m for m in self.monitors if g.contains(m[1:5], x, y)), self.monitors[0])
        x = max(m.x + 4, min(x, m.x + m.w - w - 4))
        y = max(m.y + 4, min(y, m.y + m.h - h - 4))
        menu.geometry(f"+{x}+{y}")
        menu.bind("<Escape>", lambda e: self.close_menu())
        self.menu = menu
        self.api.focus(menu)
        menu.focus_force()

    def close_menu(self):
        if self.menu:
            self.menu.destroy()
            self.menu = None

    def command(self, name):
        self.close_menu()
        if name == "empty":
            self.background(self.api.empty_recycle_bin)
        elif name == "open":
            self.api.open_recycle_bin()
        elif name == "settings":
            self.open_settings()
        elif name == "pause":
            self.paused = not self.paused
        elif name == "quit":
            self.root.quit()

    def open_settings(self):
        if self.settings:
            self.settings.win.lift()
            return
        from settings_window import SettingsWindow
        self.monitors = self.api.monitors() or self.monitors
        self.settings = SettingsWindow(self.root, self.monitors, self.cfg,
                                       self.apply_settings, self.settings_closed)

    def apply_settings(self, cfg):
        self.cfg = g.clean_config(cfg, self.monitors)
        try:
            g.save_config(self.config_path, self.cfg)
        except OSError:
            self.log(traceback.format_exc())
            messagebox.showwarning("EdgeTrash", "設定を保存できませんでした。")
        self.rebuild()

    def settings_closed(self):
        self.settings = None

    @staticmethod
    def log(text):
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            mode = "w" if os.path.exists(LOG) and os.path.getsize(LOG) > 200_000 else "a"
            with open(LOG, mode, encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S\n") + text + "\n")
        except OSError:
            pass


def start_tray(app):
    import pystray
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle((2, 4, 12, 60), fill=(255, 59, 48, 255))
    d.rectangle((24, 14, 60, 20), fill=(90, 90, 90, 255))
    d.rectangle((36, 8, 48, 14), fill=(90, 90, 90, 255))
    d.rectangle((28, 24, 56, 58), fill=(235, 235, 235, 255), outline=(90, 90, 90, 255), width=4)

    def item(label, name, **kw):
        return pystray.MenuItem(label, lambda *a: app.events.put(("command", name)), **kw)

    menu = pystray.Menu(
        item("設定", "settings", default=True),
        item("中身を見る・元に戻す", "open"),
        item("ごみ箱を空にする…", "empty"),
        item("一時停止", "pause", checked=lambda _: app.paused),
        item("終了", "quit"),
    )
    icon = pystray.Icon("EdgeTrash", img, "EdgeTrash", menu)
    icon.run_detached()
    return icon


def selftest():
    """自動ビルドの確認用。設定画面と描画を一通り動かして終了する(何も保存・削除しない)。"""
    import fonts
    import winapi
    from tkinterdnd2 import TkinterDnD
    from settings_window import SettingsWindow

    winapi.set_dpi_aware()
    root = TkinterDnD.Tk()
    root.withdraw()
    errors = []
    root.report_callback_exception = lambda *e: errors.append("".join(traceback.format_exception(*e)))
    try:
        monitors = winapi.monitors()
        window = SettingsWindow(root, monitors, g.default_config(monitors), lambda c: None, lambda: None)
        limit = time.monotonic() + 120
        while window.faces is None and not errors and time.monotonic() < limit:
            root.update()
            time.sleep(0.05)
        japanese = [k for k, f in (window.faces or {}).items() if f.japanese]
        if not japanese:
            raise RuntimeError("日本語フォントが見つからない")
        window.font_key = japanese[0]
        window.fill_fonts()
        window.show_preview()
        root.update()
        shot = winapi.capture((0, 0, render.DEPTH, 400))
        for edge in g.EDGES:
            for size in g.HOLE_SIZES:
                r = render.Renderer(edge, 400, g.STYLES, "#ff3b30", "ごみ箱", "strong",
                                    size, True, japanese[0], 30)
                r.frame(1.0, shot if edge in ("left", "right") else None, 10)
        print(f"fonts={len(window.faces)} japanese={len(japanese)}")
    except Exception:
        errors.append(traceback.format_exc())
    for text in errors:
        App.log(text)
    return 1 if errors else 0


def main():
    if sys.platform != "win32":
        raise SystemExit("Windows専用です。")
    if "--selftest" in sys.argv:
        raise SystemExit(selftest())
    import winapi
    winapi.set_dpi_aware()
    if winapi.already_running():
        return
    from tkinterdnd2 import TkinterDnD

    root = TkinterDnD.Tk()
    root.withdraw()
    root.report_callback_exception = lambda *e: App.log("".join(traceback.format_exception(*e)))
    try:
        app = App(root, winapi)
        winapi.MouseHook(app.hook_hit, lambda x, y: app.events.put(("menu", (x, y)))).start()
        icon = start_tray(app)
    except Exception:
        App.log(traceback.format_exc())
        messagebox.showerror("EdgeTrash", "起動できませんでした。%APPDATA%\\EdgeTrash\\error.log を確認してください。")
        raise SystemExit(1)
    app.tick()
    try:
        root.mainloop()
    finally:
        icon.stop()


if __name__ == "__main__":
    main()
