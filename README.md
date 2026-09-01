# SELPHY CP720 · Chuẩn bị ảnh in

Công cụ resize ảnh hàng loạt cho máy in nhiệt **Canon SELPHY CP720**, có giao diện đồ hoạ và cả bản dòng lệnh.

CP720 in ở **300 DPI cố định**. Đưa ảnh 24MP vào không làm ảnh nét hơn — máy sẽ tự thu nhỏ bằng thuật toán kém hơn, đôi khi còn làm giảm chất lượng. Công cụ này đưa ảnh về **đúng số pixel máy cần** bằng Lanczos + sharpen bù nhẹ, thêm viền trắng để ảnh không bị cắt tràn, và đóng dấu ngày nếu bạn muốn.

## Dùng ngay (không cần cài Python)

Tải `SelphyCP720.exe` ở mục [Releases](../../releases) rồi bấm đúp. Chỉ một file, không cần cài đặt gì.

## Dùng từ source

```
start.bat
```

`start.bat` tự tìm Python, tự cài thư viện thiếu, rồi mở giao diện. Cần **Python 3.10+** (khi cài nhớ tick *Add python.exe to PATH*).

Muốn cài tay:

```bash
pip install -r requirements.txt
python selphy_gui.py
```

## Giao diện có gì

| Chức năng | Mô tả |
|---|---|
| Import | Thêm từng ảnh hoặc cả thư mục, có tuỳ chọn quét thư mục con |
| Lưới ảnh | Ảo hoá — mở 5000 ảnh vẫn mượt, chỉ dựng những ô đang nhìn thấy |
| Xem trước | Bấm đúp một ảnh: so sánh gốc vs sau khi resize, khung xanh chỉ rõ phần bị cắt |
| Đánh dấu tiến độ | Ảnh nào xong thì bị làm mờ + gắn dấu ✓, chạy lại chỉ xử lý ảnh còn thiếu |
| Khổ giấy | Postcard 100×148, khổ L 89×127, Card 54×86 (mm) |
| Viền | Preset hoặc tự chỉnh mm, có kiểu polaroid viền dưới dày, chọn được màu viền |
| Dấu ngày | 4 nguồn ngày, 10 preset format, hoặc tự viết mã strftime, có ví dụ hiện trực tiếp |

Cấu hình được lưu vào `selphy_gui_settings.json` nên lần mở sau giữ nguyên lựa chọn.

## Viền nên đặt bao nhiêu

SELPHY in borderless bằng cách phóng ảnh lớn hơn khổ giấy rồi cắt tràn (**overscan ~2mm mỗi cạnh**). Nghĩa là:

- Viền **2mm** gần như bị ăn hết, không thấy gì.
- Viền **4mm** — khuyên dùng. Viền mảnh, tinh tế, an toàn với overscan.
- Viền **5–6mm** — viền rõ, kiểu ảnh có khung.
- Kiểu **polaroid** — 5mm ba cạnh, 14mm cạnh dưới.

> **Quan trọng:** khi dùng viền, trên máy CP720 phải chọn chế độ in **Bordered** (có viền). Nếu để Borderless, máy vẫn phóng-cắt và ăn mất phần viền bạn vừa thêm.

## Dấu ngày

Nguồn ngày: **ngày chụp (EXIF)** · **ngày tạo file** · **ngày sửa file** · **hôm nay**. Hoặc ghi đè bằng chữ cố định, ví dụ `Đám cưới 20/09/2026`.

Mã format hay dùng:

| Mã | Ý nghĩa | Ví dụ |
|---|---|---|
| `%d` | ngày | `31` |
| `%m` | tháng | `12` |
| `%Y` | năm 4 số | `2026` |
| `%y` | năm 2 số | `26` |
| `%H` `%M` | giờ, phút | `18` `30` |
| `%b` | tên tháng viết tắt | `Dec` |

Ví dụ: `%d/%m/%Y` → `31/12/2026`, `%d/%m/%Y %H:%M` → `31/12/2026 18:30`.

Dấu ngày được đóng **sau khi resize** nên chữ luôn nét và đúng tỉ lệ, và đóng **trước khi ghép viền** nên chữ nằm trong ảnh chứ không lấn ra viền trắng.

## Bản dòng lệnh

Dùng khi muốn xử lý tự động hoặc gộp vào script khác:

