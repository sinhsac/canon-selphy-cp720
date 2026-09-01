#!/usr/bin/env python3
"""
selphy_gui.py
---------------------------------
Giao diện đồ hoạ cho resize_for_selphy_cp720.py — chuẩn bị ảnh in trên
máy Canon SELPHY CP720.

Điểm chính:
- Import nhiều ảnh hoặc cả thư mục (có thể quét thư mục con).
- Lưới thumbnail ẢO HOÁ (virtual scrolling): chỉ dựng đúng những ô đang
  nhìn thấy nên mở vài nghìn ảnh vẫn mượt, không treo.
- Thumbnail giải mã ở luồng riêng + dùng JPEG draft() nên load rất nhanh.
- Xem trước GỐC vs SAU KHI RESIZE, có khung nét đứt chỉ rõ vùng sẽ bị cắt.
- Batch resize chạy nền, ảnh nào xong thì được "mask" (làm mờ + dấu ✓).
- Cấu hình khổ giấy, viền (padding), và dấu ngày với format tuỳ ý.

Chạy:
    python selphy_gui.py

Phụ thuộc:
    pip install Pillow piexif customtkinter
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import customtkinter as ctk
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox

from PIL import Image, ImageEnhance, ImageOps, ImageTk

import resize_for_selphy_cp720 as core

# ---------------------------------------------------------------- bảng màu
BG = "#F4F6FA"
CARD = "#FFFFFF"
CARD_ALT = "#FAFBFD"
BORDER = "#E3E8EF"
TEXT = "#1F2937"
MUTED = "#7B8794"
ACCENT = "#2563EB"
ACCENT_HOVER = "#1D4ED8"
OK_COLOR = "#16A34A"
ERR_COLOR = "#DC2626"
SKIP_COLOR = "#CA8A04"

THUMB_BOX = 148
TILE_W = 168
TILE_H = 182
GAP = 12
GRID_PAD = 14

SETTINGS_FILE = Path(__file__).with_name("selphy_gui_settings.json")

# Các preset format ngày: (nhãn hiển thị, chuỗi strftime)
DATE_FORMAT_PRESETS = [
    ("31/12/2026", "%d/%m/%Y"),
    ("31.12.2026", "%d.%m.%Y"),
    ("31-12-2026", "%d-%m-%Y"),
    ("31/12/26", "%d/%m/%y"),
    ("2026/12/31", "%Y/%m/%d"),
    ("2026.12.31", "%Y.%m.%d"),
    ("31/12/2026 18:30", "%d/%m/%Y %H:%M"),
    ("18:30 31/12/2026", "%H:%M %d/%m/%Y"),
    ("31 Dec 2026", "%d %b %Y"),
    ("Thg 12 2026", "%m/%Y"),
]

PAPER_LABELS = {
    "Postcard": "postcard",
    "Khổ L": "l",
    "Card": "card",
}
PAPER_LABELS_INV = {v: k for k, v in PAPER_LABELS.items()}

DATE_SOURCE_LABELS = {
    "Ngày chụp (EXIF)": "exif",
    "Ngày tạo file": "created",
    "Ngày sửa file": "modified",
    "Hôm nay": "now",
}
DATE_SOURCE_LABELS_INV = {v: k for k, v in DATE_SOURCE_LABELS.items()}

POSITION_LABELS = {
    "Dưới phải": "bottom-right",
    "Dưới trái": "bottom-left",
    "Trên phải": "top-right",
    "Trên trái": "top-left",
}
POSITION_LABELS_INV = {v: k for k, v in POSITION_LABELS.items()}

PADDING_PRESETS = {
    "Tràn viền": (0.0, None),
    "4 mm": (4.0, None),
    "6 mm": (6.0, None),
    "Polaroid": (5.0, 14.0),
    "Tuỳ chỉnh": None,
}

STATUS_PENDING = "pending"
STATUS_RUNNING = "running"
STATUS_DONE = "done"
STATUS_SKIPPED = "skipped"
STATUS_ERROR = "error"


# ------------------------------------------------------------------ helpers
def human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def ellipsize(text: str, limit: int = 22) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def format_sample(fmt: str) -> str:
    """Render thử format ngày để hiện ví dụ trực tiếp trong giao diện."""
    try:
        return datetime.now().strftime(fmt)
    except Exception:
        return "format không hợp lệ"


def load_thumb_image(path: Path, box: int = THUMB_BOX) -> Image.Image:
    """Đọc ảnh ở độ phân giải thấp nhất có thể rồi thu nhỏ.

    draft() cho phép bộ giải mã JPEG bỏ qua phần lớn dữ liệu ngay khi decode
    (nhanh hơn nhiều lần so với đọc full rồi resize) — đây là chìa khoá để
    lưới thumbnail không treo với ảnh 20-50MP.
    """
    with Image.open(path) as im:
        try:
            im.draft("RGB", (box * 2, box * 2))
        except Exception:
            pass
        im = ImageOps.exif_transpose(im)
        if im.mode != "RGB":
            im = im.convert("RGB")
        im.thumbnail((box, box), Image.Resampling.BILINEAR)
        return ImageOps.expand(im, border=1, fill=BORDER)


def mask_thumb_image(im: Image.Image) -> Image.Image:
    """Biến thumbnail thành dạng đã-xử-lý: nhạt màu + sáng lên, để mắt
    phân biệt ngay ảnh nào đã resize xong trong lưới."""
    faded = ImageEnhance.Color(im).enhance(0.18)
    faded = ImageEnhance.Brightness(faded).enhance(1.12)
    return Image.blend(faded, Image.new("RGB", faded.size, "white"), 0.42)


def crop_rect_for_fit(src_w: int, src_h: int, tgt_w: int, tgt_h: int):
    """Vùng sẽ được GIỮ LẠI khi crop lấp đầy (khớp logic ImageOps.fit)."""
    src_ratio = src_w / src_h
    tgt_ratio = tgt_w / tgt_h
    if src_ratio > tgt_ratio:
        cw = src_h * tgt_ratio
        ch = src_h
    else:
        cw = src_w
        ch = src_w / tgt_ratio
    x0 = (src_w - cw) / 2
    y0 = (src_h - ch) / 2
    return x0, y0, x0 + cw, y0 + ch


class PhotoItem:
    """Một ảnh trong danh sách. Chỉ giữ metadata nhẹ - thumbnail nằm ở
    ThumbStore và bị giải phóng theo LRU nên danh sách vài nghìn ảnh vẫn
    chỉ tốn vài MB RAM."""

    __slots__ = ("path", "status", "message", "out_path")

    def __init__(self, path: Path):
        self.path = path
        self.status = STATUS_PENDING
        self.message = ""
        self.out_path: Path | None = None

    @property
    def name(self) -> str:
        return self.path.name


class ThumbStore:
    """Cache thumbnail có giới hạn (LRU) + sinh thumbnail ở luồng nền.

    Luồng nền chỉ trả về PIL.Image; việc chuyển sang PhotoImage phải làm ở
    main thread vì Tk không thread-safe.
    """

    def __init__(self, tk_root: tk.Misc, max_items: int = 500, workers: int = 4):
        self.root = tk_root
        self.max_items = max_items
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="thumb")
        self._results: queue.Queue = queue.Queue()
        self._cache: OrderedDict[Path, Image.Image] = OrderedDict()
        self._photo: OrderedDict[tuple[Path, bool], ImageTk.PhotoImage] = OrderedDict()
        self._pending: set[Path] = set()
        self._failed: set[Path] = set()
        self.on_ready = None  # callback() khi có thumbnail mới sẵn sàng

    def shutdown(self):
        self._pool.shutdown(wait=False, cancel_futures=True)

    def request(self, path: Path):
        if path in self._cache or path in self._pending or path in self._failed:
            return
        self._pending.add(path)
        self._pool.submit(self._work, path)

    def _work(self, path: Path):
        try:
            self._results.put((path, load_thumb_image(path), None))
        except Exception as exc:  # ảnh lỗi/không đọc được
            self._results.put((path, None, str(exc)))

    def drain(self) -> bool:
        """Gọi từ main thread. Trả về True nếu có thumbnail mới."""
        got = False
        while True:
            try:
                path, img, err = self._results.get_nowait()
            except queue.Empty:
                break
            self._pending.discard(path)
            if img is None:
                self._failed.add(path)
            else:
                self._cache[path] = img
                self._trim()
            got = True
        return got

    def _trim(self):
        while len(self._cache) > self.max_items:
            old, _ = self._cache.popitem(last=False)
            self._photo.pop((old, False), None)
            self._photo.pop((old, True), None)

    def failed(self, path: Path) -> bool:
        return path in self._failed

    def photo(self, path: Path, masked: bool = False) -> ImageTk.PhotoImage | None:
        """PhotoImage sẵn dùng cho canvas, hoặc None nếu chưa load xong
        (lúc đó ô sẽ vẽ placeholder và thumbnail được đặt hàng ở luồng nền)."""
        key = (path, masked)
        hit = self._photo.get(key)
        if hit is not None:
            self._photo.move_to_end(key)
            return hit

        base = self._cache.get(path)
        if base is None:
            self.request(path)
            return None
        self._cache.move_to_end(path)

        img = mask_thumb_image(base) if masked else base
        photo = ImageTk.PhotoImage(img)
        self._photo[key] = photo
        # PhotoImage của Tk tốn nhiều RAM hơn PIL Image nên giữ ít hơn nhiều;
        # chỉ vài chục ô hiển thị cùng lúc nên 300 là quá đủ.
        while len(self._photo) > 300:
            self._photo.popitem(last=False)
        return photo


# --------------------------------------------------------------- lưới ảo
class VirtualGrid(ctk.CTkFrame):
    """Lưới thumbnail ảo hoá.

    Thay vì tạo widget cho mỗi ảnh (hàng nghìn widget Tk = treo chắc chắn),
    lớp này vẽ trực tiếp lên một Canvas và CHỈ dựng những ô nằm trong vùng
    nhìn thấy. Số item trên canvas luôn ~vài chục bất kể danh sách bao lớn.
    """

    def __init__(self, master, store: ThumbStore, on_select=None, on_open=None):
        super().__init__(master, fg_color=CARD, corner_radius=12,
                         border_width=1, border_color=BORDER)
        self.store = store
        self.on_select = on_select
        self.on_open = on_open
        self.items: list[PhotoItem] = []
        self.selected: int | None = None

        self.cols = 1
        self.row_h = TILE_H + GAP
        self._tiles: dict[int, dict] = {}

        self.canvas = tk.Canvas(self, bg=CARD, highlightthickness=0,
                                yscrollincrement=1)
        self.scroll = ctk.CTkScrollbar(self, command=self._yview,
                                       button_color="#CBD5E1",
                                       button_hover_color=ACCENT)
        self.canvas.configure(yscrollcommand=self.scroll.set)

        self.canvas.grid(row=0, column=0, sticky="nsew", padx=(6, 0), pady=6)
        self.scroll.grid(row=0, column=1, sticky="ns", padx=(2, 6), pady=6)
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.empty_hint = self.canvas.create_text(
            0, 0, text="Chưa có ảnh nào.\nBấm “Thêm ảnh” hoặc “Thêm thư mục” để bắt đầu.",
            fill=MUTED, font=("Segoe UI", 13), justify="center",
        )

        self.canvas.bind("<Configure>", self._on_configure)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<Double-Button-1>", self._on_double)

    # ---------------------------------------------------------- dữ liệu
    def set_items(self, items: list[PhotoItem]):
        self.items = items
        if not items or self.selected is None:
            self.selected = None
        else:
            self.selected = min(self.selected, len(items) - 1)
        self._clear_tiles()
        self._relayout()

    def refresh_item(self, index: int):
        """Vẽ lại đúng một ô (dùng khi trạng thái ảnh đổi lúc chạy batch)."""
        if index in self._tiles:
            self._destroy_tile(index)
            self._draw_tile(index)

    def refresh_visible(self):
        self._render()

    def refresh_placeholders(self):
        """Vẽ lại những ô đang là placeholder vì thumbnail vừa load xong."""
        for index, tile in list(self._tiles.items()):
            if tile["photo"] is None:
                self._destroy_tile(index)
                self._draw_tile(index)

    # -------------------------------------------------------- bố cục
    def _on_configure(self, _event=None):
        self._relayout()

    def _relayout(self):
        width = max(self.canvas.winfo_width(), TILE_W + GRID_PAD * 2)
        cols = max(1, (width - GRID_PAD * 2 + GAP) // (TILE_W + GAP))
        rows = max(1, -(-len(self.items) // cols)) if self.items else 0
        total_h = rows * self.row_h + GRID_PAD * 2 - GAP if rows else 1

        if cols != self.cols:
            self.cols = cols
            self._clear_tiles()

        self.canvas.configure(scrollregion=(0, 0, width, max(total_h, 1)))
        self.canvas.itemconfigure(self.empty_hint,
                                  state="normal" if not self.items else "hidden")
        self.canvas.coords(self.empty_hint, width / 2,
                           max(self.canvas.winfo_height() / 2, 60))
        self._render()

    def _yview(self, *args):
        self.canvas.yview(*args)
        self._render()

    def _on_wheel(self, event):
        self.canvas.yview_scroll(int(-event.delta / 120) * 70, "units")
        self._render()

    def _tile_origin(self, index: int) -> tuple[int, int]:
        row, col = divmod(index, self.cols)
        return (GRID_PAD + col * (TILE_W + GAP), GRID_PAD + row * self.row_h)

    def _index_at(self, event) -> int | None:
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        col = int((x - GRID_PAD) // (TILE_W + GAP))
        row = int((y - GRID_PAD) // self.row_h)
        if col < 0 or col >= self.cols or row < 0:
            return None
        ox, oy = GRID_PAD + col * (TILE_W + GAP), GRID_PAD + row * self.row_h
        if not (ox <= x <= ox + TILE_W and oy <= y <= oy + TILE_H):
            return None
        index = row * self.cols + col
        return index if 0 <= index < len(self.items) else None

    # ------------------------------------------------------- vẽ / xoá
    def _clear_tiles(self):
        for index in list(self._tiles):
            self._destroy_tile(index)

    def _destroy_tile(self, index: int):
        tile = self._tiles.pop(index, None)
        if tile:
            for item_id in tile["ids"]:
                self.canvas.delete(item_id)

    def _visible_range(self) -> range:
        if not self.items:
            return range(0)
        top = self.canvas.canvasy(0)
        height = max(self.canvas.winfo_height(), 1)
        first_row = max(0, int((top - GRID_PAD) // self.row_h) - 1)
        last_row = int((top + height - GRID_PAD) // self.row_h) + 1
        first = first_row * self.cols
        last = min(len(self.items), (last_row + 1) * self.cols)
        return range(first, max(first, last))

    def _render(self):
        needed = self._visible_range()
        wanted = set(needed)
        for index in list(self._tiles):
            if index not in wanted:
                self._destroy_tile(index)
        for index in needed:
            if index not in self._tiles:
                self._draw_tile(index)

    def _draw_tile(self, index: int):
        item = self.items[index]
        x, y = self._tile_origin(index)
        ids = []

        is_done = item.status in (STATUS_DONE, STATUS_SKIPPED)
        outline, width = BORDER, 1
        if index == self.selected:
            outline, width = ACCENT, 2
        elif item.status == STATUS_DONE:
            outline = OK_COLOR
        elif item.status == STATUS_ERROR:
            outline = ERR_COLOR

        ids.append(self.canvas.create_rectangle(
            x, y, x + TILE_W, y + TILE_H,
            fill=CARD_ALT if not is_done else "#F6F8FA",
            outline=outline, width=width,
        ))

        img_cx, img_cy = x + TILE_W / 2, y + 8 + THUMB_BOX / 2
        photo = self.store.photo(item.path, masked=is_done)
        if photo is not None:
            ids.append(self.canvas.create_image(img_cx, img_cy, image=photo))
        elif self.store.failed(item.path):
            ids.append(self.canvas.create_text(img_cx, img_cy, text="⚠\nkhông đọc được",
                                               fill=ERR_COLOR, font=("Segoe UI", 10),
                                               justify="center"))
        else:
            ids.append(self.canvas.create_rectangle(
                x + 14, y + 8, x + TILE_W - 14, y + 8 + THUMB_BOX,
                fill="#EEF2F7", outline="", ))
            ids.append(self.canvas.create_text(img_cx, img_cy, text="…",
                                               fill=MUTED, font=("Segoe UI", 16)))

        ids.append(self.canvas.create_text(
            x + TILE_W / 2, y + TILE_H - 16, text=ellipsize(item.name),
            fill=TEXT if not is_done else MUTED, font=("Segoe UI", 9),
        ))

        badge = {
            STATUS_DONE: ("✓", OK_COLOR),
            STATUS_SKIPPED: ("↷", SKIP_COLOR),
            STATUS_ERROR: ("!", ERR_COLOR),
            STATUS_RUNNING: ("●", ACCENT),
        }.get(item.status)
        if badge:
            glyph, color = badge
            bx, by = x + TILE_W - 20, y + 20
            ids.append(self.canvas.create_oval(bx - 11, by - 11, bx + 11, by + 11,
                                               fill=color, outline="white", width=2))
            ids.append(self.canvas.create_text(bx, by, text=glyph, fill="white",
                                               font=("Segoe UI", 11, "bold")))

        self._tiles[index] = {"ids": ids, "photo": photo}

    # --------------------------------------------------------- tương tác
    def _on_click(self, event):
        index = self._index_at(event)
        if index is None:
            return
        old, self.selected = self.selected, index
        for i in (old, index):
            if i is not None:
                self.refresh_item(i)
        if self.on_select:
            self.on_select(index)

    def _on_double(self, event):
        index = self._index_at(event)
        if index is not None and self.on_open:
            self.on_open(index)

    def select(self, index: int):
        if not (0 <= index < len(self.items)):
            return
        old, self.selected = self.selected, index
        for i in (old, index):
            if i is not None:
                self.refresh_item(i)
        # cuộn tới ô được chọn nếu đang nằm ngoài vùng nhìn
        _, y = self._tile_origin(index)
        top = self.canvas.canvasy(0)
        height = self.canvas.winfo_height()
        if y < top:
            self.canvas.yview_moveto(max(0, (y - GRID_PAD)) / max(self._total_h(), 1))
        elif y + TILE_H > top + height:
            self.canvas.yview_moveto((y + TILE_H - height) / max(self._total_h(), 1))
        self._render()
        if self.on_select:
            self.on_select(index)

    def _total_h(self) -> int:
        rows = max(1, -(-len(self.items) // self.cols)) if self.items else 1
        return rows * self.row_h + GRID_PAD * 2


# ----------------------------------------------------------- xem trước
class PreviewWindow(ctk.CTkToplevel):
    """So sánh ảnh gốc và ảnh sau khi xử lý.

    Ảnh "sau" được dựng bằng chính core.render_for_print() nên bố cục,
    viền và dấu ngày khớp 100% với file sẽ xuất ra — chỉ khác độ phân giải.
    Việc dựng chạy ở luồng nền để cửa sổ không bị đứng.
    """

    BOX_W, BOX_H = 470, 600

    def __init__(self, master, items, index, get_settings):
        super().__init__(master)
        self.title("Xem trước")
        self.geometry("1060x790")
        self.minsize(900, 640)
        self.configure(fg_color=BG)

        self.items = items
        self.index = index
        self.get_settings = get_settings
        self._seq = 0
        self._results: queue.Queue = queue.Queue()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="preview")
        self._imgs: dict[str, ctk.CTkImage] = {}

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=18, pady=(16, 6))
        self.title_label = ctk.CTkLabel(head, text="", font=ctk.CTkFont(size=15, weight="bold"),
                                        text_color=TEXT, anchor="w")
        self.title_label.pack(side="left")
        ctk.CTkButton(head, text="Sau ▶", width=76, command=lambda: self.step(1),
                      fg_color=CARD, text_color=TEXT, hover_color="#EEF2F7",
                      border_width=1, border_color=BORDER).pack(side="right", padx=(6, 0))
        ctk.CTkButton(head, text="◀ Trước", width=76, command=lambda: self.step(-1),
                      fg_color=CARD, text_color=TEXT, hover_color="#EEF2F7",
                      border_width=1, border_color=BORDER).pack(side="right")

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=18, pady=6)
        body.grid_columnconfigure((0, 1), weight=1, uniform="pane")
        body.grid_rowconfigure(0, weight=1)

        self.before_label, self.before_cap = self._make_pane(
            body, 0, "Ảnh gốc", "Khung xanh = phần được giữ lại khi cắt")
        self.after_label, self.after_cap = self._make_pane(
            body, 1, "Sau khi resize", "Đúng bố cục sẽ in ra giấy")

        self.info = ctk.CTkLabel(self, text="", text_color=MUTED, anchor="w",
                                 justify="left", font=ctk.CTkFont(size=12))
        self.info.pack(fill="x", padx=18, pady=(4, 16))

        self.bind("<Left>", lambda _e: self.step(-1))
        self.bind("<Right>", lambda _e: self.step(1))
        self.bind("<Escape>", lambda _e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)

        self.after(60, self._poll)
        self.load(index)
        self.after(200, self.focus)

    def _make_pane(self, parent, col, title, hint):
        frame = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=12,
                             border_width=1, border_color=BORDER)
        frame.grid(row=0, column=col, sticky="nsew", padx=(0, 10) if col == 0 else (10, 0))
        ctk.CTkLabel(frame, text=title, font=ctk.CTkFont(size=13, weight="bold"),
                     text_color=TEXT).pack(pady=(12, 0))
        ctk.CTkLabel(frame, text=hint, text_color=MUTED,
                     font=ctk.CTkFont(size=11)).pack(pady=(0, 6))
        img = ctk.CTkLabel(frame, text="đang dựng…", text_color=MUTED)
        img.pack(fill="both", expand=True, padx=12, pady=(0, 6))
        cap = ctk.CTkLabel(frame, text="", text_color=MUTED, font=ctk.CTkFont(size=11))
        cap.pack(pady=(0, 12))
        return img, cap

    # ------------------------------------------------------------ điều hướng
    def step(self, delta: int):
        if self.items:
            self.load((self.index + delta) % len(self.items))

    def load(self, index: int):
        if not self.items:
            return
        self.index = index % len(self.items)
        item = self.items[self.index]
        self.title_label.configure(
            text=f"{item.name}   ({self.index + 1}/{len(self.items)})")
        # Giữ nguyên ảnh cũ và chỉ đổi chú thích: tránh nhấp nháy, và CTkLabel
        # không nhận image=None nên không thể "xoá" ảnh một cách gọn gàng.
        self.before_cap.configure(text="đang dựng…")
        self.after_cap.configure(text="đang dựng…")
        self._seq += 1
        self._pool.submit(self._work, self._seq, item.path, self.get_settings())

    # ---------------------------------------------------------- luồng nền
    def _work(self, seq: int, path: Path, cfg: dict):
        try:
            payload = self._build(path, cfg)
            self._results.put((seq, payload, None))
        except Exception as exc:
            self._results.put((seq, None, str(exc)))

    def _build(self, path: Path, cfg: dict) -> dict:
        from PIL import ImageDraw

        with Image.open(path) as raw:
            stamp = None
            if cfg["date_stamp"]:
                stamp = core.resolve_stamp_text(
                    raw, path, cfg["date_source"], cfg["date_format"], cfg["date_text"])
            try:
                raw.draft("RGB", (1500, 1500))
            except Exception:
                pass
            src = ImageOps.exif_transpose(raw)
            if src.mode != "RGB":
                src = src.convert("RGB")

        full_w, full_h = src.size
        target_w, target_h = core.get_target_size(cfg["paper"], full_w >= full_h)
        scale = min(1.0, 1100 / max(target_w, target_h))

        rendered = core.render_for_print(
            src, paper=cfg["paper"], crop_to_fill=cfg["crop_to_fill"],
            sharpen=cfg["sharpen"], stamp_text=stamp,
            date_position=cfg["date_position"], date_color=cfg["date_color"],
            padding_mm=cfg["padding_mm"], padding_bottom_mm=cfg["padding_bottom_mm"],
            padding_color=cfg["padding_color"], scale=scale,
        )

        before = src.copy()
        before.thumbnail((self.BOX_W, self.BOX_H), Image.Resampling.LANCZOS)
        if cfg["crop_to_fill"]:
            k = before.width / full_w
            x0, y0, x1, y1 = crop_rect_for_fit(full_w, full_h, target_w, target_h)
            box = (x0 * k, y0 * k, x1 * k, y1 * k)
            shade = Image.new("RGBA", before.size, (17, 24, 39, 110))
            ImageDraw.Draw(shade).rectangle(box, fill=(0, 0, 0, 0))
            before = Image.alpha_composite(before.convert("RGBA"), shade).convert("RGB")
            ImageDraw.Draw(before).rectangle(box, outline=ACCENT, width=2)

        after = rendered.copy()
        after.thumbnail((self.BOX_W, self.BOX_H), Image.Resampling.LANCZOS)
        after = ImageOps.expand(after, border=1, fill="#9AA5B1")

        pad_note = "tràn viền (không padding)"
        if cfg["padding_mm"] or cfg["padding_bottom_mm"]:
            pad_note = f"viền {cfg['padding_mm']:g}mm"
            if cfg["padding_bottom_mm"]:
                pad_note += f", dưới {cfg['padding_bottom_mm']:g}mm"
        mode = "cắt lấp đầy" if cfg["crop_to_fill"] else "giữ toàn ảnh"

        w_mm, h_mm = core.PAPER_SIZES_MM[cfg["paper"]]
        return {
            "before": before,
            "after": after,
            "before_cap": f"{full_w} × {full_h} px",
            "after_cap": f"{target_w} × {target_h} px @ {core.DPI} dpi",
            "info": (f"Khổ {PAPER_LABELS_INV[cfg['paper']]} {w_mm}×{h_mm} mm"
                     f"  ·  {pad_note}  ·  {mode}"
                     + (f"  ·  dấu ngày: “{stamp}”" if stamp else "  ·  không đóng dấu ngày")),
        }

    def _poll(self):
        if not self.winfo_exists():
            return
        latest = None
        while True:
            try:
                latest = self._results.get_nowait()
            except queue.Empty:
                break
        if latest:
            seq, payload, err = latest
            if seq == self._seq:
                if err:
                    self.info.configure(text=f"Lỗi khi dựng ảnh: {err}", text_color=ERR_COLOR)
                    self.before_cap.configure(text="")
                    self.after_cap.configure(text="")
                else:
                    self.info.configure(text_color=MUTED)
                    self._show(payload)
        self.after(80, self._poll)

    def _show(self, p: dict):
        self._imgs["before"] = ctk.CTkImage(light_image=p["before"], size=p["before"].size)
        self._imgs["after"] = ctk.CTkImage(light_image=p["after"], size=p["after"].size)
        self.before_label.configure(image=self._imgs["before"], text="")
        self.after_label.configure(image=self._imgs["after"], text="")
        self.before_cap.configure(text=p["before_cap"])
        self.after_cap.configure(text=p["after_cap"])
        self.info.configure(text=p["info"])

    def close(self):
        self._pool.shutdown(wait=False, cancel_futures=True)
        self.destroy()


# ------------------------------------------------------------ tiện ích UI
SEG_SEL = "#DBEAFE"
SEG_SEL_HOVER = "#BFDBFE"
SEG_UNSEL = "#F1F5F9"
SEG_UNSEL_HOVER = "#E2E8F0"
SEG_TEXT = "#1E3A8A"


def contrast_text(hex_color: str) -> str:
    """Chọn màu chữ đen/trắng cho nền cho trước để luôn đủ tương phản."""
    try:
        h = hex_color.lstrip("#")
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        parts = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    except Exception:
        return "#111827"
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
    lum = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    return "#111827" if lum > 0.4 else "#FFFFFF"


def segmented(parent, values, variable, command=None):
    return ctk.CTkSegmentedButton(
        parent, values=values, variable=variable, command=command,
        fg_color=SEG_UNSEL, selected_color=SEG_SEL, selected_hover_color=SEG_SEL_HOVER,
        unselected_color=SEG_UNSEL, unselected_hover_color=SEG_UNSEL_HOVER,
        text_color=SEG_TEXT, corner_radius=8, border_width=2, height=32,
        font=ctk.CTkFont(size=12),
    )


def ghost_button(parent, text, command, width=100):
    return ctk.CTkButton(parent, text=text, command=command, width=width, height=32,
                         fg_color=CARD, hover_color="#EEF2F7", text_color=TEXT,
                         border_width=1, border_color=BORDER, corner_radius=8,
                         font=ctk.CTkFont(size=12))


def option_menu(parent, values, variable, command=None, width=200):
    return ctk.CTkOptionMenu(parent, values=values, variable=variable, command=command,
                             width=width, height=32, corner_radius=8,
                             fg_color=SEG_UNSEL, button_color="#CBD5E1",
                             button_hover_color="#94A3B8", text_color=TEXT,
                             dropdown_fg_color=CARD, dropdown_text_color=TEXT,
                             dropdown_hover_color=SEG_SEL,
                             font=ctk.CTkFont(size=12))


def entry(parent, variable, placeholder="", width=200):
    return ctk.CTkEntry(parent, textvariable=variable, placeholder_text=placeholder,
                        width=width, height=32, corner_radius=8, fg_color=CARD,
                        border_color=BORDER, text_color=TEXT,
                        font=ctk.CTkFont(size=12))


def slider(parent, from_, to, steps, variable, command):
    return ctk.CTkSlider(parent, from_=from_, to=to, number_of_steps=steps,
                         variable=variable, command=command, height=18,
                         progress_color=ACCENT, button_color=ACCENT,
                         button_hover_color=ACCENT_HOVER, fg_color="#E2E8F0")


def switch(parent, text, variable, command=None):
    return ctk.CTkSwitch(parent, text=text, variable=variable, command=command,
                         progress_color=ACCENT, text_color=TEXT, button_color="white",
                         font=ctk.CTkFont(size=12))


def checkbox(parent, text, variable, command=None):
    return ctk.CTkCheckBox(parent, text=text, variable=variable, command=command,
                           fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=TEXT,
                           border_color="#CBD5E1", corner_radius=5, checkbox_width=18,
                           checkbox_height=18, font=ctk.CTkFont(size=12))


# ------------------------------------------------------------------- app
class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("light")
        self.title("SELPHY CP720 · Chuẩn bị ảnh in")
        self.geometry("1340x880")
        self.minsize(1080, 700)
        self.configure(fg_color=BG)

        self.items: list[PhotoItem] = []
        self._seen: set[Path] = set()
        self.store = ThumbStore(self)
        self.pad_color = "#FFFFFF"
        self.date_color = "#FFB000"

        self._batch_pool: ThreadPoolExecutor | None = None
        self._batch_events: queue.Queue = queue.Queue()
        self._scan_events: queue.Queue = queue.Queue()
        self._cancel = threading.Event()
        self._batch_total = 0
        self._batch_seen = 0
        self._running = False
        self._preview: PreviewWindow | None = None

        self._build_vars()
        self._build_layout()
        self._load_settings()
        self._sync_dynamic_labels()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(60, self._tick)

    # --------------------------------------------------------- biến trạng thái
    def _build_vars(self):
        self.var_paper = tk.StringVar(value="Postcard")
        self.var_mode = tk.StringVar(value="Cắt lấp đầy")
        self.var_pad_preset = tk.StringVar(value="4 mm")
        self.var_pad = tk.DoubleVar(value=4.0)
        self.var_pad_bottom_on = tk.BooleanVar(value=False)
        self.var_pad_bottom = tk.DoubleVar(value=14.0)
        self.var_date_on = tk.BooleanVar(value=False)
        self.var_date_source = tk.StringVar(value="Ngày chụp (EXIF)")
        self.var_date_preset = tk.StringVar(value=DATE_FORMAT_PRESETS[0][0])
        self.var_date_fmt = tk.StringVar(value="%d/%m/%Y")
        self.var_date_text = tk.StringVar(value="")
        self.var_date_pos = tk.StringVar(value="Dưới phải")
        self.var_quality = tk.IntVar(value=95)
        self.var_sharpen = tk.BooleanVar(value=True)
        self.var_recursive = tk.BooleanVar(value=True)
        self.var_skip_done = tk.BooleanVar(value=True)
        self.var_out = tk.StringVar(value="")
        self.var_date_fmt.trace_add("write", lambda *_: self._sync_dynamic_labels())

    # ------------------------------------------------------------- bố cục
    def _build_layout(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.sidebar = ctk.CTkScrollableFrame(
            self, width=348, fg_color=BG, corner_radius=0,
            scrollbar_button_color="#CBD5E1", scrollbar_button_hover_color=ACCENT)
        self.sidebar.grid(row=0, column=0, sticky="nsew", padx=(14, 7), pady=14)

        main = ctk.CTkFrame(self, fg_color="transparent")
        main.grid(row=0, column=1, sticky="nsew", padx=(7, 14), pady=14)
        main.grid_rowconfigure(1, weight=1)
        main.grid_columnconfigure(0, weight=1)

        self._build_sidebar()
        self._build_main(main)

    def _section(self, title: str) -> ctk.CTkFrame:
        card = ctk.CTkFrame(self.sidebar, fg_color=CARD, corner_radius=12,
                            border_width=1, border_color=BORDER)
        card.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(card, text=title, anchor="w", text_color=MUTED,
                     font=ctk.CTkFont(size=11, weight="bold")).pack(
            fill="x", padx=14, pady=(12, 8))
        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="x", padx=14, pady=(0, 14))
        return inner

    @staticmethod
    def _row_label(parent, text):
        return ctk.CTkLabel(parent, text=text, anchor="w", text_color=TEXT,
                            font=ctk.CTkFont(size=12))

    def _build_sidebar(self):
        ctk.CTkLabel(self.sidebar, text="Canon SELPHY CP720", anchor="w",
                     text_color=TEXT, font=ctk.CTkFont(size=18, weight="bold")).pack(
            fill="x", pady=(0, 2))
        ctk.CTkLabel(self.sidebar, text="Resize & đóng dấu ngày cho ảnh in",
                     anchor="w", text_color=MUTED,
                     font=ctk.CTkFont(size=12)).pack(fill="x", pady=(0, 14))

        # --- nguồn ảnh ---
        s = self._section("NGUỒN ẢNH")
        row = ctk.CTkFrame(s, fg_color="transparent")
        row.pack(fill="x")
        ctk.CTkButton(row, text="+ Thêm ảnh", command=self.add_files, height=34,
                      fg_color=ACCENT, hover_color=ACCENT_HOVER, corner_radius=8,
                      font=ctk.CTkFont(size=12, weight="bold")).pack(
            side="left", expand=True, fill="x", padx=(0, 5))
        ghost_button(row, "+ Thư mục", self.add_folder).pack(
            side="left", expand=True, fill="x", padx=(5, 0))
        checkbox(s, "Quét cả thư mục con", self.var_recursive).pack(
            fill="x", pady=(10, 0))

        # --- khổ giấy ---
        s = self._section("KHỔ GIẤY")
        segmented(s, list(PAPER_LABELS.keys()), self.var_paper,
                  command=lambda _v: self._sync_dynamic_labels()).pack(fill="x")
        self.lbl_paper_px = ctk.CTkLabel(s, text="", anchor="w", text_color=MUTED,
                                         font=ctk.CTkFont(size=11))
        self.lbl_paper_px.pack(fill="x", pady=(8, 10))
        self._row_label(s, "Cách vừa khung").pack(fill="x", pady=(0, 4))
        segmented(s, ["Cắt lấp đầy", "Giữ toàn ảnh"], self.var_mode).pack(fill="x")

        # --- viền ---
        s = self._section("VIỀN (PADDING)")
        option_menu(s, list(PADDING_PRESETS.keys()), self.var_pad_preset,
                    command=self._on_pad_preset, width=300).pack(fill="x")
        self.lbl_pad = self._row_label(s, "")
        self.lbl_pad.pack(fill="x", pady=(10, 2))
        slider(s, 0, 15, 60, self.var_pad, self._on_pad_slider).pack(fill="x")
        checkbox(s, "Viền dưới dày riêng (kiểu polaroid)", self.var_pad_bottom_on,
                 command=self._on_pad_slider).pack(fill="x", pady=(10, 2))
        self.lbl_pad_bottom = self._row_label(s, "")
        self.lbl_pad_bottom.pack(fill="x", pady=(4, 2))
        slider(s, 0, 30, 120, self.var_pad_bottom, self._on_pad_slider).pack(fill="x")

        row = ctk.CTkFrame(s, fg_color="transparent")
        row.pack(fill="x", pady=(12, 0))
        self._row_label(row, "Màu viền").pack(side="left")
        self.btn_pad_color = ctk.CTkButton(
            row, text=self.pad_color, width=110, height=30, corner_radius=8,
            command=self._pick_pad_color, border_width=1, border_color=BORDER,
            font=ctk.CTkFont(size=11))
        self.btn_pad_color.pack(side="right")

        ctk.CTkLabel(s, text="SELPHY in borderless cắt tràn ~2mm mỗi cạnh, nên viền\n"
                             "dưới 4mm gần như không thấy. Nhớ chọn chế độ in\n"
                             "“Bordered” trên máy khi dùng viền.",
                     anchor="w", justify="left", text_color=MUTED,
                     font=ctk.CTkFont(size=11)).pack(fill="x", pady=(12, 0))

        # --- dấu ngày ---
        s = self._section("DẤU NGÀY TRÊN ẢNH")
        switch(s, "Đóng dấu ngày", self.var_date_on,
               command=self._sync_dynamic_labels).pack(fill="x", pady=(0, 10))
        self._row_label(s, "Lấy ngày từ").pack(fill="x", pady=(0, 4))
        option_menu(s, list(DATE_SOURCE_LABELS.keys()), self.var_date_source,
                    command=lambda _v: self._sync_dynamic_labels(), width=300).pack(fill="x")

        self._row_label(s, "Định dạng có sẵn").pack(fill="x", pady=(12, 4))
        option_menu(s, [lbl for lbl, _ in DATE_FORMAT_PRESETS], self.var_date_preset,
                    command=self._on_date_preset, width=300).pack(fill="x")
        self._row_label(s, "Hoặc tự viết (mã strftime)").pack(fill="x", pady=(12, 4))
        entry(s, self.var_date_fmt, "%d/%m/%Y", width=300).pack(fill="x")
        self.lbl_date_sample = ctk.CTkLabel(s, text="", anchor="w", text_color=ACCENT,
                                            font=ctk.CTkFont(size=12, weight="bold"))
        self.lbl_date_sample.pack(fill="x", pady=(6, 0))
        ctk.CTkLabel(s, text="%d ngày · %m tháng · %Y năm 4 số · %y năm 2 số\n"
                             "%H giờ · %M phút · %b tên tháng viết tắt",
                     anchor="w", justify="left", text_color=MUTED,
                     font=ctk.CTkFont(size=11)).pack(fill="x", pady=(4, 0))

        self._row_label(s, "Ghi đè bằng chữ cố định (tuỳ chọn)").pack(fill="x", pady=(12, 4))
        entry(s, self.var_date_text, "vd: Đám cưới 20/09/2026", width=300).pack(fill="x")

        self._row_label(s, "Vị trí").pack(fill="x", pady=(12, 4))
        option_menu(s, list(POSITION_LABELS.keys()), self.var_date_pos,
                    width=300).pack(fill="x")

        row = ctk.CTkFrame(s, fg_color="transparent")
        row.pack(fill="x", pady=(12, 0))
        self._row_label(row, "Màu chữ").pack(side="left")
        self.btn_date_color = ctk.CTkButton(
            row, text=self.date_color, width=110, height=30, corner_radius=8,
            command=self._pick_date_color, border_width=1, border_color=BORDER,
            font=ctk.CTkFont(size=11))
        self.btn_date_color.pack(side="right")

        # --- xuất file ---
        s = self._section("XUẤT FILE")
        self._row_label(s, "Thư mục lưu").pack(fill="x", pady=(0, 4))
        row = ctk.CTkFrame(s, fg_color="transparent")
        row.pack(fill="x")
        entry(row, self.var_out, "chọn thư mục…", width=200).pack(
            side="left", expand=True, fill="x")
        ghost_button(row, "Chọn…", self.pick_output, width=70).pack(side="left", padx=(6, 0))

        self.lbl_quality = self._row_label(s, "")
        self.lbl_quality.pack(fill="x", pady=(12, 2))
        slider(s, 70, 100, 30, self.var_quality, self._on_quality).pack(fill="x")
        checkbox(s, "Sharpen bù sau khi thu nhỏ", self.var_sharpen).pack(fill="x", pady=(10, 0))
        checkbox(s, "Bỏ qua ảnh đã resize xong", self.var_skip_done).pack(fill="x", pady=(6, 0))

    # ----------------------------------------------------- khu vực chính
    def _build_main(self, main):
        header = ctk.CTkFrame(main, fg_color=CARD, corner_radius=12,
                              border_width=1, border_color=BORDER, height=64)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        header.pack_propagate(False)
        header.grid_propagate(False)

        self.lbl_count = ctk.CTkLabel(header, text="0 ảnh", text_color=TEXT,
                                      font=ctk.CTkFont(size=14, weight="bold"))
        self.lbl_count.pack(side="left", padx=(18, 10))
        self.lbl_stats = ctk.CTkLabel(header, text="", text_color=MUTED,
                                      font=ctk.CTkFont(size=12))
        self.lbl_stats.pack(side="left")

        ghost_button(header, "Xoá tất cả", self.clear_all, width=90).pack(
            side="right", padx=(6, 18))
        ghost_button(header, "Bỏ ảnh đang chọn", self.remove_selected, width=130).pack(
            side="right", padx=6)
        ghost_button(header, "Đặt lại trạng thái", self.reset_status, width=130).pack(
            side="right", padx=6)
        ctk.CTkButton(header, text="Xem trước", command=self.open_preview, width=110,
                      height=34, fg_color=SEG_SEL, hover_color=SEG_SEL_HOVER,
                      text_color=SEG_TEXT, corner_radius=8,
                      font=ctk.CTkFont(size=12, weight="bold")).pack(side="right", padx=6)

        self.grid_view = VirtualGrid(main, self.store, on_select=self._on_select,
                                     on_open=lambda i: self.open_preview(i))
        self.grid_view.grid(row=1, column=0, sticky="nsew")

        footer = ctk.CTkFrame(main, fg_color=CARD, corner_radius=12,
                              border_width=1, border_color=BORDER)
        footer.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        footer.grid_columnconfigure(0, weight=1)

        left = ctk.CTkFrame(footer, fg_color="transparent")
        left.grid(row=0, column=0, sticky="ew", padx=18, pady=14)
        self.lbl_status = ctk.CTkLabel(left, text="Bấm đúp vào ảnh để xem trước.",
                                       anchor="w", text_color=MUTED,
                                       font=ctk.CTkFont(size=12))
        self.lbl_status.pack(fill="x")
        self.progress = ctk.CTkProgressBar(left, height=8, corner_radius=4,
                                           progress_color=ACCENT, fg_color="#E2E8F0")
        self.progress.set(0)
        self.progress.pack(fill="x", pady=(8, 0))

        btns = ctk.CTkFrame(footer, fg_color="transparent")
        btns.grid(row=0, column=1, sticky="e", padx=(0, 18), pady=14)
        self.btn_cancel = ghost_button(btns, "Dừng", self.cancel_batch, width=80)
        self.btn_cancel.configure(state="disabled")
        self.btn_cancel.pack(side="left", padx=(0, 8))
        self.btn_start = ctk.CTkButton(btns, text="Bắt đầu resize", command=self.start_batch,
                                       width=170, height=42, fg_color=ACCENT,
                                       hover_color=ACCENT_HOVER, corner_radius=10,
                                       font=ctk.CTkFont(size=14, weight="bold"))
        self.btn_start.pack(side="left")

    # ------------------------------------------------- cập nhật nhãn động
    def _sync_dynamic_labels(self, *_args):
        # trace_add trên biến có thể chạy trước khi widget được dựng xong
        if not hasattr(self, "lbl_paper_px"):
            return
        paper = PAPER_LABELS[self.var_paper.get()]
        w_mm, h_mm = core.PAPER_SIZES_MM[paper]
        self.lbl_paper_px.configure(
            text=f"{core.mm_to_px(w_mm)} × {core.mm_to_px(h_mm)} px @ {core.DPI} dpi "
                 f"({w_mm}×{h_mm} mm)")
        self.lbl_pad.configure(text=f"Viền quanh ảnh: {self.var_pad.get():.1f} mm")
        state = "" if self.var_pad_bottom_on.get() else " (đang tắt)"
        self.lbl_pad_bottom.configure(
            text=f"Viền dưới: {self.var_pad_bottom.get():.1f} mm{state}")
        self.lbl_quality.configure(text=f"Chất lượng JPEG: {self.var_quality.get()}")

        self.btn_pad_color.configure(fg_color=self.pad_color, text=self.pad_color,
                                     text_color=contrast_text(self.pad_color),
                                     hover_color=self.pad_color)
        self.btn_date_color.configure(fg_color=self.date_color, text=self.date_color,
                                      text_color=contrast_text(self.date_color),
                                      hover_color=self.date_color)

        if not self.var_date_on.get():
            self.lbl_date_sample.configure(text="Dấu ngày đang tắt", text_color=MUTED)
        elif self.var_date_text.get().strip():
            self.lbl_date_sample.configure(
                text=f"Sẽ in: {self.var_date_text.get().strip()}", text_color=ACCENT)
        else:
            self.lbl_date_sample.configure(
                text=f"Ví dụ: {format_sample(self.var_date_fmt.get())}", text_color=ACCENT)
        self._update_counts()

    def _update_counts(self):
        total = len(self.items)
        done = sum(1 for i in self.items if i.status == STATUS_DONE)
        errs = sum(1 for i in self.items if i.status == STATUS_ERROR)
        self.lbl_count.configure(text=f"{total} ảnh")
        bits = []
        if done:
            bits.append(f"{done} đã resize")
        if errs:
            bits.append(f"{errs} lỗi")
        if total - done - errs:
            bits.append(f"{total - done - errs} chờ")
        self.lbl_stats.configure(text="  ·  ".join(bits))

    def _on_pad_preset(self, label: str):
        preset = PADDING_PRESETS.get(label)
        if preset is not None:
            pad, bottom = preset
            self.var_pad.set(pad)
            self.var_pad_bottom_on.set(bottom is not None)
            if bottom is not None:
                self.var_pad_bottom.set(bottom)
        self._sync_dynamic_labels()

    def _on_pad_slider(self, *_args):
        if self.var_pad_preset.get() != "Tuỳ chỉnh":
            self.var_pad_preset.set("Tuỳ chỉnh")
        self._sync_dynamic_labels()

    def _on_quality(self, value):
        self.var_quality.set(int(round(float(value))))
        self._sync_dynamic_labels()

    def _on_date_preset(self, label: str):
        for lbl, fmt in DATE_FORMAT_PRESETS:
            if lbl == label:
                self.var_date_fmt.set(fmt)
                break
        self._sync_dynamic_labels()

    def _pick_pad_color(self):
        _, hexcode = colorchooser.askcolor(color=self.pad_color, parent=self,
                                           title="Màu viền")
        if hexcode:
            self.pad_color = hexcode.upper()
            self._sync_dynamic_labels()

    def _pick_date_color(self):
        _, hexcode = colorchooser.askcolor(color=self.date_color, parent=self,
                                           title="Màu chữ ngày")
        if hexcode:
            self.date_color = hexcode.upper()
            self._sync_dynamic_labels()

    # ------------------------------------------------------------ settings
    def get_settings(self) -> dict:
        return {
            "paper": PAPER_LABELS[self.var_paper.get()],
            "crop_to_fill": self.var_mode.get() == "Cắt lấp đầy",
            "padding_mm": float(self.var_pad.get()),
            "padding_bottom_mm": (float(self.var_pad_bottom.get())
                                  if self.var_pad_bottom_on.get() else None),
            "padding_color": self.pad_color,
            "sharpen": bool(self.var_sharpen.get()),
            "quality": int(self.var_quality.get()),
            "date_stamp": bool(self.var_date_on.get()),
            "date_source": DATE_SOURCE_LABELS[self.var_date_source.get()],
            "date_format": self.var_date_fmt.get() or "%d/%m/%Y",
            "date_text": self.var_date_text.get().strip() or None,
            "date_position": POSITION_LABELS[self.var_date_pos.get()],
            "date_color": self.date_color,
        }

    def _save_settings(self):
        data = self.get_settings()
        data.update({
            "ui_paper": self.var_paper.get(),
            "ui_mode": self.var_mode.get(),
            "ui_pad_preset": self.var_pad_preset.get(),
            "ui_pad_bottom_on": self.var_pad_bottom_on.get(),
            "ui_pad_bottom": self.var_pad_bottom.get(),
            "ui_date_source": self.var_date_source.get(),
            "ui_date_preset": self.var_date_preset.get(),
            "ui_date_pos": self.var_date_pos.get(),
            "ui_recursive": self.var_recursive.get(),
            "ui_skip_done": self.var_skip_done.get(),
            "ui_out": self.var_out.get(),
        })
        try:
            SETTINGS_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                                      encoding="utf-8")
        except Exception:
            pass  # không lưu được cấu hình thì cũng không nên làm app crash

    def _load_settings(self):
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except Exception:
            return
        try:
            self.var_paper.set(data.get("ui_paper", self.var_paper.get()))
            self.var_mode.set(data.get("ui_mode", self.var_mode.get()))
            self.var_pad_preset.set(data.get("ui_pad_preset", self.var_pad_preset.get()))
            self.var_pad.set(float(data.get("padding_mm", 4.0)))
            self.var_pad_bottom_on.set(bool(data.get("ui_pad_bottom_on", False)))
            self.var_pad_bottom.set(float(data.get("ui_pad_bottom", 14.0)))
            self.pad_color = data.get("padding_color", self.pad_color)
            self.var_sharpen.set(bool(data.get("sharpen", True)))
            self.var_quality.set(int(data.get("quality", 95)))
            self.var_date_on.set(bool(data.get("date_stamp", False)))
            self.var_date_source.set(data.get("ui_date_source", self.var_date_source.get()))
            self.var_date_preset.set(data.get("ui_date_preset", self.var_date_preset.get()))
            self.var_date_fmt.set(data.get("date_format", "%d/%m/%Y"))
            self.var_date_text.set(data.get("date_text") or "")
            self.var_date_pos.set(data.get("ui_date_pos", self.var_date_pos.get()))
            self.date_color = data.get("date_color", self.date_color)
            self.var_recursive.set(bool(data.get("ui_recursive", True)))
            self.var_skip_done.set(bool(data.get("ui_skip_done", True)))
            self.var_out.set(data.get("ui_out", ""))
        except Exception:
            pass

    # --------------------------------------------------------- thêm / bỏ ảnh
    def add_files(self):
        paths = filedialog.askopenfilenames(
            parent=self, title="Chọn ảnh",
            filetypes=[("Ảnh", "*.jpg *.jpeg *.png *.bmp *.tif *.tiff *.webp"),
                       ("Tất cả", "*.*")])
        if paths:
            self._add_paths([Path(p) for p in paths])

    def add_folder(self):
        folder = filedialog.askdirectory(parent=self, title="Chọn thư mục ảnh")
        if not folder:
            return
        self.lbl_status.configure(text=f"Đang quét {folder}…")
        recursive = self.var_recursive.get()
        threading.Thread(target=self._scan_folder, args=(Path(folder), recursive),
                         daemon=True).start()

    def _scan_folder(self, folder: Path, recursive: bool):
        """Quét thư mục ở luồng riêng — thư mục vài nghìn file vẫn không
        làm giao diện đứng."""
        found = []
        try:
            walker = folder.rglob("*") if recursive else folder.glob("*")
            for p in walker:
                if p.is_file() and p.suffix.lower() in core.SUPPORTED_EXT:
                    found.append(p)
        except Exception as exc:
            self._scan_events.put(("scan_error", str(exc)))
            return
        self._scan_events.put(("scan_done", sorted(found)))

    def _add_paths(self, paths: list[Path]):
        added = 0
        for p in paths:
            resolved = p.resolve()
            if resolved in self._seen:
                continue
            self._seen.add(resolved)
            self.items.append(PhotoItem(resolved))
            added += 1
        if added:
            if not self.var_out.get().strip():
                self.var_out.set(str(self.items[0].path.parent / "anh_in"))
            self.grid_view.set_items(self.items)
        self.lbl_status.configure(
            text=f"Đã thêm {added} ảnh." if added else "Không có ảnh mới nào được thêm.")
        self._update_counts()

    def clear_all(self):
        if self._running:
            return
        self.items = []
        self._seen.clear()
        self.grid_view.set_items(self.items)
        self.progress.set(0)
        self.lbl_status.configure(text="Đã xoá danh sách.")
        self._update_counts()

    def remove_selected(self):
        if self._running:
            return
        index = self.grid_view.selected
        if index is None or not (0 <= index < len(self.items)):
            return
        self._seen.discard(self.items[index].path)
        del self.items[index]
        self.grid_view.selected = None
        self.grid_view.set_items(self.items)
        self._update_counts()

    def reset_status(self):
        if self._running:
            return
        for item in self.items:
            item.status = STATUS_PENDING
            item.message = ""
        self.grid_view.set_items(self.items)
        self.progress.set(0)
        self.lbl_status.configure(text="Đã đặt lại trạng thái, có thể resize lại từ đầu.")
        self._update_counts()

    def pick_output(self):
        folder = filedialog.askdirectory(parent=self, title="Thư mục lưu ảnh đã resize")
        if folder:
            self.var_out.set(folder)

    def _on_select(self, index: int):
        item = self.items[index]
        try:
            size = human_size(item.path.stat().st_size)
        except OSError:
            size = "?"
        note = f"  ·  {item.message}" if item.message else ""
        self.lbl_status.configure(
            text=f"{item.name}  ·  {size}{note}  ·  bấm đúp để xem trước")

    def open_preview(self, index: int | None = None):
        if not self.items:
            messagebox.showinfo("Chưa có ảnh", "Hãy thêm ảnh trước đã.", parent=self)
            return
        if index is None:
            index = self.grid_view.selected if self.grid_view.selected is not None else 0
        if self._preview is not None and self._preview.winfo_exists():
            self._preview.load(index)
            self._preview.lift()
            self._preview.focus()
            return
        self._preview = PreviewWindow(self, self.items, index, self.get_settings)

    # ------------------------------------------------------- batch resize
    def start_batch(self):
        if self._running:
            return
        if not self.items:
            messagebox.showinfo("Chưa có ảnh", "Hãy thêm ảnh trước đã.", parent=self)
            return

        cfg = self.get_settings()

        # Chặn cấu hình sai TRƯỚC khi chạy, thay vì để hàng trăm ảnh lỗi giữa đường.
        short_px = core.mm_to_px(min(core.PAPER_SIZES_MM[cfg["paper"]]))
        try:
            core.get_padding_px(cfg["padding_mm"], cfg["padding_bottom_mm"],
                                short_px, short_px)
        except ValueError as exc:
            messagebox.showerror("Viền quá lớn", str(exc), parent=self)
            return
        if cfg["date_stamp"] and not cfg["date_text"]:
            try:
                datetime.now().strftime(cfg["date_format"])
            except Exception:
                messagebox.showerror("Format ngày sai",
                                      "Chuỗi định dạng ngày không hợp lệ.", parent=self)
                return

        out_dir = Path(self.var_out.get().strip() or (self.items[0].path.parent / "anh_in"))
        self.var_out.set(str(out_dir))
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            messagebox.showerror("Không tạo được thư mục", str(exc), parent=self)
            return

        skip = self.var_skip_done.get()
        targets = [i for i, it in enumerate(self.items)
                   if not (skip and it.status == STATUS_DONE)]
        if not targets:
            messagebox.showinfo("Không có gì để làm",
                                 "Mọi ảnh đã resize xong. Bấm “Đặt lại trạng thái” "
                                 "nếu muốn làm lại.", parent=self)
            return

        # Tính tên file đích ở main thread để tránh hai luồng chọn trùng tên.
        used: set[str] = set()
        plan: list[tuple[int, Path]] = []
        for index in targets:
            stem = self.items[index].path.stem
            name, counter = f"{stem}.jpg", 2
            while name.lower() in used:
                name = f"{stem}_{counter}.jpg"
                counter += 1
            used.add(name.lower())
            plan.append((index, out_dir / name))
            self.items[index].status = STATUS_PENDING
            self.items[index].message = ""

        self._cancel = threading.Event()
        self._batch_total = len(plan)
        self._batch_seen = 0
        self._running = True
        self.progress.set(0)
        self.btn_start.configure(state="disabled", text="Đang resize…")
        self.btn_cancel.configure(state="normal")
        self.lbl_status.configure(text=f"Đang xử lý 0/{self._batch_total}…")
        self.grid_view.set_items(self.items)

        workers = max(2, min(6, os.cpu_count() or 4))
        self._batch_pool = ThreadPoolExecutor(max_workers=workers,
                                              thread_name_prefix="resize")
        for index, dst in plan:
            self._batch_pool.submit(self._batch_work, index,
                                     self.items[index].path, dst, cfg, self._cancel)

    def _batch_work(self, index: int, src: Path, dst: Path, cfg: dict,
                    cancel: threading.Event):
        if cancel.is_set():
            self._batch_events.put((index, STATUS_PENDING, "đã dừng", None))
            return
        self._batch_events.put((index, STATUS_RUNNING, "", None))
        try:
            core.process_image(
                src, dst,
                paper=cfg["paper"], crop_to_fill=cfg["crop_to_fill"],
                quality=cfg["quality"], sharpen=cfg["sharpen"],
                date_stamp=cfg["date_stamp"], date_source=cfg["date_source"],
                date_format=cfg["date_format"], date_custom_text=cfg["date_text"],
                date_position=cfg["date_position"], date_color=cfg["date_color"],
                padding_mm=cfg["padding_mm"], padding_bottom_mm=cfg["padding_bottom_mm"],
                padding_color=cfg["padding_color"],
            )
            self._batch_events.put((index, STATUS_DONE, f"đã lưu {dst.name}", dst))
        except Exception as exc:
            self._batch_events.put((index, STATUS_ERROR, str(exc), None))

    def cancel_batch(self):
        if self._running:
            self._cancel.set()
            self.btn_cancel.configure(state="disabled")
            self.lbl_status.configure(text="Đang dừng… chờ các ảnh đang xử lý hoàn tất.")

    def _drain_batch(self):
        changed = False
        while True:
            try:
                index, status, message, dst = self._batch_events.get_nowait()
            except queue.Empty:
                break
            if not (0 <= index < len(self.items)):
                continue
            item = self.items[index]
            item.status = status
            item.message = message
            if dst is not None:
                item.out_path = dst
            if status in (STATUS_DONE, STATUS_ERROR, STATUS_SKIPPED, STATUS_PENDING):
                self._batch_seen += 1
            self.grid_view.refresh_item(index)
            changed = True

        if changed:
            if self._batch_total:
                self.progress.set(min(1.0, self._batch_seen / self._batch_total))
                if self._running:
                    self.lbl_status.configure(
                        text=f"Đang xử lý {self._batch_seen}/{self._batch_total}…")
            self._update_counts()
            if self._running and self._batch_seen >= self._batch_total:
                self._finish_batch()

    def _finish_batch(self):
        self._running = False
        if self._batch_pool:
            self._batch_pool.shutdown(wait=False)
            self._batch_pool = None
        self.btn_start.configure(state="normal", text="Bắt đầu resize")
        self.btn_cancel.configure(state="disabled")

        done = sum(1 for i in self.items if i.status == STATUS_DONE)
        errs = [i for i in self.items if i.status == STATUS_ERROR]
        stopped = self._cancel.is_set()
        summary = f"{'Đã dừng. ' if stopped else ''}Xong {done} ảnh"
        if errs:
            summary += f", {len(errs)} ảnh lỗi"
        self.lbl_status.configure(text=f"{summary}  ·  lưu tại {self.var_out.get()}")

        if errs:
            messagebox.showwarning(
                "Có ảnh lỗi",
                f"{summary}\n\nVí dụ: {errs[0].name}\n{errs[0].message}", parent=self)
        elif not stopped and done:
            if messagebox.askyesno("Hoàn tất",
                                    f"{summary}.\n\nMở thư mục kết quả?", parent=self):
                self.open_output()

    def open_output(self):
        folder = self.var_out.get().strip()
        if not folder or not Path(folder).exists():
            return
        try:
            if sys.platform == "win32":
                os.startfile(folder)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", folder])
            else:
                subprocess.Popen(["xdg-open", folder])
        except Exception:
            pass

    # ------------------------------------------------------------ vòng lặp
    def _tick(self):
        if self.store.drain():
            self.grid_view.refresh_placeholders()

        while True:
            try:
                kind, payload = self._scan_events.get_nowait()
            except queue.Empty:
                break
            if kind == "scan_done":
                self._add_paths(payload)
            else:
                self.lbl_status.configure(text=f"Lỗi quét thư mục: {payload}")

        self._drain_batch()
        self.after(60, self._tick)

    def _on_close(self):
        if self._running and not messagebox.askyesno(
                "Đang resize", "Vẫn còn ảnh đang xử lý. Thoát luôn?", parent=self):
            return
        self._cancel.set()
        self._save_settings()
        self.store.shutdown()
        if self._batch_pool:
            self._batch_pool.shutdown(wait=False, cancel_futures=True)
        self.destroy()


def main():
    # Khi chạy bằng pythonw.exe (không có console) thì sys.stdout là None,
    # mọi print() trong core sẽ nổ AttributeError -> chuyển hướng cho an toàn.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    ctk.set_appearance_mode("light")
    ctk.set_default_color_theme("blue")
    App().mainloop()


if __name__ == "__main__":
    main()
