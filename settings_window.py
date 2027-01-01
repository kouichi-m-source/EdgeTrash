"""設定画面:画面の並びを表示して、帯の位置と長さを決める。"""
import copy
import threading
import tkinter as tk
from tkinter import colorchooser, ttk

from PIL import Image, ImageDraw, ImageTk

import fonts
import geometry as g
import render

CW, CH, PAD = 660, 380, 36
FONT = ("Yu Gothic UI", 10)
HEAD = ("Yu Gothic UI", 10, "bold")
STANDARD = "標準(游ゴシック)"
TAB_ON = {"bg": "#5a5a5a", "fg": "#ffffff", "activebackground": "#5a5a5a",
          "activeforeground": "#ffffff"}
TAB_OFF = {"bg": "#d4d4d4", "fg": "#1a1a1a", "activebackground": "#c4c4c4",
           "activeforeground": "#1a1a1a"}
USAGE = """■ 捨て方
ファイルを帯へドラッグし、光りきってから放すと、ごみ箱へ移ります。
光りきる前に放すと、何も起きません。

■ メニューの出し方
・何も持たずに帯で右クリック
・ドラッグ中に光った帯で右クリック(ファイルは元の場所に残ります)
設定画面を開いている間と一時停止中は、帯は反応しません。

■ 閉じ方
帯の右クリックメニュー、またはタスクトレイのアイコンの右クリックから「終了」を選びます。
「メニューを閉じる」は、メニューが消えるだけです。

■ 捨てないもの
USBメモリやネットワーク上のファイルは、完全に消えるおそれがあるので捨てません。

■ デスクトップのごみ箱アイコンを隠す
デスクトップを右クリック → 個人用設定 → テーマ → デスクトップ アイコンの設定で、
「ごみ箱」のチェックを外します。EdgeTrashはそのまま使えます。

■ うまく動かないとき
%APPDATA%\\EdgeTrash\\error.log に記録が残ります。"""