```bash
# Cả thư mục, khổ postcard, viền 4mm
python resize_for_selphy_cp720.py ./anh_goc/ -o ./anh_in/ --size postcard --padding 4

# Giữ toàn bộ ảnh (không crop) + kiểu polaroid
python resize_for_selphy_cp720.py ./anh_goc/ -o ./anh_in/ --no-crop --padding 5 --padding-bottom 14

# Đóng dấu ngày tạo file
python resize_for_selphy_cp720.py ./anh_goc/ -o ./anh_in/ --padding 4 \
    --date-stamp --date-source created --date-format "%d/%m/%Y"
```

`in_anh.bat` là ví dụ sẵn dùng. Xem hết tuỳ chọn: `python resize_for_selphy_cp720.py --help`.

Các tuỳ chọn chính:

| Tuỳ chọn | Mặc định | Ghi chú |
|---|---|---|
| `--size` | `l` | `postcard` / `l` / `card` — **nhớ truyền đúng khổ giấy đang dùng** |
| `--padding` | `0` | mm, viền quanh ảnh |
| `--padding-bottom` | = `--padding` | mm, viền dưới riêng |
| `--padding-color` | `white` | tên màu hoặc hex |
| `--no-crop` | tắt | giữ toàn bộ ảnh thay vì cắt lấp đầy |
| `--date-stamp` | tắt | bật đóng dấu ngày |
| `--date-source` | `exif` | `exif` / `created` / `modified` / `now` |
| `--quality` | `95` | chất lượng JPEG |
| `--no-sharpen` | tắt | bỏ bước sharpen bù |

## Tự build file exe

```
build_exe.bat
```

Kết quả: `dist\SelphyCP720.exe` (~20MB, một file duy nhất). Script tự cài PyInstaller, sinh icon, rồi đóng gói theo `selphy_gui.spec`.

## Tạo release trên GitHub

Workflow `.github/workflows/release.yml` tự build exe trên `windows-latest` và đính vào release khi bạn đẩy tag:

```bash
git tag v1.0.0
git push origin v1.0.0
```

Vài phút sau, release `v1.0.0` sẽ có sẵn `SelphyCP720.exe` và file zip kèm README. Muốn build thử mà chưa tạo release thì chạy workflow bằng tay (**Actions → Release → Run workflow**), file exe sẽ nằm ở phần artifacts.

## Xử lý sự cố

**Máy CP720 hiện dấu `?` thay vì ảnh.** Máy đời 2006 này khó tính với JPEG:

- Ảnh **bắt buộc phải có EXIF hợp lệ kèm thumbnail nhúng**. Công cụ dùng `piexif` để giữ nguyên thumbnail gốc (thư viện Pillow sẽ xoá thumbnail này). Nhưng ảnh vốn không có thumbnail — như ảnh tải về hoặc đã qua chỉnh sửa — thì không thể tự sinh ra được, nên hãy ưu tiên dùng ảnh gốc từ máy ảnh hoặc điện thoại.
- Ảnh được ghi với **bảng Huffman chuẩn** (`optimize=False`) vì chip giải mã của CP720 không đọc được bảng tối ưu tùy biến.

**Ảnh bị cắt mất viền.** Kiểm tra hai thứ: đã chọn đúng khổ giấy chưa (khổ L và postcard tỉ lệ khác nhau, chọn sai là máy phóng-cắt), và đã đặt máy về chế độ **Bordered** chưa.

**Windows cảnh báo file exe không an toàn.** File không có chứng chỉ ký số nên SmartScreen sẽ cảnh báo: chọn *More info* → *Run anyway*. Nếu không thoải mái, chạy từ source bằng `start.bat`.

**Dấu ngày bị mờ hoặc font xấu.** Công cụ tìm font mono đậm của hệ thống (Consolas, Courier New, DejaVu Sans Mono). Không có font nào thì rơi về font bitmap mặc định của Pillow, trông kém hơn.

## Cấu trúc

```
selphy_gui.py                 giao diện (customtkinter) — không chứa logic xử lý ảnh
resize_for_selphy_cp720.py    lõi xử lý ảnh + bản dòng lệnh
selphy_gui.spec               cấu hình đóng gói PyInstaller
tools/make_icon.py            sinh assets/icon.ico
start.bat                     mở giao diện
build_exe.bat                 build exe
in_anh.bat                    ví dụ chạy bản dòng lệnh
```

GUI và CLI dùng chung một hàm `render_for_print()`, nên ảnh xem trước khớp đúng với file xuất ra, chỉ khác độ phân giải.

## Yêu cầu

Python 3.10+ · Pillow · piexif · customtkinter (xem `requirements.txt`)
