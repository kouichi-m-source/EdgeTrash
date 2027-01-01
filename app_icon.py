"""アプリのアイコン(左端の赤い帯と、下すぼまりのごみ箱)。

python app_icon.py で EdgeTrash.ico と docs/icon.png を作り直せる。
"""
from PIL import Image, ImageDraw

BG = (0x14, 0x15, 0x1A, 255)
FG = (0xED, 0xED, 0xED, 255)
BANDS = ((34, (0x3B, 0x15, 0x12, 255)), (22, (0x8E, 0x23, 0x1C, 255)), (12, (0xFF, 0x3B, 0x30, 255)))
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def draw_icon(size):
    """120x120 の下絵を大きく描いてから size に縮める。"""
    k = 10
    img = Image.new("RGBA", (120 * k, 120 * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def box(x, y, w, h):
        return (x * k, y * k, (x + w) * k - 1, (y + h) * k - 1)

    d.rounded_rectangle(box(0, 0, 120, 120), 22 * k, fill=BG)
    for width, color in BANDS:
        d.rectangle(box(0, 16, width, 88), fill=color)
    d.polygon([(x * k, y * k) for x, y in ((46, 44), (100, 44), (94, 100), (52, 100))], fill=FG)
    d.rounded_rectangle(box(40, 30, 66, 9), 3 * k, fill=FG)
    d.rounded_rectangle(box(61, 20, 24, 10), 3 * k, fill=FG)
    return img.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    draw_icon(256).save("docs/icon.png")
    images = [draw_icon(s) for s in SIZES]
    images[-1].save("EdgeTrash.ico", sizes=[(s, s) for s in SIZES], append_images=images[:-1])
