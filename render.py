"""光・穴(背景を曲げる)・文字を1枚の半透明画像にする。

左辺を基準の向き(x=辺からの距離、y=辺に沿う向き)で描いてから、各辺の向きへ回す。
"""
import math
import os

from PIL import Image, ImageChops, ImageDraw, ImageFont

DEPTH = 100          # 光と穴が内側へ広がる距離(px)
CELL = 6             # 背景を曲げるときの網目(px)
EINSTEIN = 0.62      # 背景がいちばん強く曲がる位置(穴の大きさに対する割合)
_T = Image.Transpose
ROTATED = "ー〜～-−—–…‥()（）「」『』[]［］【】〈〉《》<>＜＞=＝:："
FONTS = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", n)
         for n in ("YuGothB.ttc", "meiryob.ttc", "msgothic.ttc")]
FONTS.append("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc")


def smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def font(size):
    for path in FONTS:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def to_canonical(img, edge):
    if edge == "right":
        return img.transpose(_T.FLIP_LEFT_RIGHT)
    if edge == "top":
        return img.transpose(_T.TRANSPOSE)
    if edge == "bottom":
        return img.transpose(_T.FLIP_TOP_BOTTOM).transpose(_T.TRANSPOSE)
    return img


def to_screen(img, edge):
    if edge == "right":
        return img.transpose(_T.FLIP_LEFT_RIGHT)
    if edge == "top":
        return img.transpose(_T.TRANSPOSE)
    if edge == "bottom":
        return img.transpose(_T.TRANSPOSE).transpose(_T.FLIP_TOP_BOTTOM)
    return img


def _fade(img, amount):
    if amount < 1:
        img.putalpha(img.getchannel("A").point([int(v * amount) for v in range(256)]))
    return img