class SettingsWindow:
    def __init__(self, root, monitors, cfg, on_save, on_close):
        self.monitors, self.on_save, self.on_close = monitors, on_save, on_close
        self.cfg = copy.deepcopy(cfg)
        self.sel = None
        self.drag = None

        left = min(m.x for m in monitors)
        top = min(m.y for m in monitors)
        width = max(m.x + m.w for m in monitors) - left
        height = max(m.y + m.h for m in monitors) - top
        self.scale = min((CW - 2 * PAD) / width, (CH - 2 * PAD) / height)
        self.ox = (CW - width * self.scale) / 2 - left * self.scale
        self.oy = (CH - height * self.scale) / 2 - top * self.scale

        win = self.win = tk.Toplevel(root)
        win.title("EdgeTrash 設定")
        win.resizable(False, False)
        win.protocol("WM_DELETE_WINDOW", self.close)

        buttons = tk.Frame(win)
        buttons.pack(side="bottom", fill="x", padx=10, pady=8)
        tk.Button(buttons, text="保存", width=10, font=FONT, command=self.save).pack(side="right")
        tk.Button(buttons, text="キャンセル", width=10, font=FONT,
                  command=self.close).pack(side="right", padx=6)

        bar = tk.Frame(win)
        bar.pack(fill="x", padx=10, pady=(10, 0))
        tk.Frame(win, height=4, bg=TAB_ON["bg"]).pack(fill="x", padx=10)
        body = tk.Frame(win)
        body.pack(padx=10, fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        pages = [tk.Frame(body, padx=10, pady=8) for _ in range(3)]
        self.pages, self.tab_buttons = pages, []
        for i, (page, title) in enumerate(zip(pages, ("帯と動き", "見た目", "使用方法"))):
            page.grid(row=0, column=0, sticky="nsew")      # 同じ場所に重ねて切り替える
            button = tk.Button(bar, text=title, font=("Yu Gothic UI", 12, "bold"), pady=10,
                               relief="flat", bd=0, command=lambda n=i: self.select_tab(n))
            button.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 4, 0))
            bar.columnconfigure(i, weight=1, uniform="tab")
            self.tab_buttons.append(button)
        self.build_band_page(pages[0])
        self.build_look_page(pages[1])
        tk.Label(pages[2], text=USAGE, font=FONT, justify="left", anchor="nw").pack(anchor="nw")

        self.select_tab(0)
        self.draw()
        win.lift()
        win.focus_force()

    def select_tab(self, index):
        for i, (page, button) in enumerate(zip(self.pages, self.tab_buttons)):
            button.configure(**(TAB_ON if i == index else TAB_OFF))
            if i == index:
                page.grid()
                page.tkraise()
            else:
                page.grid_remove()

    def build_band_page(self, page):
        tk.Label(page, font=FONT, justify="left", text=(
            "緑の辺をクリックすると帯を追加。帯はドラッグで移動、両端の□で長さを変更。\n"
            "帯を右クリック、またはDeleteキーで削除。灰色の点線は画面がつながる部分で置けません。")
        ).pack(anchor="w")
        cv = self.cv = tk.Canvas(page, width=CW, height=CH, bg="#f6f6f6", highlightthickness=0)
        cv.pack(pady=8)
        cv.bind("<ButtonPress-1>", self.press)
        cv.bind("<B1-Motion>", self.move)
        cv.bind("<ButtonRelease-1>", lambda e: setattr(self, "drag", None))
        cv.bind("<ButtonPress-3>", self.delete_at)
        cv.bind("<Delete>", lambda e: self.delete_selected())
        line = tk.Frame(page)
        line.pack(fill="x")
        tk.Button(line, text="選んだ帯を削除", font=FONT,
                  command=self.delete_selected).pack(side="left")
        self.note = tk.Label(line, font=FONT, fg="#666666")
        self.note.pack(side="left", padx=10)

        form = tk.Frame(page)
        form.pack(anchor="w", pady=(8, 0))
        self.dwell = tk.DoubleVar(self.win, self.cfg["dwell"])
        f = self.row(form, 0, "ため")
        for v in g.DWELLS:
            tk.Radiobutton(f, text=f"{v:g}秒", value=v, variable=self.dwell, font=FONT).pack(side="left")
        self.width = tk.StringVar(self.win, str(self.cfg["width"]))
        f = self.row(form, 1, "反応する幅(px)")
        tk.Spinbox(f, from_=1, to=20, textvariable=self.width, width=4, font=FONT).pack(side="left")

    def row(self, form, r, text):
        tk.Label(form, text=text, font=FONT, width=14, anchor="w").grid(
            row=r, column=0, sticky="w", pady=2)
        f = tk.Frame(form)
        f.grid(row=r, column=1, sticky="w", pady=2)
        return f

    def group(self, page, title):
        box = tk.LabelFrame(page, text=title, font=HEAD, padx=10, pady=4)
        box.pack(fill="x", pady=(0, 8))
        return box

    def radios(self, parent, var, choices):
        made = []
        for value, label in choices:
            b = tk.Radiobutton(parent, text=label, value=value, variable=var, font=FONT)
            b.pack(side="left")
            made.append(b)
        return made

    def build_look_page(self, page):
        win = self.win
        self.styles = {s: tk.BooleanVar(win, s in self.cfg["styles"]) for s in g.STYLES}
        self.boxes = {}
        box = self.section(page, "glow", "発光")
        self.color = self.cfg["color"]
        f = self.row(box, 0, "色")
        self.swatch = tk.Button(f, width=6, bg=self.color, activebackground=self.color,
                                command=self.pick_color)
        self.swatch.pack(side="left")
        self.strength = tk.StringVar(win, self.cfg["strength"])
        self.radios(self.row(box, 1, "強さ"), self.strength,
                    zip(g.STRENGTHS, ("弱", "中", "強")))
        self.glow_follow = tk.BooleanVar(win, self.cfg["glow_follow"])
        tk.Checkbutton(self.row(box, 2, "位置"), text="マウスに追従(マウスの周りを明るくする)",
                       variable=self.glow_follow, font=FONT).pack(side="left")

        box = self.section(page, "hole", "穴")
        self.hole_size = tk.StringVar(win, self.cfg["hole_size"])
        for b in self.radios(self.row(box, 0, "大きさ"), self.hole_size,
                             zip(g.HOLE_SIZES, ("小(半円)", "中", "大(帯の全長)"))):
            b.configure(command=self.update_follow)
        self.follow = tk.BooleanVar(win, self.cfg["hole_follow"])
        self.follow_buttons = self.radios(self.row(box, 1, "位置"), self.follow,
                                          ((False, "中央に固定"), (True, "マウスに追従")))

        box = self.section(page, "text", "文字")
        self.text = tk.StringVar(win, self.cfg["text"])
        f = self.row(box, 0, "内容")
        tk.Entry(f, textvariable=self.text, width=34, font=FONT).pack(side="left")
        tk.Label(f, text=f"{g.MAX_TEXT}文字まで", font=FONT, fg="#666666").pack(side="left", padx=8)
        f = self.row(box, 1, "フォント")
        self.font_box = ttk.Combobox(f, width=40, state="disabled", font=FONT, height=15)
        self.font_box.set("読み込み中…")
        self.font_box.pack(side="left")
        self.japanese = tk.BooleanVar(win, True)
        tk.Checkbutton(f, text="日本語が使えるものだけ", variable=self.japanese, font=FONT,
                       command=self.fill_fonts).pack(side="left", padx=6)
        f = self.row(box, 2, "サイズ")
        self.font_size = tk.StringVar(win, str(self.cfg["font_size"]))
        tk.Spinbox(f, from_=g.FONT_SIZES[0], to=g.FONT_SIZES[1], textvariable=self.font_size,
                   width=4, font=FONT).pack(side="left")
        tk.Label(f, text="帯に収まらないときは自動で縮めます", font=FONT,
                 fg="#666666").pack(side="left", padx=8)
        f = self.row(box, 3, "色")
        self.text_color = self.cfg["text_color"]
        self.text_swatch = tk.Button(f, width=6, bg=self.text_color,
                                     activebackground=self.text_color, command=self.pick_text_color)
        self.text_swatch.pack(side="left")
        self.outline = tk.BooleanVar(win, self.cfg["outline"])
        tk.Checkbutton(f, text="縁取りあり", variable=self.outline, font=FONT,
                       command=self.show_preview).pack(side="left", padx=12)
        f = self.row(box, 4, "見本")
        self.preview = tk.Label(f, bg="#3a3a42")
        self.preview.pack(side="left")

        self.font_key = self.cfg["font"]
        self.faces = None
        self.labels = {}
        self.font_box.bind("<<ComboboxSelected>>", self.choose_font)
        self.text.trace_add("write", lambda *a: self.show_preview())
        self.font_size.trace_add("write", lambda *a: self.show_preview())
        self.update_states()
        result = []
        threading.Thread(target=lambda: result.append(fonts.scan()), daemon=True).start()

        def wait():
            if not self.win.winfo_exists():
                return
            if not result:
                self.win.after(100, wait)
                return
            self.faces = result[0]
            self.fill_fonts()
            self.show_preview()

        wait()

    def section(self, page, style, title):
        """タイトルの左にチェックボックスがある枠。"""
        box = tk.LabelFrame(page, padx=10, pady=4)
        check = tk.Checkbutton(page, text=title, variable=self.styles[style], font=HEAD,
                               command=self.update_states)
        box.configure(labelwidget=check)
        box.pack(fill="x", pady=(0, 8))
        check.lift()
        self.boxes[style] = box
        return box

    def update_states(self):
        """チェックを外した枠の中は操作できなくする。"""
        def apply(widget, state):
            for child in widget.winfo_children():
                if "state" in child.keys():
                    child.configure(state=state)
                apply(child, state)

        for style, box in self.boxes.items():
            apply(box, "normal" if self.styles[style].get() else "disabled")
        if self.styles["text"].get():
            self.font_box.configure(state="readonly" if self.faces else "disabled")
        self.update_follow()

    def update_follow(self):
        off = self.hole_size.get() == "large" or not self.styles["hole"].get()
        for b in self.follow_buttons:
            b.configure(state="disabled" if off else "normal")

    def pick_text_color(self):
        chosen = colorchooser.askcolor(self.text_color, parent=self.win, title="文字の色")[1]
        if chosen:
            self.text_color = chosen
            self.text_swatch.configure(bg=chosen, activebackground=chosen)
            self.show_preview()

    def fill_fonts(self):
        if self.faces is None:
            return
        self.labels = {STANDARD: ""}
        for key, face in self.faces.items():
            if face.japanese or not self.japanese.get():
                label = face.label if face.label not in self.labels else f"{face.label} ({key})"
                self.labels[label] = key
        self.font_box.configure(values=list(self.labels),
                                state="readonly" if self.styles["text"].get() else "disabled")
        face = self.faces.get(self.font_key)
        if not self.font_key:
            self.font_box.set(STANDARD)
        elif face:
            self.font_box.set(face.label)
        else:
            self.font_box.set(f"(見つかりません) {self.font_key}")

    def choose_font(self, _event=None):
        self.font_key = self.labels.get(self.font_box.get(), self.font_key)
        self.show_preview()

    def size_value(self):
        try:
            value = int(self.font_size.get())
        except ValueError:
            return self.cfg["font_size"]
        return min(g.FONT_SIZES[1], max(g.FONT_SIZES[0], value))

    def show_preview(self):
        if self.faces is None:
            return
        image = Image.new("RGB", (420, 56), (58, 58, 66))
        ImageDraw.Draw(image).text(
            (10, 28), self.text.get()[:g.MAX_TEXT], font=render.font(self.size_value(), self.font_key),
            anchor="lm", **render.text_paint(self.text_color, self.outline.get()))
        self.photo = ImageTk.PhotoImage(image, master=self.win)
        self.preview.configure(image=self.photo)

    def pick_color(self):
        chosen = colorchooser.askcolor(self.color, parent=self.win, title="発光の色")[1]
        if chosen:
            self.color = chosen
            self.swatch.configure(bg=chosen, activebackground=chosen)

    # ---- 座標 ----
    def monitor(self, name):
        return next((m for m in self.monitors if m.name == name), None)

    def point(self, m, edge, along):
        """辺の上の実座標 along を、表示上の座標にする。"""
        if edge in ("left", "right"):
            x, y = m.x if edge == "left" else m.x + m.w, along
        else:
            x, y = along, m.y if edge == "top" else m.y + m.h
        return x * self.scale + self.ox, y * self.scale + self.oy

    def along(self, edge, e):
        return (e.y - self.oy) / self.scale if edge in ("left", "right") else (e.x - self.ox) / self.scale

    def distance(self, m, edge, lo, hi, e):
        x1, y1 = self.point(m, edge, lo)
        x2, y2 = self.point(m, edge, hi)
        dx = max(x1 - e.x, 0, e.x - x2)
        dy = max(y1 - e.y, 0, e.y - y2)
        return max(dx, dy)

    def zone_range(self, z):
        m = self.monitor(z["monitor"])
        start, length = g.edge_span(m, z["edge"])
        return m, start + z["start"] * length, start + z["end"] * length

    def bounds(self, m, edge, value):
        """value を含む、帯を置ける範囲。"""
        segs = g.allowed_segments(self.monitors, m, edge)
        return next((s for s in segs if s[0] <= value <= s[1]), None)

    def set_zone(self, z, lo, hi):
        start, length = g.edge_span(self.monitor(z["monitor"]), z["edge"])
        z["start"] = max(0.0, min(1.0, (lo - start) / length))
        z["end"] = max(0.0, min(1.0, (hi - start) / length))

    def zone_at(self, e):
        best = None
        for z in self.cfg["zones"]:
            if self.monitor(z["monitor"]) is None:
                continue
            m, lo, hi = self.zone_range(z)
            d = self.distance(m, z["edge"], lo, hi, e)
            if d <= 9 and (best is None or d < best[0] or z is self.sel):
                best = (d, z)
        return best[1] if best else None

    # ---- 操作 ----
    def press(self, e):
        self.cv.focus_set()
        if self.sel:
            m, lo, hi = self.zone_range(self.sel)
            for end, value in (("lo", lo), ("hi", hi)):
                x, y = self.point(m, self.sel["edge"], value)
                if abs(e.x - x) <= 7 and abs(e.y - y) <= 7:
                    self.drag = (end, lo, hi)
                    return
        z = self.zone_at(e)
        if z is None:
            z = self.add(e)
        self.sel = z
        if z:
            m, lo, hi = self.zone_range(z)
            self.drag = ("move", self.along(z["edge"], e) - lo, hi - lo)
        self.draw()

    def add(self, e):
        for m in self.monitors:
            for edge in g.EDGES:
                for lo, hi in g.allowed_segments(self.monitors, m, edge):
                    if self.distance(m, edge, lo, hi, e) > 9:
                        continue
                    size = min(hi - lo, g.edge_span(m, edge)[1] * 0.25)
                    a = max(lo, min(self.along(edge, e) - size / 2, hi - size))
                    z = {"monitor": m.name, "edge": edge, "start": 0, "end": 1}
                    self.set_zone(z, a, a + size)
                    self.cfg["zones"].append(z)
                    return z
        return None

    def move(self, e):
        if not (self.drag and self.sel):
            return
        z = self.sel
        m, lo, hi = self.zone_range(z)
        edge = z["edge"]
        start, length = g.edge_span(m, edge)
        low, high = self.bounds(m, edge, (lo + hi) / 2) or (start, start + length)
        low, high = min(low, lo), max(high, hi)
        least = min(length * g.MIN_LEN, high - low)
        value = self.along(edge, e)
        kind = self.drag[0]
        if kind == "move":
            offset, size = self.drag[1], self.drag[2]
            lo = max(low, min(value - offset, high - size))
            hi = lo + size
        elif kind == "lo":
            lo = max(low, min(value, hi - least))
        else:
            hi = min(high, max(value, lo + least))
        self.set_zone(z, lo, hi)
        self.draw()

    def delete_at(self, e):
        z = self.zone_at(e)
        if z:
            self.sel = z
            self.delete_selected()

    def delete_selected(self):
        if self.sel in self.cfg["zones"]:
            self.cfg["zones"].remove(self.sel)
        self.sel = self.drag = None
        self.draw()

    def draw(self):
        cv = self.cv
        cv.delete("all")
        for i, m in enumerate(self.monitors, 1):
            x1, y1 = m.x * self.scale + self.ox, m.y * self.scale + self.oy
            x2, y2 = x1 + m.w * self.scale, y1 + m.h * self.scale
            cv.create_rectangle(x1, y1, x2, y2, fill="#ffffff", outline="#999999", dash=(4, 3))
            cv.create_text((x1 + x2) / 2, (y1 + y2) / 2, font=FONT, fill="#555555", justify="center",
                           text=f"{i}{'(メイン)' if m.primary else ''}\n{m.w}×{m.h}")
            for edge in g.EDGES:
                for lo, hi in g.allowed_segments(self.monitors, m, edge):
                    cv.create_line(*self.point(m, edge, lo), *self.point(m, edge, hi),
                                   fill="#4caf7d", width=4)
        missing = 0
        for z in self.cfg["zones"]:
            if self.monitor(z["monitor"]) is None:
                missing += 1
                continue
            m, lo, hi = self.zone_range(z)
            color = "#e8590c" if z is self.sel else "#ff3b30"
            cv.create_line(*self.point(m, z["edge"], lo), *self.point(m, z["edge"], hi),
                           fill="#f3b6b2", width=10, dash=(3, 3))   # ふさがって休止する部分
            for a, b in g.allowed_segments(self.monitors, m, z["edge"]):
                if max(a, lo) < min(b, hi):
                    cv.create_line(*self.point(m, z["edge"], max(a, lo)),
                                   *self.point(m, z["edge"], min(b, hi)), fill=color, width=10)
            if z is self.sel:
                for value in (lo, hi):
                    x, y = self.point(m, z["edge"], value)
                    cv.create_rectangle(x - 6, y - 6, x + 6, y + 6, fill="#ffffff", outline=color, width=2)
        self.note.configure(text=f"接続していない画面の帯 {missing}本は保持しています。" if missing else "")

    def save(self):
        try:
            width = int(self.width.get())
        except ValueError:
            width = self.cfg["width"]
        self.cfg.update(dwell=self.dwell.get(), width=width, color=self.color, text=self.text.get(),
                        styles=[s for s, v in self.styles.items() if v.get()],
                        strength=self.strength.get(), hole_size=self.hole_size.get(),
                        hole_follow=self.follow.get(), font=self.font_key,
                        font_size=self.size_value(), glow_follow=self.glow_follow.get(),
                        text_color=self.text_color, outline=self.outline.get())
        cfg = self.cfg
        self.close()
        self.on_save(cfg)

    def close(self):
        self.win.destroy()
        self.on_close()
