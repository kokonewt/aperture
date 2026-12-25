import tkinter as tk
from tkinterdnd2 import DND_FILES, TkinterDnD
from tkinter import messagebox, filedialog, ttk
from tkinter import font as tk_font
from PIL import Image, ImageTk, ImageFont, ImageDraw, ImageOps
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import functools
import queue
import shutil
import sys
import os
import re
import traceback
from fractions import Fraction
from datetime import datetime
import json
import threading
try:
    import sv_ttk
except ImportError:
    sv_ttk = None

try:
    import piexif
except ImportError:
    piexif = None

import ctypes as ct

try:
    import tkintermapview
except ImportError:
    tkintermapview = None

# Set APERTURE_DEBUG=1 to get verbose layout/EXIF logging on the console.
DEBUG = os.environ.get("APERTURE_DEBUG") == "1"

def debug(*args):
    if DEBUG:
        print(*args)

# Pillow defaults to quality 75, which visibly softens photos. Lower this if file size matters more.
JPEG_QUALITY = 95
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".bmp")
JPEG_EXTENSIONS = (".jpg", ".jpeg")

def list_files_with_ext(directory, extensions):
    """List files in directory whose suffix matches (case-insensitively).

    Unlike combining Path.glob("*.jpg") + Path.glob("*.JPG"), this never yields the
    same file twice on case-insensitive filesystems such as Windows.
    """
    directory = Path(directory)
    if not directory.is_dir():
        return []
    exts = tuple(e.lower() for e in extensions)
    return [p for p in directory.iterdir() if p.suffix.lower() in exts and p.is_file()]

def open_image_upright(path):
    """Open an image fully loaded, rotated per its EXIF Orientation, and in RGB mode."""
    with Image.open(path) as src:
        img = ImageOps.exif_transpose(src)  # always returns a loaded copy
    if img.mode != "RGB":
        img = img.convert("RGB")
    return img

def expand_dropped_paths(paths):
    """Turn dropped/selected paths into image files; a folder contributes the images inside it."""
    files = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            files.extend(sorted(list_files_with_ext(path, IMAGE_EXTENSIONS), key=lambda p: p.name.lower()))
        elif path.is_file():
            files.append(path)
    return files

def open_folder(path):
    """Open a folder in Windows Explorer, creating it first if needed."""
    try:
        Path(path).mkdir(parents=True, exist_ok=True)
        os.startfile(str(path))
    except Exception as e:
        messagebox.showerror("Open Folder", f"Could not open {path}:\n{e}")

def send_to_recycle_bin(paths):
    """Move files to the Windows Recycle Bin. Returns True if the shell reported success."""
    paths = [str(Path(p).resolve()) for p in paths]
    if sys.platform != "win32" or not paths:
        return False
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ct.Structure):
        _pack_ = 8 if ct.sizeof(ct.c_void_p) == 8 else 1  # shellapi.h packs it to 1 byte on 32-bit
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("wFunc", wintypes.UINT),
            ("pFrom", ct.c_void_p),
            ("pTo", ct.c_void_p),
            ("fFlags", ct.c_ushort),
            ("fAnyOperationsAborted", wintypes.BOOL),
            ("hNameMappings", ct.c_void_p),
            ("lpszProgressTitle", wintypes.LPCWSTR),
        ]

    FO_DELETE = 3
    FOF_NOCONFIRMATION = 0x0010
    FOF_ALLOWUNDO = 0x0040
    FOF_NOERRORUI = 0x0400
    FOF_WANTNUKEWARNING = 0x4000  # warn instead of silently deleting if recycling isn't possible
    # pFrom is a list of NUL-separated paths terminated by a double NUL.
    joined = "\0".join(paths) + "\0\0"
    buffer = (ct.c_wchar * len(joined))(*joined)
    op = SHFILEOPSTRUCTW(
        hwnd=None, wFunc=FO_DELETE, pFrom=ct.cast(buffer, ct.c_void_p), pTo=None,
        fFlags=FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_NOERRORUI | FOF_WANTNUKEWARNING,
    )
    try:
        result = ct.windll.shell32.SHFileOperationW(ct.byref(op))
    except Exception as e:
        print(f"Recycle Bin error: {e}")
        return False
    return result == 0 and not op.fAnyOperationsAborted

def _candidate_drive_roots():
    """Root folders of local drives that could hold an SD card (skips network/CD drives and C:)."""
    if sys.platform != "win32":
        return []
    kernel32 = ct.windll.kernel32
    system_drive = os.environ.get("SystemDrive", "C:").upper()
    roots = []
    mask = kernel32.GetLogicalDrives()
    for i in range(26):
        if not mask & (1 << i):
            continue
        root_path = f"{chr(65 + i)}:\\"
        if root_path[:2] == system_drive:
            continue
        DRIVE_REMOVABLE, DRIVE_FIXED = 2, 3
        if kernel32.GetDriveTypeW(root_path) in (DRIVE_REMOVABLE, DRIVE_FIXED):
            roots.append(Path(root_path))
    return roots

def find_sd_card_folder():
    """Find the camera folder: SD_CARD_PATH if present, else DCIM/<same folder> on any drive.

    Card readers don't always get the same drive letter, so a hardcoded F: often fails.
    """
    if SD_CARD_PATH.is_dir():
        return SD_CARD_PATH
    old_mode = None
    if sys.platform == "win32":
        # Don't let an empty card-reader slot pop up a "No disk" system dialog.
        SEM_FAILCRITICALERRORS, SEM_NOOPENFILEERRORBOX = 0x0001, 0x8000
        old_mode = ct.windll.kernel32.SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOOPENFILEERRORBOX)
    try:
        for drive_root in _candidate_drive_roots():
            candidate = drive_root / "DCIM" / SD_CARD_PATH.name
            try:
                if candidate.is_dir():
                    return candidate
            except OSError:
                continue
    finally:
        if old_mode is not None:
            ct.windll.kernel32.SetErrorMode(old_mode)
    return None

# Callbacks run after new output images are written (e.g. to update explorer badges).
output_listeners = []

def notify_outputs_changed():
    for callback in output_listeners:
        try:
            callback()
        except Exception as e:
            print(f"Output listener error: {e}")

class Tooltip:
    """Hover tooltip. `text` may be a callable so it follows language changes."""

    def __init__(self, widget, text, delay=550):
        self.widget = widget
        self.text = text
        self.delay = delay
        self._after_id = None
        self._tip = None
        # Composite buttons (modern_button) expose their sub-widgets as `.parts`.
        self._widgets = list(getattr(widget, "parts", None) or [widget])
        for w in self._widgets:
            w.bind("<Enter>", self._schedule, add="+")
            w.bind("<Leave>", self._on_leave, add="+")
            w.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event=None):
        if self._tip is not None:
            return  # already showing; the pointer just moved between parts
        self._cancel()
        self._after_id = self.widget.after(self.delay, self._show)

    def _on_leave(self, event):
        try:
            still_inside = event.widget.winfo_containing(event.x_root, event.y_root) in self._widgets
        except (tk.TclError, KeyError):
            still_inside = False
        if not still_inside:
            self._hide()

    def _cancel(self):
        if self._after_id is not None:
            self.widget.after_cancel(self._after_id)
            self._after_id = None

    def _show(self):
        self._after_id = None
        text = self.text() if callable(self.text) else self.text
        if not text or self._tip is not None or not self.widget.winfo_exists():
            return
        tip = tk.Toplevel(self.widget)
        tip.wm_overrideredirect(True)
        tip.attributes("-topmost", True)
        tk.Label(tip, text=text, bg="#111111", fg="#e6e6e6", font=FONT_SMALL, justify="left",
                 padx=8, pady=4, relief="solid", bd=1, wraplength=320).pack()
        tip.update_idletasks()
        x = self.widget.winfo_rootx() + 10
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        # Keep it on screen (the explorer sits at the right edge).
        x = max(0, min(x, self.widget.winfo_screenwidth() - tip.winfo_reqwidth() - 8))
        if y + tip.winfo_reqheight() > self.widget.winfo_screenheight():
            y = self.widget.winfo_rooty() - tip.winfo_reqheight() - 6
        tip.geometry(f"+{x}+{y}")
        self._tip = tip

    def _hide(self, _event=None):
        self._cancel()
        if self._tip is not None:
            self._tip.destroy()
            self._tip = None

def dark_title_bar(window):
    window.update()
    DWMWA_USE_IMMERSIVE_DARK_MODE = 20
    set_window_attribute = ct.windll.dwmapi.DwmSetWindowAttribute
    get_parent = ct.windll.user32.GetParent
    hwnd = get_parent(window.winfo_id())
    rendering_policy = DWMWA_USE_IMMERSIVE_DARK_MODE
    value = 2
    value = ct.c_int(value)
    set_window_attribute(hwnd, rendering_policy, ct.byref(value),
                         ct.sizeof(value))

def resource_path(relative_path):
    """ Get absolute path to resource, works for dev and PyInstaller """
    base_path = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_path, relative_path)

LANGUAGE_FILES = {"EN": "en.json", "JP": "jp.json"}
FALLBACK_TRANSLATIONS = {}
ACTIVE_TRANSLATIONS = {}
BUILTIN_TRANSLATIONS = {
    "EN": {
        "title_ratio": "RATIO",
        "title_stitch": "STITCH",
        "title_edit": "EDIT",
        "drop_hint": "Drag & Drop JPG Files Here",
        "custom_title": "Custom Title:",
        "clear": "Clear",
        "btn_transfer": "Transfer",
        "btn_match_nefs": "Match NEFs",
        "btn_move_nefs": "Move NEFs",
        "mode_ratio": "Ratio",
        "mode_stitch": "Stitch",
        "mode_edit": "Edit",
        "details_clean": "Clean",
        "details_stamped": "Stamped",
        "status_waiting": "Waiting for files...",
        "status_processed_images": "Processed {count} image(s)",
        "status_image_stitched": "Image stitched",
        "status_metadata_loaded": "Loaded {count} image(s) for metadata editing",
        "status_metadata_saved": "Metadata saved for {count} image(s)",
        "status_metadata_no_images": "No images loaded",
        "status_metadata_no_selection": "Select an image first",
        "settings_stamp_elements": "STAMP ELEMENTS:",
        "settings_misc": "MISC:",
        "settings_show_preview": "Show Preview",
        "settings_add_border": "Add Border",
        "settings_compress": "Compress Image",
        "settings_padding_pct": "Padding %:",
        "settings_language": "Language:",
        "settings_font_size": "FONT SIZE:",
        "settings_bottom_text_pct": "Bottom Text %:",
        "settings_left_text_pct": "Left Text %:",
        "settings_save": "Save Settings",
        "detail_iso": "ISO",
        "detail_shutter_speed": "Shutter Speed",
        "detail_f_stop": "F-stop",
        "detail_focal_length": "Focal Length",
        "detail_date": "Date",
        "detail_time": "Time",
        "detail_camera_model": "Camera Model",
        "detail_show_divider": "Show Divider",
        "explorer_title": "Edited Images",
        "explorer_open_folder": "Open Folder",
        "explorer_refresh": "Refresh",
        "explorer_show_latest": "Show latest:",
        "explorer_selected_prefix": "Selected",
        "explorer_process_selected": "Process Selected",
        "warn_no_selection_title": "No Selection",
        "warn_no_selection_msg": "Please select images to process",
        "metadata_title": "Image Metadata",
        "metadata_browse": "Browse Images",
        "metadata_apply_selected": "Apply Selected",
        "metadata_apply_all": "Apply All",
        "metadata_file_list": "Files",
        "metadata_hint": "Select an image to edit its metadata",
        "metadata_model": "Camera Model",
        "metadata_date": "Date",
        "metadata_time": "Time",
        "metadata_iso": "ISO",
        "metadata_shutter": "Shutter Speed",
        "metadata_fstop": "F-stop",
        "metadata_focal": "Focal Length",
        "metadata_latitude": "Latitude",
        "metadata_longitude": "Longitude",
        "metadata_altitude": "Altitude",
        "metadata_category": "Category Tag",
        "map_title": "Interactive Map Coordinate Selector",
        "map_search": "Search Location:",
        "map_btn_search": "Search",
        "map_btn_apply": "Apply",
        "map_btn_cancel": "Cancel",
        "map_no_coords": "Please select a location on the map first.",
        "map_search_error": "Could not find address: {address}",
        "status_busy": "Still working - please wait for the current task to finish",
        "status_processing": "Processing {current}/{total}: {name}",
        "status_metadata_no_changes": "No changes to save",
        "explorer_open_output": "Output",
        "btn_open_captures": "Captures",
        "explorer_select": "Select \u25be",
        "select_all": "All  (Ctrl+A)",
        "select_unprocessed": "Not processed at current ratio",
        "select_none": "None  (Esc)",
        "recent_titles_empty": "No recent titles",
        "recent_titles_clear": "Clear history",
        "tip_mode_ratio": "Ratio mode - pad photos to the selected ratio (Ctrl+1)",
        "tip_mode_stitch": "Stitch mode - stack several photos into one image (Ctrl+2)",
        "tip_mode_edit": "Edit mode - change shooting details and location (Ctrl+3)",
        "tip_transfer": "Copy new JPGs and their NEFs from the SD card",
        "tip_match": "Move NEFs that no longer have a JPG to the Recycle Bin",
        "tip_captures": "Open the camera folder",
        "tip_refresh": "Reload the list (F5). New exports also appear automatically.",
        "tip_output": "Open the output folder (Edited/Bordered)",
        "tip_process_selected": "Process the selected images (Ctrl+Enter)",
        "tip_recent_titles": "Pick a recently used title"
    },
    "JP": {
        "title_ratio": "白枠",
        "title_stitch": "結合",
        "drop_hint": "ここにJPGファイルをドラッグ＆ドロップ",
        "custom_title": "カスタムタイトル:",
        "clear": "選択クリア",
        "btn_transfer": "写真転送",
        "btn_match_nefs": "NEF照合",
        "btn_move_nefs": "NEF移動",
        "mode_ratio": "白枠モード",
        "mode_stitch": "結合モード",
        "details_clean": "クリーン",
        "details_stamped": "詳細つき",
        "status_waiting": "ファイル待機中...",
        "status_processed_images": "{count}枚を処理しました",
        "settings_stamp_elements": "詳細項目:",
        "settings_misc": "その他:",
        "settings_show_preview": "処理後のプレビューを表示",
        "settings_compress": "短辺を1080pxに圧縮",
        "settings_language": "言語:",
        "settings_font_size": "フォントサイズ:",
        "settings_bottom_text_pct": "下部テキスト %:",
        "settings_left_text_pct": "左テキスト %:",
        "settings_save": "設定を保存",
        "detail_iso": "ISO",
        "detail_shutter_speed": "シャッタースピード",
        "detail_f_stop": "F値",
        "detail_focal_length": "焦点距離",
        "detail_date": "日付",
        "detail_time": "時刻",
        "detail_camera_model": "カメラモデル",
        "detail_show_divider": "区切り線を表示",
        "explorer_title": "エクスプローラー",
        "explorer_open_folder": "フォルダを開く",
        "explorer_refresh": "更新",
        "explorer_show_latest": "最新表示:",
        "explorer_selected_prefix": "選択中",
        "explorer_process_selected": "選択を処理",
        "warn_no_selection_title": "未選択",
        "warn_no_selection_msg": "処理する画像を選択してください",
        "map_title": "インタラクティブ地図座標選択",
        "map_search": "場所を検索:",
        "map_btn_search": "検索",
        "map_btn_apply": "適用",
        "map_btn_cancel": "キャンセル",
        "map_no_coords": "最初に地図上で場所を選択してください。",
        "map_search_error": "アドレスが見つかりませんでした: {address}",
        "title_edit": "編集",
        "mode_edit": "編集モード",
        "status_image_stitched": "画像を結合しました",
        "status_metadata_loaded": "{count}枚の画像を読み込みました",
        "status_metadata_saved": "{count}枚のメタデータを保存しました",
        "status_metadata_no_images": "画像が読み込まれていません",
        "status_metadata_no_selection": "先に画像を選択してください",
        "status_metadata_no_changes": "変更はありません",
        "status_busy": "処理中です。完了までお待ちください",
        "status_processing": "処理中 {current}/{total}: {name}",
        "settings_add_border": "外枠を追加",
        "settings_padding_pct": "余白 %:",
        "metadata_title": "画像メタデータ",
        "metadata_browse": "画像を参照",
        "metadata_apply_selected": "選択に適用",
        "metadata_apply_all": "すべてに適用",
        "metadata_file_list": "ファイル",
        "metadata_hint": "画像を選択してメタデータを編集",
        "metadata_model": "カメラモデル",
        "metadata_date": "日付",
        "metadata_time": "時刻",
        "metadata_iso": "ISO",
        "metadata_shutter": "シャッタースピード",
        "metadata_fstop": "F値",
        "metadata_focal": "焦点距離",
        "metadata_latitude": "緯度",
        "metadata_longitude": "経度",
        "metadata_altitude": "高度",
        "metadata_category": "カテゴリタグ",
        "explorer_open_output": "出力",
        "btn_open_captures": "撮影フォルダ",
        "explorer_select": "選択 \u25be",
        "select_all": "すべて  (Ctrl+A)",
        "select_unprocessed": "現在の比率で未処理",
        "select_none": "なし  (Esc)",
        "recent_titles_empty": "履歴なし",
        "recent_titles_clear": "履歴を消去",
        "tip_mode_ratio": "白枠モード - 選択した比率に余白を追加 (Ctrl+1)",
        "tip_mode_stitch": "結合モード - 複数の写真を縦に並べて1枚に (Ctrl+2)",
        "tip_mode_edit": "編集モード - 撮影情報と位置情報を編集 (Ctrl+3)",
        "tip_transfer": "SDカードから新しいJPGと対応するNEFをコピー",
        "tip_match": "対応するJPGがないNEFをごみ箱へ移動",
        "tip_captures": "撮影フォルダを開く",
        "tip_refresh": "一覧を再読み込み (F5)。新しい画像は自動で表示されます。",
        "tip_output": "出力フォルダを開く (Edited/Bordered)",
        "tip_process_selected": "選択した画像を処理 (Ctrl+Enter)",
        "tip_recent_titles": "最近使ったタイトルを選択"
    }
}

def _load_translation_file(lang_code):
    filename = LANGUAGE_FILES.get(lang_code, LANGUAGE_FILES["EN"])
    candidate_paths = []

    # Normal runtime path (source tree / PyInstaller _MEIPASS).
    candidate_paths.append(Path(resource_path(f"locales/{filename}")))

    # Nearby paths as fallback for different launch contexts.
    candidate_paths.append(Path(__file__).resolve().parent / "locales" / filename)
    if getattr(sys, "_MEIPASS", None):
        candidate_paths.append(Path(sys._MEIPASS) / "locales" / filename)
    candidate_paths.append(Path(sys.executable).resolve().parent / "locales" / filename)

    seen = set()
    for path in candidate_paths:
        if path in seen:
            continue
        seen.add(path)
        if not path.exists():
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception as e:
            print(f"Localization load error ({lang_code}) at {path}: {e}")
    return {}

def refresh_translations():
    global FALLBACK_TRANSLATIONS, ACTIVE_TRANSLATIONS
    if not FALLBACK_TRANSLATIONS:
        FALLBACK_TRANSLATIONS = dict(BUILTIN_TRANSLATIONS["EN"])
        FALLBACK_TRANSLATIONS.update(_load_translation_file("EN"))
    lang_code = "EN"
    try:
        lang_code = app_language.get()
    except Exception:
        pass
    ACTIVE_TRANSLATIONS = dict(BUILTIN_TRANSLATIONS.get(lang_code, BUILTIN_TRANSLATIONS["EN"]))
    ACTIVE_TRANSLATIONS.update(_load_translation_file(lang_code))

def tr(key):
    return ACTIVE_TRANSLATIONS.get(key, FALLBACK_TRANSLATIONS.get(key, key))

refresh_translations()

CUSTOM_FONT_NAME = "Righteous"  # Change this to your installed font name, or None for Arial

# Font sizes
FONT_SMALL = ("Arial", 10)
FONT_NORMAL = ("Arial", 11)
FONT_LARGE = ("Arial", 12)
UI_EN_FONT_FAMILY = "Arial"
UI_JP_FONT_FAMILY = None

