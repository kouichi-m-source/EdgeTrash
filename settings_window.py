"""設定画面:画面の並びを表示して、帯の位置と長さを決める。"""
import copy
import tkinter as tk
from tkinter import colorchooser

import geometry as g

CW, CH, PAD = 660, 380, 36
FONT = ("Yu Gothic UI", 10)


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
        tk.Label(win, font=FONT, justify="left", text=(
            "緑の辺をクリックすると帯を追加。帯はドラッグで移動、両端の□で長さを変更。\n"
            "帯を右クリック、またはDeleteキーで削除。灰色の点線は画面がつながる部分で置けません。")
        ).pack(padx=10, pady=(8, 0), anchor="w")
        cv = self.cv = tk.Canvas(win, width=CW, height=CH, bg="#f6f6f6", highlightthickness=0)
        cv.pack(padx=10, pady=8)
        cv.bind("<ButtonPress-1>", self.press)
        cv.bind("<B1-Motion>", self.move)
        cv.bind("<ButtonRelease-1>", lambda e: setattr(self, "drag", None))
        cv.bind("<ButtonPress-3>", self.delete_at)
        win.bind("<Delete>", lambda e: self.delete_selected())

        self.note = tk.Label(win, font=FONT, fg="#666666")
        self.note.pack(anchor="w", padx=10)
        form = tk.Frame(win)
        form.pack(anchor="w", padx=10, pady=4)

        def row(r, text):
            tk.Label(form, text=text, font=FONT).grid(row=r, column=0, sticky="w", padx=(0, 12))
            f = tk.Frame(form)
            f.grid(row=r, column=1, sticky="w")
            return f

        self.dwell = tk.DoubleVar(win, self.cfg["dwell"])
        f = row(0, "ため")
        for v in g.DWELLS:
            tk.Radiobutton(f, text=f"{v:g}秒", value=v, variable=self.dwell, font=FONT).pack(side="left")
        names = {"glow": "発光", "hole": "穴", "text": "文字"}
        self.styles = {s: tk.BooleanVar(win, s in self.cfg["styles"]) for s in g.STYLES}
        f = row(1, "見た目(重ねて選べる)")
        for s in g.STYLES:
            tk.Checkbutton(f, text=names[s], variable=self.styles[s], font=FONT).pack(side="left")
        self.width = tk.StringVar(win, str(self.cfg["width"]))
        f = row(2, "反応する幅(px)")
        tk.Spinbox(f, from_=1, to=20, textvariable=self.width, width=4, font=FONT).pack(side="left")

        self.color = self.cfg["color"]
        f = row(3, "発光の色")
        self.swatch = tk.Button(f, width=6, bg=self.color, activebackground=self.color,
                                command=self.pick_color)
        self.swatch.pack(side="left")
        self.text = tk.StringVar(win, self.cfg["text"])
        f = row(4, "文字")
        tk.Entry(f, textvariable=self.text, width=28, font=FONT).pack(side="left")
        tk.Label(f, text=f"{g.MAX_TEXT}文字まで", font=FONT, fg="#666666").pack(side="left", padx=8)

        buttons = tk.Frame(win)
        buttons.pack(fill="x", padx=10, pady=8)
        tk.Button(buttons, text="保存", width=10, font=FONT, command=self.save).pack(side="right")
        tk.Button(buttons, text="キャンセル", width=10, font=FONT, command=self.close).pack(side="right", padx=6)
        tk.Button(buttons, text="選んだ帯を削除", font=FONT, command=self.delete_selected).pack(side="left")
        self.draw()
        win.lift()
        win.focus_force()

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
                        styles=[s for s, v in self.styles.items() if v.get()])
        cfg = self.cfg
        self.close()
        self.on_save(cfg)

    def close(self):
        self.win.destroy()
        self.on_close()
