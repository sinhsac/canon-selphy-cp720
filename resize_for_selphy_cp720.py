#!/usr/bin/env python3
"""
resize_for_selphy_cp720.py
---------------------------------
Resize ảnh về đúng kích thước tối ưu cho máy in Canon SELPHY CP720
(máy in nhiệt thăng hoa, in cố định ở 300 DPI).

Vì máy in ở DPI cố định, in ảnh có độ phân giải CAO HƠN mức cần thiết
không giúp ảnh nét hơn - máy in sẽ tự downsample (thường bằng thuật
toán kém hơn Lanczos), đôi khi làm giảm chất lượng hoặc tăng thời
gian xử lý. Script này đưa ảnh về ĐÚNG số pixel cần thiết bằng thuật
toán resample chất lượng cao (Lanczos) + sharpen bù nhẹ, để đảm bảo
chất lượng tối đa khi in ra.

Khổ giấy hỗ trợ bởi CP720:
- postcard : 100 x 148 mm (~4x6 inch)     -> 1200 x 1800 px @300dpi (mặc định)
- l        : 89  x 127 mm (khổ L, 3.5x5") -> 1051 x 1500 px @300dpi
- card     : 54  x 86  mm (thẻ tín dụng)  -> 638  x 1016 px @300dpi

Về viền (padding):
- SELPHY in borderless bằng cách phóng ảnh lớn hơn khổ giấy một chút rồi
  cắt tràn (overscan/bleed) khoảng 2mm mỗi cạnh. Vì vậy padding 2mm gần
  như bị ăn hết. Muốn THẤY viền trắng thì nên dùng >= 4mm.
- Gợi ý: 4mm (viền mảnh, tinh tế - khuyên dùng), 5-6mm (viền rõ kiểu
  ảnh khung), hoặc kiểu polaroid: --padding 5 --padding-bottom 14.

Cách dùng:
    python resize_for_selphy_cp720.py input.jpg
    python resize_for_selphy_cp720.py input.jpg -o output.jpg --size postcard
    python resize_for_selphy_cp720.py ./anh_goc/ -o ./anh_in/ --size card
    python resize_for_selphy_cp720.py ./anh_goc/ -o ./anh_in/ --no-crop
    python resize_for_selphy_cp720.py ./anh_goc/ -o ./anh_in/ --size postcard --padding 4

Phụ thuộc:
    pip install Pillow piexif
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageOps, ImageFilter, ImageDraw, ImageFont
import piexif

try:
    from PIL.ExifTags import TAGS
except ImportError:  # pragma: no cover
    TAGS = {}

DPI = 300

# Font mono có sẵn trên hệ thống, dùng cho date stamp kiểu "đồng hồ số".
# Nếu không tìm thấy, script sẽ tự rơi về font mặc định của PIL.
DATE_FONT_CANDIDATES = [
    # Windows
    "C:/Windows/Fonts/consolab.ttf",   # Consolas Bold - gần nhất với date stamp máy film
    "C:/Windows/Fonts/courbd.ttf",     # Courier New Bold
    "C:/Windows/Fonts/arialbd.ttf",    # Arial Bold
    # Linux
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
    # macOS
    "/System/Library/Fonts/Supplemental/Courier New Bold.ttf",
]

# (width_mm, height_mm) - chiều dài luôn > chiều rộng, script sẽ tự
# xoay theo tỉ lệ khung ảnh gốc (ngang/dọc) cho phù hợp.
PAPER_SIZES_MM = {
    "postcard": (100, 148),   # khổ 4x6 - khổ chính, phổ biến nhất
    "l": (89, 127),           # khổ L (3.5x5 inch) - phổ biến ở VN/Nhật
    "card": (54, 86),         # khổ thẻ (credit card size)
}

SUPPORTED_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


def mm_to_px(mm: float, dpi: int = DPI) -> int:
    return round(mm / 25.4 * dpi)


def get_target_size(paper: str, source_is_landscape: bool) -> tuple[int, int]:
    """Trả về (width_px, height_px) theo đúng chiều của ảnh gốc."""
    w_mm, h_mm = PAPER_SIZES_MM[paper]
    w_px, h_px = mm_to_px(w_mm), mm_to_px(h_mm)
    # w_mm < h_mm mặc định (khổ dọc). Nếu ảnh gốc là ngang -> đảo lại.
    if source_is_landscape:
        w_px, h_px = h_px, w_px
    else:
        w_px, h_px = w_px, h_px
    return w_px, h_px


def get_padding_px(
    padding_mm: float,
    padding_bottom_mm: float | None,
    target_w: int,
    target_h: int,
) -> tuple[int, int, int, int]:
    """Trả về (left, top, right, bottom) tính bằng pixel.

    padding_bottom_mm cho phép làm viền dưới dày hơn (kiểu polaroid).
    """
    pad = max(0, mm_to_px(padding_mm))
    pad_bottom = pad if padding_bottom_mm is None else max(0, mm_to_px(padding_bottom_mm))

    # Chặn trường hợp padding quá lớn làm vùng ảnh còn lại <= 0.
    if pad * 2 >= target_w or pad + pad_bottom >= target_h:
        raise ValueError(
            f"Padding quá lớn cho khổ giấy này (khổ {target_w}x{target_h}px). "
            "Giảm --padding / --padding-bottom xuống."
        )
    return pad, pad, pad, pad_bottom


def get_photo_date(im: Image.Image, src_path: Path, source: str = "exif") -> datetime:
    """Lấy ngày của ảnh theo nguồn được chọn.

    - "exif"     : ngày chụp thực tế (DateTimeOriginal) - giống hệt cách máy
                   SELPHY tự làm khi in date-imprint từ thẻ nhớ. Nếu ảnh không
                   có EXIF thì tự rơi về ngày sửa file.
    - "created"  : ngày tạo file trên đĩa (trên Windows là creation time thật).
    - "modified" : ngày sửa file lần cuối.
    - "now"      : thời điểm chạy.
    """
    if source == "now":
        return datetime.now()
    if source == "created":
        return datetime.fromtimestamp(src_path.stat().st_ctime)
    if source == "modified":
        return datetime.fromtimestamp(src_path.stat().st_mtime)

    try:
        exif = im.getexif()
        # 36867 = DateTimeOriginal, 306 = DateTime (fallback)
        for tag_id in (36867, 306):
            raw = exif.get(tag_id)
            if raw:
                return datetime.strptime(str(raw).strip(), "%Y:%m:%d %H:%M:%S")
    except Exception:
        pass
    return datetime.fromtimestamp(src_path.stat().st_mtime)


def resolve_stamp_text(
    im: Image.Image,
    src_path: Path,
    date_source: str = "exif",
    date_format: str = "%d/%m/%Y",
    date_custom_text: str | None = None,
) -> str:
    """Tính chuỗi text sẽ đóng dấu. Gọi TRƯỚC khi resize/convert vì lúc đó
    EXIF còn nguyên."""
    if date_custom_text:
        return date_custom_text
    return get_photo_date(im, src_path, date_source).strftime(date_format)


def load_date_font(size: int) -> ImageFont.FreeTypeFont:
    for path in DATE_FONT_CANDIDATES:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size=size)


def draw_date_stamp(
    im: Image.Image,
    date_text: str,
    position: str = "bottom-right",
    color: str = "#FFB000",   # cam-vàng, giống date stamp máy film cũ
    margin_ratio: float = 0.025,
    size_ratio: float = 0.028,
    shadow: bool = True,
) -> Image.Image:
    """Đóng dấu ngày lên ảnh. size/margin tính theo tỉ lệ cạnh ngắn của
    ảnh nên luôn cân đối dù ảnh khổ nào."""
    im = im.convert("RGB")
    draw = ImageDraw.Draw(im)
    short_side = min(im.size)
    font_size = max(14, round(short_side * size_ratio))
    margin = max(6, round(short_side * margin_ratio))
    font = load_date_font(font_size)

    bbox = draw.textbbox((0, 0), date_text, font=font)
    text_w, text_h = bbox[2] - bbox[0], bbox[3] - bbox[1]

    positions = {
        "bottom-right": (im.width - text_w - margin, im.height - text_h - margin),
        "bottom-left": (margin, im.height - text_h - margin),
        "top-right": (im.width - text_w - margin, margin),
        "top-left": (margin, margin),
    }
    x, y = positions.get(position, positions["bottom-right"])
    x, y = x - bbox[0], y - bbox[1]  # bù offset của bbox

    if shadow:
        # Bóng đen mờ phía sau chữ để chữ luôn đọc được dù nền sáng/tối
        offset = max(1, font_size // 18)
        draw.text((x + offset, y + offset), date_text, font=font, fill=(0, 0, 0, 160))
    draw.text((x, y), date_text, font=font, fill=color)
    return im


def build_exif_bytes(original_exif_bytes: bytes | None) -> bytes:
    """Tạo bytes Exif an toàn cho CP720 — giữ nguyên thumbnail nhúng (IFD1).

    Pillow Image.Exif().load()/tobytes() sẽ XÓA thumbnail → máy CP720 báo "?".
    piexif load/dump giữ nguyên thumbnail và mọi IFD khác, chỉ sửa Orientation.
    """
    if original_exif_bytes:
        try:
            exif_dict = piexif.load(original_exif_bytes)
            # Ảnh đã xoay vật lý bằng ImageOps.exif_transpose →
            # Orientation phải = 1 để không bị xoay thêm lần nữa.
            if "0th" not in exif_dict:
                exif_dict["0th"] = {}
            exif_dict["0th"][piexif.ImageIFD.Orientation] = 1
            return piexif.dump(exif_dict)
        except Exception:
            # Exif gốc lỗi/lạ → giữ nguyên bytes (vẫn có thumbnail nếu có)
            return original_exif_bytes

    # Không có Exif gốc: tạo tối thiểu (DateTime + Orientation=1).
    # Ảnh loại này (đã chỉnh sửa / tải từ máy) vốn không có thumbnail
    # nên CP720 vẫn có thể báo "?" — nên dùng ảnh gốc từ camera/điện thoại.
    zeroth_ifd = {
        piexif.ImageIFD.Orientation: 1,
        piexif.ImageIFD.DateTime: datetime.now().strftime("%Y:%m:%d %H:%M:%S"),
    }
    return piexif.dump({"0th": zeroth_ifd})


def render_for_print(
    im: Image.Image,
    paper: str = "postcard",
    crop_to_fill: bool = True,
    sharpen: bool = True,
    stamp_text: str | None = None,
    date_position: str = "bottom-right",
    date_color: str = "#FFB000",
    padding_mm: float = 0.0,
    padding_bottom_mm: float | None = None,
    padding_color: str = "white",
    scale: float = 1.0,
) -> Image.Image:
    """Dựng ảnh thành đúng bố cục sẽ in ra và TRẢ VỀ ảnh (không ghi file).

    Ảnh đầu vào phải đã qua ImageOps.exif_transpose. Dùng chung cho cả CLI
    (ghi file) và GUI (xem trước), nên preview luôn khớp 100% với file xuất.

    scale < 1.0 dựng ở kích thước nhỏ hơn để preview nhanh, giữ nguyên mọi
    tỉ lệ bố cục.
    """
    if im.mode not in ("RGB", "L"):
        im = im.convert("RGB")

    src_w, src_h = im.size
    is_landscape = src_w >= src_h
    target_w, target_h = get_target_size(paper, is_landscape)

    pad_l, pad_t, pad_r, pad_b = get_padding_px(
        padding_mm, padding_bottom_mm, target_w, target_h
    )

    if scale != 1.0:
        target_w = max(1, round(target_w * scale))
        target_h = max(1, round(target_h * scale))
        pad_l, pad_t = round(pad_l * scale), round(pad_t * scale)
        pad_r, pad_b = round(pad_r * scale), round(pad_b * scale)

    # Vùng ảnh thực tế = khổ giấy trừ đi viền.
    inner_w = max(1, target_w - pad_l - pad_r)
    inner_h = max(1, target_h - pad_t - pad_b)

    if crop_to_fill:
        # Resize + center-crop để LẤP ĐẦY vùng ảnh đúng tỉ lệ,
        # không bị méo, không bị khoảng trắng thừa bên trong viền.
        im = ImageOps.fit(
            im,
            (inner_w, inner_h),
            method=Image.Resampling.LANCZOS,
            centering=(0.5, 0.5),
        )
    else:
        # Giữ nguyên toàn bộ ảnh, có thể có khoảng trắng (letterbox)
        # nếu tỉ lệ ảnh lệch so với vùng ảnh.
        im = im.copy()
        im.thumbnail((inner_w, inner_h), Image.Resampling.LANCZOS)

    if sharpen:
        # Bù lại độ nét bị mất nhẹ sau khi downsample - dùng UnsharpMask
        # nhẹ nhàng, tránh gây hạt/nhiễu khi in. Làm TRƯỚC khi dán lên
        # canvas để không tạo viền sáng (halo) ở mép giáp phần padding.
        im = im.filter(ImageFilter.UnsharpMask(radius=1.2, percent=60, threshold=2))

    if stamp_text:
        # Đóng dấu SAU khi đã resize để chữ luôn đúng tỉ lệ với ảnh in ra,
        # không bị mờ/vỡ do resize lại sau khi vẽ chữ. Đóng trước khi dán
        # lên canvas để dấu ngày nằm TRONG ảnh, không lấn ra viền trắng.
        im = draw_date_stamp(
            im, stamp_text,
            position=date_position,
            color=date_color,
        )

    if im.size != (target_w, target_h):
        # Dán ảnh vào giữa vùng ảnh của khổ giấy, phần còn lại là viền.
        canvas = Image.new("RGB", (target_w, target_h), padding_color)
        offset = (
            pad_l + (inner_w - im.width) // 2,
            pad_t + (inner_h - im.height) // 2,
        )
        canvas.paste(im.convert("RGB"), offset)
        im = canvas

    return im


def process_image(
    src_path: Path,
    dst_path: Path,
    paper: str = "postcard",
    crop_to_fill: bool = True,
    quality: int = 95,
    sharpen: bool = True,
    date_stamp: bool = False,
    date_source: str = "exif",
    date_format: str = "%d/%m/%Y",
    date_custom_text: str = None,
    date_position: str = "bottom-right",
    date_color: str = "#FFB000",
    padding_mm: float = 0.0,
    padding_bottom_mm: float | None = None,
    padding_color: str = "white",
) -> None:
    with Image.open(src_path) as im:
        # Lấy Exif GỐC trước khi resize - máy CP720 (đời 2006) BẮT BUỘC ảnh
        # phải có Exif hợp lệ + thumbnail nhúng mới hiển thị được, thiếu là
        # hiện dấu "?" ngay cả khi file JPEG hoàn toàn bình thường.
        original_exif_bytes = im.info.get("exif")

        # Lấy ngày TRƯỚC khi resize (EXIF sẽ mất sau khi convert/resize)
        stamp_text = None
        if date_stamp:
            stamp_text = resolve_stamp_text(
                im, src_path, date_source, date_format, date_custom_text
            )

        # Tôn trọng thông tin xoay ảnh từ EXIF (chụp bằng điện thoại hay bị xoay sai)
        im = ImageOps.exif_transpose(im)

        im = render_for_print(
            im,
            paper=paper,
            crop_to_fill=crop_to_fill,
            sharpen=sharpen,
            stamp_text=stamp_text,
            date_position=date_position,
            date_color=date_color,
            padding_mm=padding_mm,
            padding_bottom_mm=padding_bottom_mm,
            padding_color=padding_color,
        )
        target_w, target_h = im.size
        has_padding = padding_mm > 0 or bool(padding_bottom_mm)

        dst_path.parent.mkdir(parents=True, exist_ok=True)

        # Exif cho CP720: BẮT BUỘC giữ thumbnail nhúng (IFD1).
        # Pillow Image.Exif().load()/tobytes() sẽ XÓA thumbnail → máy báo "?".
        # piexif load → sửa Orientation=1 → dump giữ nguyên thumbnail + mọi tag.
        out_exif_bytes = build_exif_bytes(original_exif_bytes)

        im.save(
            dst_path,
            format="JPEG",
            quality=quality,
            dpi=(DPI, DPI),
            subsampling=2,      # 4:2:0 - chuẩn JPEG phổ biến nhất, tương thích
                                 # với chip giải mã phần cứng đời cũ.
            optimize=False,     # QUAN TRỌNG: dùng bảng Huffman CHUẨN cố định
                                 # (giống hệt Windows Paint xuất ra) thay vì bảng
                                 # tối ưu tùy biến theo từng ảnh. Máy in đời cũ như
                                 # CP720 có chip giải mã chỉ đọc được bảng chuẩn,
                                 # gặp bảng tùy biến (dù vẫn là JPEG hợp lệ) sẽ báo
                                 # "?" không nhận diện được ảnh. optimize=False chỉ
                                 # làm file to hơn một chút, KHÔNG ảnh hưởng chất
                                 # lượng ảnh (chỉ ảnh hưởng cách nén, không phải
                                 # cách mã hoá màu/độ chi tiết).
            exif=out_exif_bytes,
        )
        pad_note = ""
        if has_padding:
            pad_note = (
                f", viền {padding_mm:g}mm"
                + (f"/dưới {padding_bottom_mm:g}mm" if padding_bottom_mm is not None else "")
            )
        print(f"OK  {src_path.name} -> {dst_path.name}  "
              f"({target_w}x{target_h}px @ {DPI}dpi{pad_note})")


def collect_inputs(input_path: Path):
    if input_path.is_file():
        yield input_path
    elif input_path.is_dir():
        for p in sorted(input_path.iterdir()):
            if p.suffix.lower() in SUPPORTED_EXT:
                yield p


def main():
    parser = argparse.ArgumentParser(description="Resize ảnh tối ưu cho Canon SELPHY CP720")
    parser.add_argument("input", type=Path, help="File ảnh hoặc thư mục chứa ảnh")
    parser.add_argument("-o", "--output", type=Path, default=None,
                         help="File/thư mục output (mặc định: thêm hậu tố _selphy)")
    parser.add_argument("--size", choices=PAPER_SIZES_MM.keys(), default="l",
                         help="Khổ giấy in (mặc định: l = 3.5x5\")")
    parser.add_argument("--no-crop", action="store_true",
                         help="Không crop, giữ toàn bộ ảnh (có thể có viền trắng)")
    parser.add_argument("--quality", type=int, default=95, help="Chất lượng JPEG (1-100)")
    parser.add_argument("--no-sharpen", action="store_true", help="Tắt sharpen bù sau resize")

    # --- Padding / viền ---
    parser.add_argument("--padding", type=float, default=0.0,
                         help="Viền quanh ảnh, tính bằng mm (mặc định 0 = tràn viền). "
                              "SELPHY in borderless cắt tràn ~2mm mỗi cạnh nên nên "
                              "dùng >= 4mm mới thấy viền. Gợi ý: 4 (mảnh), 5-6 (rõ).")
    parser.add_argument("--padding-bottom", type=float, default=None,
                         help="Viền dưới riêng, mm (kiểu polaroid: --padding 5 "
                              "--padding-bottom 14). Mặc định bằng --padding.")
    parser.add_argument("--padding-color", default="white",
                         help="Màu viền (tên màu hoặc hex, vd '#F2EFE9'). Mặc định trắng.")

    # --- Date stamp ---
    parser.add_argument("--date-stamp", action="store_true",
                         help="Đóng dấu ngày lên ảnh")
    parser.add_argument("--date-source",
                         choices=["exif", "created", "modified", "now"], default="exif",
                         help="Nguồn ngày: 'exif' = ngày chụp thực tế (mặc định), "
                              "'created' = ngày tạo file, 'modified' = ngày sửa file, "
                              "'now' = ngày hiện tại lúc chạy script")
    parser.add_argument("--date-format", default="%d/%m/%Y",
                         help="Định dạng ngày kiểu strftime, mặc định 'DD/MM/YYYY'")
    parser.add_argument("--date-text", default=None,
                         help="Ghi đè: dùng đúng chuỗi text này thay vì tính ngày tự động "
                              "(ví dụ '--date-text \"Đám cưới 20/09/2026\"')")
    parser.add_argument("--date-position",
                         choices=["bottom-right", "bottom-left", "top-right", "top-left"],
                         default="bottom-right", help="Vị trí đóng dấu ngày")
    parser.add_argument("--date-color", default="#FFB000",
                         help="Màu chữ ngày, dạng hex, mặc định cam-vàng kiểu máy film cũ")
    args = parser.parse_args()

    if not args.input.exists():
        print(f"Không tìm thấy: {args.input}", file=sys.stderr)
        sys.exit(1)

    inputs = list(collect_inputs(args.input))
    if not inputs:
        print("Không tìm thấy ảnh hợp lệ.", file=sys.stderr)
        sys.exit(1)

    # Kiểm tra padding sớm, dựa trên cạnh ngắn nhất của khổ giấy.
    short_mm = min(PAPER_SIZES_MM[args.size])
    try:
        short_px = mm_to_px(short_mm)
        get_padding_px(args.padding, args.padding_bottom, short_px, short_px)
    except ValueError as e:
        print(e, file=sys.stderr)
        sys.exit(1)

    is_batch = args.input.is_dir()
    if args.output is None:
        args.output = (
            args.input.parent / f"{args.input.name}_selphy" if is_batch
            else args.input.with_stem(args.input.stem + "_selphy").with_suffix(".jpg")
        )

    for src in inputs:
        if is_batch:
            dst = args.output / (src.stem + ".jpg")
        else:
            dst = args.output
        process_image(
            src, dst,
            paper=args.size,
            crop_to_fill=not args.no_crop,
            quality=args.quality,
            sharpen=not args.no_sharpen,
            date_stamp=args.date_stamp,
            date_source=args.date_source,
            date_format=args.date_format,
            date_custom_text=args.date_text,
            date_position=args.date_position,
            date_color=args.date_color,
            padding_mm=args.padding,
            padding_bottom_mm=args.padding_bottom,
            padding_color=args.padding_color,
        )

    print(f"\nHoàn tất {len(inputs)} ảnh. Khổ: {args.size} @ {DPI}dpi"
          + (f", viền {args.padding:g}mm." if args.padding else "."))
    if args.padding:
        print("Lưu ý: trên máy CP720 hãy chọn chế độ in 'Bordered' (có viền) "
              "để máy không phóng-cắt tràn làm mất viền bạn vừa thêm.")


if __name__ == "__main__":
    main()