class Renderer:
    """帯1本分。大きさで決まる画像は最初に一度だけ作る。"""

    def __init__(self, edge, length, styles, color, text):
        self.edge, self.length, self.styles, self.text = edge, length, styles, text
        self.rgb = tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
        self.glow = self._glow() if "glow" in styles else None
        self.shade, self.mask = self._hole_parts() if "hole" in styles else (None, None)

    def _glow(self):
        length = self.length
        alpha, col = Image.new("L", (DEPTH, 1)), Image.new("RGB", (DEPTH, 1))
        for v in range(DEPTH):
            a = 0.75 * math.exp(-v / 11) + 0.45 * math.exp(-v / 38)
            alpha.putpixel((v, 0), int(255 * min(1, a) * smooth((DEPTH - v) / 30)))
            white = 0.85 * math.exp(-v / 3.5)
            col.putpixel((v, 0), tuple(int(c + (255 - c) * white) for c in self.rgb))
        along = Image.new("L", (1, length))
        for y in range(length):
            along.putpixel((0, y), int(255 * smooth(min(y, length - 1 - y) / (length * 0.28))))
        size = (DEPTH, length)
        img = col.resize(size).convert("RGBA")
        img.putalpha(ImageChops.multiply(alpha.resize(size), along.resize(size)))
        return img

    def _hole_parts(self):
        """穴の影と、楕円の切り抜き型。"""
        half = self.length / 2
        shade, mask = [], []
        for y in range(self.length):
            ny = (y + 0.5 - half) / half
            for x in range(DEPTH):
                r = math.hypot((x + 0.5) / DEPTH, ny)
                dark = 0.75 * (1 - smooth((r - 0.3) / 0.45))
                if r < 0.34:
                    dark = max(dark, 1 - smooth((r - 0.28) / 0.06))
                m = 1 - smooth((r - 0.94) / 0.06)
                shade.append((0, 0, 0, int(255 * dark * m)))
                mask.append(int(255 * m))
        size = (DEPTH, self.length)
        s, m = Image.new("RGBA", size), Image.new("L", size)
        s.putdata(shade)
        m.putdata(mask)
        return s, m

    def _lens(self, bg, a, b):
        """背景を重力レンズのように曲げる。a=横の半径, b=縦の半径。"""
        width, height = bg.size
        mid = self.length / 2

        def source(x, y):
            nx, ny = x / a, (y - mid) / b
            r = math.hypot(nx, ny)
            if r >= 1:
                return x, y
            r = max(r, 0.02)
            s = 1 - EINSTEIN ** 2 / (r * r) * (1 - smooth((r - 0.6) / 0.4))
            return (min(width - 1, abs(nx * s * a)),
                    min(height - 1, max(0, mid + ny * s * b)))

        xs = list(range(0, width, CELL)) + [width]
        ys = list(range(0, height, CELL)) + [height]
        grid = [[source(x, y) for x in xs] for y in ys]
        mesh = []
        for j in range(len(ys) - 1):
            for i in range(len(xs) - 1):
                quad = grid[j][i] + grid[j + 1][i] + grid[j + 1][i + 1] + grid[j][i + 1]
                mesh.append(((xs[i], ys[j], xs[i + 1], ys[j + 1]), quad))
        return bg.transform(bg.size, Image.Transform.MESH, mesh, Image.Resampling.BILINEAR)

    def _hole(self, background, progress):
        k = 0.3 + 0.7 * smooth(progress)
        width = max(4, int(DEPTH * k))
        height = max(8, int(self.length * k))
        top = (self.length - height) // 2
        if background is None:      # 取り込めなかったときは暗い背景で代用
            bg = Image.new("RGBA", (DEPTH, self.length), (24, 24, 30, 255))
        else:
            bg = to_canonical(background, self.edge).convert("RGBA")
        out = self._lens(bg, width, height / 2)
        shade = Image.new("RGBA", out.size, (0, 0, 0, 0))
        shade.paste(self.shade.resize((width, height), Image.Resampling.BILINEAR), (0, top))
        out.alpha_composite(shade)
        mask = Image.new("L", out.size, 0)
        mask.paste(self.mask.resize((width, height), Image.Resampling.BILINEAR), (0, top))
        out.putalpha(mask)
        return _fade(out, min(1.0, progress * 2.5))

    def _draw_text(self, img, alpha):
        chars = list(self.text)
        if not chars:
            return
        vertical = self.edge in ("left", "right")
        margin = self.length * 0.18
        step = (self.length - 2 * margin) / max(1, len(chars) - 1)
        size = max(8, min(20, int(step * 0.95)))
        f = font(size)
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        near = 24
        for i, ch in enumerate(chars):
            along = self.length / 2 if len(chars) == 1 else margin + step * i
            across = {"left": near, "right": img.width - near,
                      "top": near, "bottom": img.height - near}[self.edge]
            x, y = (across, along) if vertical else (along, across)
            box = size * 2
            tile = Image.new("RGBA", (box, box), (0, 0, 0, 0))
            ImageDraw.Draw(tile).text((size, size), ch, font=f, anchor="mm",
                                      fill=(255, 255, 255, 255), stroke_width=2,
                                      stroke_fill=(20, 20, 20, 200))
            if vertical and ch in ROTATED:
                tile = tile.rotate(-90)
            elif vertical and ch in "、。，．":
                x, y = x + size * 0.55, y - size * 0.55
            layer.paste(tile, (int(x) - size, int(y) - size), tile)
        img.alpha_composite(_fade(layer, alpha))

    def frame(self, progress, background=None):
        """progress 0〜1 の画像(画面の向き)。"""
        eased = smooth(progress)
        out = Image.new("RGBA", (DEPTH, self.length), (0, 0, 0, 0))
        if self.shade is not None:
            out.alpha_composite(self._hole(background, progress))
        if self.glow is not None:
            out.alpha_composite(_fade(self.glow.copy(), eased * (0.8 if self.shade else 1.0)))
        if progress >= 1 and self.glow is not None:
            ImageDraw.Draw(out).rectangle(
                (0, int(self.length * 0.12), 2, int(self.length * 0.88)), fill=(255, 255, 255, 255))
        out = to_screen(out, self.edge)
        if "text" in self.styles:
            self._draw_text(out, eased)
        return out
