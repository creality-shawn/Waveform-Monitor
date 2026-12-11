# -*- coding: utf-8 -*-
"""生成「多机位波形实时监控器」快捷方式图标（科技蓝扁平波形风格）。"""
from PIL import Image, ImageDraw, ImageFilter, ImageFont
import os

S = 1024  # 超采样分辨率，向下采样出清晰边缘

# ---------- 配色 ----------
BG_TOP = (18, 58, 99)        # 深蓝（上）
BG_BOT = (9, 33, 58)         # 深蓝（下）
SCREEN = (8, 30, 52)         # 内屏
GRID = (35, 82, 128)         # 网格
ORANGE = (255, 165, 60)      # Src 原始波形
CYAN = (63, 224, 208)        # Ftr 滤波波形
RED = (255, 91, 91)          # 拐点标记
WHITE = (235, 245, 255)


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def catmull_rom(pts, per_seg=14):
    out = []
    p = [pts[0]] + pts + [pts[-1]]
    for i in range(1, len(p) - 2):
        p0, p1, p2, p3 = p[i - 1], p[i], p[i + 1], p[i + 2]
        for j in range(per_seg):
            t = j / per_seg
            t2, t3 = t * t, t * t * t
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t +
                       (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 +
                       (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t +
                       (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 +
                       (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            out.append((round(x), round(y)))
    out.append(pts[-1])
    return out


def main():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    m = int(S * 0.055)
    r = int(S * 0.23)
    mask = Image.new("L", (S, S), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([m, m, S - m, S - m], radius=r, fill=255)
    bg = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bg)
    for y in range(S):
        c = lerp(BG_TOP, BG_BOT, y / S)
        bd.line([(0, y), (S, y)], fill=c + (255,))
    img.paste(bg, (0, 0), mask)
    d = ImageDraw.Draw(img)

    s0, s1 = int(S * 0.135), int(S * 0.865)
    d.rounded_rectangle([s0, s0, s1, s1], radius=int(S * 0.10),
                        fill=SCREEN + (255,), outline=(46, 104, 156, 255), width=int(S * 0.006))

    for i in range(1, 6):
        x = s0 + (s1 - s0) * i / 6
        y = s0 + (s1 - s0) * i / 6
        d.line([(x, s0), (x, s1)], fill=GRID + (95,), width=int(S * 0.004))
        d.line([(s0, y), (s1, y)], fill=GRID + (95,), width=int(S * 0.004))

    def to_px(points):
        return [(s0 + (s1 - s0) * x, s0 + (s1 - s0) * y) for x, y in points]

    wave_main = [(0.04, 0.68), (0.12, 0.68), (0.18, 0.61), (0.26, 0.68),
                 (0.32, 0.68), (0.37, 0.50), (0.43, 0.19), (0.47, 0.72),
                 (0.53, 0.58), (0.60, 0.68), (0.70, 0.68), (0.75, 0.56),
                 (0.81, 0.68), (0.96, 0.68)]
    wave_sub = [(0.04, 0.76), (0.14, 0.76), (0.20, 0.70), (0.28, 0.76),
                (0.35, 0.64), (0.43, 0.43), (0.49, 0.74), (0.56, 0.66),
                (0.64, 0.76), (0.74, 0.76), (0.80, 0.66), (0.88, 0.76),
                (0.96, 0.76)]

    main_pts = catmull_rom(to_px(wave_main), 16)
    sub_pts = catmull_rom(to_px(wave_sub), 16)

    # 光晕：单独图层 + 高斯模糊，再合成，避免锯齿
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.line(sub_pts, fill=CYAN + (150,), width=int(S * 0.030), joint="curve")
    gd.line(sub_pts, fill=CYAN + (150,), width=int(S * 0.030), joint="curve")
    gd.line(main_pts, fill=ORANGE + (150,), width=int(S * 0.032), joint="curve")
    gd.line(main_pts, fill=ORANGE + (150,), width=int(S * 0.032), joint="curve")
    glow = glow.filter(ImageFilter.GaussianBlur(int(S * 0.018)))
    img = Image.alpha_composite(img, glow)
    d = ImageDraw.Draw(img)

    d.line(sub_pts, fill=CYAN + (255,), width=int(S * 0.020), joint="curve")
    d.line(main_pts, fill=ORANGE + (255,), width=int(S * 0.024), joint="curve")

    # 拐点红色虚线 + 标记
    kx = s0 + (s1 - s0) * 0.43
    y0, y1 = s0 + int(S * 0.070), s1 - int(S * 0.070)
    step = int(S * 0.032)
    y = y0
    while y < y1:
        d.line([(kx, y), (kx, min(y + step // 2, y1))], fill=RED + (230,), width=int(S * 0.009))
        y += step
    ky = s0 + (s1 - s0) * 0.19
    rr = int(S * 0.020)
    d.ellipse([kx - rr, ky - rr, kx + rr, ky + rr], fill=RED + (255,),
              outline=WHITE + (255,), width=int(S * 0.005))

    # 右下角小字 V1（避开波形）
    try:
        f = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", int(S * 0.072))
        txt = "V1"
        bb = d.textbbox((0, 0), txt, font=f)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        d.text((s1 - tw - int(S * 0.035), s1 - th - int(S * 0.030)), txt,
               font=f, fill=WHITE + (225,))
    except Exception:
        pass

    base = os.path.dirname(os.path.abspath(__file__))
    preview = os.path.join(base, "图标预览.png")
    img.resize((512, 512), Image.LANCZOS).save(preview)

    ico = os.path.join(base, "多机位波形实时监控器.ico")
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    img.save(ico, format="ICO", sizes=sizes)
    print("预览:", preview)
    print("图标:", ico, os.path.getsize(ico), "bytes")


if __name__ == "__main__":
    main()
