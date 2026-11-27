# Canon SELPHY CP720 · Photo Print Prep

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](requirements.txt)
[![Release](https://github.com/sinhsac/canon-selphy-cp720/actions/workflows/release.yml/badge.svg)](https://github.com/sinhsac/canon-selphy-cp720/actions/workflows/release.yml)
[![Latest Release](https://img.shields.io/github/v/release/sinhsac/canon-selphy-cp720)](https://github.com/sinhsac/canon-selphy-cp720/releases)

A batch photo resizing and print-preparation tool for the **Canon SELPHY CP720** dye-sublimation photo printer, featuring both a desktop GUI with live side-by-side preview and a scriptable CLI.

The CP720 prints at a **fixed 300 DPI**. Sending a 24 MP photo does not make prints sharper — the printer downsamples the image internally with a lower-quality algorithm, often degrading detail and slowing down printing. This tool resizes photos to the **exact pixel dimensions the printer expects** using Lanczos resampling with gentle compensating sharpening (`UnsharpMask`), adds overscan-safe borders so edges are not cropped off, preserves CP720-compatible EXIF/JPEG formatting, and optionally imprints retro-style date stamps.

## Quick Start (No Python Required)

Download `SelphyCP720.exe` from [Releases](https://github.com/sinhsac/canon-selphy-cp720/releases) and double-click to launch. It is a single portable executable — no installation needed.

## Running from Source

On Windows, simply run:

```bat
start.bat
```

`start.bat` automatically detects Python, installs any missing dependencies, and launches the GUI (or launches `SelphyCP720.exe` directly if already built). Requires **Python 3.10+** (be sure to check *Add python.exe to PATH* during installation).

To install and run manually on Windows, Linux, or macOS:

```bash
pip install -r requirements.txt
python selphy_gui.py
```

## GUI Features

| Feature | Description |
|---|---|
| Import | Add individual photos or entire folders, with optional recursive subfolder scanning |
| Photo grid | Virtualized scrolling — handles 5,000+ photos smoothly by rendering only visible tiles |
| Live preview | Double-click any photo to compare original vs. resized output, with a green frame showing the exact area that will be cropped |
| Progress tracking | Completed photos are dimmed and marked with a `✓` badge; re-running processes only remaining photos |
| Paper sizes | Postcard (`100×148 mm`), L-size (`89×127 mm`), and Card (`54×86 mm`) |
| Borders (Padding) | Built-in presets or custom millimeter values, including a Polaroid style with a thicker bottom margin, plus custom border color picker |
| Date stamp | 4 date sources, 10 format presets, or custom `strftime` format codes with live example output |

Your configuration is saved automatically to `selphy_gui_settings.json` and restored the next time you open the app.

## Choosing Border Width

SELPHY borderless printing works by scaling the photo slightly larger than the paper and cropping the excess (**~2 mm overscan on each edge**). That means:

- **2 mm** border — almost completely trimmed off and barely visible.
- **4 mm** border — **recommended**. Clean, subtle border that stays safely clear of overscan.
- **5–6 mm** border — bold, classic framed-photo look.
- **Polaroid** style — 5 mm on the top/left/right edges, 14 mm on the bottom edge.

> **Important:** When printing photos with borders, set your CP720 printer to **Bordered** mode. If left on **Borderless**, the printer will still scale and crop the image, trimming away the border you added.

## Date Stamps

Supported date sources: **Capture date (EXIF)** · **File created date** · **File modified date** · **Today**. You can also override the date with fixed custom text, such as `Wedding 20/09/2026`.

Common `strftime` format codes:

| Code | Meaning | Example |
|---|---|---|
| `%d` | Day of month | `31` |
| `%m` | Month (zero-padded) | `12` |
| `%Y` | 4-digit year | `2026` |
| `%y` | 2-digit year | `26` |
| `%H` `%M` | Hour (24h), minute | `18` `30` |
| `%b` | Abbreviated month name | `Dec` |

Examples: `%d/%m/%Y` → `31/12/2026`, `%d/%m/%Y %H:%M` → `31/12/2026 18:30`.

The date stamp is drawn **after resizing** so the typography stays sharp and properly proportioned, and **before adding the border** so the stamp sits inside the photo rather than overlapping the margin.

## Command-Line Interface (CLI)

Use the CLI for automated workflows or integration into other scripts:

```bash
# Entire folder, Postcard size, 4 mm white border
python resize_for_selphy_cp720.py ./photos/ -o ./print_ready/ --size postcard --padding 4

# Keep the full image (no cropping) + Polaroid-style border
python resize_for_selphy_cp720.py ./photos/ -o ./print_ready/ --no-crop --padding 5 --padding-bottom 14

# Imprint file creation date
python resize_for_selphy_cp720.py ./photos/ -o ./print_ready/ --padding 4 \
    --date-stamp --date-source created --date-format "%d/%m/%Y"
```

See `in_anh.bat` for a ready-to-use Windows batch example, or run `python resize_for_selphy_cp720.py --help` to view all flags.

Key options:

| Option | Default | Notes |
|---|---|---|
| `--size` | `l` | `postcard` / `l` / `card` — **make sure this matches the paper loaded in your printer** |
| `--padding` | `0` | Border width around the image in mm (`0` = full bleed) |
| `--padding-bottom` | same as `--padding` | Separate bottom border width in mm (e.g., Polaroid style) |
| `--padding-color` | `white` | CSS color name or hex code (e.g., `#F2EFE9`) |
| `--no-crop` | off | Keep the entire photo (letterboxed) instead of center-cropping to fill |
| `--date-stamp` | off | Enable date stamp overlay |
| `--date-source` | `exif` | `exif` / `created` / `modified` / `now` |
| `--date-format` | `%d/%m/%Y` | `strftime` date format string |
| `--date-text` | none | Override automatic date with fixed custom text |
| `--date-position` | `bottom-right` | `bottom-right` / `bottom-left` / `top-right` / `top-left` |
| `--date-color` | `#FFB000` | Hex text color (defaults to classic film-camera amber) |
| `--quality` | `95` | JPEG output quality (`1–100`) |
| `--no-sharpen` | off | Disable post-resize compensating sharpening |

## Building the Windows Executable

```bat
build_exe.bat
```

Output: `dist\SelphyCP720.exe` (~20 MB, single standalone file). The script automatically installs dependencies and PyInstaller, generates `assets/icon.ico`, and packages the app using `selphy_gui.spec`.

## Creating a GitHub Release

The workflow in `.github/workflows/release.yml` automatically builds the Windows `.exe` on `windows-latest`, verifies that the GUI window launches, and publishes a GitHub Release when you push a version tag:

```bash
git tag v1.0.0
git push origin v1.0.0
```

Within a few minutes, the `v1.0.0` release will include `SelphyCP720.exe` and a zip archive (`SelphyCP720-v1.0.0-win64.zip`) bundled with the README. To run a test build without creating a release, trigger the workflow manually (**Actions → Release → Run workflow**) and download the build from the workflow artifacts.

## Troubleshooting

**The CP720 shows a `?` icon instead of the photo.** This 2006 printer is strict about JPEG compliance:

- Photos **must include valid EXIF metadata with an embedded thumbnail (IFD1)**. This tool uses `piexif` to preserve the original embedded thumbnail (Pillow strips thumbnails when writing EXIF). However, photos that never had a thumbnail — such as web downloads or re-exported edits — cannot have one generated automatically, so prefer original photos straight from your camera or phone.
- Output JPEGs are saved with **standard Huffman tables** (`optimize=False`) and `4:2:0` chroma subsampling (`subsampling=2`), because the CP720's legacy hardware decoder cannot read custom optimized Huffman tables.

**Photo borders get cut off when printing.** Check two things: verify you selected the matching paper size (L-size and Postcard have different aspect ratios, and a mismatch causes the printer to zoom and crop), and confirm the printer is set to **Bordered** mode.

**Windows warns that the `.exe` is unsafe.** Because the binary is not code-signed, Windows SmartScreen may prompt a warning: click *More info* → *Run anyway*. If you prefer not to run prebuilt executables, run from source via `start.bat`.

**The date stamp looks blurry or uses a plain font.** The tool searches for bold system monospace fonts (`Consolas Bold`, `Courier New Bold`, or `Arial Bold` on Windows; `DejaVu Sans Mono Bold` or `Liberation Mono Bold` on Linux; `Courier New Bold` on macOS). If none are available, it falls back to Pillow's default bitmap font, which renders less crisply.

## Project Structure

```text
selphy_gui.py                 GUI application (CustomTkinter) — no image-processing logic
resize_for_selphy_cp720.py    Core image-processing engine & CLI
selphy_gui.spec               PyInstaller packaging specification
tools/make_icon.py            Generates assets/icon.ico
start.bat                     Launches the GUI (auto-installs missing packages)
build_exe.bat                 Builds the standalone Windows .exe
in_anh.bat                    Ready-to-use CLI batch example
```

Both the GUI and CLI share the exact same `render_for_print()` function, ensuring the live preview matches the exported print file faithfully (differing only in preview resolution).

## Requirements

Python 3.10+ · Pillow · piexif · customtkinter (see [requirements.txt](requirements.txt))

## License

This project is licensed under the MIT License — see [LICENSE](LICENSE) for details.
