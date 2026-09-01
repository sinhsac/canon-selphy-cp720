#!/usr/bin/env python3
"""Sinh assets/icon.ico cho file exe.

Icon được vẽ bằng code thay vì commit file binary vào repo, nên cả build ở
máy mình và build trên GitHub Actions đều tạo ra icon giống nhau.

Hình: nền xanh bo góc (màu nhấn của app) + tấm postcard trắng, bên trong là
khung ảnh có chừa viền trắng - đúng ý tưởng chính của app - kèm vạch cam nhỏ
tượng trưng cho dấu ngày.
"""

from pathlib import Path

from PIL import Image, ImageDraw

ACCENT = (37, 99, 235)
ACCENT_DARK = (29, 78, 216)
PAPER = (255, 255, 255)
SKY = (125, 200, 247)
GROUND = (74, 163, 112)
SUN = (255, 214, 102)
STAMP = (255, 176, 0)

SIZE = 1024  # vẽ lớn rồi thu nhỏ để các cạnh mượt
OUT = Path(__file__).resolve().parent.parent / "assets" / "icon.ico"
ICO_SIZES = [16, 24, 32, 48, 64, 128, 256]


def draw_icon(s: int) -> Image.Image:
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # nền xanh bo góc, có dải sáng chéo nhẹ cho đỡ phẳng
    d.rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * 0.22), fill=ACCENT_DARK)
    d.rounded_rectangle([0, 0, s - 1, int(s * 0.72)], radius=int(s * 0.22), fill=ACCENT)

    # tấm giấy postcard (tỉ lệ 100x148 nằm ngang cho dễ nhìn ở cỡ nhỏ)
    pw, ph = int(s * 0.70), int(s * 0.50)
    px, py = (s - pw) // 2, (s - ph) // 2
    d.rounded_rectangle([px, py, px + pw, py + ph], radius=int(s * 0.045), fill=PAPER)

    # vùng ảnh bên trong, chừa viền trắng -> chính là padding
    m = int(s * 0.055)
    ix0, iy0, ix1, iy1 = px + m, py + m, px + pw - m, py + ph - m
    horizon = iy0 + int((iy1 - iy0) * 0.62)
    d.rectangle([ix0, iy0, ix1, horizon], fill=SKY)
    d.rectangle([ix0, horizon, ix1, iy1], fill=GROUND)
    r = int(s * 0.035)
    cx, cy = ix0 + int((ix1 - ix0) * 0.26), iy0 + int((horizon - iy0) * 0.42)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=SUN)
    # đường đồi thoải cho ảnh có hình khối
    d.polygon([(ix0, horizon), (ix0 + (ix1 - ix0) * 0.45, horizon - (iy1 - iy0) * 0.22),
               (ix0 + (ix1 - ix0) * 0.78, horizon)], fill=(60, 140, 96))

    # dấu ngày ở góc dưới phải vùng ảnh
    bw, bh = int((ix1 - ix0) * 0.30), max(2, int(s * 0.022))
    bx1, by1 = ix1 - int(s * 0.022), iy1 - int(s * 0.030)
    d.rounded_rectangle([bx1 - bw, by1 - bh, bx1, by1], radius=bh // 2, fill=STAMP)
    return img


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    base = draw_icon(SIZE)
    frames = [base.resize((n, n), Image.Resampling.LANCZOS) for n in ICO_SIZES]
    frames[-1].save(OUT, format="ICO",
                    sizes=[(n, n) for n in ICO_SIZES], append_images=frames[:-1])
    print(f"Da tao {OUT} ({', '.join(f'{n}x{n}' for n in ICO_SIZES)})")


if __name__ == "__main__":
    main()