# Available detail fonts
DETAIL_FONTS = []
selected_detail_font = "RobotoCondensed.ttf"
JP_DETAIL_FONT = "NotoSansJP.ttf"

def get_effective_detail_font():
    """Return the user-selected stamp font."""
    return selected_detail_font

@functools.lru_cache(maxsize=256)
def load_detail_font(font_file, size):
    """Load (and cache) a bundled TrueType font at a given pixel size.

    The stamp layout shrinks the font one size at a time until the text fits; caching
    avoids re-reading the font file from disk on every step.
    """
    try:
        return ImageFont.truetype(resource_path(f"resources/fonts/{font_file}"), size)
    except Exception as e:
        debug(f"Failed to load font {font_file} at size {size}: {e}")
        return ImageFont.load_default()

def load_available_fonts():
    """Scan resources/fonts directory for .ttf files."""
    global DETAIL_FONTS
    fonts_dir = Path(resource_path("resources/fonts"))
    if fonts_dir.exists():
        DETAIL_FONTS = sorted([f.name for f in fonts_dir.glob("*.ttf")])
    return DETAIL_FONTS

def register_private_font(font_path):
    """Make a bundled font usable by Tk for this process only (Windows)."""
    if sys.platform != "win32" or not Path(font_path).exists():
        return False
    try:
        FR_PRIVATE = 0x10
        return bool(ct.windll.gdi32.AddFontResourceExW(str(font_path), FR_PRIVATE, 0))
    except Exception as e:
        print(f"Could not register font {font_path}: {e}")
        return False

def font_family_available(family):
    """Tk silently substitutes unknown families, so check the installed list explicitly."""
    try:
        return family.lower() in {f.lower() for f in tk_font.families()}
    except Exception:
        return False

def init_fonts():
    global FONT_SMALL, FONT_NORMAL, FONT_LARGE, UI_EN_FONT_FAMILY

    UI_EN_FONT_FAMILY = "Arial"
    if CUSTOM_FONT_NAME:
        if not font_family_available(CUSTOM_FONT_NAME):
            # Use the copy bundled in resources/fonts so the font works without installing it.
            for candidate in Path(resource_path("resources/fonts")).glob(f"{CUSTOM_FONT_NAME}*.ttf"):
                register_private_font(candidate)
        if font_family_available(CUSTOM_FONT_NAME):
            UI_EN_FONT_FAMILY = CUSTOM_FONT_NAME
            print(f"Loaded custom font: {CUSTOM_FONT_NAME}")
        else:
            print(f"Font '{CUSTOM_FONT_NAME}' not available - falling back to Arial")

    FONT_SMALL = tk_font.Font(family=UI_EN_FONT_FAMILY, size=10)
    FONT_NORMAL = tk_font.Font(family=UI_EN_FONT_FAMILY, size=11)
    FONT_LARGE = tk_font.Font(family=UI_EN_FONT_FAMILY, size=12)

def resolve_jp_ui_font_family():
    """Resolve the best Japanese UI font family, preferring NotoSansJP.ttf."""
    global UI_JP_FONT_FAMILY
    if UI_JP_FONT_FAMILY:
        return UI_JP_FONT_FAMILY

    preferred_name = "Noto Sans JP"
    font_path = Path(resource_path(f"resources/fonts/{JP_DETAIL_FONT}"))
    if font_path.exists():
        try:
            # Use PIL to read the embedded family name from the font file.
            preferred_name = ImageFont.truetype(str(font_path), 12).getname()[0]
        except Exception:
            preferred_name = "Noto Sans JP"
        register_private_font(font_path)

    candidates = [
        preferred_name,
        "Noto Sans JP",
        "Yu Gothic UI",
        "Meiryo UI",
        "Meiryo",
        UI_EN_FONT_FAMILY,
    ]

    for family in candidates:
        if font_family_available(family):
            UI_JP_FONT_FAMILY = family
            return UI_JP_FONT_FAMILY

    UI_JP_FONT_FAMILY = "Arial"
    return UI_JP_FONT_FAMILY

def apply_ui_font_for_language():
    """Apply UI font family based on selected app language."""
    if app_language.get() == "JP":
        family = resolve_jp_ui_font_family()
    else:
        family = UI_EN_FONT_FAMILY

    FONT_SMALL.configure(family=family, size=10)
    FONT_NORMAL.configure(family=family, size=11)
    FONT_LARGE.configure(family=family, size=12)
    root.option_add("*Font", (family, 11))

# -------------------------
# Helper: load_icon()
# -------------------------
def load_icon(name, size=(20, 20)):
    """Load an icon from ./icons/<name> and return ImageTk.PhotoImage.
    Returns None if missing, allowing UI to still work."""
    icon_path = Path(resource_path(f"resources/icons/{name}"))
    if not icon_path.exists():
        return None
    with Image.open(icon_path) as src:
        img = src.resize(size, Image.Resampling.LANCZOS)
    return ImageTk.PhotoImage(img)

# -------------------------
# Drop Zone
# -------------------------
def create_drop_zone(parent, text, icon=None):
    frame = tk.Frame(parent, bg="#2b2b2b", highlightbackground="#5a5a5a",
                     highlightthickness=2, bd=0, relief="flat")
    frame.pack(pady=12, padx=20, fill="both", expand=True)

    inner = tk.Frame(frame, bg="#2b2b2b")
    inner.pack(expand=True)

    if icon:
        icon_lbl = tk.Label(inner, image=icon, bg="#2b2b2b")
        icon_lbl.pack(pady=(0,4))

    lbl = tk.Label(inner, text=text, bg="#2b2b2b", fg="#e6e6e6", font=FONT_NORMAL)
    lbl.pack()
    return frame, lbl, inner

# -------------------------
# Modern Button w/Optional Icon
# -------------------------
def modern_button(parent, text, command, icon=None):
    btn_frame = tk.Frame(parent, bg="#3a3a3a", bd=1, relief="ridge")

    if icon:
        icon_lbl = tk.Label(btn_frame, image=icon, bg="#3a3a3a")
        icon_lbl.pack(side="left", padx=(6, 2))

    txt_lbl = tk.Label(btn_frame, text=text, font=FONT_LARGE,
                       bg="#3a3a3a", fg="white", padx=10, pady=6, cursor="hand2")
    txt_lbl.pack(side="left", padx=(2, 8))

    parts = [btn_frame, txt_lbl] + ([icon_lbl] if icon else [])

    def paint(color):
        for w in parts:
            w.config(bg=color)

    def hover(e): paint("#4a4a4a")
    def leave(e): paint("#3a3a3a")
    def press(e): paint("#2e2e2e")

    def release(e):
        paint("#4a4a4a")
        # Like a normal button: dragging off before releasing cancels the click.
        if e.widget.winfo_containing(e.x_root, e.y_root) in parts:
            command()

    # The icon is clickable too (it used to ignore clicks).
    for w in parts:
        w.bind("<Enter>", hover)
        w.bind("<Leave>", leave)
        w.bind("<ButtonPress-1>", press)
        w.bind("<ButtonRelease-1>", release)

    btn_frame.txt_lbl = txt_lbl
    btn_frame.parts = parts
    return btn_frame

