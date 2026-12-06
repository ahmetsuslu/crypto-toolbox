"""Uygulama simgesini üretir: kripto/kilit temalı, yuvarlak köşeli gradyan arka
plan üzerinde modern bir asma kilit. assets/icon.ico ve assets/icon.png yazar."""
import os
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
S = 1024  # süper örnekleme


def lerp(a, b, t):
    return int(a + (b - a) * t)


def make():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

    # Gradyan arka plan (koyu lacivert → teal), diyagonal
    bg = Image.new("RGBA", (S, S))
    bd = ImageDraw.Draw(bg)
    c0 = (0x15, 0x24, 0x44)   # koyu lacivert
    c1 = (0x0E, 0xA5, 0xA0)   # teal
    for y in range(S):
        t = y / S
        bd.line([(0, y), (S, y)], fill=(lerp(c0[0], c1[0], t),
                                        lerp(c0[1], c1[1], t),
                                        lerp(c0[2], c1[2], t), 255))

    # Yuvarlak köşe maskesi
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, S - 1, S - 1], radius=210, fill=255)
    img.paste(bg, (0, 0), mask)

    d = ImageDraw.Draw(img)
    cx = S // 2

    # İnce iç çerçeve (parlak hat)
    d.rounded_rectangle([34, 34, S - 34, S - 34], radius=185, outline=(255, 255, 255, 40), width=6)

    # Gölge (kilit için)
    shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)

    # --- Asma kilit ---
    metal = (233, 239, 252, 255)
    metal_dark = (200, 210, 230, 255)
    body_top = (247, 250, 255, 255)
    accent = (0x12, 0x20, 0x3c, 255)

    # Shackle (üst kemer) + bacaklar
    sx0, sx1 = cx - 150, cx + 150
    sy0, sy1 = 280, 660
    legw = 78
    midy = (sy0 + sy1) // 2
    body_y0 = 560
    for drawer, col in ((sd, (0, 0, 0, 90)), (d, metal_dark)):
        off = 16 if col[0] == 0 else 0  # gölge biraz aşağıda
        drawer.arc([sx0, sy0 + off, sx1, sy1 + off], start=180, end=360, fill=col, width=legw)
        drawer.rectangle([sx0, midy + off, sx0 + legw, body_y0 + 24 + off], fill=col)
        drawer.rectangle([sx1 - legw, midy + off, sx1, body_y0 + 24 + off], fill=col)

    # Kilit gövdesi (gölge + gövde)
    bw, bh = 470, 380
    bx0, bx1 = cx - bw // 2, cx + bw // 2
    by0, by1 = body_y0, body_y0 + bh
    sd.rounded_rectangle([bx0, by0 + 18, bx1, by1 + 18], radius=72, fill=(0, 0, 0, 110))

    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    img.alpha_composite(shadow)
    d = ImageDraw.Draw(img)

    # gövde: hafif dikey gradyan
    body = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    bdr = ImageDraw.Draw(body)
    for y in range(bh):
        t = y / bh
        bdr.line([(0, y), (bw, y)], fill=(lerp(body_top[0], metal[0], t),
                                          lerp(body_top[1], metal[1], t),
                                          lerp(body_top[2], metal[2], t), 255))
    bmask = Image.new("L", (bw, bh), 0)
    ImageDraw.Draw(bmask).rounded_rectangle([0, 0, bw - 1, bh - 1], radius=72, fill=255)
    img.paste(body, (bx0, by0), bmask)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([bx0, by0, bx1, by1], radius=72, outline=(255, 255, 255, 120), width=4)

    # Anahtar deliği
    kcx, kcy = cx, by0 + 150
    d.ellipse([kcx - 52, kcy - 52, kcx + 52, kcy + 52], fill=accent)
    d.polygon([(kcx - 26, kcy + 28), (kcx + 26, kcy + 28),
               (kcx + 46, by1 - 64), (kcx - 46, by1 - 64)], fill=accent)

    # Simgeye küçük "01" dokunuşu (şifre teması) — gövde üstünde değil, köşede soluk
    # (sade kalması için atlıyoruz)

    # Kaydet: çok boyutlu .ico + png önizleme
    base = img.resize((256, 256), Image.LANCZOS)
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    ico_path = os.path.join(HERE, "icon.ico")
    base.save(ico_path, format="ICO", sizes=sizes)
    img.resize((512, 512), Image.LANCZOS).save(os.path.join(HERE, "icon.png"))
    print("yazıldı:", ico_path)


if __name__ == "__main__":
    make()
