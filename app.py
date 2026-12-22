import tkinter as tk
from tkinterdnd2 import DND_FILES, TkinterDnD
from tkinter import messagebox, filedialog
from tkinter import font as tk_font
from PIL import Image, ImageTk, ImageFont, ImageDraw
from pathlib import Path
import shutil
import sys
import os
import re
from fractions import Fraction
from datetime import datetime
import json
import threading
from PIL.Image import Exif
try:
    import sv_ttk
except ImportError:
    sv_ttk = None

import ctypes as ct

try:
    import tkintermapview
except ImportError:
    tkintermapview = None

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
        "map_search_error": "Could not find address: {address}"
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
        "map_search_error": "アドレスが見つかりませんでした: {address}"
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

def load_available_fonts():
    """Scan resources/fonts directory for .ttf files."""
    global DETAIL_FONTS
    fonts_dir = Path(resource_path("resources/fonts"))
    if fonts_dir.exists():
        DETAIL_FONTS = sorted([f.name for f in fonts_dir.glob("*.ttf")])
    return DETAIL_FONTS

def init_fonts():
    global FONT_SMALL, FONT_NORMAL, FONT_LARGE, UI_EN_FONT_FAMILY
    
    if CUSTOM_FONT_NAME:
        try:
            # Try to use the custom font
            tk_font.Font(family=CUSTOM_FONT_NAME, size=11)
            FONT_SMALL = tk_font.Font(family=CUSTOM_FONT_NAME, size=10)
            FONT_NORMAL = tk_font.Font(family=CUSTOM_FONT_NAME, size=11)
            FONT_LARGE = tk_font.Font(family=CUSTOM_FONT_NAME, size=12)
            UI_EN_FONT_FAMILY = CUSTOM_FONT_NAME
            print(f"? Loaded custom font: {CUSTOM_FONT_NAME}")
        except Exception as e:
            print(f"? Font '{CUSTOM_FONT_NAME}' not found or not installed: {e}")
            print(f"  To use a custom font:")
            print(f"  1. Locate your .ttf file (e.g., in ./resources/fonts/)")
            print(f"  2. Right-click it  'Install for all users'")
            print(f"  3. Set CUSTOM_FONT_NAME = '<FontName>' in this file")
            print(f"  Falling back to Arial...")
            UI_EN_FONT_FAMILY = "Arial"
            FONT_SMALL = tk_font.Font(family=UI_EN_FONT_FAMILY, size=10)
            FONT_NORMAL = tk_font.Font(family=UI_EN_FONT_FAMILY, size=11)
            FONT_LARGE = tk_font.Font(family=UI_EN_FONT_FAMILY, size=12)
    else:
        UI_EN_FONT_FAMILY = "Arial"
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

        if sys.platform == "win32":
            try:
                import ctypes
                FR_PRIVATE = 0x10
                ctypes.windll.gdi32.AddFontResourceExW(str(font_path), FR_PRIVATE, 0)
            except Exception as e:
                print(f"DEBUG: Could not register JP font privately: {e}")

    candidates = [
        preferred_name,
        "Noto Sans JP",
        "Yu Gothic UI",
        "Meiryo UI",
        "Meiryo",
        UI_EN_FONT_FAMILY,
        "Arial"
    ]

    for family in candidates:
        try:
            tk_font.Font(family=family, size=11)
            UI_JP_FONT_FAMILY = family
            return UI_JP_FONT_FAMILY
        except Exception:
            continue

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
    img = Image.open(icon_path).resize(size, Image.Resampling.LANCZOS)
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

    def hover(e): btn_frame.config(bg="#4a4a4a")
    def leave(e): btn_frame.config(bg="#3a3a3a")
    def press(e): btn_frame.config(bg="#2e2e2e")
    def release(e): btn_frame.config(bg="#4a4a4a"); command()

    for w in (btn_frame, txt_lbl):
        w.bind("<Enter>", hover)
        w.bind("<Leave>", leave)
        w.bind("<ButtonPress-1>", press)
        w.bind("<ButtonRelease-1>", release)

    btn_frame.txt_lbl = txt_lbl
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
        self.canvas_size = self.icon_size  # square canvas
        self.blank_canvas = Image.new("RGBA", (self.canvas_size, self.canvas_size), (0, 0, 0, 0))
        self.tk_icon = ImageTk.PhotoImage(self.base_icon)
        self.knob = self.create_image(3, self.h // 2, image=self.tk_icon, anchor="center")

        # Place the image (we will move it)
        self.knob = self.create_image(3, self.h // 2, image=self.tk_icon, anchor="w")

        # Bind click
        self.bind("<Button-1>", lambda e: self.toggle())

        try:
            self.variable.trace_add("write", lambda *a: self._animate())
        except:
            self.variable.trace("w", lambda *a: self._animate())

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
        target = 1 if self.variable.get() else 0

        # smooth knob position
        if initial:
            self.knob_pos = target

        if abs(self.knob_pos - target) > 0.02:
            self.knob_pos += (target - self.knob_pos) * 0.25
            self.after(self.animation_speed, self._animate)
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

APP_ROOT_DIR = None
WORK_DIR = Path(".")
NEF_DIR = Path(".")
OUTPUT_DIR = Path(".")

def apply_root_dir(root_dir_str):
    """Apply root directory and derive working paths."""
    global APP_ROOT_DIR, WORK_DIR, NEF_DIR, OUTPUT_DIR
    root_text = (root_dir_str or "").strip()
    if not root_text:
        APP_ROOT_DIR = None
        return False

    APP_ROOT_DIR = Path(root_text)
    WORK_DIR = APP_ROOT_DIR / CAPTURE_SUBDIR
    NEF_DIR = WORK_DIR / "NEFs"
    OUTPUT_DIR = APP_ROOT_DIR / EDITED_SUBDIR / BORDERED_SUBDIR

    # Keep expected structure available for all features.
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    NEF_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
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


def gps_to_decimal(value, ref):
    """Convert EXIF GPS DMS rationals to signed decimal degrees."""
    if not value or len(value) != 3:
        return None
    try:
        degrees = value[0][0] / value[0][1]
        minutes = value[1][0] / value[1][1]
        seconds = value[2][0] / value[2][1]
        decimal = degrees + (minutes / 60.0) + (seconds / 3600.0)
        if isinstance(ref, bytes):
            ref = ref.decode("ascii", errors="ignore")
        if str(ref).upper() in ("S", "W"):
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

# --- EXIF data extraction ---
def get_photo_details(filepath):
    """Extract all EXIF metadata: ISO, Shutter Speed, F-stop, Focal Length, Date, Time, Camera Model."""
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
    
    try:
        # Try piexif first if available (more reliable for Nikon)
        try:
            import piexif
            from datetime import datetime
            exif_dict = piexif.load(str(filepath))
            print(f"DEBUG EXIF: Using piexif library")
            
            # 0th IFD (main tags)
            if "0th" in exif_dict:
                zeroth_ifd = exif_dict["0th"]
                # Camera Model (tag 271)
                if piexif.ImageIFD.Model in zeroth_ifd:
                    model = zeroth_ifd[piexif.ImageIFD.Model]
                    if isinstance(model, bytes):
                        model = model.decode('utf-8', errors='ignore').strip('\x00')
                    details["Camera Model"] = str(model)
                    print(f"DEBUG EXIF: Found Camera Model: {details['Camera Model']}")
            
            # Exif IFD
            if "Exif" in exif_dict:
                exif_ifd = exif_dict["Exif"]
                
                # ISO (tag 34855)
                if piexif.ExifIFD.ISOSpeedRatings in exif_ifd:
                    iso_val = exif_ifd[piexif.ExifIFD.ISOSpeedRatings]
                    details["ISO"] = str(iso_val)
                    print(f"DEBUG EXIF: Found ISO: {details['ISO']}")
                
                # Exposure Time / Shutter Speed (tag 33434)
                if piexif.ExifIFD.ExposureTime in exif_ifd:
                    exposure_val = exif_ifd[piexif.ExifIFD.ExposureTime]
                    if isinstance(exposure_val, tuple) and len(exposure_val) == 2:
                        num, denom = exposure_val
                        if denom != 0:
                            details["Shutter Speed"] = f"1/{int(denom / num)}"
                    print(f"DEBUG EXIF: Found Shutter Speed: {details['Shutter Speed']}")
                
                # F-stop / F-number (tag 33437)
                if piexif.ExifIFD.FNumber in exif_ifd:
                    fnumber_val = exif_ifd[piexif.ExifIFD.FNumber]
                    if isinstance(fnumber_val, tuple) and len(fnumber_val) == 2:
                        num, denom = fnumber_val
                        if denom != 0:
                            details["F-stop"] = f"f/{num / denom:.1f}"
                    print(f"DEBUG EXIF: Found F-stop: {details['F-stop']}")
                
                # Focal Length (tag 37386)
                if piexif.ExifIFD.FocalLength in exif_ifd:
                    focal_val = exif_ifd[piexif.ExifIFD.FocalLength]
                    if isinstance(focal_val, tuple) and len(focal_val) == 2:
                        num, denom = focal_val
                        if denom != 0:
                            details["Focal Length"] = f"{int(num / denom)}mm"
                    print(f"DEBUG EXIF: Found Focal Length: {details['Focal Length']}")
                
                # Date/Time Original (tag 36867)
                if piexif.ExifIFD.DateTimeOriginal in exif_ifd:
                    datetime_str = exif_ifd[piexif.ExifIFD.DateTimeOriginal]
                    if isinstance(datetime_str, bytes):
                        datetime_str = datetime_str.decode('utf-8', errors='ignore')
                    # Parse "YYYY:MM:DD HH:MM:SS"
                    try:
                        dt_obj = datetime.strptime(datetime_str, "%Y:%m:%d %H:%M:%S")
                        details["Date"] = dt_obj.strftime("%Y-%m-%d")
                        details["Time"] = dt_obj.strftime("%H:%M:%S")
                        print(f"DEBUG EXIF: Found Date: {details['Date']}, Time: {details['Time']}")
                    except Exception as e:
                        print(f"DEBUG EXIF: Could not parse datetime: {e}")

            if "GPS" in exif_dict:
                gps_ifd = exif_dict["GPS"]
                lat = gps_to_decimal(
                    gps_ifd.get(piexif.GPSIFD.GPSLatitude),
                    gps_ifd.get(piexif.GPSIFD.GPSLatitudeRef)
                )
                lon = gps_to_decimal(
                    gps_ifd.get(piexif.GPSIFD.GPSLongitude),
                    gps_ifd.get(piexif.GPSIFD.GPSLongitudeRef)
                )
                if lat is not None:
                    details["Latitude"] = f"{lat:.6f}"
                if lon is not None:
                    details["Longitude"] = f"{lon:.6f}"
                altitude = gps_ifd.get(piexif.GPSIFD.GPSAltitude)
                if isinstance(altitude, tuple) and len(altitude) == 2 and altitude[1]:
                    altitude_value = altitude[0] / altitude[1]
                    if gps_ifd.get(piexif.GPSIFD.GPSAltitudeRef) == 1:
                        altitude_value *= -1
                    details["Altitude"] = f"{altitude_value:.1f}"

            category_value = decode_xp_text(zeroth_ifd.get(piexif.ImageIFD.XPKeywords, b"")) if "0th" in exif_dict else ""
            if category_value:
                details["Category"] = category_value
            
            print(f"DEBUG EXIF: Final result (piexif): {details}")
            return details
            
        except ImportError:
            print(f"DEBUG EXIF: piexif not available, trying PIL approach")
        except Exception as e:
            print(f"DEBUG EXIF: piexif error: {e}, trying PIL approach")
        
        # Fallback to PIL if piexif not available
        from datetime import datetime
        img = Image.open(filepath)
        exif = img.getexif()
        
        print(f"DEBUG EXIF: Using PIL, main EXIF tags: {list(exif.keys())}")
        
        # Try to get the Exif IFD (tag 34665)
        try:
            exif_ifd = exif.get_ifd(34665)
            print(f"DEBUG EXIF: Got Exif IFD from PIL")
            
            # ISO (tag 34855)
            if 34855 in exif_ifd:
                details["ISO"] = str(exif_ifd[34855])
            
            # Exposure Time (tag 33434)
            if 33434 in exif_ifd:
                exposure_val = exif_ifd[33434]
                if isinstance(exposure_val, tuple) and len(exposure_val) == 2:
                    num, denom = exposure_val
                    if denom != 0:
                        details["Shutter Speed"] = f"1/{int(denom / num)}"
            
            # F-number (tag 33437)
            if 33437 in exif_ifd:
                fnumber_val = exif_ifd[33437]
                if isinstance(fnumber_val, tuple) and len(fnumber_val) == 2:
                    num, denom = fnumber_val
                    if denom != 0:
                        details["F-stop"] = f"f/{num / denom:.1f}"
            
            # Focal Length (tag 37386)
            if 37386 in exif_ifd:
                focal_val = exif_ifd[37386]
                if isinstance(focal_val, tuple) and len(focal_val) == 2:
                    num, denom = focal_val
                    if denom != 0:
                        details["Focal Length"] = f"{int(num / denom)}mm"
            
            # Date/Time Original (tag 36867)
            if 36867 in exif_ifd:
                datetime_str = exif_ifd[36867]
                try:
                    dt_obj = datetime.strptime(datetime_str, "%Y:%m:%d %H:%M:%S")
                    details["Date"] = dt_obj.strftime("%Y-%m-%d")
                    details["Time"] = dt_obj.strftime("%H:%M:%S")
                except Exception as e:
                    print(f"DEBUG EXIF: Could not parse datetime: {e}")
            
        except Exception as e:
            print(f"DEBUG EXIF: Could not access Exif IFD: {e}")
        
        # Camera Model (tag 271 in main IFD)
        if 271 in exif:
            model = exif[271]
            if isinstance(model, bytes):
                model = model.decode('utf-8', errors='ignore').strip('\x00')
            details["Camera Model"] = str(model)

        if 40094 in exif:
            category_value = decode_xp_text(exif[40094])
            if category_value:
                details["Category"] = category_value

        try:
            gps_ifd = exif.get_ifd(34853)
            lat = gps_to_decimal(gps_ifd.get(2), gps_ifd.get(1))
            lon = gps_to_decimal(gps_ifd.get(4), gps_ifd.get(3))
            if lat is not None:
                details["Latitude"] = f"{lat:.6f}"
            if lon is not None:
                details["Longitude"] = f"{lon:.6f}"
            altitude = gps_ifd.get(6)
            if isinstance(altitude, tuple) and len(altitude) == 2 and altitude[1]:
                altitude_value = altitude[0] / altitude[1]
                if gps_ifd.get(5) == 1:
                    altitude_value *= -1
                details["Altitude"] = f"{altitude_value:.1f}"
        except Exception as e:
            print(f"DEBUG EXIF: Could not access GPS IFD: {e}")
        
        print(f"DEBUG EXIF: Final result (PIL): {details}")
        return details
        
    except Exception as e:
        print(f"Error extracting EXIF: {e}")
        import traceback
        traceback.print_exc()
        return details

# --- Preview Window ---
def show_preview_window(image, output_path, original_filename, source_path=None):
    """Display a preview window for the processed image with Save/Decline buttons."""
    preview = tk.Toplevel(root)
    preview.title(f"Preview - {original_filename}")
    
    # Resize image to fit window (max 1200x900)
    display_img = image.copy()
    max_w, max_h = 1200, 900
    if display_img.width > max_w or display_img.height > max_h:
        display_img.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
    
    # Convert to PhotoImage
    photo = ImageTk.PhotoImage(display_img)
    
    # Display image
    img_label = tk.Label(preview, image=photo, bg="#2b2b2b")
    img_label.image = photo  # Keep a reference
    img_label.pack(pady=10, padx=10)
    
    # Track user choice
    result = {"save": False}
    
    def on_save():
        save_jpeg_with_metadata(image, output_path, source_path)
        result["save"] = True
        preview.destroy()
        status_label.config(text="Image saved!")
        root.update_idletasks()
    
    def on_decline():
        result["save"] = False
        preview.destroy()
        status_label.config(text="Image declined")
        root.update_idletasks()
    
    # Buttons frame
    button_frame = tk.Frame(preview, bg="#2b2b2b")
    button_frame.pack(pady=10)
    
    save_btn = modern_button(button_frame, "Save", on_save)
    save_btn.pack(side="left", padx=5)
    
    decline_btn = modern_button(button_frame, "Decline", on_decline)
    decline_btn.pack(side="left", padx=5)
    
    preview.configure(bg="#2b2b2b")
    preview.resizable(True, True)
    preview.geometry("1300x1050")

# --- Image border processing ---
def get_ratio_settings():
    """Return the currently selected ratio label, numeric ratio, and filename suffix."""
    try:
        selected_ratio = ratio_var.get()
    except NameError:
        selected_ratio = "4:5"

    ratio_map = {
        "4:5": 4 / 5,
        "1.91:1": 1.91,
        "16:9": 16 / 9,
        "1:1": 1.0,
    }

    ratio_suffix_map = {
        "4:5": "_45",
        "1.91:1": "_1191",
        "16:9": "_169",
        "1:1": "_11",
    }
    return selected_ratio, ratio_map.get(selected_ratio, 4 / 5), ratio_suffix_map.get(selected_ratio, "_45")


def compress_short_side(image, target_short_side=1080):
    """Resize image so the short side becomes target_short_side, preserving aspect ratio."""
    if not compress_var.get():
        return image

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

def _coerce_exif_bytes(exif_data, output_size=None):
    """Preserve source EXIF while updating output dimensions when possible."""
    if not exif_data:
        return None

    try:
        import piexif
        exif_dict = piexif.load(exif_data)
        if output_size:
            width, height = output_size
            exif_dict.setdefault("0th", {})
            exif_dict.setdefault("Exif", {})
            exif_dict["0th"][piexif.ImageIFD.ImageWidth] = width
            exif_dict["0th"][piexif.ImageIFD.ImageLength] = height
            exif_dict["Exif"][piexif.ExifIFD.PixelXDimension] = width
            exif_dict["Exif"][piexif.ExifIFD.PixelYDimension] = height
        return piexif.dump(exif_dict)
    except Exception as e:
        print(f"Metadata EXIF copy fallback: {e}")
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
    output_image.save(output_path, "JPEG", **save_kwargs)


def parse_metadata_rational(value):
    """Parse user-friendly rational metadata values such as 1/250, f/2.8, or 50mm."""
    text = str(value or "").strip()
    if not text or text.upper() == "N/A":
        return None

    text = text.lower()
    text = text.replace("seconds", "").replace("second", "").replace("sec", "")
    text = text.replace("mm", "").replace("f/", "").replace("f", "").replace("s", "")
    text = text.strip()

    try:
        if "/" in text:
            number = Fraction(text)
        else:
            number = Fraction(float(text)).limit_denominator(1000000)
        return (number.numerator, number.denominator)
    except Exception:
        return None


def normalize_metadata_datetime(date_text, time_text):
    date_text = str(date_text or "").strip()
    time_text = str(time_text or "").strip()
    if not date_text or date_text.upper() == "N/A":
        return None
    if not time_text or time_text.upper() == "N/A":
        time_text = "00:00:00"
    if re.fullmatch(r"\d{1,2}:\d{2}", time_text):
        time_text = f"{time_text}:00"

    date_text = date_text.replace("-", ":").replace("/", ":")
    if re.fullmatch(r"\d{8}", date_text):
        date_text = f"{date_text[0:4]}:{date_text[4:6]}:{date_text[6:8]}"
    if re.fullmatch(r"\d{4}:\d{2}:\d{2}", date_text):
        return f"{date_text} {time_text}"
    return None


def write_image_metadata(image_path, values):
    """Edit common JPEG EXIF fields in-place while preserving untouched metadata."""
    path = Path(image_path)
    if path.suffix.lower() not in (".jpg", ".jpeg"):
        raise ValueError("Metadata editing currently supports JPG/JPEG files.")

    import piexif

    try:
        exif_dict = piexif.load(str(path))
    except Exception:
        exif_dict = {"0th": {}, "Exif": {}, "GPS": {}, "1st": {}, "thumbnail": None}

    zeroth = exif_dict.setdefault("0th", {})
    exif = exif_dict.setdefault("Exif", {})
    gps = exif_dict.setdefault("GPS", {})

    def set_or_remove(ifd, tag, raw_value, converter=lambda x: x):
        text = str(raw_value or "").strip()
        if not text or text.upper() == "N/A":
            ifd.pop(tag, None)
            return
        ifd[tag] = converter(text)

    set_or_remove(zeroth, piexif.ImageIFD.Model, values.get("Camera Model"), lambda x: x.encode("utf-8"))
    set_or_remove(zeroth, piexif.ImageIFD.XPKeywords, values.get("Category"), encode_xp_text)

    try:
        iso_text = str(values.get("ISO", "")).strip()
        if iso_text and iso_text.upper() != "N/A":
            exif[piexif.ExifIFD.ISOSpeedRatings] = int(float(iso_text))
        else:
            exif.pop(piexif.ExifIFD.ISOSpeedRatings, None)
    except Exception:
        pass

    rational_fields = [
        ("Shutter Speed", piexif.ExifIFD.ExposureTime),
        ("F-stop", piexif.ExifIFD.FNumber),
        ("Focal Length", piexif.ExifIFD.FocalLength),
    ]
    for field_name, tag in rational_fields:
        parsed = parse_metadata_rational(values.get(field_name))
        if parsed:
            exif[tag] = parsed
        else:
            exif.pop(tag, None)

    dt_value = normalize_metadata_datetime(values.get("Date"), values.get("Time"))
    if dt_value:
        dt_bytes = dt_value.encode("ascii", errors="ignore")
        zeroth[piexif.ImageIFD.DateTime] = dt_bytes
        exif[piexif.ExifIFD.DateTimeOriginal] = dt_bytes
        exif[piexif.ExifIFD.DateTimeDigitized] = dt_bytes
    else:
        zeroth.pop(piexif.ImageIFD.DateTime, None)
        exif.pop(piexif.ExifIFD.DateTimeOriginal, None)
        exif.pop(piexif.ExifIFD.DateTimeDigitized, None)

    lat_text = str(values.get("Latitude", "")).strip()
    lon_text = str(values.get("Longitude", "")).strip()
    if lat_text and lon_text and lat_text.upper() != "N/A" and lon_text.upper() != "N/A":
        try:
            lat_value = float(lat_text)
            lon_value = float(lon_text)
            gps[piexif.GPSIFD.GPSLatitudeRef] = b"N" if lat_value >= 0 else b"S"
            gps[piexif.GPSIFD.GPSLatitude] = decimal_to_gps(lat_value)
            gps[piexif.GPSIFD.GPSLongitudeRef] = b"E" if lon_value >= 0 else b"W"
            gps[piexif.GPSIFD.GPSLongitude] = decimal_to_gps(lon_value)
        except Exception as e:
            print(f"GPS metadata write skipped: {e}")
    else:
        for tag in (
            piexif.GPSIFD.GPSLatitudeRef,
            piexif.GPSIFD.GPSLatitude,
            piexif.GPSIFD.GPSLongitudeRef,
            piexif.GPSIFD.GPSLongitude,
        ):
            gps.pop(tag, None)

    altitude_text = str(values.get("Altitude", "")).strip()
    if altitude_text and altitude_text.upper() != "N/A":
        try:
            altitude_value = float(altitude_text)
            altitude_fraction = Fraction(abs(altitude_value)).limit_denominator(1000000)
            gps[piexif.GPSIFD.GPSAltitudeRef] = 1 if altitude_value < 0 else 0
            gps[piexif.GPSIFD.GPSAltitude] = (altitude_fraction.numerator, altitude_fraction.denominator)
        except Exception as e:
            print(f"GPS altitude metadata write skipped: {e}")
    else:
        gps.pop(piexif.GPSIFD.GPSAltitudeRef, None)
        gps.pop(piexif.GPSIFD.GPSAltitude, None)

    piexif.insert(piexif.dump(exif_dict), str(path))

def process_images(filepaths):
    if not require_root_dir():
        return
    status_label.config(text="Processing...")
    root.update_idletasks()

    for file in filepaths:
        file = Path(file)

        img = Image.open(file)
        w, h = img.size
        selected_ratio, target_ratio, ratio_suffix = get_ratio_settings()

        if w / h > target_ratio:
            new_h = int(w / target_ratio)
            new_w = w
        else:
            new_w = int(h * target_ratio)
            new_h = h

        new_img = Image.new("RGB", (new_w, new_h), (255, 255, 255))
        offset = ((new_w - w) // 2, (new_h - h) // 2)
        new_img.paste(img, offset)

        # Add photo details if enabled
        draw_commands = []
        details_text = ""
        try:
            include_details = details_var.get()
            print(f"DEBUG: details_var.get() = {include_details}")
        except NameError as e:
            print(f"DEBUG: NameError getting details_var: {e}")
            include_details = False
        except Exception as e:
            print(f"DEBUG: Error getting details_var: {e}")
            include_details = False
        
        if include_details:
            print(f"DEBUG: Processing details for {file.name}")
            detail_font_file = get_effective_detail_font()
            details_parts = []
            all_details = {}
            
            # Check if custom title is provided
            custom_title = custom_title_var.get().strip()
            
            # Determine padding dimensions
            h_padding = new_w - w  # Horizontal padding (left + right)
            v_padding = new_h - h  # Vertical padding (top + bottom)
            
            # Check if there's bottom padding (more vertical padding than horizontal)
            has_bottom_padding = v_padding > h_padding
            
            print(f"DEBUG: Padding - horizontal: {h_padding}, vertical: {v_padding}, has_bottom_padding: {has_bottom_padding}")
            
            # Build stamp values and include title in the stamp flow.
            all_details = get_photo_details(file)
            for detail_name in ["ISO", "Shutter Speed", "F-stop", "Focal Length", "Date", "Time", "Camera Model"]:
                if selected_details[detail_name].get():
                    value = all_details[detail_name]
                    if detail_name == "ISO":
                        details_parts.append(f"ISO: {value}")
                    else:
                        details_parts.append(value)

            divider = "  |  " if selected_details["Show Divider"].get() else "   "
            details_text = divider.join(details_parts) if details_parts else ""

            print(f"DEBUG: Details text: {details_text}")

            # Draw context for measuring/rendering text
            draw = ImageDraw.Draw(new_img)
            draw_commands = []
            font = None
            try:
                # Try to use selected detail font
                font_path = resource_path(f"resources/fonts/{detail_font_file}")
                print(f"DEBUG: Attempting to load font from: {font_path}")
                font = ImageFont.truetype(font_path, 20)
                print(f"DEBUG: Successfully loaded TrueType font")
            except Exception as e:
                print(f"DEBUG: Failed to load TrueType font: {e}")
                print(f"DEBUG: Falling back to default font")
                font = ImageFont.load_default()
            
            print(f"DEBUG: Image dimensions - original: {w}x{h}, new: {new_w}x{new_h}")
            
            # Calculate font size based on settings (percentage of FINAL image dimension with white bars)
            if selected_ratio in ("1:1", "16:9"):
                # 1:1 and 16:9 modes always place text in a centered bottom strip.
                percentage = font_size_bottom.get() / 100.0
                font_size = max(10, int(new_h * percentage))
                print(f"DEBUG: {selected_ratio} mode - using {font_size_bottom.get():.1f}% of final height ({new_h}px) = {font_size}px")
            elif has_bottom_padding:
                # Bottom padding: text on bottom, use percentage of FINAL image height (includes white bars)
                percentage = font_size_bottom.get() / 100.0
                font_size = max(10, int(new_h * percentage))
                print(f"DEBUG: Bottom padding mode - using {font_size_bottom.get():.1f}% of final height ({new_h}px) = {font_size}px")
            else:
                # Side padding: text on side, use percentage of FINAL image width (includes white bars)
                percentage = font_size_left.get() / 100.0
                font_size = max(10, int(new_w * percentage))
                print(f"DEBUG: Side padding mode - using {font_size_left.get():.1f}% of final width ({new_w}px) = {font_size}px")
            
            # Reload font with calculated size
            try:
                font_path = resource_path(f"resources/fonts/{detail_font_file}")
                font = ImageFont.truetype(font_path, font_size)
                print(f"DEBUG: Reloaded font with size {font_size}")
            except Exception as e:
                print(f"DEBUG: Failed to reload font at size {font_size}: {e}")
                font = ImageFont.load_default()

            # Get text bounding box to measure it
            bbox = draw.textbbox((0, 0), details_text, font=font)
            text_width = bbox[2] - bbox[0]
            text_height = bbox[3] - bbox[1]
            print(f"DEBUG: Text dimensions - width: {text_width}, height: {text_height}")

            # Calculate left and bottom padding (each side)
            left_padding = (new_w - w) // 2
            bottom_padding = (new_h - h) // 2
            print(f"DEBUG: Side paddings - left: {left_padding}, bottom: {bottom_padding}")

            if selected_ratio in ("1:1", "16:9"):
                print(f"DEBUG: {selected_ratio} mode - centering text below image")
                top_gap = max(6, int(font_size * 0.18))
                bottom_gap = max(4, int(font_size * 0.10))
                bottom_strip_height = text_height + top_gap + bottom_gap
                available_image_height = max(1, new_h - bottom_strip_height)

                # Resize image to ensure dedicated space for bottom text while keeping a square output.
                scale = min(new_w / w, available_image_height / h)
                scaled_w = max(1, int(round(w * scale)))
                scaled_h = max(1, int(round(h * scale)))

                if scaled_w != w or scaled_h != h:
                    fitted_img = img.resize((scaled_w, scaled_h), Image.Resampling.LANCZOS)
                else:
                    fitted_img = img

                new_img = Image.new("RGB", (new_w, new_h), (255, 255, 255))
                img_x = (new_w - scaled_w) // 2
                img_y = max(0, (available_image_height - scaled_h) // 2)
                new_img.paste(fitted_img, (img_x, img_y))

                draw = ImageDraw.Draw(new_img)
                edge_inset = max(8, int(font_size * 0.25))

                def measure_text(text_value):
                    text_bbox = draw.textbbox((0, 0), text_value, font=font)
                    return text_bbox[2] - text_bbox[0], text_bbox[3] - text_bbox[1]

                # 1:1 details layout:
                # Left  = ISO / Shutter / F-stop / Focal Length
                # Right = Time / Camera Model / Date
                intra_sep = " | " if selected_details["Show Divider"].get() else "   "
                left_fields = ["ISO", "Shutter Speed", "F-stop", "Focal Length"]
                right_fields = ["Time", "Camera Model", "Date"]

                left_items = []
                right_items = []
                for field in left_fields:
                    if selected_details[field].get():
                        value = all_details.get(field, "")
                        if field == "ISO":
                            left_items.append(f"ISO: {value}")
                        else:
                            left_items.append(value)
                for field in right_fields:
                    if selected_details[field].get():
                        value = all_details.get(field, "")
                        right_items.append(value)

                left_items = [v for v in left_items if v]
                right_items = [v for v in right_items if v]
                left_text = intra_sep.join(left_items)
                right_text = intra_sep.join(right_items)
                center_text = custom_title

                # Reduce font size until left/center/right can coexist in the photo text area.
                min_gap_px = max(12, int(font_size * 0.50))
                max_text_area = max(10, scaled_w - edge_inset * 2)
                while font_size > 10:
                    left_w, left_h = measure_text(left_text) if left_text else (0, 0)
                    center_w, center_h = measure_text(center_text) if center_text else (0, 0)
                    right_w, right_h = measure_text(right_text) if right_text else (0, 0)

                    active_count = sum(1 for t in (left_text, center_text, right_text) if t)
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
                    try:
                        font_path = resource_path(f"resources/fonts/{detail_font_file}")
                        font = ImageFont.truetype(font_path, font_size)
                    except Exception:
                        font = ImageFont.load_default()
                    edge_inset = max(8, int(font_size * 0.25))
                    min_gap_px = max(12, int(font_size * 0.50))
                    max_text_area = max(10, scaled_w - edge_inset * 2)

                left_w, left_h = measure_text(left_text) if left_text else (0, 0)
                center_w, center_h = measure_text(center_text) if center_text else (0, 0)
                right_w, right_h = measure_text(right_text) if right_text else (0, 0)
                row_h = max(left_h, center_h, right_h, text_height)
                y = min(new_h - row_h - bottom_gap, img_y + scaled_h + top_gap)

                if left_text:
                    left_x = img_x + edge_inset
                    print(f"DEBUG: Scheduling 1:1 left text at ({left_x}, {y})")
                    draw_commands.append(("text", left_text, (left_x, y), font))
                if center_text:
                    center_x = img_x + ((scaled_w - center_w) // 2)
                    print(f"DEBUG: Scheduling 1:1 center title at ({center_x}, {y})")
                    draw_commands.append(("text", center_text, (center_x, y), font))
                if right_text:
                    right_x = img_x + scaled_w - edge_inset - right_w
                    print(f"DEBUG: Scheduling 1:1 right text at ({right_x}, {y})")
                    draw_commands.append(("text", right_text, (right_x, y), font))
            elif selected_ratio in ("4:5", "1.91:1"):
                print(f"DEBUG: {selected_ratio} mode - title left, stamps right")
                edge_inset = max(8, int(font_size * 0.25))
                top_gap = max(6, int(font_size * 0.16))
                bottom_gap = max(4, int(font_size * 0.10))
                title_text = custom_title
                stamp_items = [item for item in details_parts if item]
                right_text = divider.join(stamp_items) if stamp_items else ""

                def measure_text(text_value):
                    text_bbox = draw.textbbox((0, 0), text_value, font=font)
                    return text_bbox[2] - text_bbox[0], text_bbox[3] - text_bbox[1]

                while font_size > 10:
                    title_w, title_h = measure_text(title_text) if title_text else (0, 0)
                    right_w, right_h = measure_text(right_text) if right_text else (0, 0)

                    row_h = max(text_height, title_h, right_h)
                    strip_h = row_h + top_gap + bottom_gap
                    avail_h = max(1, new_h - strip_h)

                    scale = min(new_w / w, avail_h / h)
                    scaled_w = max(1, int(round(w * scale)))
                    scaled_h = max(1, int(round(h * scale)))
                    img_x = (new_w - scaled_w) // 2

                    line_left = img_x + edge_inset
                    line_right = img_x + scaled_w - edge_inset
                    title_gap = max(14, int(font_size * 0.55))

                    needed = title_w + right_w
                    if title_text and right_text:
                        needed += title_gap

                    available = max(0, line_right - line_left)
                    if needed <= available:
                        break

                    font_size -= 1
                    try:
                        font_path = resource_path(f"resources/fonts/{detail_font_file}")
                        font = ImageFont.truetype(font_path, font_size)
                    except Exception:
                        font = ImageFont.load_default()
                    edge_inset = max(8, int(font_size * 0.25))
                    top_gap = max(6, int(font_size * 0.16))
                    bottom_gap = max(4, int(font_size * 0.10))

                # Recompute final geometry using settled font size.
                title_w, title_h = measure_text(title_text) if title_text else (0, 0)
                right_w, right_h = measure_text(right_text) if right_text else (0, 0)
                row_h = max(text_height, title_h, right_h)
                strip_h = row_h + top_gap + bottom_gap
                avail_h = max(1, new_h - strip_h)

                scale = min(new_w / w, avail_h / h)
                scaled_w = max(1, int(round(w * scale)))
                scaled_h = max(1, int(round(h * scale)))
                if scaled_w != w or scaled_h != h:
                    fitted_img = img.resize((scaled_w, scaled_h), Image.Resampling.LANCZOS)
                else:
                    fitted_img = img

                new_img = Image.new("RGB", (new_w, new_h), (255, 255, 255))
                img_x = (new_w - scaled_w) // 2
                img_y = max(0, (avail_h - scaled_h) // 2)
                new_img.paste(fitted_img, (img_x, img_y))

                draw = ImageDraw.Draw(new_img)
                line_left = img_x + edge_inset
                line_right = img_x + scaled_w - edge_inset
                y = min(new_h - row_h - bottom_gap, img_y + scaled_h + top_gap)

                if title_text:
                    print(f"DEBUG: Scheduling non-1:1 title at ({line_left}, {y})")
                    draw_commands.append(("text", title_text, (line_left, y), font))

                if right_text:
                    right_x = line_right - right_w
                    print(f"DEBUG: Scheduling non-1:1 right stamps at ({right_x}, {y})")
                    draw_commands.append(("text", right_text, (right_x, y), font))
            elif left_padding > bottom_padding:
                # Horizontal padding is larger: place text on left side, reading upwards
                print(f"DEBUG: More horizontal padding - placing text on left side vertically")
                # Create text image (width x height) then rotate.
                # If rotated text is taller than the image, reduce font size until it fits.
                pad = 8
                max_height = new_h - 20
                attempt = 0
                max_attempts = 6
                max_scale_horiz = int(new_w * 0.4)
                cur_font_size = font_size
                while True:
                    attempt += 1
                    try:
                        tmp_font = ImageFont.truetype(resource_path(f"resources/fonts/{detail_font_file}"), max(10, cur_font_size))
                    except Exception:
                        tmp_font = ImageFont.load_default()

                    # Recompute text bbox for the current font to avoid clipping
                    measure_img = Image.new("RGBA", (10, 10), (255, 255, 255, 0))
                    measure_dd = ImageDraw.Draw(measure_img)
                    try:
                        bbox = measure_dd.textbbox((0, 0), details_text, font=tmp_font)
                    except Exception:
                        # fallback to textsize if textbbox not available
                        w, h = measure_dd.textsize(details_text, font=tmp_font)
                        bbox = (0, 0, w, h)

                    text_w = bbox[2] - bbox[0]
                    text_h = bbox[3] - bbox[1]
                    tmp_draw_img = Image.new("RGBA", (text_w + pad, text_h + pad), (255, 255, 255, 0))
                    tmp_dd = ImageDraw.Draw(tmp_draw_img)
                    # draw at offset to respect bbox origin
                    draw_x = pad // 2 - bbox[0]
                    draw_y = pad // 2 - bbox[1]
                    tmp_dd.text((draw_x, draw_y), details_text, fill="black", font=tmp_font)
                    tmp_rot = tmp_draw_img.rotate(90, expand=True)

                    if tmp_rot.height <= max_height or cur_font_size <= 10 or attempt >= max_attempts:
                        # Accept this size
                        text_img_rotated = tmp_rot
                        font = tmp_font
                        text_img_final = tmp_draw_img
                        break
                    # Reduce font size proportionally and retry
                    scale = (max_height / float(tmp_rot.height))
                    cur_font_size = max(10, int(cur_font_size * scale))
                    cur_font_size = min(cur_font_size, max_scale_horiz)  # Enforce cap

                # Position inside left padding area (centered within left padding)
                left_x = max(5, (left_padding - text_img_rotated.width) // 2)
                left_y = (new_h - text_img_rotated.height) // 2

                print(f"DEBUG: Scheduling rotated text at ({left_x}, {left_y}) size {text_img_rotated.size} after {attempt} attempts")
                draw_commands.append(("image", text_img_rotated, (left_x, left_y), text_img_rotated))
            else:
                # Vertical padding is larger: place text in top-right of the bottom padding
                print(f"DEBUG: More vertical padding - placing text in top-right of bottom padding")
                
                # The original image occupies pixels from offset_y to (offset_y + h)
                # Bottom padding goes from (h + offset_y) to new_h
                offset_y = (new_h - h) // 2  # Top padding
                bottom_padding_top = h + offset_y  # Where bottom padding starts
                
                print(f"DEBUG: offset_y={offset_y}, h={h}, bottom_padding_top={bottom_padding_top}")
                
                # Place text in top-right of bottom padding with small margin
                margin = 15
                x = new_w - text_width - margin  # Right side with margin
                y = bottom_padding_top + margin  # Top of padding with margin
                
                print(f"DEBUG: Scheduling text at ({x}, {y}) - top-right of bottom padding")
                draw_commands.append(("text", details_text, (x, y), font))

        if add_border_var.get():
            border_x = max(1, int(round(new_img.width * (padding_percent.get() / 100.0))))
            border_y = max(1, int(round(new_img.height * (padding_percent.get() / 100.0))))
            bordered_img = Image.new(
                "RGB",
                (new_img.width + border_x * 2, new_img.height + border_y * 2),
                (255, 255, 255),
            )
            bordered_img.paste(new_img, (border_x, border_y))
            new_img = bordered_img
            draw = ImageDraw.Draw(new_img)
            offset_x, offset_y = border_x, border_y
        else:
            draw = ImageDraw.Draw(new_img)
            offset_x, offset_y = 0, 0

        for cmd in draw_commands:
            if cmd[0] == "text":
                _, text, (x, y), font_obj = cmd
                draw.text((x + offset_x, y + offset_y), text, fill="black", font=font_obj)
            elif cmd[0] == "image":
                _, img_obj, (x, y), mask = cmd
                new_img.paste(img_obj, (x + offset_x, y + offset_y), mask)

        output_stem = f"{file.stem}{ratio_suffix}"
        
        # Add _Stamped suffix if details were added to the image
        if include_details and details_text:
            output_stem = f"{output_stem}_Stamped"

        if compress_var.get():
            new_img = compress_short_side(new_img)
            output_stem = f"{output_stem}_cmp"

        out_path = OUTPUT_DIR / f"{output_stem}{file.suffix}"
        
        # Check if preview is enabled
        if show_preview.get():
            show_preview_window(new_img, out_path, file.name, source_path=file)
        else:
            save_jpeg_with_metadata(new_img, out_path, file)

    if show_preview.get():
        status_label.config(text="Preview completed - check preview windows")
    else:
        status_label.config(text=f"Processed {len(filepaths)} images")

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
    if len(filepaths) < 2:
        messagebox.showwarning("Stitch Error", "Please provide at least 2 images to stitch")
        status_label.config(text="Error: Need at least 2 images")
        return
    
    status_label.config(text="Stitching...")
    root.update_idletasks()
    
    try:
        # Open all images
        images = [Image.open(Path(f)).convert("RGB") for f in filepaths]
        
        # Find the maximum width and resize all to match
        max_width = max(img.width for img in images)
        resized_images = []
        for img in images:
            if img.width != max_width:
                new_height = int(img.height * (max_width / img.width))
                img = img.resize((max_width, new_height), Image.Resampling.LANCZOS)
            resized_images.append(img)
        
        # Calculate total padding space available
        num_gaps = len(resized_images) + 1  # gaps before first, between, and after last image
        
        # Determine available padding space (will be calculated below)
        # First, get total image height without inter-image padding
        images_only_height = sum(img.height for img in resized_images)
        
        _, target_ratio, _ = get_ratio_settings()

        # Calculate what final dimensions should be to maintain the selected ratio.
        if max_width / images_only_height > target_ratio:
            # Too wide, need vertical padding
            final_w = max_width
            final_h = int(max_width / target_ratio)
        else:
            # Too tall, need horizontal padding
            final_w = int(images_only_height * target_ratio)
            final_h = images_only_height
        
        # Calculate total vertical padding available
        total_v_padding = final_h - images_only_height
        padding_per_gap = total_v_padding // num_gaps
        
        # Create final image with inter-image padding
        final_img = Image.new("RGB", (final_w, final_h), (255, 255, 255))
        
        # Calculate horizontal offset for centering (if adding horizontal padding)
        h_offset = (final_w - max_width) // 2
        
        # Paste images with equal padding
        y_offset = padding_per_gap
        for img in resized_images:
            final_img.paste(img, (h_offset, y_offset))
            y_offset += img.height + padding_per_gap

        # Apply optional border in stitch mode as well (same behavior as ratio mode)
        if add_border_var.get():
            border_x = max(1, int(round(final_img.width * (padding_percent.get() / 100.0))))
            border_y = max(1, int(round(final_img.height * (padding_percent.get() / 100.0))))
            bordered_img = Image.new(
                "RGB",
                (final_img.width + border_x * 2, final_img.height + border_y * 2),
                (255, 255, 255),
            )
            bordered_img.paste(final_img, (border_x, border_y))
            final_img = bordered_img

        if compress_var.get():
            final_img = compress_short_side(final_img)

        # Save with timestamp to distinguish from ratio-mode images
        import time
        import re
        
        # Extract the highest number from filenames for naming
        numbers = []
        for fp in filepaths:
            match = re.search(r'(\d+)', Path(fp).stem)
            if match:
                numbers.append(int(match.group(1)))
        
        highest_num = max(numbers) if numbers else 0
        output_name = f"DSC_{highest_num}_Stacked"
        if compress_var.get():
            output_name = f"{output_name}_cmp"
        out_path = OUTPUT_DIR / f"{output_name}.jpg"

        if show_preview.get():
            show_preview_window(final_img, out_path, out_path.name, source_path=filepaths[0])
        else:
            save_jpeg_with_metadata(final_img, out_path, filepaths[0])

        status_label.config(text=tr("status_image_stitched"))
    except Exception as e:
        messagebox.showerror("Stitch Error", f"Error stitching images: {e}")
        status_label.config(text="Error: Stitching failed")

# --- Match NEFs ---
def match_nefs():
    if not require_root_dir():
        return
    status_label.config(text="Matching NEFs...")
    root.update_idletasks()

    jpg_files = {f.stem.lower() for f in WORK_DIR.glob("*.jp*g")}

    deleted = 0
    kept = 0
    if NEF_DIR.exists():
        for nef in NEF_DIR.glob("*.nef"):
            if nef.stem.lower() not in jpg_files:
                nef.unlink()
                deleted += 1
            else:
                kept += 1

    messagebox.showinfo("Match NEFs", f"Deleted {deleted}, kept {kept}")
    status_label.config(text=f"Deleted {deleted} NEFs, kept {kept}")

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
    status_label.config(text="Analyzing local files...")
    root.update_idletasks()
    
    SD_CARD_PATH = Path("F:/DCIM/100NZ502")
    DEST_DIR = WORK_DIR
    NEFS_DEST_DIR = WORK_DIR / "NEFs"
    
    # Ensure NEFs directory exists
    NEFS_DEST_DIR.mkdir(exist_ok=True)
    
    # Check if SD card path exists
    if not SD_CARD_PATH.exists():
        messagebox.showerror("Error", f"SD card path not found: {SD_CARD_PATH}\n\nPlease ensure your SD card is connected and the path is correct.")
        status_label.config(text="SD card not found")
        return
    
    try:
        # Get all JPGs in local directory
        local_jpgs = list(DEST_DIR.glob("*.jpg")) + list(DEST_DIR.glob("*.JPG")) + \
                     list(DEST_DIR.glob("*.jpeg")) + list(DEST_DIR.glob("*.JPEG"))
        
        # If no local JPGs exist, start from scratch
        if not local_jpgs:
            newest_local_jpg_name = None
            status_label.config(text="No local JPGs found - transferring all from SD card...")
        else:
            # Sort by filename to find the newest one
            local_jpgs.sort(key=lambda x: x.name, reverse=True)
            newest_local_jpg = local_jpgs[0]
            newest_local_jpg_name = newest_local_jpg.name
            status_label.config(text=f"Found newest local JPG: {newest_local_jpg_name}")
            root.update_idletasks()
        
        # Get all JPGs and NEFs from SD card
        sd_jpgs = list(SD_CARD_PATH.glob("*.jpg")) + list(SD_CARD_PATH.glob("*.JPG")) + \
                  list(SD_CARD_PATH.glob("*.jpeg")) + list(SD_CARD_PATH.glob("*.JPEG"))
        sd_nefs = list(SD_CARD_PATH.glob("*.nef"))
        
        # Filter JPGs to transfer (only those after the newest local JPG)
        jpgs_to_transfer = []
        if newest_local_jpg_name is None:
            # No local JPGs, transfer all from SD card
            jpgs_to_transfer = sd_jpgs
        else:
            # Only transfer JPGs with filenames greater than newest local JPG
            for jpg in sd_jpgs:
                if jpg.name > newest_local_jpg_name:
                    jpgs_to_transfer.append(jpg)
        
        # Sort for consistent order
        jpgs_to_transfer.sort(key=lambda x: x.name)
        
        if not jpgs_to_transfer:
            messagebox.showinfo("No New Files", f"No JPGs newer than {newest_local_jpg_name} found on SD card.\n\nAll files up to date!")
            status_label.config(text="All files up to date")
            return
        
        # Get the stems (filenames without extension) of JPGs to transfer
        jpg_stems_to_transfer = {jpg.stem for jpg in jpgs_to_transfer}
        
        # Find matching NEFs
        nefs_to_transfer = [nef for nef in sd_nefs if nef.stem in jpg_stems_to_transfer]
        
        # Show transfer summary
        messagebox.showinfo(
            "Transfer Summary",
            f"Ready to transfer:\n\n"
            f"New JPGs: {len(jpgs_to_transfer)}\n"
            f"Matching NEFs: {len(nefs_to_transfer)}\n\n"
            f"From: {newest_local_jpg_name or 'start'}\n"
            f"To: {jpgs_to_transfer[-1].name if jpgs_to_transfer else 'N/A'}"
        )
        
        # Proceed with transfer
        jpg_count = 0
        nef_count = 0
        failed_count = 0
        
        # Transfer JPG files
        status_label.config(text="Transferring JPGs...")
        root.update_idletasks()
        
        for i, jpg_file in enumerate(jpgs_to_transfer, 1):
            try:
                dest_path = DEST_DIR / jpg_file.name
                shutil.copy2(str(jpg_file), dest_path)
                jpg_count += 1
                status_label.config(text=f"Transferring JPGs: {i}/{len(jpgs_to_transfer)}...")
                root.update_idletasks()
            except Exception as e:
                print(f"Error copying {jpg_file.name}: {e}")
                failed_count += 1
        
        # Transfer matching NEF files to NEFs subdirectory
        status_label.config(text=f"Transferred {jpg_count} JPGs - transferring NEFs...")
        root.update_idletasks()
        
        for i, nef_file in enumerate(nefs_to_transfer, 1):
            try:
                dest_path = NEFS_DEST_DIR / nef_file.name
                shutil.copy2(str(nef_file), dest_path)
                nef_count += 1
                status_label.config(text=f"Transferring NEFs: {i}/{len(nefs_to_transfer)}...")
                root.update_idletasks()
            except Exception as e:
                print(f"Error copying {nef_file.name}: {e}")
                failed_count += 1
        
        # Show completion message
        summary = f"Transfer Complete!\n\n"
        summary += f"JPGs transferred: {jpg_count}\n"
        summary += f"NEFs transferred: {nef_count}\n"
        if failed_count > 0:
            summary += f"Failed: {failed_count}\n"
        summary += f"\nFirst file: {jpgs_to_transfer[0].name}\n"
        summary += f"Last file: {jpgs_to_transfer[-1].name}"
        
        messagebox.showinfo("Transfer Complete", summary)
        status_label.config(text=f"Transferred {jpg_count} JPGs and {nef_count} NEFs")
    
    except Exception as e:
        messagebox.showerror("Transfer Error", f"An error occurred during transfer:\n\n{str(e)}")
        status_label.config(text="Transfer failed")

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
window_width = 1680
window_height = 920
x = (screen_width - window_width) // 2
y = (screen_height - window_height) // 2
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
            with open(SETTINGS_FILE, 'r') as f:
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
        except Exception as e:
            print(f"Error loading settings: {e}")

def save_settings():
    """Save settings to JSON file."""
    try:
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
            "padding_percent": padding_percent.get()
        }
        
        with open(SETTINGS_FILE, 'w') as f:
            json.dump(settings, f, indent=2)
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
    if current and apply_root_dir(current):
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
        if address:
            try:
                loc = map_widget.set_address(address)
                if loc:
                    lat = getattr(loc, "latitude", loc[0] if isinstance(loc, tuple) else None)
                    lon = getattr(loc, "longitude", loc[1] if isinstance(loc, tuple) else None)
                    if lat is not None and lon is not None:
                        update_marker(lat, lon)
                else:
                    # Fallback center position
                    pos = map_widget.get_position()
                    update_marker(pos[0], pos[1])
            except Exception as e:
                print(f"Map search geocoding error: {e}")
                try:
                    pos = map_widget.get_position()
                    update_marker(pos[0], pos[1])
                except:
                    pass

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

    def clear_form():
        current_image_path["path"] = None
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
            write_image_metadata(path, values)
            status_label.config(text=tr("status_metadata_saved").format(count=1))
            load_image(path)
        except Exception as e:
            messagebox.showerror("Metadata Error", f"{Path(path).name}: {e}")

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
                            command=lambda: refresh_thumbnails(),
                            font=FONT_NORMAL, bg="#3a3a3a", fg="white",
                            relief="ridge", bd=1, cursor="hand2")
    refresh_btn.pack(side="left", padx=4, pady=4)
    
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

    def clear_selection():
        """Clear explorer selection and reset thumbnail highlight state."""
        nonlocal last_clicked_index
        selected_indices.clear()
        last_clicked_index = None
        for state in thumbnail_states.values():
            state["selected"] = False
            apply_thumbnail_style(state)
        update_selection_label()
        if is_edit_mode() and hasattr(edit_frame, "clear_form"):
            edit_frame.clear_form()
    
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
        file_size = img_path.stat().st_size / (1024 * 1024)
        mod_time = img_path.stat().st_mtime
        date_str = datetime.fromtimestamp(mod_time).strftime("%Y-%m-%d %H:%M")
        
        details = tk.Label(info_frame, text=f"{file_size:.1f} MB ? {date_str}", 
                          font=FONT_SMALL, fg="#888888", bg="#2b2b2b")
        details.pack(anchor="w")
        
        # Lazy load the thumbnail image with faster resampling
        def load_thumbnail():
            try:
                img = Image.open(img_path)
                # Use BILINEAR instead of LANCZOS for faster loading (~2-3x faster)
                img.thumbnail((96, 96), Image.Resampling.BILINEAR)
                photo = ImageTk.PhotoImage(img)
                
                # Update UI from main thread
                def update_ui():
                    img_label.config(image=photo, relief="flat", bd=0, width=96, height=96)
                    img_label.image = photo  # Keep reference
                
                parent.after(0, update_ui)
            except Exception as e:
                def show_error():
                    img_label.config(text="?", fg="#ff6b6b", font=("Arial", 24))
                parent.after(0, show_error)
        
        # Load thumbnails in background threads for parallelism
        thumb_thread = threading.Thread(target=load_thumbnail, daemon=True)
        thumb_thread.start()
        
        state = {
            "selected": False,
            "hovered": False,
            "thumb_frame": thumb_frame,
            "content_frame": content_frame,
            "info_frame": info_frame,
            "filename": filename,
            "details": details,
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
        
        for widget in (thumb_frame, content_frame, info_frame, img_label, filename, details):
            widget.bind("<Enter>", on_enter)
            widget.bind("<Leave>", on_leave)
            widget.bind("<Button-1>", on_click)
    
    def refresh_thumbnails(force_refresh=False):
        """Refresh the thumbnail grid with lazy loading.
        Only rebuilds if force_refresh=True or if the displayed limit increased."""
        nonlocal image_file_paths
        
        try:
            edited_dir = get_edited_dir()
            if not edited_dir:
                return
            edited_dir.mkdir(parents=True, exist_ok=True)
            # Get all image files
            all_images = [f for f in edited_dir.glob("*") if f.suffix.lower() in [".jpg", ".jpeg", ".png", ".bmp"]]
            
            # Sort by the numeric part in the filename (DSC_####) in descending order
            def extract_number(filepath):
                """Extract the numeric part from filenames like DSC_1234.jpg"""
                import re
                match = re.search(r'(\d+)', filepath.stem)
                return int(match.group(1)) if match else 0
            
            all_images = sorted(all_images, key=extract_number, reverse=True)
            
            # Apply limit
            limit = limit_var.get()
            if limit == "All":
                new_image_paths = all_images
            else:
                new_image_paths = all_images[:int(limit)]
            
            # Only rebuild if force_refresh or if we're showing more images than before
            if force_refresh or len(new_image_paths) > len(image_file_paths):
                # Clear existing widgets and selection
                for widget in thumb_container.winfo_children():
                    widget.destroy()
                thumbnail_states.clear()
                clear_selection()
                
                image_file_paths = new_image_paths
                
                # Create thumbnail for each image
                for idx, img_path in enumerate(image_file_paths):
                    create_thumbnail(thumb_container, img_path, idx)
                
                # Update scroll region
                thumb_container.update_idletasks()
                canvas.config(scrollregion=canvas.bbox("all"))
                
                # Setup mousewheel scrolling for new thumbnails
                setup_mousewheel()
            
        except Exception as e:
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
        
        # Get the selected file paths
        selected_files = [str(image_file_paths[i]) for i in sorted(selected_indices)]
        
        # Create fake event with proper format for multiple files
        # Format: {path1} {path2} {path3} for multiple files
        class FakeEvent:
            def __init__(self, filepaths):
                self.data = " ".join([f"{{{fp}}}" for fp in filepaths])
        
        fake_event = FakeEvent(selected_files)
        drop_files(fake_event)
        
        # Keep selection active so the user can quickly reprocess the same set.
        if is_stitch_mode():
            status_label.config(text=tr("status_image_stitched"))
        else:
            status_label.config(text=tr("status_processed_images").format(count=len(selected_files)))
        update_selection_label()
    
    # --- Batch processing buttons ---
    button_frame = tk.Frame(parent, bg="#1a1a1a")
    button_frame.pack(fill="x", padx=8, pady=4)
    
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

    def update_explorer_for_mode(*_args):
        nonlocal last_clicked_index
        if is_edit_mode():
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
            if not process_batch_btn.winfo_manager():
                process_batch_btn.pack(side="left", padx=4)
        update_selection_label()

    mode_var.trace_add("write", update_explorer_for_mode)
    update_explorer_for_mode()
    

    def refresh_explorer_paths():
        edited_dir = get_edited_dir()
        if edited_dir:
            path_label.config(text=f"{tr('explorer_title')}: {edited_dir}")
            refresh_thumbnails(force_refresh=True)
        else:
            path_label.config(text=f"{tr('explorer_title')}: (not set)")
            for widget in thumb_container.winfo_children():
                widget.destroy()
            thumbnail_states.clear()
            clear_selection()

    # Defer first thumbnail scan until after initial UI paint.
    parent.after(1, refresh_explorer_paths)
    path_refreshers.append(refresh_explorer_paths)

    def refresh_explorer_texts():
        open_folder_txt.config(text=tr("explorer_open_folder"))
        refresh_btn.config(text=tr("explorer_refresh"))
        limit_label.config(text=tr("explorer_show_latest"))
        clear_btn.config(text=tr("clear"))
        process_batch_btn.config(text=tr("explorer_process_selected"))
        update_selection_label()
        edited_dir = get_edited_dir()
        if edited_dir:
            path_label.config(text=f"{tr('explorer_title')}: {edited_dir}")
        else:
            path_label.config(text=f"{tr('explorer_title')}: (not set)")

    language_refreshers.append(refresh_explorer_texts)
    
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
            except:
                pass
        self._wheel_widgets = []

        if self.dropdown_window:
            try:
                self.dropdown_window.destroy()
            except:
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
    print(f"DEBUG: Selected font: {selected_detail_font}")

font_var.trace_add("write", on_font_change)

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

# Load settings at startup
load_settings()
if root_dir_var.get().strip():
    apply_root_dir(root_dir_var.get().strip())
else:
    ensure_root_dir(prompt_if_missing=True)
refresh_localized_ui()

# Save settings on exit
def on_exit():
    save_settings()
    root.destroy()

root.protocol("WM_DELETE_WINDOW", on_exit)

root.mainloop()