class ToggleSwitch(tk.Canvas):
    def __init__(self, master, variable=None,
                 width=34, height=18,
                 track_color="#1C1C1C",
                 knob_icon="arrow.png",
                 animation_speed=4,
                 **kwargs):

        super().__init__(master, width=width, height=height,
                         highlightthickness=0, bg=master["bg"], bd=0, **kwargs)

        self.variable = variable or tk.BooleanVar(value=False)
        self.track_color = track_color
        self.animation_speed = animation_speed

        self.w = width
        self.h = height
        self.knob_pos = 1 if self.variable.get() else 0

        # --- DRAW TRACK ---
        self.track = self._rounded_rect(
            0, 0, self.w, self.h,
            radius=self.h // 2,
            fill=self.track_color, outline=""
        )

        # --- LOAD ARROW ICON ---
        icon_path = resource_path(f"resources/icons/{knob_icon}")
        self.base_icon = Image.open(icon_path).convert("RGBA")
        self.icon_size = self.h - 6
        self.base_icon = self.base_icon.resize((self.icon_size, self.icon_size), Image.Resampling.LANCZOS)
        self.tk_icon = ImageTk.PhotoImage(self.base_icon)
        self._after_id = None

        # Place the image (we will move it)
        self.knob = self.create_image(3, self.h // 2, image=self.tk_icon, anchor="w")

        # Bind click
        self.bind("<Button-1>", lambda e: self.toggle())

        self.variable.trace_add("write", lambda *a: self._animate())

        self._animate(initial=True)

    def _rounded_rect(self, x1, y1, x2, y2, radius=10, **kwargs):
        pts = [
            x1+radius, y1, x2-radius, y1, x2, y1, x2, y1+radius,
            x2, y2-radius, x2, y2, x2-radius, y2, x1+radius, y2,
            x1, y2, x1, y2-radius, x1, y1+radius, x1, y1
        ]
        return self.create_polygon(pts, smooth=True, **kwargs)

    def toggle(self):
        self.variable.set(not self.variable.get())

    def _animate(self, initial=False):
        # Only one animation loop at a time: rapid toggles used to stack extra loops.
        if self._after_id is not None:
            self.after_cancel(self._after_id)
            self._after_id = None

        target = 1 if self.variable.get() else 0

        # smooth knob position
        if initial:
            self.knob_pos = target

        if abs(self.knob_pos - target) > 0.02:
            self.knob_pos += (target - self.knob_pos) * 0.25
            self._after_id = self.after(self.animation_speed, self._animate)
        else:
            self.knob_pos = target

        # Slide position
        x = 3 + (self.w - self.icon_size - 6) * self.knob_pos
        self.coords(self.knob, x, self.h // 2)

        # Rotation angle (0d -> 180d -> 360d)
        angle = 180 * self.knob_pos
        rotated = self.base_icon.rotate(angle, expand=True)
        self.tk_icon = ImageTk.PhotoImage(rotated)
        self.itemconfig(self.knob, image=self.tk_icon)

# --- Configurable project directories (derived from user-selected root) ---
CAPTURE_SUBDIR = "100NZ502"
EDITED_SUBDIR = "Edited"
BORDERED_SUBDIR = "Bordered"

SD_CARD_PATH = Path("F:/DCIM/100NZ502")

APP_ROOT_DIR = None
WORK_DIR = Path(".")
NEF_DIR = Path(".")
OUTPUT_DIR = Path(".")

def apply_root_dir(root_dir_str):
    """Apply root directory and derive working paths.

    Returns False (instead of raising) when the folder can't be used, e.g. the
    saved root lives on an external drive that is not connected right now.
    """
    global APP_ROOT_DIR, WORK_DIR, NEF_DIR, OUTPUT_DIR
    root_text = (root_dir_str or "").strip()
    if not root_text:
        APP_ROOT_DIR = None
        return False

    root_path = Path(root_text)
    work_dir = root_path / CAPTURE_SUBDIR
    nef_dir = work_dir / "NEFs"
    output_dir = root_path / EDITED_SUBDIR / BORDERED_SUBDIR

    # Keep expected structure available for all features.
    try:
        work_dir.mkdir(parents=True, exist_ok=True)
        nef_dir.mkdir(parents=True, exist_ok=True)
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        print(f"Root folder unavailable ({root_text}): {e}")
        APP_ROOT_DIR = None
        return False

    APP_ROOT_DIR = root_path
    WORK_DIR = work_dir
    NEF_DIR = nef_dir
    OUTPUT_DIR = output_dir
    return True

def get_edited_dir():
    return APP_ROOT_DIR / EDITED_SUBDIR if APP_ROOT_DIR else None

def require_root_dir():
    if ensure_root_dir(prompt_if_missing=True):
        return True
    messagebox.showwarning("Root Folder Required", "Please select your DCIM root folder to continue.")
    return False

def decode_xp_text(value):
    """Decode Windows XP EXIF string fields such as XPKeywords."""
    if not value:
        return ""
    try:
        if isinstance(value, tuple):
            value = bytes(value)
        if isinstance(value, bytes):
            return value.decode("utf-16le", errors="ignore").strip("\x00").strip()
    except Exception:
        pass
    return str(value).strip("\x00").strip()


def encode_xp_text(value):
    text = str(value or "").strip()
    if not text:
        return b""
    return (text + "\x00").encode("utf-16le", errors="ignore")


def _rational_parts(value):
    """Return (numerator, denominator) for piexif tuples or Pillow IFDRational values."""
    if isinstance(value, tuple) and len(value) == 2:
        return value
    num = getattr(value, "numerator", None)
    den = getattr(value, "denominator", None)
    if num is not None and den is not None:
        return num, den
    return None


def _rational_to_float(value):
    parts = _rational_parts(value)
    if not parts or not parts[1]:
        return None
    return parts[0] / parts[1]


def gps_to_decimal(value, ref):
    """Convert EXIF GPS DMS rationals to signed decimal degrees."""
    if not value or len(value) != 3:
        return None
    try:
        parts = [_rational_to_float(v) for v in value]
        if any(p is None for p in parts):
            return None
        degrees, minutes, seconds = parts
        decimal = degrees + (minutes / 60.0) + (seconds / 3600.0)
        if isinstance(ref, bytes):
            ref = ref.decode("ascii", errors="ignore")
        if str(ref).strip("\x00").upper() in ("S", "W"):
            decimal *= -1
        return decimal
    except Exception:
        return None


def decimal_to_gps(value):
    """Convert decimal degrees to EXIF GPS DMS rationals."""
    decimal = abs(float(value))
    degrees = int(decimal)
    minutes_float = (decimal - degrees) * 60
    minutes = int(minutes_float)
    seconds = (minutes_float - minutes) * 60
    seconds_fraction = Fraction(seconds).limit_denominator(1000000)
    return (
        (degrees, 1),
        (minutes, 1),
        (seconds_fraction.numerator, seconds_fraction.denominator),
    )


def format_exposure(value):
    """Format an EXIF ExposureTime the way cameras show it: 1/250, 1/2.5, 1/1.6, 2s."""
    parts = _rational_parts(value)
    if not parts:
        return None
    num, den = parts
    if not num or not den:
        return None
    seconds = num / den
    if seconds >= 1:
        # Long exposures used to render as "1/0" (2s) or "1/1" (1.3s).
        return f"{round(seconds, 1):g}s"
    reciprocal = den / num
    if reciprocal >= 10:
        return f"1/{int(round(reciprocal))}"
    return f"1/{round(reciprocal, 1):g}"


def format_fnumber(value):
    number = _rational_to_float(value)
    return f"f/{number:.1f}" if number is not None else None


def format_focal_length(value):
    number = _rational_to_float(value)
    return f"{int(number)}mm" if number is not None else None


def _read_raw_exif_piexif(filepath):
    exif_dict = piexif.load(str(filepath))
    zeroth = exif_dict.get("0th") or {}
    exif_ifd = exif_dict.get("Exif") or {}
    gps = exif_dict.get("GPS") or {}
    return {
        "model": zeroth.get(piexif.ImageIFD.Model),
        "keywords": zeroth.get(piexif.ImageIFD.XPKeywords),
        "iso": exif_ifd.get(piexif.ExifIFD.ISOSpeedRatings),
        "exposure": exif_ifd.get(piexif.ExifIFD.ExposureTime),
        "fnumber": exif_ifd.get(piexif.ExifIFD.FNumber),
        "focal": exif_ifd.get(piexif.ExifIFD.FocalLength),
        "datetime": exif_ifd.get(piexif.ExifIFD.DateTimeOriginal),
        "lat": gps.get(piexif.GPSIFD.GPSLatitude),
        "lat_ref": gps.get(piexif.GPSIFD.GPSLatitudeRef),
        "lon": gps.get(piexif.GPSIFD.GPSLongitude),
        "lon_ref": gps.get(piexif.GPSIFD.GPSLongitudeRef),
        "alt": gps.get(piexif.GPSIFD.GPSAltitude),
        "alt_ref": gps.get(piexif.GPSIFD.GPSAltitudeRef),
    }


def _read_raw_exif_pil(filepath):
    with Image.open(filepath) as img:
        exif = img.getexif()
        exif_ifd = exif.get_ifd(0x8769)
        gps = exif.get_ifd(0x8825)
    return {
        "model": exif.get(272),  # 272 = Model (271 is Make, e.g. "NIKON CORPORATION")
        "keywords": exif.get(40094),
        "iso": exif_ifd.get(34855),
        "exposure": exif_ifd.get(33434),
        "fnumber": exif_ifd.get(33437),
        "focal": exif_ifd.get(37386),
        "datetime": exif_ifd.get(36867),
        "lat": gps.get(2),
        "lat_ref": gps.get(1),
        "lon": gps.get(4),
        "lon_ref": gps.get(3),
        "alt": gps.get(6),
        "alt_ref": gps.get(5),
    }


# --- EXIF data extraction ---
def get_photo_details(filepath):
    """Extract all EXIF metadata: ISO, Shutter Speed, F-stop, Focal Length, Date, Time, Camera Model, GPS, Category."""
    details = {
        "ISO": "N/A",
        "Shutter Speed": "N/A",
        "F-stop": "N/A",
        "Focal Length": "N/A",
        "Date": "N/A",
        "Time": "N/A",
        "Camera Model": "N/A",
        "Latitude": "N/A",
        "Longitude": "N/A",
        "Altitude": "N/A",
        "Category": "N/A"
    }

    raw = None
    if piexif is not None:  # piexif is more reliable for Nikon files
        try:
            raw = _read_raw_exif_piexif(filepath)
        except Exception as e:
            debug(f"EXIF: piexif error for {filepath}: {e}, trying PIL")
    if raw is None:
        try:
            raw = _read_raw_exif_pil(filepath)
        except Exception as e:
            print(f"Error extracting EXIF from {filepath}: {e}")
            return details

    model = raw["model"]
    if model is not None:
        if isinstance(model, bytes):
            model = model.decode("utf-8", errors="ignore")
        details["Camera Model"] = str(model).strip("\x00")

    iso = raw["iso"]
    if isinstance(iso, (tuple, list)):
        iso = iso[0] if iso else None
    if iso is not None:
        details["ISO"] = str(iso)

    for key, formatter, value in (
        ("Shutter Speed", format_exposure, raw["exposure"]),
        ("F-stop", format_fnumber, raw["fnumber"]),
        ("Focal Length", format_focal_length, raw["focal"]),
    ):
        try:
            formatted = formatter(value) if value is not None else None
        except Exception:
            formatted = None
        if formatted:
            details[key] = formatted

    datetime_str = raw["datetime"]
    if datetime_str:
        if isinstance(datetime_str, bytes):
            datetime_str = datetime_str.decode("utf-8", errors="ignore")
        try:
            dt_obj = datetime.strptime(datetime_str.strip("\x00").strip(), "%Y:%m:%d %H:%M:%S")
            details["Date"] = dt_obj.strftime("%Y-%m-%d")
            details["Time"] = dt_obj.strftime("%H:%M:%S")
        except Exception as e:
            debug(f"EXIF: Could not parse datetime {datetime_str!r}: {e}")

    lat = gps_to_decimal(raw["lat"], raw["lat_ref"])
    lon = gps_to_decimal(raw["lon"], raw["lon_ref"])
    if lat is not None:
        details["Latitude"] = f"{lat:.6f}"
    if lon is not None:
        details["Longitude"] = f"{lon:.6f}"
    altitude_value = _rational_to_float(raw["alt"]) if raw["alt"] is not None else None
    if altitude_value is not None:
        if raw["alt_ref"] in (1, b"\x01"):
            altitude_value *= -1
        details["Altitude"] = f"{altitude_value:.1f}"

    category_value = decode_xp_text(raw["keywords"])
    if category_value:
        details["Category"] = category_value

    debug(f"EXIF: {filepath}: {details}")
    return details

# --- Preview Window ---
def show_preview_window(image, output_path, original_filename, source_path=None, on_close=None):
    """Display a preview window for the processed image with Save/Decline buttons.

    on_close(saved: bool) runs once when the window is dismissed by Save, Decline,
    Enter/Escape or the window's close button.
    """
    preview = tk.Toplevel(root)
    preview.title(f"Preview - {original_filename}")
    preview.configure(bg="#2b2b2b")

    # Fit the preview on screen (max 1200x900) without copying the full-res image first.
    max_w = max(200, min(1200, root.winfo_screenwidth() - 120))
    max_h = max(200, min(900, root.winfo_screenheight() - 220))
    scale = min(max_w / image.width, max_h / image.height, 1.0)
    if scale < 1.0:
        display_size = (max(1, int(image.width * scale)), max(1, int(image.height * scale)))
        display_img = image.resize(display_size, Image.Resampling.LANCZOS, reducing_gap=2.0)
    else:
        display_img = image

    photo = ImageTk.PhotoImage(display_img)
    img_label = tk.Label(preview, image=photo, bg="#2b2b2b")
    img_label.image = photo  # Keep a reference
    img_label.pack(pady=10, padx=10)

    closed = {"done": False}

    def finish(saved):
        if closed["done"]:
            return
        closed["done"] = True
        preview.destroy()
        if on_close:
            on_close(saved)

    def on_save():
        if closed["done"]:
            return
        try:
            save_jpeg_with_metadata(image, output_path, source_path)
        except Exception as e:
            messagebox.showerror("Save Error", f"Could not save {Path(output_path).name}:\n{e}", parent=preview)
            return
        status_label.config(text="Image saved!")
        notify_outputs_changed()
        finish(True)

    def on_decline():
        if closed["done"]:
            return
        status_label.config(text="Image declined")
        finish(False)

    button_frame = tk.Frame(preview, bg="#2b2b2b")
    button_frame.pack(pady=10)

    save_btn = modern_button(button_frame, "Save", on_save)
    save_btn.pack(side="left", padx=5)

    decline_btn = modern_button(button_frame, "Decline", on_decline)
    decline_btn.pack(side="left", padx=5)

    # Closing the window counts as Decline so a queued batch keeps moving.
    preview.protocol("WM_DELETE_WINDOW", on_decline)
    preview.bind("<Return>", lambda e: on_save())
    preview.bind("<Escape>", lambda e: on_decline())
    preview.resizable(True, True)
    preview.lift()
    preview.focus_set()

    preview.save = on_save
    preview.decline = on_decline
    return preview


# --- Preview queue: one preview window at a time instead of one per file at once ---
_preview_state = {"queue": [], "window": None}

def preview_session_active():
    return _preview_state["window"] is not None or bool(_preview_state["queue"])

def enqueue_previews(jobs):
    """Queue preview jobs. Each job is a callable returning (image, out_path, title, source_path)."""
    _preview_state["queue"].extend(jobs)
    if _preview_state["window"] is None:
        _show_next_preview()

def _show_next_preview():
    while _preview_state["queue"]:
        job = _preview_state["queue"].pop(0)
        status_label.config(text=f"Rendering preview... ({len(_preview_state['queue'])} more queued)")
        root.update_idletasks()
        try:
            image, out_path, title, source_path = job()
        except Exception as e:
            traceback.print_exc()
            messagebox.showerror("Processing Error", str(e))
            continue
        remaining = len(_preview_state["queue"])
        if remaining:
            title = f"{title}  ({remaining} more queued)"
        _preview_state["window"] = show_preview_window(
            image, out_path, title, source_path=source_path, on_close=_on_preview_closed
        )
        return
    _preview_state["window"] = None

def _on_preview_closed(saved):
    _preview_state["window"] = None
    if _preview_state["queue"]:
        root.after(1, _show_next_preview)


# --- Background tasks: keep the window responsive during long batches/transfers ---
_task_state = {"running": False}

def is_task_running():
    return _task_state["running"]

def is_busy():
    return _task_state["running"] or preview_session_active()

def run_in_background(work, on_done):
    """Run work(report) on a worker thread.

    report(text, fraction=None) updates the status label and, when a 0-1 fraction is
    given, the progress bar. on_done(result, error) is called on the Tk main thread.
    Worker code must not touch Tk widgets or variables directly, so callers snapshot
    settings before starting.
    """
    if _task_state["running"]:
        status_label.config(text=tr("status_busy"))
        return False
    _task_state["running"] = True
    events = queue.Queue()

    def report(text, fraction=None):
        events.put(("status", text, fraction))

    def runner():
        try:
            result = work(report)
            events.put(("done", result, None))
        except Exception as e:
            traceback.print_exc()
            events.put(("done", None, e))

    def poll():
        try:
            while True:
                event = events.get_nowait()
                if event[0] == "status":
                    status_label.config(text=event[1])
                    if event[2] is not None:
                        show_progress(event[2])
                    continue
                _task_state["running"] = False
                hide_progress()
                on_done(event[1], event[2])
                return
        except queue.Empty:
            pass
        root.after(40, poll)

    threading.Thread(target=runner, daemon=True).start()
    root.after(40, poll)
    return True

# --- Image border processing ---
def get_ratio_settings():
    """Return the currently selected ratio label, numeric ratio, and filename suffix."""
    try:
        selected_ratio = ratio_var.get()
    except NameError:
        selected_ratio = "4:5"

    if selected_ratio not in RATIO_VALUES:
        selected_ratio = "4:5"
    return selected_ratio, RATIO_VALUES[selected_ratio], RATIO_SUFFIXES[selected_ratio]

RATIO_VALUES = {
    "4:5": 4 / 5,
    "1.91:1": 1.91,
    "16:9": 16 / 9,
    "1:1": 1.0,
}

# Output filename suffix per ratio, e.g. DSC_0101_45.JPG
RATIO_SUFFIXES = {
    "4:5": "_45",
    "1.91:1": "_1191",
    "16:9": "_169",
    "1:1": "_11",
}


def compress_short_side(image, target_short_side=1080):
    """Resize image so the short side becomes target_short_side, preserving aspect ratio.

    Callers decide whether compression is enabled (this may run on a worker thread).
    """
    width, height = image.size
    short_side = min(width, height)
    if short_side <= target_short_side:
        return image

    if width < height:
        new_width = target_short_side
        new_height = max(1, int(round(height * (target_short_side / width))))
    else:
        new_height = target_short_side
        new_width = max(1, int(round(width * (target_short_side / height))))

    return image.resize((new_width, new_height), Image.Resampling.LANCZOS)

def sanitize_exif_dict(exif_dict):
    """Work around piexif.load() values that piexif.dump() rejects.

    Many cameras store SceneType/FileSource as plain ints, which makes dump() raise
    "Got as <class 'int'>" and silently skips the metadata update.
    """
    exif_ifd = exif_dict.get("Exif") or {}
    for tag in (piexif.ExifIFD.SceneType, piexif.ExifIFD.FileSource):
        value = exif_ifd.get(tag)
        if isinstance(value, int):
            exif_ifd[tag] = bytes([value & 0xFF])
    return exif_dict


def _coerce_exif_bytes(exif_data, output_size=None):
    """Preserve source EXIF for a newly rendered image.

    - Output pixels are already upright (see open_image_upright), so Orientation is reset
      to 1; keeping the camera's value would make viewers rotate the bordered image again.
    - The camera's embedded thumbnail shows the original un-bordered photo, so it is dropped.
    - Pixel dimensions are updated to the output size.
    """
    if not exif_data:
        return None

    if piexif is not None:
        try:
            exif_dict = sanitize_exif_dict(piexif.load(exif_data))
            exif_dict.setdefault("0th", {})
            exif_dict.setdefault("Exif", {})
            exif_dict["0th"][piexif.ImageIFD.Orientation] = 1
            exif_dict["thumbnail"] = None
            exif_dict["1st"] = {}
            if output_size:
                width, height = output_size
                exif_dict["0th"][piexif.ImageIFD.ImageWidth] = width
                exif_dict["0th"][piexif.ImageIFD.ImageLength] = height
                exif_dict["Exif"][piexif.ExifIFD.PixelXDimension] = width
                exif_dict["Exif"][piexif.ExifIFD.PixelYDimension] = height
            return piexif.dump(exif_dict)
        except Exception as e:
            print(f"Metadata EXIF copy fallback: {e}")

    # Fallback: Pillow can at least fix the orientation tag.
    try:
        exif = Image.Exif()
        exif.load(exif_data)
        exif[0x0112] = 1
        return exif.tobytes()
    except Exception as e:
        print(f"Metadata EXIF orientation fallback failed: {e}")
        return exif_data


def get_output_metadata(source_path, output_size=None):
    """Return save kwargs that copy metadata from a source image."""
    if not source_path:
        return {}

    metadata = {}
    try:
        with Image.open(source_path) as source:
            exif_data = source.info.get("exif")
            exif_data = _coerce_exif_bytes(exif_data, output_size=output_size)
            if exif_data:
                metadata["exif"] = exif_data

            for key in ("icc_profile", "dpi", "comment", "xmp"):
                value = source.info.get(key)
                if value:
                    metadata[key] = value
    except Exception as e:
        print(f"Metadata copy error for {source_path}: {e}")

    return metadata


def save_jpeg_with_metadata(image, output_path, source_path=None):
    """Save a JPEG output while carrying over metadata from the source image."""
    output_image = image.convert("RGB") if image.mode != "RGB" else image
    save_kwargs = get_output_metadata(source_path, output_size=output_image.size)
    output_image.save(output_path, "JPEG", quality=JPEG_QUALITY, **save_kwargs)


def parse_metadata_rational(value):
    """Parse user-friendly rational metadata values such as 1/250, 1/1.6, 2s, f/2.8, or 50mm.

    Returns None for an empty value and raises ValueError for text that can't be parsed.
    """
    text = str(value or "").strip()
    if not text or text.upper() == "N/A":
        return None

    cleaned = text.lower()
    for token in ("seconds", "second", "sec", "mm", "f/", '"'):
        cleaned = cleaned.replace(token, "")
    cleaned = cleaned.replace("f", "").replace("s", "").strip()

    try:
        if "/" in cleaned:
            num_text, den_text = cleaned.split("/", 1)
            number = Fraction(num_text.strip()) / Fraction(den_text.strip())
        else:
            number = Fraction(cleaned)
        number = number.limit_denominator(1000000)
    except (ValueError, ZeroDivisionError):
        raise ValueError(f"'{text}' is not a valid value") from None
    if number <= 0:
        raise ValueError(f"'{text}' must be greater than zero")
    return (number.numerator, number.denominator)


def normalize_metadata_datetime(date_text, time_text):
    """Return an EXIF "YYYY:MM:DD HH:MM:SS" string, None if the date is empty, or raise ValueError."""
    date_text = str(date_text or "").strip()
    time_text = str(time_text or "").strip()
    if not date_text or date_text.upper() == "N/A":
        return None
    if not time_text or time_text.upper() == "N/A":
        time_text = "00:00:00"

    date_match = (re.fullmatch(r"(\d{4})[-/:.](\d{1,2})[-/:.](\d{1,2})", date_text)
                  or re.fullmatch(r"(\d{4})(\d{2})(\d{2})", date_text))
    if not date_match:
        raise ValueError(f"Date '{date_text}' should look like 2024-03-14")
    time_match = re.fullmatch(r"(\d{1,2}):(\d{1,2})(?::(\d{1,2}))?", time_text)
    if not time_match:
        raise ValueError(f"Time '{time_text}' should look like 14:30 or 14:30:05")

    year, month, day = (int(part) for part in date_match.groups())
    hour, minute, second = (int(part or 0) for part in time_match.groups())
    try:
        datetime(year, month, day, hour, minute, second)
    except ValueError as e:
        raise ValueError(f"Invalid date/time '{date_text} {time_text}': {e}") from None
    return f"{year:04d}:{month:02d}:{day:02d} {hour:02d}:{minute:02d}:{second:02d}"


def _parse_coordinate(text, limit, name):
    try:
        number = float(text)
    except ValueError:
        raise ValueError(f"{name} '{text}' is not a number") from None
    if not -limit <= number <= limit:
        raise ValueError(f"{name} must be between -{limit} and {limit}")
    return number


def write_image_metadata(image_path, values, original_values=None):
    """Edit common JPEG EXIF fields in-place while preserving untouched metadata.

    If original_values (what the form showed when the image was loaded) is given, only
    fields the user changed are written. The form shows rounded values (e.g. an 18.5mm
    focal length appears as "18mm"), so rewriting untouched fields would lose precision.

    Empty fields remove their tag. Invalid values raise ValueError before the file is
    modified. Returns the number of fields written.
    """
    path = Path(image_path)
    if path.suffix.lower() not in JPEG_EXTENSIONS:
        raise ValueError("Metadata editing currently supports JPG/JPEG files.")
    if piexif is None:
        raise RuntimeError("The 'piexif' package is required for metadata editing.")

    def text_of(mapping, key):
        text = str((mapping or {}).get(key, "") or "").strip()
        return "" if text.upper() == "N/A" else text

    def changed(*keys):
        if original_values is None:
            return True
        return any(text_of(values, key) != text_of(original_values, key) for key in keys)

    try:
        exif_dict = piexif.load(str(path))
    except Exception:
        exif_dict = {"0th": {}, "Exif": {}, "GPS": {}, "1st": {}, "thumbnail": None}
    sanitize_exif_dict(exif_dict)
    zeroth = exif_dict.setdefault("0th", {})
    exif = exif_dict.setdefault("Exif", {})
    gps = exif_dict.setdefault("GPS", {})

    pending = []  # (ifd, tag, value) - value None removes the tag
    errors = []
    fields_written = 0

    if changed("Camera Model"):
        text = text_of(values, "Camera Model")
        pending.append((zeroth, piexif.ImageIFD.Model, text.encode("utf-8") if text else None))
        fields_written += 1

    if changed("Category"):
        text = text_of(values, "Category")
        pending.append((zeroth, piexif.ImageIFD.XPKeywords, encode_xp_text(text) if text else None))
        fields_written += 1

    if changed("ISO"):
        text = text_of(values, "ISO")
        if text:
            try:
                pending.append((exif, piexif.ExifIFD.ISOSpeedRatings, int(float(text))))
            except ValueError:
                errors.append(f"ISO: '{text}' is not a number")
        else:
            pending.append((exif, piexif.ExifIFD.ISOSpeedRatings, None))
        fields_written += 1

    for field_name, tag in (
        ("Shutter Speed", piexif.ExifIFD.ExposureTime),
        ("F-stop", piexif.ExifIFD.FNumber),
        ("Focal Length", piexif.ExifIFD.FocalLength),
    ):
        if changed(field_name):
            try:
                pending.append((exif, tag, parse_metadata_rational(text_of(values, field_name))))
            except ValueError as e:
                errors.append(f"{field_name}: {e}")
            fields_written += 1

    if changed("Date", "Time"):
        try:
            dt_value = normalize_metadata_datetime(text_of(values, "Date"), text_of(values, "Time"))
            dt_bytes = dt_value.encode("ascii") if dt_value else None
            pending.append((zeroth, piexif.ImageIFD.DateTime, dt_bytes))
            pending.append((exif, piexif.ExifIFD.DateTimeOriginal, dt_bytes))
            pending.append((exif, piexif.ExifIFD.DateTimeDigitized, dt_bytes))
        except ValueError as e:
            errors.append(str(e))
        fields_written += 1

    if changed("Latitude", "Longitude"):
        lat_text, lon_text = text_of(values, "Latitude"), text_of(values, "Longitude")
        gps_tags = (
            piexif.GPSIFD.GPSLatitudeRef,
            piexif.GPSIFD.GPSLatitude,
            piexif.GPSIFD.GPSLongitudeRef,
            piexif.GPSIFD.GPSLongitude,
        )
        if lat_text and lon_text:
            try:
                lat_value = _parse_coordinate(lat_text, 90, "Latitude")
                lon_value = _parse_coordinate(lon_text, 180, "Longitude")
                pending.extend(zip(
                    (gps,) * 4,
                    gps_tags,
                    (b"N" if lat_value >= 0 else b"S", decimal_to_gps(lat_value),
                     b"E" if lon_value >= 0 else b"W", decimal_to_gps(lon_value)),
                ))
            except ValueError as e:
                errors.append(str(e))
        elif lat_text or lon_text:
            errors.append("Latitude and Longitude must both be filled in (or both left empty)")
        else:
            pending.extend((gps, tag, None) for tag in gps_tags)
        fields_written += 1

    if changed("Altitude"):
        text = text_of(values, "Altitude")
        if text:
            try:
                altitude_value = float(text)
                altitude_fraction = Fraction(abs(altitude_value)).limit_denominator(1000000)
                pending.append((gps, piexif.GPSIFD.GPSAltitudeRef, 1 if altitude_value < 0 else 0))
                pending.append((gps, piexif.GPSIFD.GPSAltitude,
                                (altitude_fraction.numerator, altitude_fraction.denominator)))
            except ValueError:
                errors.append(f"Altitude: '{text}' is not a number")
        else:
            pending.append((gps, piexif.GPSIFD.GPSAltitudeRef, None))
            pending.append((gps, piexif.GPSIFD.GPSAltitude, None))
        fields_written += 1

    if errors:
        raise ValueError("\n".join(errors))
    if not pending:
        return 0

    for ifd, tag, value in pending:
        if value is None:
            ifd.pop(tag, None)
        else:
            ifd[tag] = value
    piexif.insert(piexif.dump(exif_dict), str(path))
    return fields_written


# --- Rendering (pure functions: safe to run on a worker thread) ---
def collect_render_settings():
    """Snapshot every setting rendering needs. Tk variables must be read on the main thread."""
    selected_ratio, target_ratio, ratio_suffix = get_ratio_settings()
    return {
        "ratio": selected_ratio,
        "target_ratio": target_ratio,
        "ratio_suffix": ratio_suffix,
        "include_details": bool(details_var.get()),
        "custom_title": custom_title_var.get().strip(),
        "selected_details": {key: bool(var.get()) for key, var in selected_details.items()},
        "detail_font": get_effective_detail_font(),
        "font_size_bottom": font_size_bottom.get(),
        "font_size_left": font_size_left.get(),
        "add_border": bool(add_border_var.get()),
        "padding_percent": padding_percent.get(),
        "compress": bool(compress_var.get()),
        "output_dir": OUTPUT_DIR,
    }


def _measure_text(draw, text_value, font):
    if not text_value:
        return 0, 0
    text_bbox = draw.textbbox((0, 0), text_value, font=font)
    return text_bbox[2] - text_bbox[0], text_bbox[3] - text_bbox[1]


def add_white_border(image, padding_pct):
    """Add a white border of padding_pct% of each dimension. Returns (image, border_x, border_y)."""
    border_x = max(1, int(round(image.width * (padding_pct / 100.0))))
    border_y = max(1, int(round(image.height * (padding_pct / 100.0))))
    bordered = Image.new("RGB", (image.width + border_x * 2, image.height + border_y * 2), (255, 255, 255))
    bordered.paste(image, (border_x, border_y))
    return bordered, border_x, border_y


def _fit_image(img, scaled_w, scaled_h):
    if (scaled_w, scaled_h) == img.size:
        return img
    return img.resize((scaled_w, scaled_h), Image.Resampling.LANCZOS)


def render_ratio_image(file, settings):
    """Pad one photo to the selected ratio, optionally stamped, bordered and compressed.

    Returns (image, output_path).
    """
    file = Path(file)
    img = open_image_upright(file)
    w, h = img.size
    selected_ratio = settings["ratio"]
    target_ratio = settings["target_ratio"]
    selected = settings["selected_details"]

    if w / h > target_ratio:
        new_h = int(w / target_ratio)
        new_w = w
    else:
        new_w = int(h * target_ratio)
        new_h = h

    include_details = settings["include_details"]
    draw_commands = []  # (text, (x, y), font) drawn after the optional border is added
    details_text = ""

    if not include_details:
        new_img = Image.new("RGB", (new_w, new_h), (255, 255, 255))
        new_img.paste(img, ((new_w - w) // 2, (new_h - h) // 2))
    else:
        detail_font_file = settings["detail_font"]
        custom_title = settings["custom_title"]
        has_bottom_padding = (new_h - h) > (new_w - w)

        all_details = get_photo_details(file)
        details_parts = []
        for detail_name in ["ISO", "Shutter Speed", "F-stop", "Focal Length", "Date", "Time", "Camera Model"]:
            if selected[detail_name]:
                value = all_details[detail_name]
                details_parts.append(f"ISO: {value}" if detail_name == "ISO" else value)

        divider = "  |  " if selected["Show Divider"] else "   "
        details_text = divider.join(details_parts) if details_parts else ""

        # Font size is a percentage of the FINAL image dimension (including white bars).
        if selected_ratio in ("1:1", "16:9") or has_bottom_padding:
            font_size = max(10, int(new_h * (settings["font_size_bottom"] / 100.0)))
        else:
            font_size = max(10, int(new_w * (settings["font_size_left"] / 100.0)))
        font = load_detail_font(detail_font_file, font_size)
        debug(f"{file.name}: {selected_ratio} {w}x{h} -> {new_w}x{new_h}, font {font_size}px")

        # Text measurement doesn't depend on the canvas, so measure on a tiny scratch image.
        draw = ImageDraw.Draw(Image.new("RGB", (1, 1)))
        text_height = _measure_text(draw, details_text, font)[1]

        if selected_ratio in ("1:1", "16:9"):
            # Left = ISO / Shutter / F-stop / Focal Length, center = title, right = Time / Model / Date.
            top_gap = max(6, int(font_size * 0.18))
            bottom_gap = max(4, int(font_size * 0.10))
            available_image_height = max(1, new_h - (text_height + top_gap + bottom_gap))

            # Shrink the photo so the text strip below it has dedicated space.
            scale = min(new_w / w, available_image_height / h)
            scaled_w = max(1, int(round(w * scale)))
            scaled_h = max(1, int(round(h * scale)))
            new_img = Image.new("RGB", (new_w, new_h), (255, 255, 255))
            img_x = (new_w - scaled_w) // 2
            img_y = max(0, (available_image_height - scaled_h) // 2)
            new_img.paste(_fit_image(img, scaled_w, scaled_h), (img_x, img_y))

            intra_sep = " | " if selected["Show Divider"] else "   "
            left_items = []
            for field in ["ISO", "Shutter Speed", "F-stop", "Focal Length"]:
                if selected[field]:
                    value = all_details.get(field, "")
                    left_items.append(f"ISO: {value}" if field == "ISO" else value)
            right_items = [all_details.get(field, "") for field in ["Time", "Camera Model", "Date"] if selected[field]]
            left_text = intra_sep.join(v for v in left_items if v)
            right_text = intra_sep.join(v for v in right_items if v)
            center_text = custom_title

            # Reduce font size until left/center/right can coexist under the photo.
            edge_inset = max(8, int(font_size * 0.25))
            min_gap_px = max(12, int(font_size * 0.50))
            max_text_area = max(10, scaled_w - edge_inset * 2)
            active_count = sum(1 for t in (left_text, center_text, right_text) if t)
            while font_size > 10:
                left_w = _measure_text(draw, left_text, font)[0]
                center_w = _measure_text(draw, center_text, font)[0]
                right_w = _measure_text(draw, right_text, font)[0]
                needed = left_w + center_w + right_w + (max(0, active_count - 1) * min_gap_px)

                center_x = img_x + ((scaled_w - center_w) // 2) if center_text else 0
                left_x = img_x + edge_inset
                right_x = img_x + scaled_w - edge_inset - right_w

                no_overlap = True
                if left_text and center_text:
                    no_overlap = no_overlap and (left_x + left_w + min_gap_px <= center_x)
                if center_text and right_text:
                    no_overlap = no_overlap and (center_x + center_w + min_gap_px <= right_x)
                if left_text and right_text and not center_text:
                    no_overlap = no_overlap and (left_x + left_w + min_gap_px <= right_x)

                if needed <= max_text_area and no_overlap:
                    break

                font_size -= 1
                font = load_detail_font(detail_font_file, font_size)
                edge_inset = max(8, int(font_size * 0.25))
                min_gap_px = max(12, int(font_size * 0.50))
                max_text_area = max(10, scaled_w - edge_inset * 2)

            left_w, left_h = _measure_text(draw, left_text, font)
            center_w, center_h = _measure_text(draw, center_text, font)
            right_w, right_h = _measure_text(draw, right_text, font)
            row_h = max(left_h, center_h, right_h, text_height)
            y = min(new_h - row_h - bottom_gap, img_y + scaled_h + top_gap)

            if left_text:
                draw_commands.append((left_text, (img_x + edge_inset, y), font))
            if center_text:
                draw_commands.append((center_text, (img_x + ((scaled_w - center_w) // 2), y), font))
            if right_text:
                draw_commands.append((right_text, (img_x + scaled_w - edge_inset - right_w, y), font))
        else:
            # 4:5 and 1.91:1: title on the left, stamps on the right, in a strip below the photo.
            edge_inset = max(8, int(font_size * 0.25))
            top_gap = max(6, int(font_size * 0.16))
            bottom_gap = max(4, int(font_size * 0.10))
            title_text = custom_title
            stamp_items = [item for item in details_parts if item]
            right_text = divider.join(stamp_items) if stamp_items else ""

            def strip_geometry(font, top_gap, bottom_gap):
                title_w, title_h = _measure_text(draw, title_text, font)
                right_w, right_h = _measure_text(draw, right_text, font)
                row_h = max(text_height, title_h, right_h)
                avail_h = max(1, new_h - (row_h + top_gap + bottom_gap))
                scale = min(new_w / w, avail_h / h)
                return title_w, right_w, row_h, avail_h, scale

            while font_size > 10:
                title_w, right_w, _row_h, _avail_h, scale = strip_geometry(font, top_gap, bottom_gap)
                scaled_w = max(1, int(round(w * scale)))
                title_gap = max(14, int(font_size * 0.55))
                needed = title_w + right_w + (title_gap if title_text and right_text else 0)
                if needed <= max(0, scaled_w - 2 * edge_inset):
                    break

                font_size -= 1
                font = load_detail_font(detail_font_file, font_size)
                edge_inset = max(8, int(font_size * 0.25))
                top_gap = max(6, int(font_size * 0.16))
                bottom_gap = max(4, int(font_size * 0.10))

            # Final geometry using the settled font size.
            title_w, right_w, row_h, avail_h, scale = strip_geometry(font, top_gap, bottom_gap)
            scaled_w = max(1, int(round(w * scale)))
            scaled_h = max(1, int(round(h * scale)))
            new_img = Image.new("RGB", (new_w, new_h), (255, 255, 255))
            img_x = (new_w - scaled_w) // 2
            img_y = max(0, (avail_h - scaled_h) // 2)
            new_img.paste(_fit_image(img, scaled_w, scaled_h), (img_x, img_y))

            line_left = img_x + edge_inset
            line_right = img_x + scaled_w - edge_inset
            y = min(new_h - row_h - bottom_gap, img_y + scaled_h + top_gap)
            if title_text:
                draw_commands.append((title_text, (line_left, y), font))
            if right_text:
                draw_commands.append((right_text, (line_right - right_w, y), font))

    offset_x = offset_y = 0
    if settings["add_border"]:
        new_img, offset_x, offset_y = add_white_border(new_img, settings["padding_percent"])

    if draw_commands:
        draw = ImageDraw.Draw(new_img)
        for text, (x, y), font_obj in draw_commands:
            draw.text((x + offset_x, y + offset_y), text, fill="black", font=font_obj)

    output_stem = f"{file.stem}{settings['ratio_suffix']}"
    if include_details and details_text:
        output_stem = f"{output_stem}_Stamped"
    if settings["compress"]:
        new_img = compress_short_side(new_img)
        output_stem = f"{output_stem}_cmp"

    # Output is always JPEG data, so a .png/.bmp source must not keep its extension.
    suffix = file.suffix if file.suffix.lower() in JPEG_EXTENSIONS else ".jpg"
    return new_img, settings["output_dir"] / f"{output_stem}{suffix}"


def render_stitch(filepaths, settings):
    """Stack images vertically with equal white gaps to reach the selected ratio.

    Returns (image, output_path).
    """
    images = [open_image_upright(f) for f in filepaths]

    # Resize all images to the widest width.
    max_width = max(img.width for img in images)
    resized_images = [
        img if img.width == max_width
        else img.resize((max_width, int(img.height * (max_width / img.width))), Image.Resampling.LANCZOS)
        for img in images
    ]

    num_gaps = len(resized_images) + 1  # before first, between, and after last image
    images_only_height = sum(img.height for img in resized_images)
    target_ratio = settings["target_ratio"]

    if max_width / images_only_height > target_ratio:
        final_w = max_width  # too wide: vertical padding
        final_h = int(max_width / target_ratio)
    else:
        final_w = int(images_only_height * target_ratio)  # too tall: horizontal padding
        final_h = images_only_height

    padding_per_gap = (final_h - images_only_height) // num_gaps
    final_img = Image.new("RGB", (final_w, final_h), (255, 255, 255))
    h_offset = (final_w - max_width) // 2
    y_offset = padding_per_gap
    for img in resized_images:
        final_img.paste(img, (h_offset, y_offset))
        y_offset += img.height + padding_per_gap

    if settings["add_border"]:
        final_img = add_white_border(final_img, settings["padding_percent"])[0]
    if settings["compress"]:
        final_img = compress_short_side(final_img)

    # Name after the highest frame number, e.g. DSC_1234_Stacked.jpg
    numbers = []
    for fp in filepaths:
        match = re.search(r"(\d+)", Path(fp).stem)
        if match:
            numbers.append(int(match.group(1)))
    output_name = f"DSC_{max(numbers) if numbers else 0}_Stacked"
    if settings["compress"]:
        output_name = f"{output_name}_cmp"
    return final_img, settings["output_dir"] / f"{output_name}.jpg"


def _existing_files(filepaths):
    # Folders are expanded to the images inside them, so a whole export folder can be dropped.
    return expand_dropped_paths(filepaths)


def _format_failures(failures, limit=15):
    text = "\n".join(failures[:limit])
    if len(failures) > limit:
        text += f"\n... and {len(failures) - limit} more"
    return text


def process_images(filepaths):
    if not require_root_dir():
        return
    files = _existing_files(filepaths)
    if not files:
        status_label.config(text="No image files to process")
        return
    if is_task_running() or (preview_session_active() and not show_preview.get()):
        status_label.config(text=tr("status_busy"))
        return

    settings = collect_render_settings()
    if settings["include_details"]:
        remember_title(settings["custom_title"])

    if show_preview.get():
        def make_job(file):
            def job():
                image, out_path = render_ratio_image(file, settings)
                return image, out_path, file.name, file
            return job
        enqueue_previews([make_job(f) for f in files])
        return

    total = len(files)
    progress_template = tr("status_processing")

    def work(report):
        processed, failures = 0, []
        for index, file in enumerate(files, 1):
            report(progress_template.format(current=index, total=total, name=file.name), (index - 1) / total)
            try:
                image, out_path = render_ratio_image(file, settings)
                save_jpeg_with_metadata(image, out_path, file)
                processed += 1
            except Exception as e:
                traceback.print_exc()
                failures.append(f"{file.name}: {e}")
        return processed, failures

    def done(result, error):
        if error:
            status_label.config(text="Processing failed")
            messagebox.showerror("Processing Error", str(error))
            return
        processed, failures = result
        text = tr("status_processed_images").format(count=processed)
        if failures:
            text = f"{text} - {len(failures)} failed"
        status_label.config(text=text)
        if processed:
            notify_outputs_changed()
        if failures:
            messagebox.showwarning("Some images failed", _format_failures(failures))

    status_label.config(text="Processing...")
    run_in_background(work, done)

def parse_drop_files(raw):
    """Return file paths from tkinterdnd's Tcl list format."""
    raw = str(raw).strip()
    if not raw:
        return []

    if Path(raw).exists():
        return [raw]

    try:
        return [f for f in root.tk.splitlist(raw) if f]
    except tk.TclError:
        if raw.startswith("{") and raw.endswith("}"):
            return [f.strip("{}") for f in raw.split("} {")]
        return [f for f in raw.split() if f]


def drop_files(event):
    files = parse_drop_files(event.data)

    # Route to appropriate handler based on mode
    if is_stitch_mode():
        process_stitch(files)
    elif is_ratio_mode():
        process_images(files)

# --- Image stitching ---
def process_stitch(filepaths):
    """Combine multiple images vertically with padding to achieve the selected ratio."""
    if not require_root_dir():
        return
    files = _existing_files(filepaths)
    if len(files) < 2:
        messagebox.showwarning("Stitch Error", "Please provide at least 2 images to stitch")
        status_label.config(text="Error: Need at least 2 images")
        return
    if is_task_running() or (preview_session_active() and not show_preview.get()):
        status_label.config(text=tr("status_busy"))
        return

    settings = collect_render_settings()
    source = files[0]

    if show_preview.get():
        def job():
            image, out_path = render_stitch(files, settings)
            return image, out_path, out_path.name, source
        enqueue_previews([job])
        return

    def work(report):
        report("Stitching...")
        image, out_path = render_stitch(files, settings)
        save_jpeg_with_metadata(image, out_path, source)
        return out_path

    def done(result, error):
        if error:
            messagebox.showerror("Stitch Error", f"Error stitching images: {error}")
            status_label.config(text="Error: Stitching failed")
            return
        status_label.config(text=tr("status_image_stitched"))
        notify_outputs_changed()

    status_label.config(text="Stitching...")
    run_in_background(work, done)

# --- Match NEFs ---
def match_nefs():
    if not require_root_dir():
        return
    status_label.config(text="Matching NEFs...")
    root.update_idletasks()

    jpg_stems = {f.stem.lower() for f in list_files_with_ext(WORK_DIR, JPEG_EXTENSIONS)}
    nefs = list_files_with_ext(NEF_DIR, (".nef",))
    orphans = [nef for nef in nefs if nef.stem.lower() not in jpg_stems]
    kept = len(nefs) - len(orphans)

    if not orphans:
        messagebox.showinfo("Match NEFs", f"Nothing to delete - all {kept} NEFs have a matching JPG.")
        status_label.config(text=f"Deleted 0 NEFs, kept {kept}")
        return

    # Always confirm (and shout if it would remove everything). Files go to the Recycle Bin
    # so an accidental click can be undone.
    warning = (
        f"Move {len(orphans)} NEF file(s) that have no matching JPG in\n{WORK_DIR}\nto the Recycle Bin?\n\n"
        f"{kept} NEF(s) with a matching JPG will be kept."
    )
    if kept == 0:
        warning = f"WARNING: this removes ALL {len(orphans)} NEFs - no matching JPGs were found.\n\n" + warning
    if not messagebox.askyesno("Match NEFs", warning, icon="warning", default="no"):
        status_label.config(text="Match NEFs cancelled")
        return

    status_label.config(text=f"Moving {len(orphans)} NEFs to the Recycle Bin...")
    root.update_idletasks()
    failures = []
    if send_to_recycle_bin(orphans):
        action = "Moved to Recycle Bin"
    else:
        if not messagebox.askyesno(
            "Match NEFs",
            "The NEFs could not be moved to the Recycle Bin.\n\nDelete them permanently instead?",
            icon="warning", default="no",
        ):
            status_label.config(text="Match NEFs cancelled")
            return
        action = "Deleted"
        for nef in orphans:
            if not nef.exists():
                continue  # the Recycle Bin already took it before failing on another file
            try:
                nef.unlink()
            except OSError as e:
                failures.append(f"{nef.name}: {e}")

    removed = sum(1 for nef in orphans if not nef.exists())
    summary = f"{action}: {removed}, kept {kept}"
    if failures:
        summary += f"\n\nCould not delete {len(failures)}:\n" + _format_failures(failures)
    messagebox.showinfo("Match NEFs", summary)
    status_label.config(text=f"{action}: {removed} NEFs, kept {kept}")

# --- Move NEFs ---
def move_nefs():
    if not require_root_dir():
        return
    moved = 0
    for nef in WORK_DIR.glob("*.nef"):
        target = NEF_DIR / nef.name
        shutil.move(str(nef), target)
        moved += 1

    messagebox.showinfo("Move NEFs", f"Moved {moved} NEF files to {NEF_DIR}")
    status_label.config(text=f"Moved {moved} NEF files")

# --- Transfer from SD Card ---
def transfer_from_sd():
    """Transfer new JPGs and matching NEFs from SD card, based on newest local JPG."""
    if not require_root_dir():
        return
    if is_busy():
        status_label.config(text=tr("status_busy"))
        return
    status_label.config(text="Analyzing local files...")
    root.update_idletasks()

    dest_dir = WORK_DIR
    nefs_dest_dir = NEF_DIR

    sd_card_path = find_sd_card_folder()
    if sd_card_path is None:
        messagebox.showerror(
            "SD Card Not Found",
            f"Couldn't find DCIM\\{SD_CARD_PATH.name} on {SD_CARD_PATH.drive} or any other drive.\n\n"
            "Please make sure your SD card is connected.",
        )
        status_label.config(text="SD card not found")
        return

    try:
        nefs_dest_dir.mkdir(parents=True, exist_ok=True)
        local_jpgs = list_files_with_ext(dest_dir, JPEG_EXTENSIONS)
        newest_local_jpg_name = max((p.name for p in local_jpgs), default=None)

        sd_jpgs = list_files_with_ext(sd_card_path, JPEG_EXTENSIONS)
        sd_nefs = list_files_with_ext(sd_card_path, (".nef",))

        # Only transfer JPGs whose filenames sort after the newest local JPG.
        jpgs_to_transfer = sorted(
            (jpg for jpg in sd_jpgs if newest_local_jpg_name is None or jpg.name > newest_local_jpg_name),
            key=lambda p: p.name,
        )
    except OSError as e:
        messagebox.showerror("Transfer Error", f"Could not read files:\n\n{e}")
        status_label.config(text="Transfer failed")
        return

    if not jpgs_to_transfer:
        messagebox.showinfo("No New Files", f"No JPGs newer than {newest_local_jpg_name} found on SD card.\n\nAll files up to date!")
        status_label.config(text="All files up to date")
        return

    jpg_stems_to_transfer = {jpg.stem for jpg in jpgs_to_transfer}
    nefs_to_transfer = sorted((nef for nef in sd_nefs if nef.stem in jpg_stems_to_transfer), key=lambda p: p.name)

    proceed = messagebox.askokcancel(
        "Transfer Summary",
        f"Ready to transfer:\n\n"
        f"New JPGs: {len(jpgs_to_transfer)}\n"
        f"Matching NEFs: {len(nefs_to_transfer)}\n\n"
        f"From: {newest_local_jpg_name or 'start'}\n"
        f"To: {jpgs_to_transfer[-1].name}\n\n"
        f"Card: {sd_card_path}"
    )
    if not proceed:
        status_label.config(text="Transfer cancelled")
        return

    def work(report):
        jpg_count = nef_count = 0
        failures = []
        jobs = [(f, dest_dir, "JPGs", len(jpgs_to_transfer)) for f in jpgs_to_transfer]
        jobs += [(f, nefs_dest_dir, "NEFs", len(nefs_to_transfer)) for f in nefs_to_transfer]
        # Progress by bytes: NEFs are several times larger than JPGs.
        sizes = []
        for source, *_ in jobs:
            try:
                sizes.append(source.stat().st_size)
            except OSError:
                sizes.append(0)
        total_bytes = max(1, sum(sizes))
        copied_bytes = 0
        done_by_kind = {"JPGs": 0, "NEFs": 0}
        for (source, target_dir, kind, kind_total), size in zip(jobs, sizes):
            done_by_kind[kind] += 1
            report(f"Transferring {kind}: {done_by_kind[kind]}/{kind_total}...", copied_bytes / total_bytes)
            copied_bytes += size
            try:
                shutil.copy2(str(source), target_dir / source.name)
                if kind == "JPGs":
                    jpg_count += 1
                else:
                    nef_count += 1
            except Exception as e:
                print(f"Error copying {source.name}: {e}")
                failures.append(f"{source.name}: {e}")
        return jpg_count, nef_count, failures

    def done(result, error):
        if error:
            messagebox.showerror("Transfer Error", f"An error occurred during transfer:\n\n{error}")
            status_label.config(text="Transfer failed")
            return
        jpg_count, nef_count, failures = result
        summary = "Transfer Complete!\n\n"
        summary += f"JPGs transferred: {jpg_count}\n"
        summary += f"NEFs transferred: {nef_count}\n"
        if failures:
            summary += f"Failed: {len(failures)}\n{_format_failures(failures, limit=5)}\n"
        summary += f"\nFirst file: {jpgs_to_transfer[0].name}\n"
        summary += f"Last file: {jpgs_to_transfer[-1].name}"
        messagebox.showinfo("Transfer Complete", summary)
        status_label.config(text=f"Transferred {jpg_count} JPGs and {nef_count} NEFs")

    status_label.config(text="Transferring JPGs...")
    run_in_background(work, done)

# -------------------------
# Window Setup
# -------------------------
root = TkinterDnD.Tk()
root.title("Aperture")
root.geometry("800x720")
root.minsize(750, 580)

# Center the window on the screen
root.update_idletasks()
screen_width = root.winfo_screenwidth()
screen_height = root.winfo_screenheight()
# Clamp to the screen so smaller/laptop displays don't put the window partly off-screen.
window_width = max(750, min(1680, screen_width - 40))
window_height = max(580, min(920, screen_height - 80))
x = max(0, (screen_width - window_width) // 2)
y = max(0, (screen_height - window_height) // 2)
root.geometry(f"{window_width}x{window_height}+{x}+{y}")

# Load available fonts early
load_available_fonts()

# Initialize fonts after root window exists
init_fonts()

# Load Icons (after root window exists)
tray_icon = load_icon("tray.png", size=(32,32))
match_icon = load_icon("match.png")
move_icon = load_icon("move.png")
ratio_icon = load_icon("ratio.png", size=(24, 24))
stitch_icon = load_icon("stitch.png", size=(24, 24))
edit_icon = load_icon("edit.png", size=(24, 24))

if sv_ttk:
    sv_ttk.set_theme("dark")
root.option_add("*Font", (UI_EN_FONT_FAMILY, 11))

# Mode variable ("ratio", "stitch", or "edit")
mode_var = tk.StringVar(value="ratio")

def current_mode():
    return mode_var.get()

def is_ratio_mode():
    return current_mode() == "ratio"

def is_stitch_mode():
    return current_mode() == "stitch"

def is_edit_mode():
    return current_mode() == "edit"

def set_app_mode(mode):
    if mode in ("ratio", "stitch", "edit"):
        mode_var.set(mode)

# --- Main Layout (Settings | Center | Explorer) ---
main_layout = tk.Frame(root, bg="#1a1a1a")
main_layout.pack(fill="both", expand=True)

settings_host = tk.Frame(main_layout, bg="#2b2b2b", width=260)
settings_host.pack(side="left", fill="y", padx=(20, 0))
settings_host.pack_propagate(False)

center_frame = tk.Frame(main_layout, bg="#1a1a1a")
center_frame.pack(side="left", fill="both", expand=True)

explorer_host = tk.Frame(main_layout, bg="#1a1a1a", width=340)
explorer_host.pack(side="right", fill="both")
explorer_host.pack_propagate(False)

# --- Title Frame ---
title_frame = tk.Frame(center_frame, bg="#1a1a1a", height=56)
title_frame.pack(fill="x", padx=0, pady=0)
title_frame.pack_propagate(False)

title_label = tk.Label(title_frame, text=tr("title_ratio"), font=("Arial", 16, "bold"), 
                       bg="#1a1a1a", fg="#ffd900")
title_label.pack(pady=20)

# Define the settings popup
selected_details = {
    "ISO": tk.BooleanVar(value=True),
    "Shutter Speed": tk.BooleanVar(value=True),
    "F-stop": tk.BooleanVar(value=True),
    "Focal Length": tk.BooleanVar(value=True),
    "Date": tk.BooleanVar(value=False),
    "Time": tk.BooleanVar(value=False),
    "Camera Model": tk.BooleanVar(value=False),
    "Show Divider": tk.BooleanVar(value=False)
}
detail_label_keys = {
    "ISO": "detail_iso",
    "Shutter Speed": "detail_shutter_speed",
    "F-stop": "detail_f_stop",
    "Focal Length": "detail_focal_length",
    "Date": "detail_date",
    "Time": "detail_time",
    "Camera Model": "detail_camera_model",
    "Show Divider": "detail_show_divider"
}

language_refreshers = []
path_refreshers = []

# Misc settings
show_preview = tk.BooleanVar(value=False)
add_border_var = tk.BooleanVar(value=False)
compress_var = tk.BooleanVar(value=False)
app_language = tk.StringVar(value="EN")
root_dir_var = tk.StringVar(value="")
ratio_var = tk.StringVar(value="4:5")

# Font size percentages (percentage of image dimension)
font_size_bottom = tk.DoubleVar(value=3.0)   # For bottom text (percentage of final image height with bars)
font_size_left = tk.DoubleVar(value=3.0)     # For left text (percentage of final image width with bars)
padding_percent = tk.DoubleVar(value=3.0)    # White border padding on each side as percentage of image size

# Settings persistence - save in user's home directory (writable location, no extra deps needed)
SETTINGS_DIR = Path.home() / "AppData" / "Local" / "Aperture" if sys.platform == "win32" else Path.home() / ".config" / "Aperture"
SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
SETTINGS_FILE = SETTINGS_DIR / "settings.json"

def load_settings():
    """Load settings from JSON file."""
    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, 'r', encoding="utf-8") as f:
                settings = json.load(f)
            
            # Load boolean variables
            for key, var in selected_details.items():
                if key in settings.get("selected_details", {}):
                    var.set(settings["selected_details"][key])
            
            # Load show preview
            if "show_preview" in settings:
                show_preview.set(settings["show_preview"])
            if "add_border" in settings:
                add_border_var.set(settings["add_border"])
            if "compress" in settings:
                compress_var.set(settings["compress"])

            # Load language
            if "app_language" in settings and settings["app_language"] in ("EN", "JP"):
                app_language.set(settings["app_language"])

            # Load root directory
            if "root_dir" in settings:
                root_dir_var.set(settings["root_dir"])

            # Load ratio choice
            if settings.get("ratio") in ("4:5", "1.91:1", "16:9", "1:1"):
                ratio_var.set(settings["ratio"])
            elif "wide_ratio" in settings:
                ratio_var.set("1.91:1" if settings["wide_ratio"] else "4:5")
            
            # Load font sizes
            if "font_size_bottom" in settings:
                font_size_bottom.set(settings["font_size_bottom"])
            if "font_size_left" in settings:
                font_size_left.set(settings["font_size_left"])
            if "padding_percent" in settings:
                padding_percent.set(settings["padding_percent"])

            # Load stamp font
            if settings.get("detail_font") in DETAIL_FONTS:
                select_detail_font(settings["detail_font"])

            # Recent custom titles
            titles = settings.get("recent_titles")
            if isinstance(titles, list):
                recent_titles[:] = [str(t) for t in titles if str(t).strip()][:MAX_RECENT_TITLES]
                rebuild_recent_titles_menu()

            # Last mode and window placement
            if settings.get("mode") in ("ratio", "stitch", "edit"):
                set_app_mode(settings["mode"])
            restore_window_geometry(settings.get("window_geometry"), settings.get("window_zoomed", False))
        except Exception as e:
            print(f"Error loading settings: {e}")

_window_state = {"normal_geometry": None}

def restore_window_geometry(geometry, zoomed=False):
    """Re-apply a saved window size/position if it still fits on the (virtual) screen."""
    # Tk reports positions as "+x+y"; x/y are negative ("+-1912") on a monitor left of/above the primary.
    match = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", str(geometry or ""))
    if match:
        width, height, x, y = (int(v) for v in match.groups())
        if sys.platform == "win32":
            metrics = ct.windll.user32.GetSystemMetrics
            # Virtual screen covers all monitors: SM_X/Y/CX/CYVIRTUALSCREEN
            left, top, span_w, span_h = metrics(76), metrics(77), metrics(78), metrics(79)
        else:
            left, top, span_w, span_h = 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()
        fits = (width >= 750 and height >= 580 and width <= span_w and height <= span_h
                and left - 50 <= x <= left + span_w - 200 and top - 10 <= y <= top + span_h - 100)
        if fits:
            restored = f"{width}x{height}+{x}+{y}"
            root.geometry(restored)
            _window_state["normal_geometry"] = restored
    if zoomed:
        root.after(0, lambda: root.state("zoomed"))

def current_window_geometry():
    """Normal (un-maximized) geometry, so a maximized window still restores to a sensible size."""
    try:
        if root.state() == "normal":
            _window_state["normal_geometry"] = root.geometry()
        return _window_state["normal_geometry"] or root.geometry(), root.state() == "zoomed"
    except tk.TclError:
        return _window_state["normal_geometry"], False

def save_settings():
    """Save settings to JSON file."""
    try:
        window_geometry, window_zoomed = current_window_geometry()
        settings = {
            "selected_details": {key: var.get() for key, var in selected_details.items()},
            "show_preview": show_preview.get(),
            "add_border": add_border_var.get(),
            "compress": compress_var.get(),
            "app_language": app_language.get(),
            "root_dir": root_dir_var.get(),
            "ratio": ratio_var.get(),
            "font_size_bottom": font_size_bottom.get(),
            "font_size_left": font_size_left.get(),
            "padding_percent": padding_percent.get(),
            "detail_font": selected_detail_font,
            "recent_titles": list(recent_titles),
            "mode": mode_var.get(),
            "window_geometry": window_geometry,
            "window_zoomed": window_zoomed,
        }

        # Write to a temp file and swap it in, so a crash mid-write can't corrupt settings.
        tmp_file = SETTINGS_FILE.with_suffix(".json.tmp")
        with open(tmp_file, 'w', encoding="utf-8") as f:
            json.dump(settings, f, indent=2)
        os.replace(tmp_file, SETTINGS_FILE)
    except Exception as e:
        print(f"Error saving settings: {e}")

def refresh_project_paths_ui():
    for callback in path_refreshers:
        try:
            callback()
        except Exception as e:
            print(f"Path refresher error: {e}")

def set_root_dir(new_root, persist=True):
    root_text = (new_root or "").strip()
    root_dir_var.set(root_text)
    ok = apply_root_dir(root_text)
    if ok:
        refresh_project_paths_ui()
    if persist:
        save_settings()
    return ok

def prompt_for_root_dir():
    selected = filedialog.askdirectory(title="Select DCIM root folder")
    if not selected:
        return False
    return set_root_dir(selected)

def ensure_root_dir(prompt_if_missing=True):
    current = root_dir_var.get().strip()
    was_applied = APP_ROOT_DIR is not None
    if current and apply_root_dir(current):
        if not was_applied:
            # e.g. the external drive holding the root folder was plugged in after startup
            refresh_project_paths_ui()
        return True
    if not prompt_if_missing:
        return False
    return prompt_for_root_dir()

def build_settings_panel(parent):
    """Build the settings panel directly in the main window."""
    parent.configure(bg="#1a1a1a")

    canvas = tk.Canvas(parent, bg="#1a1a1a", highlightthickness=0)
    scrollbar = tk.Scrollbar(parent, orient="vertical", command=canvas.yview)
    scrollable_frame = tk.Frame(canvas, bg="#1a1a1a")

    scrollable_frame.bind(
        "<Configure>",
        lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
    )

    canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
    canvas.configure(yscrollcommand=scrollbar.set)

    canvas.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")

    stamp_elements_label = tk.Label(scrollable_frame, text=tr("settings_stamp_elements"), font=FONT_LARGE, bg="#1a1a1a", fg="#ffd900")
    stamp_elements_label.pack(pady=10)

    detail_checkboxes = []
    for detail, var in selected_details.items():
        checkbox = tk.Checkbutton(
            scrollable_frame, text=tr(detail_label_keys.get(detail, detail)), variable=var, font=FONT_NORMAL, bg="#1a1a1a", fg="#e6e6e6",
            selectcolor="#444444", activebackground="#1a1a1a", activeforeground="#ffd900"
        )
        checkbox.pack(anchor="w", padx=20, pady=5)
        detail_checkboxes.append((checkbox, detail_label_keys.get(detail, detail)))

    misc_label = tk.Label(scrollable_frame, text=tr("settings_misc"), font=FONT_LARGE, bg="#1a1a1a", fg="#ffd900")
    misc_label.pack(pady=(15, 10))
    preview_checkbox = tk.Checkbutton(
        scrollable_frame, text=tr("settings_show_preview"), variable=show_preview, font=FONT_NORMAL, bg="#1a1a1a", fg="#e6e6e6",
        selectcolor="#444444", activebackground="#1a1a1a", activeforeground="#ffd900"
    )
    preview_checkbox.pack(anchor="w", padx=20, pady=5)

    add_border_checkbox = tk.Checkbutton(
        scrollable_frame, text=tr("settings_add_border"), variable=add_border_var, font=FONT_NORMAL, bg="#1a1a1a", fg="#e6e6e6",
        selectcolor="#444444", activebackground="#1a1a1a", activeforeground="#ffd900"
    )
    add_border_checkbox.pack(anchor="w", padx=20, pady=5)

    compress_checkbox = tk.Checkbutton(
        scrollable_frame, text=tr("settings_compress"), variable=compress_var, font=FONT_NORMAL, bg="#1a1a1a", fg="#e6e6e6",
        selectcolor="#444444", activebackground="#1a1a1a", activeforeground="#ffd900"
    )
    compress_checkbox.pack(anchor="w", padx=20, pady=5)

    padding_label_frame = tk.Frame(scrollable_frame, bg="#1a1a1a")
    padding_label_frame.pack(fill="x", padx=20, pady=5)

    padding_label = tk.Label(padding_label_frame, text=tr("settings_padding_pct"), font=FONT_NORMAL, bg="#1a1a1a", fg="#e6e6e6")
    padding_label.pack(side="left")
    padding_value_label = tk.Label(
        padding_label_frame, text=f"{padding_percent.get():.1f}%", font=FONT_NORMAL, bg="#1a1a1a", fg="#ffd900", width=6
    )
    padding_value_label.pack(side="right")

    def update_padding_label(*args):
        padding_value_label.config(text=f"{padding_percent.get():.1f}%")

    padding_percent.trace_add("write", update_padding_label)

    padding_slider = tk.Scale(
        scrollable_frame, from_=1, to=10, orient="horizontal", variable=padding_percent,
        bg="#3a3a3a", fg="#ffd900", troughcolor="#1a1a1a", highlightthickness=0,
        resolution=0.1, showvalue=0
    )
    padding_slider.pack(fill="x", padx=20, pady=5)

    def update_padding_state(*args):
        enabled = add_border_var.get()
        padding_slider.config(state="normal" if enabled else "disabled")
        padding_label.config(fg="#e6e6e6" if enabled else "#777777")
        padding_value_label.config(fg="#ffd900" if enabled else "#777777")

    add_border_var.trace_add("write", update_padding_state)
    update_padding_state()

    root_row = tk.Frame(scrollable_frame, bg="#1a1a1a")
    root_row.pack(fill="x", padx=20, pady=6)

    root_label = tk.Label(root_row, text="Root Directory:", font=FONT_NORMAL, bg="#1a1a1a", fg="#e6e6e6")
    root_label.pack(anchor="w", pady=(0, 4))

    root_controls = tk.Frame(root_row, bg="#1a1a1a")
    root_controls.pack(fill="x")

    root_entry = tk.Entry(
        root_controls,
        textvariable=root_dir_var,
        font=FONT_SMALL,
        bg="#2b2b2b",
        fg="#e6e6e6",
        insertbackground="#ffd900",
        readonlybackground="#2b2b2b",
        state="readonly",
        relief="flat",
        bd=1
    )
    root_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))

    browse_root_btn = tk.Button(
        root_controls, text="Browse", command=prompt_for_root_dir,
        font=FONT_SMALL, bg="#3a3a3a", fg="#e6e6e6", relief="ridge", bd=1, cursor="hand2"
    )
    browse_root_btn.pack(side="right")

    language_row = tk.Frame(scrollable_frame, bg="#1a1a1a")
    language_row.pack(fill="x", padx=20, pady=6)

    language_label = tk.Label(language_row, text=tr("settings_language"), font=FONT_NORMAL, bg="#1a1a1a", fg="#e6e6e6")
    language_label.pack(side="left")
    language_dropdown = tk.OptionMenu(language_row, app_language, "EN", "JP")
    language_dropdown.config(
        font=FONT_NORMAL, bg="#3a3a3a", fg="white", relief="ridge", bd=1, activebackground="#4a4a4a",
        activeforeground="white", highlightthickness=0
    )
    language_dropdown["menu"].config(
        bg="#3a3a3a", fg="white", activebackground="#4a4a4a", activeforeground="white", font=FONT_NORMAL
    )
    language_dropdown.pack(side="right")

    font_size_label = tk.Label(scrollable_frame, text=tr("settings_font_size"), font=FONT_LARGE, bg="#1a1a1a", fg="#ffd900")
    font_size_label.pack(pady=(15, 10))

    bottom_label_frame = tk.Frame(scrollable_frame, bg="#1a1a1a")
    bottom_label_frame.pack(fill="x", padx=20, pady=5)

    bottom_text_label = tk.Label(bottom_label_frame, text=tr("settings_bottom_text_pct"), font=FONT_NORMAL, bg="#1a1a1a", fg="#e6e6e6")
    bottom_text_label.pack(side="left")
    bottom_value_label = tk.Label(
        bottom_label_frame, text=f"{font_size_bottom.get():.1f}%", font=FONT_NORMAL, bg="#1a1a1a", fg="#ffd900", width=6
    )
    bottom_value_label.pack(side="right")

    def update_bottom_label(*args):
        bottom_value_label.config(text=f"{font_size_bottom.get():.1f}%")

    font_size_bottom.trace_add("write", update_bottom_label)

    bottom_slider = tk.Scale(
        scrollable_frame, from_=1, to=5, orient="horizontal", variable=font_size_bottom,
        bg="#3a3a3a", fg="#ffd900", troughcolor="#1a1a1a", highlightthickness=0,
        resolution=0.1, showvalue=0
    )
    bottom_slider.pack(fill="x", padx=20, pady=5)

    left_label_frame = tk.Frame(scrollable_frame, bg="#1a1a1a")
    left_label_frame.pack(fill="x", padx=20, pady=5)

    left_text_label = tk.Label(left_label_frame, text=tr("settings_left_text_pct"), font=FONT_NORMAL, bg="#1a1a1a", fg="#e6e6e6")
    left_text_label.pack(side="left")
    left_value_label = tk.Label(
        left_label_frame, text=f"{font_size_left.get():.1f}%", font=FONT_NORMAL, bg="#1a1a1a", fg="#ffd900", width=6
    )
    left_value_label.pack(side="right")

    def update_left_label(*args):
        left_value_label.config(text=f"{font_size_left.get():.1f}%")

    font_size_left.trace_add("write", update_left_label)

    left_slider = tk.Scale(
        scrollable_frame, from_=1, to=5, orient="horizontal", variable=font_size_left,
        bg="#3a3a3a", fg="#ffd900", troughcolor="#1a1a1a", highlightthickness=0,
        resolution=0.1, showvalue=0
    )
    left_slider.pack(fill="x", padx=20, pady=5)

    def refresh_settings_texts():
        stamp_elements_label.config(text=tr("settings_stamp_elements"))
        for checkbox, key in detail_checkboxes:
            checkbox.config(text=tr(key))
        misc_label.config(text=tr("settings_misc"))
        preview_checkbox.config(text=tr("settings_show_preview"))
        add_border_checkbox.config(text=tr("settings_add_border"))
        compress_checkbox.config(text=tr("settings_compress"))
        padding_label.config(text=tr("settings_padding_pct"))
        language_label.config(text=tr("settings_language"))
        font_size_label.config(text=tr("settings_font_size"))
        bottom_text_label.config(text=tr("settings_bottom_text_pct"))
        left_text_label.config(text=tr("settings_left_text_pct"))

    language_refreshers.append(refresh_settings_texts)

# Build embedded settings panel
build_settings_panel(settings_host)

# --- Mode Buttons ---
mode_button_row = tk.Frame(center_frame, bg="#1a1a1a")
mode_button_row.pack(fill="x", padx=20, pady=(8, 0))

mode_button_widgets = {}

def create_mode_button(parent, mode, icon, text_key):
    btn = tk.Button(
        parent,
        image=icon,
        text=tr(text_key) if not icon else "",
        compound="top",
        command=lambda: set_app_mode(mode),
        bg="#2b2b2b",
        fg="#e6e6e6",
        activebackground="#3a3a3a",
        activeforeground="#ffffff",
        relief="ridge",
        bd=1,
        cursor="hand2",
        width=46,
        height=40,
        highlightthickness=0,
    )
    btn.image = icon
    btn.pack(side="left", padx=(0, 8))
    mode_button_widgets[mode] = btn
    return btn

create_mode_button(mode_button_row, "ratio", ratio_icon, "mode_ratio")
create_mode_button(mode_button_row, "stitch", stitch_icon, "mode_stitch")
create_mode_button(mode_button_row, "edit", edit_icon, "mode_edit")
for _mode in ("ratio", "stitch", "edit"):
    Tooltip(mode_button_widgets[_mode], lambda m=_mode: tr(f"tip_mode_{m}"))

# --- Drop Zone ---
drop_frame, drop_label, drop_inner = create_drop_zone(center_frame, tr("drop_hint"), icon=tray_icon)
drop_frame.drop_target_register(DND_FILES)
drop_frame.dnd_bind("<<Drop>>", drop_files)



def open_map_selector(parent, lat_var, lon_var):
    """Open a Toplevel window with an embedded OpenStreetMap to select coordinates."""
    if not tkintermapview:
        messagebox.showerror(
            "Map Error",
            "The map library 'tkintermapview' is not installed or could not be loaded.",
            parent=parent
        )
        return

    map_win = tk.Toplevel(parent)
    map_win.title(tr("map_title"))
    map_win.configure(bg="#2b2b2b")
    
    # Transient and grab make the window modal
    map_win.transient(parent)
    map_win.grab_set()

    # Center window relative to parent
    map_win.update_idletasks()
    parent_x = parent.winfo_rootx()
    parent_y = parent.winfo_rooty()
    parent_width = parent.winfo_width()
    parent_height = parent.winfo_height()
    
    win_width = 850
    win_height = 650
    x = parent_x + (parent_width - win_width) // 2
    y = parent_y + (parent_height - win_height) // 2
    map_win.geometry(f"{win_width}x{win_height}+{x}+{y}")

    # Track selected state and marker
    selected_coords = {
        "lat": None,
        "lon": None
    }
    current_marker = [None]

    def update_marker(lat, lon):
        selected_coords["lat"] = lat
        selected_coords["lon"] = lon
        coord_lbl.config(text=f"Latitude: {lat:.6f}   |   Longitude: {lon:.6f}")
        
        if current_marker[0]:
            current_marker[0].delete()
        current_marker[0] = map_widget.set_marker(lat, lon, text="Selected Position")

    def search_location():
        address = search_entry.get().strip()
        if not address:
            return
        try:
            # Returns False when nothing was found; otherwise re-centres the map on the match.
            result = map_widget.set_address(address)
        except Exception as e:
            print(f"Map search geocoding error: {e}")
            result = False
        if result is False:
            # Previously this silently dropped the marker on the old map centre.
            messagebox.showwarning(tr("map_title"), tr("map_search_error").format(address=address), parent=map_win)
            return
        lat, lon = map_widget.get_position()
        update_marker(lat, lon)

    # Address search bar at the top
    search_frame = tk.Frame(map_win, bg="#2b2b2b")
    search_frame.pack(fill="x", padx=15, pady=10)
    
    search_label = tk.Label(search_frame, text=tr("map_search"), font=FONT_NORMAL, bg="#2b2b2b", fg="#e6e6e6")
    search_label.pack(side="left", padx=(0, 6))
    
    search_entry = tk.Entry(
        search_frame,
        font=FONT_NORMAL,
        bg="#1f1f1f",
        fg="#e6e6e6",
        insertbackground="#ffd900",
        relief="flat",
        bd=1
    )
    search_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
    search_entry.bind("<Return>", lambda e: search_location())
    
    search_btn = tk.Button(
        search_frame,
        text=tr("map_btn_search"),
        font=FONT_NORMAL,
        bg="#3a3a3a",
        fg="#ffd900",
        activebackground="#4a4a4a",
        activeforeground="#ffd900",
        relief="ridge",
        bd=1,
        cursor="hand2",
        command=search_location
    )
    search_btn.pack(side="left")

    # Map container
    map_frame = tk.Frame(map_win, bg="#1a1a1a", highlightbackground="#5a5a5a", highlightthickness=1)
    map_frame.pack(fill="both", expand=True, padx=15, pady=(0, 10))
    
    map_widget = tkintermapview.TkinterMapView(map_frame, corner_radius=0)
    
    # Use Google Maps tile server for instant global performance and high detail!
    lang = "ja" if app_language.get() == "JP" else "en"
    map_widget.set_tile_server(f"https://mt0.google.com/vt/lyrs=m&hl={lang}&x={{x}}&y={{y}}&z={{z}}", max_zoom=22)
    
    map_widget.pack(fill="both", expand=True)

    # Click command on map
    def map_click(coords):
        update_marker(coords[0], coords[1])
    map_widget.add_left_click_map_command(map_click)

    # Coordinates display label
    coord_lbl = tk.Label(
        map_win,
        text="Latitude: N/A   |   Longitude: N/A",
        font=FONT_LARGE,
        bg="#2b2b2b",
        fg="#ffd900"
    )
    coord_lbl.pack(pady=(0, 10))

    # Controls frame at the bottom
    btn_frame = tk.Frame(map_win, bg="#2b2b2b")
    btn_frame.pack(pady=(0, 15))

    def on_apply():
        if selected_coords["lat"] is not None and selected_coords["lon"] is not None:
            lat_var.set(f"{selected_coords['lat']:.6f}")
            lon_var.set(f"{selected_coords['lon']:.6f}")
            map_win.destroy()
        else:
            messagebox.showwarning(
                "No Location Selected",
                tr("map_no_coords"),
                parent=map_win
            )

    apply_btn = tk.Button(
        btn_frame,
        text=tr("map_btn_apply"),
        font=FONT_NORMAL,
        bg="#3a3a3a",
        fg="#ffd900",
        activebackground="#4a4a4a",
        activeforeground="#ffd900",
        relief="ridge",
        bd=1,
        width=12,
        cursor="hand2",
        command=on_apply
    )
    apply_btn.pack(side="left", padx=10)

    cancel_btn = tk.Button(
        btn_frame,
        text=tr("map_btn_cancel"),
        font=FONT_NORMAL,
        bg="#3a3a3a",
        fg="#e6e6e6",
        activebackground="#4a4a4a",
        activeforeground="#ffffff",
        relief="ridge",
        bd=1,
        width=12,
        cursor="hand2",
        command=map_win.destroy
    )
    cancel_btn.pack(side="left", padx=10)

    # Determine initial map coordinates
    start_lat, start_lon = None, None
    try:
        start_lat = float(lat_var.get().strip())
        start_lon = float(lon_var.get().strip())
    except ValueError:
        pass

    if start_lat is not None and start_lon is not None:
        map_widget.set_position(start_lat, start_lon)
        map_widget.set_zoom(15)
        update_marker(start_lat, start_lon)
    else:
        # Default starting position is Tokyo
        map_widget.set_position(35.6762, 139.6503)
        map_widget.set_zoom(4)


def build_metadata_editor(parent):
    frame = tk.Frame(parent, bg="#2b2b2b", highlightbackground="#5a5a5a",
                     highlightthickness=2, bd=0, relief="flat")

    current_image_path = {"path": None}
    edit_field_vars = {
        "Camera Model": tk.StringVar(value=""),
        "Date": tk.StringVar(value=""),
        "Time": tk.StringVar(value=""),
        "ISO": tk.StringVar(value=""),
        "Shutter Speed": tk.StringVar(value=""),
        "F-stop": tk.StringVar(value=""),
        "Focal Length": tk.StringVar(value=""),
        "Latitude": tk.StringVar(value=""),
        "Longitude": tk.StringVar(value=""),
        "Altitude": tk.StringVar(value=""),
        "Category": tk.StringVar(value=""),
    }

    header = tk.Frame(frame, bg="#2b2b2b")
    header.pack(fill="x", padx=18, pady=(14, 8))

    title = tk.Label(header, text=tr("metadata_title"), font=FONT_LARGE,
                     bg="#2b2b2b", fg="#ffd900")
    title.pack(side="left")

    actions = tk.Frame(header, bg="#2b2b2b")
    actions.pack(side="right")

    body = tk.Frame(frame, bg="#2b2b2b")
    body.pack(fill="both", expand=True, padx=18, pady=(0, 16))

    form_panel = tk.Frame(body, bg="#2b2b2b")
    form_panel.pack(fill="both", expand=True)

    hint_label = tk.Label(form_panel, text=tr("metadata_hint"), font=FONT_NORMAL,
                          bg="#2b2b2b", fg="#888888", anchor="w")
    hint_label.pack(fill="x", pady=(0, 8))

    field_rows = []
    field_specs = [
        ("Camera Model", "metadata_model"),
        ("Date", "metadata_date"),
        ("Time", "metadata_time"),
        ("ISO", "metadata_iso"),
        ("Shutter Speed", "metadata_shutter"),
        ("F-stop", "metadata_fstop"),
        ("Focal Length", "metadata_focal"),
        ("Latitude", "metadata_latitude"),
        ("Longitude", "metadata_longitude"),
        ("Altitude", "metadata_altitude"),
        ("Category", "metadata_category"),
    ]

    for field_name, label_key in field_specs:
        row = tk.Frame(form_panel, bg="#2b2b2b")
        row.pack(fill="x", pady=4)
        lbl = tk.Label(row, text=tr(label_key), width=16, anchor="w",
                       font=FONT_NORMAL, bg="#2b2b2b", fg="#e6e6e6")
        lbl.pack(side="left", padx=(0, 8))

        if field_name in ("Latitude", "Longitude"):
            map_btn = tk.Button(
                row,
                text="📍 Map",
                font=FONT_SMALL,
                bg="#3a3a3a",
                fg="#ffd900",
                activebackground="#4a4a4a",
                activeforeground="#ffd900",
                relief="ridge",
                bd=1,
                cursor="hand2",
                command=lambda: open_map_selector(root, edit_field_vars["Latitude"], edit_field_vars["Longitude"])
            )
            map_btn.pack(side="right", padx=(6, 0))

        entry = tk.Entry(
            row,
            textvariable=edit_field_vars[field_name],
            font=FONT_NORMAL,
            bg="#1f1f1f",
            fg="#e6e6e6",
            insertbackground="#ffd900",
            relief="flat",
            bd=1,
        )
        entry.pack(side="left", fill="x", expand=True)
        field_rows.append((lbl, label_key))

    loaded_values = {}

    def clear_form():
        current_image_path["path"] = None
        loaded_values.clear()
        for var in edit_field_vars.values():
            var.set("")
        hint_label.config(text=tr("metadata_hint"), fg="#888888")

    def load_image(path):
        if not path:
            clear_form()
            return
        current_image_path["path"] = str(path)
        details = get_photo_details(path)
        for field_name, var in edit_field_vars.items():
            var.set("" if details.get(field_name) == "N/A" else details.get(field_name, ""))
        # Remember what was shown so Apply only rewrites fields the user actually edited.
        loaded_values.clear()
        loaded_values.update(current_form_values())
        hint_label.config(text=str(path), fg="#ffd900")

    def current_form_values():
        return {field: var.get() for field, var in edit_field_vars.items()}

    def apply_current():
        path = current_image_path["path"]
        if not path:
            status_label.config(text=tr("status_metadata_no_selection"))
            return
        values = current_form_values()
        try:
            written = write_image_metadata(path, values, original_values=loaded_values)
        except Exception as e:
            messagebox.showerror("Metadata Error", f"{Path(path).name}:\n{e}")
            return
        if not written:
            status_label.config(text=tr("status_metadata_no_changes"))
            return
        status_label.config(text=tr("status_metadata_saved").format(count=1))
        load_image(path)

    apply_selected_btn = tk.Button(actions, text=tr("metadata_apply_selected"), command=apply_current,
                                   font=FONT_NORMAL, bg="#3a3a3a", fg="#ffd900",
                                   relief="ridge", bd=1, cursor="hand2")
    apply_selected_btn.pack(side="left", padx=4)

    clear_btn = tk.Button(actions, text=tr("clear"), command=clear_form,
                          font=FONT_NORMAL, bg="#3a3a3a", fg="#888888",
                          relief="ridge", bd=1, cursor="hand2")
    clear_btn.pack(side="left", padx=4)

    def refresh_editor_texts():
        title.config(text=tr("metadata_title"))
        apply_selected_btn.config(text=tr("metadata_apply_selected"))
        clear_btn.config(text=tr("clear"))
        if not current_image_path["path"]:
            hint_label.config(text=tr("metadata_hint"))
        for label, key in field_rows:
            label.config(text=tr(key))

    language_refreshers.append(refresh_editor_texts)

    frame.load_image = load_image
    frame.clear_form = clear_form
    frame.apply_current = apply_current
    return frame


edit_frame = build_metadata_editor(center_frame)


def update_mode_ui(*a):
    """Update UI colors and labels based on mode."""
    mode = current_mode()

    def pack_workspace(widget):
        before_widget = globals().get("title_input_frame")
        pack_kwargs = {"pady": 12, "padx": 20, "fill": "both", "expand": True}
        if before_widget and before_widget.winfo_exists():
            widget.pack(before=before_widget, **pack_kwargs)
        else:
            widget.pack(**pack_kwargs)

    for btn_mode, btn in mode_button_widgets.items():
        active = btn_mode == mode
        active_color = {"ratio": "#ffd900", "stitch": "#ff6b6b", "edit": "#4ade80"}.get(btn_mode, "#ffd900")
        btn.config(
            bg="#3a3a3a" if active else "#2b2b2b",
            activebackground="#4a4a4a" if active else "#3a3a3a",
            highlightbackground=active_color,
            relief="sunken" if active else "ridge",
        )

    if is_edit_mode():
        root.config(bg="#1a2a20")
        title_frame.config(bg="#1a2a20")
        title_label.config(text=tr("title_edit"), bg="#1a2a20", fg="#4ade80")
        drop_frame.pack_forget()
        if not edit_frame.winfo_manager():
            pack_workspace(edit_frame)
        mode_button_row.config(bg="#1a1a1a")
        return

    edit_frame.pack_forget()
    if not drop_frame.winfo_manager():
        pack_workspace(drop_frame)

    if is_stitch_mode():
        root.config(bg="#2a1a1a")
        title_frame.config(bg="#3a1a1a")
        title_label.config(text=tr("title_stitch"), bg="#3a1a1a", fg="#ff6b6b")
        drop_bg = "#2b1a1a"
        drop_highlight = "#6b3a3a"
        controls_bg = "#2a1a1a"
    else:
        root.config(bg="#1a1a1a")
        title_frame.config(bg="#1a1a1a")
        title_label.config(text=tr("title_ratio"), bg="#1a1a1a", fg="#ffd900")
        drop_bg = "#2b2b2b"
        drop_highlight = "#5a5a5a"
        controls_bg = "#1a1a1a"

    drop_label.config(text=tr("drop_hint"), bg=drop_bg, fg="#e6e6e6")
    drop_frame.config(bg=drop_bg, highlightbackground=drop_highlight)
    drop_inner.config(bg=drop_bg)
    for child in drop_inner.winfo_children():
        if isinstance(child, tk.Label) and child.cget("image"):
            child.config(bg=drop_bg)

    for widget_name in ("toggles_frame", "ratio_row", "ratio_label", "details_row", "empty_row"):
        widget = globals().get(widget_name)
        if widget:
            widget.config(bg=controls_bg)

mode_var.trace_add("write", update_mode_ui)

# --- Custom Title Input ---
title_input_frame = tk.Frame(center_frame, bg="#1a1a1a")
title_input_frame.pack(pady=8, padx=20, fill="x")

title_label_text = tk.Label(title_input_frame, text=tr("custom_title"), font=FONT_NORMAL, bg="#1a1a1a", fg="#ffd900")
title_label_text.pack(side="left", padx=(0, 8))

custom_title_var = tk.StringVar(value="")
title_entry = tk.Entry(title_input_frame, textvariable=custom_title_var, font=FONT_NORMAL, 
                       bg="#2b2b2b", fg="#e6e6e6", insertbackground="#ffd900", relief="flat", bd=1)
title_entry.pack(side="left", fill="x", expand=True)

# Recently used titles (most recent first), so place names don't need retyping.
MAX_RECENT_TITLES = 12
recent_titles = []

recent_titles_btn = tk.Menubutton(
    title_input_frame, text="\u25be", font=FONT_SMALL, bg="#3a3a3a", fg="#e6e6e6",
    activebackground="#4a4a4a", activeforeground="#ffd900", relief="ridge", bd=1, cursor="hand2", padx=6,
)
recent_titles_menu = tk.Menu(recent_titles_btn, tearoff=0, bg="#3a3a3a", fg="white",
                             activebackground="#4a4a4a", activeforeground="white", font=FONT_NORMAL)
recent_titles_btn["menu"] = recent_titles_menu
recent_titles_btn.pack(side="left", padx=(6, 0))

def rebuild_recent_titles_menu():
    recent_titles_menu.delete(0, "end")
    if not recent_titles:
        recent_titles_menu.add_command(label=tr("recent_titles_empty"), state="disabled")
        return
    for title in recent_titles:
        recent_titles_menu.add_command(label=title, command=lambda t=title: custom_title_var.set(t))
    recent_titles_menu.add_separator()
    recent_titles_menu.add_command(label=tr("recent_titles_clear"), command=clear_recent_titles)

def remember_title(title):
    title = (title or "").strip()
    if not title:
        return
    if title in recent_titles:
        recent_titles.remove(title)
    recent_titles.insert(0, title)
    del recent_titles[MAX_RECENT_TITLES:]
    rebuild_recent_titles_menu()

def clear_recent_titles():
    recent_titles.clear()
    rebuild_recent_titles_menu()

rebuild_recent_titles_menu()

clear_title_btn = tk.Button(title_input_frame, text=tr("clear"), command=lambda: custom_title_var.set(""),
                            font=FONT_SMALL, bg="#3a3a3a", fg="#888888", relief="ridge", bd=1, cursor="hand2")
clear_title_btn.pack(side="left", padx=(8, 0))

# --- Buttons ---
button_row = tk.Frame(center_frame)
button_row.pack(pady=10)

btn_transfer = modern_button(button_row, tr("btn_transfer"), transfer_from_sd, icon=move_icon)
btn_transfer.grid(row=0, column=0, padx=8)

btn_match = modern_button(button_row, tr("btn_match_nefs"), match_nefs, icon=match_icon)
btn_match.grid(row=0, column=1, padx=8)

def open_captures_folder():
    if require_root_dir():
        open_folder(WORK_DIR)

captures_icon = load_icon("folder.png")  # module-level so Tk's image isn't garbage-collected
btn_captures = modern_button(button_row, tr("btn_open_captures"), open_captures_folder, icon=captures_icon)
btn_captures.grid(row=0, column=2, padx=8)

Tooltip(btn_transfer, lambda: tr("tip_transfer"))
Tooltip(btn_match, lambda: tr("tip_match"))
Tooltip(btn_captures, lambda: tr("tip_captures"))
Tooltip(recent_titles_btn, lambda: tr("tip_recent_titles"))

def build_explorer_panel(parent):
    """Build the explorer panel directly in the main window."""
    parent.configure(bg="#1a1a1a")
    
    # --- Path display ---
    path_frame = tk.Frame(parent, bg="#2b2b2b")
    path_frame.pack(fill="x", padx=8, pady=8)
    
    path_label = tk.Label(path_frame, text="", 
                          font=FONT_SMALL, fg="#ffd900", bg="#2b2b2b")
    path_label.pack(anchor="w")
    
    # --- Buttons frame ---
    nav_frame = tk.Frame(parent, bg="#1a1a1a")
    nav_frame.pack(fill="x", padx=8, pady=4)
    
    # Load folder icon for the button
    folder_icon = load_icon("folder.png", size=(16, 16))
    
    # Create Open Folder button with icon
    open_folder_frame = tk.Frame(nav_frame, bg="#3a3a3a", bd=1, relief="ridge")
    open_folder_frame.pack(side="left", padx=4, pady=4)
    
    if folder_icon:
        icon_lbl = tk.Label(open_folder_frame, image=folder_icon, bg="#3a3a3a")
        icon_lbl.pack(side="left", padx=(6, 2))
    
    open_folder_txt = tk.Label(open_folder_frame, text=tr("explorer_open_folder"), font=FONT_NORMAL,
                              bg="#3a3a3a", fg="white", padx=10, pady=6, cursor="hand2")
    open_folder_txt.pack(side="left", padx=(2, 8))
    
    # Make button interactive
    def open_folder_hover(e):
        open_folder_frame.config(bg="#4a4a4a")
        open_folder_txt.config(bg="#4a4a4a")
        if folder_icon:
            icon_lbl.config(bg="#4a4a4a")
    
    def open_folder_leave(e):
        open_folder_frame.config(bg="#3a3a3a")
        open_folder_txt.config(bg="#3a3a3a")
        if folder_icon:
            icon_lbl.config(bg="#3a3a3a")
    
    def open_folder_press(e):
        open_folder_frame.config(bg="#2e2e2e")
        open_folder_txt.config(bg="#2e2e2e")
        if folder_icon:
            icon_lbl.config(bg="#2e2e2e")
    
    def open_folder_release(e):
        open_folder_frame.config(bg="#4a4a4a")
        open_folder_txt.config(bg="#4a4a4a")
        if folder_icon:
            icon_lbl.config(bg="#4a4a4a")
        edited_dir = get_edited_dir()
        if not edited_dir:
            if not require_root_dir():
                return
            edited_dir = get_edited_dir()
        edited_dir.mkdir(parents=True, exist_ok=True)
        os.startfile(str(edited_dir))
    
    for w in (open_folder_frame, open_folder_txt):
        if folder_icon:
            icon_lbl.bind("<Enter>", open_folder_hover)
            icon_lbl.bind("<Leave>", open_folder_leave)
            icon_lbl.bind("<ButtonPress-1>", open_folder_press)
            icon_lbl.bind("<ButtonRelease-1>", open_folder_release)
        w.bind("<Enter>", open_folder_hover)
        w.bind("<Leave>", open_folder_leave)
        w.bind("<ButtonPress-1>", open_folder_press)
        w.bind("<ButtonRelease-1>", open_folder_release)
    
    refresh_btn = tk.Button(nav_frame, text=tr("explorer_refresh"),
                            command=lambda: refresh_thumbnails(force_refresh=True),
                            font=FONT_NORMAL, bg="#3a3a3a", fg="white",
                            relief="ridge", bd=1, cursor="hand2")
    refresh_btn.pack(side="left", padx=4, pady=4)

    def open_output_folder():
        if require_root_dir():
            open_folder(OUTPUT_DIR)

    output_btn = tk.Button(nav_frame, text=tr("explorer_open_output"), command=open_output_folder,
                           font=FONT_NORMAL, bg="#3a3a3a", fg="white",
                           relief="ridge", bd=1, cursor="hand2")
    output_btn.pack(side="left", padx=4, pady=4)
    Tooltip(refresh_btn, lambda: tr("tip_refresh"))
    Tooltip(output_btn, lambda: tr("tip_output"))

    # --- Limit selector frame ---
    limit_frame = tk.Frame(parent, bg="#1a1a1a")
    limit_frame.pack(fill="x", padx=8, pady=4)
    
    limit_label = tk.Label(limit_frame, text=tr("explorer_show_latest"), 
                           font=FONT_NORMAL, fg="#ffd900", bg="#1a1a1a")
    limit_label.pack(side="left", padx=(0, 8))
    
    limit_var = tk.StringVar(value="30")
    limit_dropdown = tk.OptionMenu(limit_frame, limit_var, "30", "50", "70", "90", "All",
                                   command=lambda x: refresh_thumbnails())
    limit_dropdown.config(font=FONT_NORMAL, bg="#3a3a3a", fg="white", 
                         relief="ridge", bd=1, activebackground="#4a4a4a")
    limit_dropdown["menu"].config(bg="#3a3a3a", fg="white", activebackground="#4a4a4a", 
                                  activeforeground="white", font=FONT_NORMAL)
    limit_dropdown.pack(side="left")
    
    # Selection counter
    selection_label = tk.Label(limit_frame, text="", 
                              font=FONT_NORMAL, fg="#888888", bg="#1a1a1a")
    selection_label.pack(side="right", padx=8)
    
    # --- Scrollable thumbnail frame ---
    list_frame = tk.Frame(parent, bg="#1a1a1a")
    list_frame.pack(fill="both", expand=True, padx=8, pady=8)
    
    scrollbar = tk.Scrollbar(list_frame, bg="#3a3a3a")
    scrollbar.pack(side="right", fill="y")
    
    canvas = tk.Canvas(list_frame, bg="#1a1a1a", highlightthickness=0, 
                       yscrollcommand=scrollbar.set)
    canvas.pack(side="left", fill="both", expand=True)
    scrollbar.config(command=canvas.yview)
    
    # Frame inside canvas to hold thumbnails
    thumb_container = tk.Frame(canvas, bg="#1a1a1a")
    canvas_window = canvas.create_window(0, 0, window=thumb_container, anchor="nw", width=460)
    
    # Make canvas resizable
    def on_canvas_configure(e):
        canvas.itemconfig(canvas_window, width=e.width)
    
    canvas.bind("<Configure>", on_canvas_configure)

    # Thumbnails grow once their images load, so keep the scroll region in sync
    # (otherwise the last items can't be scrolled into view).
    thumb_container.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))

    # --- Thumbnail loading ---
    # Decoding runs on a small thread pool; Tk widgets and PhotoImages are only touched
    # on the main thread (Tk is not thread-safe).
    thumb_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="thumb")
    thumb_results = queue.Queue()
    thumb_jobs = {"generation": 0, "futures": [], "polling": False}

    def decode_thumbnail(img_path):
        with Image.open(img_path) as src:
            src.draft("RGB", (192, 192))  # JPEG: decode at reduced scale (much faster than full size)
            thumb = ImageOps.exif_transpose(src)
        thumb.thumbnail((96, 96), Image.Resampling.BILINEAR)
        return thumb

    def apply_thumbnail_results():
        try:
            for _ in range(24):  # cap per tick so a big batch doesn't stall the UI
                generation, img_label, thumb = thumb_results.get_nowait()
                if generation != thumb_jobs["generation"] or not img_label.winfo_exists():
                    continue
                if thumb is None:
                    img_label.config(text="?", fg="#ff6b6b", font=("Arial", 24))
                    continue
                photo = ImageTk.PhotoImage(thumb)
                img_label.config(image=photo, relief="flat", bd=0, width=96, height=96)
                img_label.image = photo  # Keep reference
        except queue.Empty:
            pass
        # Check "all done" before "queue empty": a result is queued before its future completes.
        if all(f.done() for f in thumb_jobs["futures"]) and thumb_results.empty():
            thumb_jobs["polling"] = False
            thumb_jobs["futures"] = []
        else:
            parent.after(30, apply_thumbnail_results)

    def queue_thumbnail(img_label, img_path):
        generation = thumb_jobs["generation"]

        def task():
            try:
                thumb = decode_thumbnail(img_path)
            except Exception:
                thumb = None
            thumb_results.put((generation, img_label, thumb))

        thumb_jobs["futures"].append(thumb_executor.submit(task))
        if not thumb_jobs["polling"]:
            thumb_jobs["polling"] = True
            parent.after(30, apply_thumbnail_results)

    def cancel_thumbnail_jobs():
        thumb_jobs["generation"] += 1
        for future in thumb_jobs["futures"]:
            future.cancel()

    def shutdown_thumbnails():
        cancel_thumbnail_jobs()
        thumb_executor.shutdown(wait=False, cancel_futures=True)

    parent.shutdown_thumbnails = shutdown_thumbnails

    # Mousewheel scrolling - properly bind to handle scrolling from any child widget
    def on_mousewheel(e):
        canvas.yview_scroll(int(-1*(e.delta/120)), "units")
    
    def bind_mousewheel_recursive(widget):
        """Recursively bind mousewheel events to widget and all children."""
        widget.bind("<MouseWheel>", on_mousewheel)
        for child in widget.winfo_children():
            bind_mousewheel_recursive(child)
    
    # We'll do this after creating thumbnails to ensure all widgets exist
    def setup_mousewheel():
        """Setup mousewheel binding after widgets are created."""
        bind_mousewheel_recursive(parent)
    
    # Store image file paths and selected states
    image_file_paths = []
    selected_indices = set()
    thumbnail_states = {}
    last_clicked_index = None
    
    def update_selection_label():
        """Update the selection counter label."""
        if selected_indices:
            selection_label.config(text=f"{tr('explorer_selected_prefix')}: {len(selected_indices)}", fg="#ffd900")
        else:
            selection_label.config(text="", fg="#888888")

    def apply_thumbnail_style(state):
        """Apply the correct visual style for a thumbnail."""
        is_selected = state["selected"]
        is_hovered = state["hovered"]

        if is_selected:
            bg = "#4a7c4e"
            highlight = "#5a9c5e"
            details_fg = "#888888"
        elif is_hovered:
            bg = "#3a3a3a"
            highlight = "#3a3a3a"
            details_fg = "#888888"
        else:
            bg = "#2b2b2b"
            highlight = "#3a3a3a"
            details_fg = "#888888"

        state["thumb_frame"].config(bg=bg, highlightbackground=highlight)
        state["content_frame"].config(bg=bg)
        state["info_frame"].config(bg=bg)
        state["filename"].config(bg=bg, fg="#ffd900")
        state["details"].config(bg=bg, fg=details_fg)
        state["badge"].config(bg=bg)

    def set_thumbnail_selected(index, is_selected):
        thumb_state = thumbnail_states.get(index)
        if not thumb_state:
            return
        thumb_state["selected"] = is_selected
        if is_selected:
            selected_indices.add(index)
        else:
            selected_indices.discard(index)
        apply_thumbnail_style(thumb_state)

    def clear_selection(reset_form=True):
        """Clear explorer selection and reset thumbnail highlight state."""
        nonlocal last_clicked_index
        selected_indices.clear()
        last_clicked_index = None
        for state in thumbnail_states.values():
            state["selected"] = False
            apply_thumbnail_style(state)
        update_selection_label()
        if reset_form and is_edit_mode() and hasattr(edit_frame, "clear_form"):
            edit_frame.clear_form()

    def select_all():
        if is_edit_mode() or not thumbnail_states:
            return
        for idx in thumbnail_states:
            set_thumbnail_selected(idx, True)
        update_selection_label()

    def select_unprocessed():
        """Select images with no output yet at the currently selected ratio."""
        if is_edit_mode():
            return
        current_ratio = get_ratio_settings()[0]
        for idx, state in thumbnail_states.items():
            set_thumbnail_selected(idx, current_ratio not in state.get("processed", []))
        update_selection_label()

    # --- "Already processed" badges, based on files in the output (Bordered) folder ---
    def scan_output_stems():
        if not APP_ROOT_DIR:
            return set()
        return {p.stem.lower() for p in list_files_with_ext(OUTPUT_DIR, JPEG_EXTENSIONS)}

    def processed_ratios(img_path, output_stems):
        base = img_path.stem.lower()
        return [
            label for label, suffix in RATIO_SUFFIXES.items()
            if any(f"{base}{suffix}{variant}" in output_stems for variant in ("", "_stamped", "_cmp", "_stamped_cmp"))
        ]

    def refresh_badges():
        output_stems = scan_output_stems()
        for idx, state in thumbnail_states.items():
            if idx >= len(image_file_paths) or not state["badge"].winfo_exists():
                continue
            ratios = processed_ratios(image_file_paths[idx], output_stems)
            state["processed"] = ratios
            state["badge"].config(text=("\u2713 " + "  ".join(ratios)) if ratios else "")

    output_listeners.append(refresh_badges)

    # --- Auto-refresh: pick up new exports (e.g. from Lightroom) without pressing Refresh ---
    FOLDER_POLL_MS = 2000
    folder_watch = {"edited_seen": None, "edited_applied": None, "output_seen": None}

    def folder_signature(directory):
        """Cheap fingerprint of the image files in a folder (names, sizes, mtimes)."""
        if not directory:
            return None
        items = []
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    if entry.is_file() and os.path.splitext(entry.name)[1].lower() in IMAGE_EXTENSIONS:
                        info = entry.stat()  # served from the directory listing on Windows
                        items.append((entry.name, info.st_mtime_ns, info.st_size))
        except OSError:
            return None
        return frozenset(items)

    def poll_folders():
        try:
            if not is_task_running():
                edited_dir = get_edited_dir()
                signature = folder_signature(edited_dir)
                # Only react once the folder has been stable for one poll, so a batch export
                # that is still being written triggers a single rebuild at the end.
                if (signature is not None and signature == folder_watch["edited_seen"]
                        and signature != folder_watch["edited_applied"]):
                    refresh_thumbnails(force_refresh=True)
                folder_watch["edited_seen"] = signature

                output_signature = folder_signature(OUTPUT_DIR) if APP_ROOT_DIR else None
                if output_signature != folder_watch["output_seen"]:
                    folder_watch["output_seen"] = output_signature
                    refresh_badges()
        except tk.TclError:
            return  # window is closing
        except Exception as e:
            debug(f"Folder poll failed: {e}")
        parent.after(FOLDER_POLL_MS, poll_folders)

    parent.after(FOLDER_POLL_MS, poll_folders)

    def open_image(img_path):
        try:
            os.startfile(str(img_path))
        except Exception as e:
            messagebox.showerror("Open Image", f"Could not open {img_path.name}:\n{e}")
    
    def create_thumbnail(parent, img_path, idx):
        """Create a thumbnail widget for an image with lazy loading and selection."""
        thumb_frame = tk.Frame(parent, bg="#2b2b2b", relief="flat", bd=1, 
                               highlightbackground="#3a3a3a", highlightthickness=1,
                               cursor="hand2")
        thumb_frame.pack(fill="x", padx=4, pady=4)
        
        # Content frame
        content_frame = tk.Frame(thumb_frame, bg="#2b2b2b")
        content_frame.pack(fill="both", expand=True, padx=6, pady=6)
        
        # Image placeholder
        img_label = tk.Label(content_frame, bg="#1a1a1a", width=12, height=4, 
                            relief="sunken", bd=1)
        img_label.pack(side="left", padx=(0, 10))
        
        # File info
        info_frame = tk.Frame(content_frame, bg="#2b2b2b")
        info_frame.pack(side="left", fill="both", expand=True)
        
        filename = tk.Label(info_frame, text=img_path.name, 
                           font=FONT_NORMAL, fg="#ffd900", bg="#2b2b2b", 
                           wraplength=300, justify="left")
        filename.pack(anchor="w", pady=(2, 4))
        
        # File size and date
        try:
            stat = img_path.stat()
            date_str = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M")
            details_text = f"{stat.st_size / (1024 * 1024):.1f} MB \u2022 {date_str}"
        except OSError:
            details_text = "unavailable"

        details = tk.Label(info_frame, text=details_text,
                          font=FONT_SMALL, fg="#888888", bg="#2b2b2b")
        details.pack(anchor="w")

        # Ratios this image has already been exported at (filled by refresh_badges)
        badge = tk.Label(info_frame, text="", font=FONT_SMALL, fg="#4ade80", bg="#2b2b2b")
        badge.pack(anchor="w", pady=(2, 0))

        # Lazy load the thumbnail image on the shared pool
        queue_thumbnail(img_label, img_path)

        state = {
            "selected": False,
            "hovered": False,
            "processed": [],
            "thumb_frame": thumb_frame,
            "content_frame": content_frame,
            "info_frame": info_frame,
            "filename": filename,
            "details": details,
            "badge": badge,
        }
        thumbnail_states[idx] = state

        # Click handler for selection (supports shift-click range select)
        def on_click(e):
            nonlocal last_clicked_index
            is_shift_click = bool(e.state & 0x0001)

            if is_edit_mode():
                clear_selection()
                set_thumbnail_selected(idx, True)
                last_clicked_index = idx
                update_selection_label()
                if hasattr(edit_frame, "load_image"):
                    edit_frame.load_image(image_file_paths[idx])
                return

            if is_shift_click:
                anchor = last_clicked_index if last_clicked_index is not None else idx
                start, end = sorted((anchor, idx))
                for i in range(start, end + 1):
                    set_thumbnail_selected(i, True)
            else:
                set_thumbnail_selected(idx, not state["selected"])

            last_clicked_index = idx
            update_selection_label()
        
        # Hover effect
        def on_enter(e):
            state["hovered"] = True
            apply_thumbnail_style(state)
        
        def on_leave(e):
            state["hovered"] = False
            apply_thumbnail_style(state)
        
        for widget in (thumb_frame, content_frame, info_frame, img_label, filename, details, badge):
            widget.bind("<Enter>", on_enter)
            widget.bind("<Leave>", on_leave)
            widget.bind("<Button-1>", on_click)
            widget.bind("<Double-Button-1>", lambda e: open_image(img_path))  # open in default viewer
    
    def extract_number(filepath):
        """Extract the numeric part from filenames like DSC_1234.jpg"""
        match = re.search(r'(\d+)', filepath.stem)
        return int(match.group(1)) if match else 0

    def clear_thumbnails(reset_form=True):
        cancel_thumbnail_jobs()
        for widget in thumb_container.winfo_children():
            widget.destroy()
        thumbnail_states.clear()
        clear_selection(reset_form=reset_form)

    def refresh_thumbnails(force_refresh=False):
        """Refresh the thumbnail list.

        Rebuilds when force_refresh=True (Refresh button / folder change) or when the set of
        files to show changed (new files, or a different "Show latest" limit). The current
        selection is kept for files that are still listed.
        """
        nonlocal image_file_paths, last_clicked_index

        try:
            edited_dir = get_edited_dir()
            if not edited_dir:
                return
            edited_dir.mkdir(parents=True, exist_ok=True)
            all_images = sorted(list_files_with_ext(edited_dir, IMAGE_EXTENSIONS),
                                key=extract_number, reverse=True)

            limit = limit_var.get()
            new_image_paths = all_images if limit == "All" else all_images[:int(limit)]

            if force_refresh or new_image_paths != image_file_paths:
                previously_selected = {image_file_paths[i] for i in selected_indices if i < len(image_file_paths)}
                anchor_path = (image_file_paths[last_clicked_index]
                               if last_clicked_index is not None and last_clicked_index < len(image_file_paths)
                               else None)

                scroll_top = canvas.yview()[0]
                # Don't wipe the metadata form: the selected image is usually still listed.
                clear_thumbnails(reset_form=False)
                image_file_paths = new_image_paths
                for idx, img_path in enumerate(image_file_paths):
                    create_thumbnail(thumb_container, img_path, idx)

                for idx, img_path in enumerate(image_file_paths):
                    if img_path in previously_selected:
                        set_thumbnail_selected(idx, True)
                if anchor_path in image_file_paths:
                    last_clicked_index = image_file_paths.index(anchor_path)
                if is_edit_mode() and previously_selected and not selected_indices and hasattr(edit_frame, "clear_form"):
                    edit_frame.clear_form()  # the image being edited is gone
                update_selection_label()
                refresh_badges()
                folder_watch["edited_applied"] = folder_signature(edited_dir)

                thumb_container.update_idletasks()
                canvas.config(scrollregion=canvas.bbox("all"))
                canvas.yview_moveto(scroll_top)  # keep the user's place when the list refreshes
                setup_mousewheel()

        except Exception as e:
            clear_thumbnails()
            image_file_paths = []
            error_label = tk.Label(thumb_container, text=f"Error loading images: {str(e)}",
                                   fg="#ff6b6b", bg="#1a1a1a", font=FONT_SMALL)
            error_label.pack(pady=10)

    def process_selected_batch():
        """Process all selected images in batch."""
        if is_edit_mode():
            return
        if not selected_indices:
            messagebox.showwarning(tr("warn_no_selection_title"), tr("warn_no_selection_msg"))
            return

        selected_files = [str(image_file_paths[i]) for i in sorted(selected_indices)]

        # Call the processors directly; they report their own status (including errors).
        # Selection stays active so the user can quickly reprocess the same set.
        if is_stitch_mode():
            process_stitch(selected_files)
        else:
            process_images(selected_files)
        update_selection_label()
    
    # --- Batch processing buttons ---
    button_frame = tk.Frame(parent, bg="#1a1a1a")
    button_frame.pack(fill="x", padx=8, pady=4)

    select_btn = tk.Menubutton(button_frame, text=tr("explorer_select"), font=FONT_NORMAL,
                               bg="#3a3a3a", fg="white", activebackground="#4a4a4a",
                               activeforeground="white", relief="ridge", bd=1, cursor="hand2",
                               padx=8, pady=4)
    select_menu = tk.Menu(select_btn, tearoff=False)
    select_btn.configure(menu=select_menu)

    def rebuild_select_menu():
        select_menu.delete(0, "end")
        select_menu.add_command(label=tr("select_all"), command=select_all)
        select_menu.add_command(label=tr("select_unprocessed"), command=select_unprocessed)
        select_menu.add_separator()
        select_menu.add_command(label=tr("select_none"), command=clear_selection)

    rebuild_select_menu()
    select_btn.pack(side="left", padx=4)

    clear_btn = tk.Button(button_frame, text=tr("clear"),
                         command=clear_selection,
                         font=FONT_NORMAL, bg="#3a3a3a", fg="white",
                         relief="ridge", bd=1, cursor="hand2")
    clear_btn.pack(side="left", padx=4)
    
    process_batch_btn = tk.Button(button_frame, text=tr("explorer_process_selected"), 
                                 command=process_selected_batch,
                                 font=FONT_NORMAL, bg="#3a3a3a", fg="#ffd900",
                                 relief="ridge", bd=1, cursor="hand2", 
                                 activeforeground="#ffd900", activebackground="#3a3a3a")
    process_batch_btn.pack(side="left", padx=4)
    Tooltip(process_batch_btn, lambda: tr("tip_process_selected"))

    def update_explorer_for_mode(*_args):
        nonlocal last_clicked_index
        if is_edit_mode():
            select_btn.pack_forget()
            process_batch_btn.pack_forget()
            if len(selected_indices) > 1:
                keep_index = last_clicked_index if last_clicked_index in selected_indices else next(iter(selected_indices))
                for index in list(selected_indices):
                    set_thumbnail_selected(index, index == keep_index)
                last_clicked_index = keep_index
            if selected_indices and hasattr(edit_frame, "load_image"):
                selected_index = next(iter(selected_indices))
                if selected_index < len(image_file_paths):
                    edit_frame.load_image(image_file_paths[selected_index])
            elif hasattr(edit_frame, "clear_form"):
                edit_frame.clear_form()
        else:
            if not select_btn.winfo_manager():
                select_btn.pack(side="left", padx=4, before=clear_btn)
            if not process_batch_btn.winfo_manager():
                process_batch_btn.pack(side="left", padx=4)
        update_selection_label()

    mode_var.trace_add("write", update_explorer_for_mode)
    update_explorer_for_mode()
    

    def refresh_explorer_paths():
        nonlocal image_file_paths
        edited_dir = get_edited_dir()
        if edited_dir:
            path_label.config(text=f"{tr('explorer_title')}: {edited_dir}")
            refresh_thumbnails(force_refresh=True)
        else:
            path_label.config(text=f"{tr('explorer_title')}: (not set)")
            clear_thumbnails()
            image_file_paths = []

    # Defer first thumbnail scan until after initial UI paint.
    parent.after(1, refresh_explorer_paths)
    path_refreshers.append(refresh_explorer_paths)

    def refresh_explorer_texts():
        open_folder_txt.config(text=tr("explorer_open_folder"))
        refresh_btn.config(text=tr("explorer_refresh"))
        output_btn.config(text=tr("explorer_open_output"))
        limit_label.config(text=tr("explorer_show_latest"))
        select_btn.config(text=tr("explorer_select"))
        rebuild_select_menu()
        clear_btn.config(text=tr("clear"))
        process_batch_btn.config(text=tr("explorer_process_selected"))
        update_selection_label()
        edited_dir = get_edited_dir()
        if edited_dir:
            path_label.config(text=f"{tr('explorer_title')}: {edited_dir}")
        else:
            path_label.config(text=f"{tr('explorer_title')}: (not set)")

    language_refreshers.append(refresh_explorer_texts)

    # Hooks for the main window's keyboard shortcuts
    parent.select_all = select_all
    parent.clear_selection = clear_selection
    parent.process_selected = process_selected_batch
    parent.refresh = lambda: refresh_thumbnails(force_refresh=True)

    return parent

# Build embedded explorer panel
build_explorer_panel(explorer_host)

# --- Declare toggle frames early for update_mode_ui ---
toggles_frame = tk.Frame(center_frame)
ratio_row = tk.Frame(toggles_frame)
details_row = tk.Frame(toggles_frame)
empty_row = tk.Frame(toggles_frame)

# --- Toggles Grid (2x2) ---
toggles_frame.pack(pady=8)

# --- Row 1: Ratio Toggle ---
ratio_row.grid(row=0, column=0, padx=12, pady=6)

ratio_label = tk.Label(ratio_row, text=tr("title_ratio"), font=FONT_LARGE, bg="#1a1a1a", fg="#e6e6e6")
ratio_label.pack(side="left", padx=(6, 10))

ratio_dropdown = tk.OptionMenu(ratio_row, ratio_var, "4:5", "1.91:1", "16:9", "1:1", command=lambda *_: save_settings())
ratio_dropdown.config(
    font=FONT_NORMAL, bg="#3a3a3a", fg="white", relief="ridge", bd=1, activebackground="#4a4a4a",
    activeforeground="white", highlightthickness=0, width=8
)
ratio_dropdown["menu"].config(
    bg="#3a3a3a", fg="white", activebackground="#4a4a4a", activeforeground="white", font=FONT_NORMAL
)
ratio_dropdown.pack(side="left")

# --- Row 2: Photo Details Toggle ---
details_var = tk.BooleanVar(value=False)

details_row.grid(row=1, column=0, padx=12, pady=6)

details_off = tk.Label(details_row, text=tr("details_clean"), font=FONT_LARGE)
details_off.pack(side="left", padx=6)

details_toggle = ToggleSwitch(details_row, variable=details_var)
details_toggle.pack(side="left")

details_on = tk.Label(details_row, text=tr("details_stamped"), font=FONT_LARGE)
details_on.pack(side="left", padx=6)

def update_details_colors(*a):
    if details_var.get():
        details_off.config(fg="#888888")
        details_on.config(fg="#4ade80")
    else:
        details_off.config(fg="#ffd900")
        details_on.config(fg="#888888")

details_var.trace_add("write", update_details_colors)
update_details_colors()

# --- Row 2: Font Selector ---
empty_row.grid(row=1, column=1, padx=12, pady=6)

# Create display names without .ttf extension, but keep full names for internal use
font_display_names = [f.replace(".ttf", "") for f in DETAIL_FONTS]
display_to_full = {display: full for display, full in zip(font_display_names, DETAIL_FONTS)}

font_label = tk.Label(empty_row, text="", font=FONT_LARGE, fg="#888888")
font_label.pack(side="left", padx=6)

# Create a styled font dropdown that shows each font in its own font
class FontDropdown(tk.Frame):
    """Custom dropdown showing fonts in their own fonts."""
    def __init__(self, parent, font_list, font_display_names, selected_font, **kwargs):
        super().__init__(parent, **kwargs)
        
        self.font_list = font_list
        self.font_display_names = font_display_names
        self.selected_font = selected_font
        self.is_open = False
        self.selected_index = 0
        self.font_images = {}  # Store PhotoImage references
        self.font_objects = {}  # Lazy cache of loaded font objects
        self.display_to_file = {display: full for display, full in zip(self.font_display_names, self.font_list)}
        
        # Find initial index
        display_value = self.selected_font.replace(".ttf", "")
        try:
            self.selected_index = self.font_display_names.index(display_value)
        except ValueError:
            self.selected_index = 0
        
        # Create button to show selected font
        self.button = tk.Button(self, text=font_display_names[self.selected_index], 
                              bg="#3a3a3a", fg="#e6e6e6", relief="ridge", bd=1,
                              command=self.toggle_dropdown, cursor="hand2", width=20)
        self.button.pack(side="left", fill="both", expand=True)
        
        # Create dropdown window (hidden initially)
        self.dropdown_window = None
        self.canvas = None
    
    def create_font_preview(self, font_name, size=14):
        """Create a PIL image of the font name rendered in that font."""
        if font_name in self.font_images:  # rendered on a previous open
            return self.font_images[font_name]
        try:
            if font_name not in self.font_objects:
                font_file = self.display_to_file.get(font_name)
                if font_file:
                    font_path = resource_path(f"resources/fonts/{font_file}")
                    self.font_objects[font_name] = ImageFont.truetype(font_path, size)
                else:
                    self.font_objects[font_name] = ImageFont.load_default()
            font = self.font_objects.get(font_name, ImageFont.load_default())
        except Exception:
            font = ImageFont.load_default()
        
        # Create image with text
        img = Image.new("RGB", (300, 30), color=(43, 43, 43))  # Dark background (#2b2b2b)
        draw = ImageDraw.Draw(img)
        
        # Draw the font name in its own font
        draw.text((10, 6), font_name, fill=(230, 230, 230), font=font)  # Light gray text
        
        # Convert to PhotoImage
        photo = ImageTk.PhotoImage(img)
        # Keep a reference to prevent garbage collection
        self.font_images[font_name] = photo
        return photo
    
    def toggle_dropdown(self):
        """Toggle the dropdown open/close."""
        if self.is_open:
            self.close_dropdown()
        else:
            self.open_dropdown()
    
    def open_dropdown(self):
        """Open the dropdown menu."""
        if self.dropdown_window:
            return
        
        # Create popup window
        self.dropdown_window = tk.Toplevel(self)
        self.dropdown_window.wm_overrideredirect(True)
        
        # Position below button
        button_x = self.button.winfo_rootx()
        button_y = self.button.winfo_rooty()
        button_height = self.button.winfo_height()
        
        self.dropdown_window.geometry(f"320x{min(330, len(self.font_list) * 30 + 20)}+{button_x}+{button_y + button_height}")
        self.dropdown_window.configure(bg="#1a1a1a")
        
        # Create canvas with scrollbar
        main_frame = tk.Frame(self.dropdown_window, bg="#1a1a1a")
        main_frame.pack(fill="both", expand=True)
        
        canvas = tk.Canvas(main_frame, bg="#2b2b2b", highlightthickness=0, relief="solid", bd=1)
        scrollbar = tk.Scrollbar(main_frame, orient="vertical", command=canvas.yview)
        scrollable_frame = tk.Frame(canvas, bg="#2b2b2b")
        
        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        
        canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        
        self._wheel_widgets = []

        # Bind mousewheel locally to dropdown widgets only.
        def on_mousewheel(event):
            try:
                if canvas.winfo_exists():
                    canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
            except tk.TclError:
                pass
            return "break"

        for w in (canvas, scrollable_frame, scrollbar):
            w.bind("<MouseWheel>", on_mousewheel)
            self._wheel_widgets.append(w)

        # Create button for each font
        self.font_buttons = []
        for i, (font_name, font_file) in enumerate(zip(self.font_display_names, self.font_list)):
            try:
                # Create preview image
                preview_photo = self.create_font_preview(font_name)
                
                # Create button with image
                def create_click_handler(index):
                    def click_handler():
                        self.selected_index = index
                        selected_name = self.font_display_names[index]
                        self.button.config(text=selected_name)
                        font_var.set(selected_name)
                        self.close_dropdown()
                    return click_handler
                
                btn = tk.Button(scrollable_frame, image=preview_photo, bg="#2b2b2b", 
                              relief="flat", bd=0, cursor="hand2", activebackground="#3a3a3a",
                              command=create_click_handler(i))
                btn.image = preview_photo  # Keep reference
                btn.pack(fill="x", padx=5, pady=3)
                
                # Highlight the selected font
                if i == self.selected_index:
                    btn.config(bg="#3a3a3a", relief="sunken")
                
                self.font_buttons.append(btn)
                btn.bind("<MouseWheel>", on_mousewheel)
                self._wheel_widgets.append(btn)
                
            except Exception as e:
                print(f"Error creating font preview for {font_name}: {e}")
        
        self.dropdown_window.bind("<FocusOut>", lambda e: self.close_dropdown())
        
        self.is_open = True
        self.canvas = canvas
    
    def close_dropdown(self):
        """Close the dropdown menu."""
        for w in getattr(self, "_wheel_widgets", []):
            try:
                w.unbind("<MouseWheel>")
            except tk.TclError:
                pass
        self._wheel_widgets = []

        if self.dropdown_window:
            try:
                self.dropdown_window.destroy()
            except tk.TclError:
                pass
            self.dropdown_window = None
            self.canvas = None
        self.is_open = False
    
    def get(self):
        """Get selected font name."""
        return self.font_display_names[self.selected_index]
    
    def set_enabled(self, enabled):
        """Enable or disable the dropdown."""
        state = "normal" if enabled else "disabled"
        self.button.config(state=state)

font_combo = None
font_menu = None

display_value = selected_detail_font.replace(".ttf", "")
font_var = tk.StringVar(value=display_value)

# Create custom font dropdown
font_combo = FontDropdown(empty_row, DETAIL_FONTS, font_display_names, 
                         selected_detail_font, bg="#1a1a1a")
font_combo.pack(side="left", padx=6)

def on_font_change(*args):
    global selected_detail_font
    display_name = font_var.get()
    selected_detail_font = display_to_full.get(display_name, selected_detail_font)
    debug(f"Selected font: {selected_detail_font}")

font_var.trace_add("write", on_font_change)

def select_detail_font(font_file):
    """Select a stamp font by file name (used when restoring saved settings)."""
    display_name = font_file.replace(".ttf", "")
    if display_name not in font_display_names:
        return
    font_combo.selected_index = font_display_names.index(display_name)
    font_combo.button.config(text=display_name)
    font_var.set(display_name)

# Update font selector state based on Details toggle
def update_font_selector_state(*a):
    if details_var.get():
        font_label.config(fg="#ffd900")
        if font_combo:
            font_combo.set_enabled(True)
        if font_menu:
            font_menu.config(state="normal", fg="#e6e6e6")
    else:
        font_label.config(fg="#888888")
        if font_combo:
            font_combo.set_enabled(False)
        if font_menu:
            font_menu.config(state="disabled", fg="#888888")

details_var.trace_add("write", update_font_selector_state)

# Hide/show details and font rows based on mode (keep space in layout)
def update_mode_visibility(*a):
    if not is_ratio_mode():  # Stitch/Edit modes - hide ratio-only stamp controls
        details_off.pack_forget()
        details_toggle.pack_forget()
        details_on.pack_forget()
        font_label.pack_forget()
        if font_combo:
            font_combo.pack_forget()
        if font_menu:
            font_menu.pack_forget()
    else:  # Ratio mode - show children
        details_off.pack(side="left", padx=6)
        details_toggle.pack(side="left")
        details_on.pack(side="left", padx=6)
        font_label.pack(side="left", padx=6)
        if font_combo:
            font_combo.pack(side="left", padx=6)
        if font_menu:
            font_menu.pack(side="left", padx=6)

mode_var.trace_add("write", update_mode_visibility)

# --- Status ---
status_label = tk.Label(center_frame, text=tr("status_waiting"), font=FONT_LARGE, 
                       wraplength=500, justify="center", fg="#e6e6e6")
status_label.pack(pady=10, padx=20, fill="x")

# Determinate progress bar shown under the status text while a background task runs.
progress_bar = ttk.Progressbar(center_frame, mode="determinate", maximum=1.0)

def show_progress(fraction):
    if not progress_bar.winfo_manager():
        progress_bar.pack(after=status_label, fill="x", padx=60, pady=(0, 10))
    progress_bar["value"] = max(0.0, min(1.0, float(fraction)))

def hide_progress():
    progress_bar["value"] = 0
    progress_bar.pack_forget()

# --- Keyboard shortcuts ---
TEXT_INPUT_CLASSES = {"Entry", "TEntry", "Text", "Spinbox", "TSpinbox", "TCombobox"}

def typing_in_text_field():
    try:
        widget = root.focus_get()
    except (KeyError, tk.TclError):  # focus is in a Tk-internal popup (e.g. combobox list)
        return True
    return widget is not None and widget.winfo_class() in TEXT_INPUT_CLASSES

def bind_shortcut(sequences, action, allow_in_text=False):
    def handler(_event):
        if not allow_in_text and typing_in_text_field():
            return None  # let the text field handle the key (Ctrl+A, Esc, ...)
        action()
        return "break"
    for sequence in sequences:
        root.bind(sequence, handler)

def apply_metadata_shortcut():
    if is_edit_mode() and hasattr(edit_frame, "apply_current"):
        edit_frame.apply_current()

bind_shortcut(["<Control-Key-1>"], lambda: set_app_mode("ratio"), allow_in_text=True)
bind_shortcut(["<Control-Key-2>"], lambda: set_app_mode("stitch"), allow_in_text=True)
bind_shortcut(["<Control-Key-3>"], lambda: set_app_mode("edit"), allow_in_text=True)
bind_shortcut(["<F5>"], lambda: explorer_host.refresh(), allow_in_text=True)
bind_shortcut(["<Control-Return>"], lambda: explorer_host.process_selected(), allow_in_text=True)
bind_shortcut(["<Control-s>", "<Control-S>"], apply_metadata_shortcut, allow_in_text=True)
bind_shortcut(["<Control-a>", "<Control-A>"], lambda: explorer_host.select_all())
def clear_selection_shortcut():
    if not is_edit_mode():  # in Edit mode this would wipe unsaved form edits
        explorer_host.clear_selection()

bind_shortcut(["<Escape>"], clear_selection_shortcut)

def refresh_localized_ui(*a):
    refresh_translations()
    apply_ui_font_for_language()
    active_family = FONT_NORMAL.cget("family")
    title_label.config(font=(active_family, 16, "bold"))
    update_mode_ui()
    title_label_text.config(text=tr("custom_title"))
    clear_title_btn.config(text=tr("clear"))
    btn_transfer.txt_lbl.config(text=tr("btn_transfer"))
    btn_match.txt_lbl.config(text=tr("btn_match_nefs"))
    btn_captures.txt_lbl.config(text=tr("btn_open_captures"))
    rebuild_recent_titles_menu()
    ratio_label.config(text=tr("title_ratio"))
    details_off.config(text=tr("details_clean"))
    details_on.config(text=tr("details_stamped"))
    update_font_selector_state()
    waiting_texts = {"Waiting for files...", "ファイル待機中..."}
    if status_label.cget("text") in waiting_texts:
        status_label.config(text=tr("status_waiting"))
    for callback in language_refreshers:
        callback()

app_language.trace_add("write", refresh_localized_ui)

# Save settings on exit
def on_exit():
    if is_task_running() and not messagebox.askyesno(
        "Quit Aperture?",
        "A task is still running (processing or transferring files).\n"
        "Quitting now may leave a partially written file.\n\nQuit anyway?",
        icon="warning", default="no",
    ):
        return
    save_settings()
    explorer_host.shutdown_thumbnails()
    root.destroy()

def main():
    # Load settings at startup
    load_settings()
    saved_root = root_dir_var.get().strip()
    if saved_root:
        if not apply_root_dir(saved_root):
            root.after(300, lambda: messagebox.showwarning(
                "Root Folder Unavailable",
                f"The saved root folder can't be opened right now:\n{saved_root}\n\n"
                "If it is on an external drive, connect it, or choose another folder in Settings.",
            ))
    else:
        ensure_root_dir(prompt_if_missing=True)
    refresh_localized_ui()

    root.protocol("WM_DELETE_WINDOW", on_exit)
    root.mainloop()

if __name__ == "__main__":
    main()
