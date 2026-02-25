import tkinter as tk
from tkinterdnd2 import DND_FILES, TkinterDnD
from tkinter import messagebox
from tkinter import font as tk_font
from PIL import Image, ImageTk, ImageFont, ImageDraw
from pathlib import Path
import shutil
import sys
import os
from PIL.Image import Exif
try:
    import sv_ttk
except ImportError:
    sv_ttk = None

def resource_path(relative_path):
    """ Get absolute path to resource, works for dev and PyInstaller """
    base_path = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_path, relative_path)

CUSTOM_FONT_NAME = "Righteous"  # Change this to your installed font name, or None for Arial

# Font sizes
FONT_SMALL = ("Arial", 10)
FONT_NORMAL = ("Arial", 11)
FONT_LARGE = ("Arial", 12)

# Available detail fonts
DETAIL_FONTS = []
selected_detail_font = "RobotoCondensed.ttf"

def load_available_fonts():
    """Scan resources/fonts directory for .ttf files."""
    global DETAIL_FONTS
    fonts_dir = Path(resource_path("resources/fonts"))
    if fonts_dir.exists():
        DETAIL_FONTS = sorted([f.name for f in fonts_dir.glob("*.ttf")])
    return DETAIL_FONTS

def init_fonts():
    global FONT_SMALL, FONT_NORMAL, FONT_LARGE
    
    if CUSTOM_FONT_NAME:
        try:
            # Try to use the custom font
            test_font = tk_font.Font(family=CUSTOM_FONT_NAME, size=11)
            FONT_SMALL = tk_font.Font(family=CUSTOM_FONT_NAME, size=10)
            FONT_NORMAL = tk_font.Font(family=CUSTOM_FONT_NAME, size=11)
            FONT_LARGE = tk_font.Font(family=CUSTOM_FONT_NAME, size=12)
            print(f"? Loaded custom font: {CUSTOM_FONT_NAME}")
        except Exception as e:
            print(f"? Font '{CUSTOM_FONT_NAME}' not found or not installed: {e}")
            print(f"  To use a custom font:")
            print(f"  1. Locate your .ttf file (e.g., in ./resources/fonts/)")
            print(f"  2. Right-click it  'Install for all users'")
            print(f"  3. Set CUSTOM_FONT_NAME = '<FontName>' in this file")
            print(f"  Falling back to Arial...")
            FONT_SMALL = ("Arial", 10)
            FONT_NORMAL = ("Arial", 11)
            FONT_LARGE = ("Arial", 12)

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

# --- Hardcoded working directories ---
WORK_DIR = Path(r"C:\Users\Koshi\Pictures\Wireless Transmitter Utility\Z50_2 2024920\DCIM\100NZ502")
NEF_DIR = WORK_DIR / "NEFs"
OUTPUT_DIR = WORK_DIR.parent / "Edited" / "Bordered"   # <-- NEW location
NEF_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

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
        "Camera Model": "N/A"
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
        
        print(f"DEBUG EXIF: Final result (PIL): {details}")
        return details
        
    except Exception as e:
        print(f"Error extracting EXIF: {e}")
        import traceback
        traceback.print_exc()
        return details

# --- Image border processing ---
def process_images(filepaths):
    status_label.config(text="Processing...")
    root.update_idletasks()

    for file in filepaths:
        file = Path(file)

        img = Image.open(file)
        w, h = img.size
        # Respect the UI toggle: use 1.91:1 when wide mode enabled, otherwise 4:5
        try:
            use_wide = wide_var.get()
        except NameError:
            use_wide = False
        target_ratio = 1.91 if use_wide else 4 / 5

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
            all_details = get_photo_details(file)
            
            # Build details_text based on selected options
            details_parts = []
            for detail_name in ["ISO", "Shutter Speed", "F-stop", "Focal Length", "Date", "Time", "Camera Model"]:
                if selected_details[detail_name].get():
                    value = all_details[detail_name]
                    # Only ISO gets a label; others show just the value
                    if detail_name == "ISO":
                        details_parts.append(f"ISO: {value}")
                    else:
                        details_parts.append(value)
            
            # Use divider if enabled
            divider = "  |  " if selected_details["Show Divider"].get() else "   "
            details_text = divider.join(details_parts) if details_parts else ""
            print(f"DEBUG: Details text: {details_text}")
            
            # Add text to image
            draw = ImageDraw.Draw(new_img)
            font = None
            try:
                # Try to use selected detail font
                font_path = resource_path(f"resources/fonts/{selected_detail_font}")
                print(f"DEBUG: Attempting to load font from: {font_path}")
                font = ImageFont.truetype(font_path, 20)
                print(f"DEBUG: Successfully loaded TrueType font")
            except Exception as e:
                print(f"DEBUG: Failed to load TrueType font: {e}")
                print(f"DEBUG: Falling back to default font")
                font = ImageFont.load_default()
            
            # Determine padding dimensions
            h_padding = new_w - w  # Horizontal padding (left + right)
            v_padding = new_h - h  # Vertical padding (top + bottom)
            
            print(f"DEBUG: Image dimensions - original: {w}x{h}, new: {new_w}x{new_h}")
            print(f"DEBUG: Padding - horizontal: {h_padding}, vertical: {v_padding}")
            
            # Calculate font size based on padding
            max_scale_vert = 50
            max_scale_horiz = 100
            if use_wide:
                # Wide mode: padding is vertical, scale font based on vertical padding
                available_space = v_padding // 2
                font_size = max(12, (available_space // 8))  # Use ~12% of padding height
                font_size = min(font_size, max_scale_vert)  # Cap font size to max_scale_vert
                print(f"DEBUG: Wide mode - vertical padding: {v_padding}, font size: {font_size}")
            else:
                # 4:5 mode: padding is horizontal, scale font based on horizontal padding
                available_space = h_padding // 2
                font_size = max(12, (available_space // 4))  # Use ~12% of padding width
                font_size = min(font_size, max_scale_horiz)  # Cap font size to max_scale_horiz
                print(f"DEBUG: 4:5 mode - horizontal padding: {h_padding}, font size: {font_size}")
            
            # Reload font with calculated size
            try:
                font_path = resource_path(f"resources/fonts/{selected_detail_font}")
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

            if left_padding > bottom_padding:
                # Horizontal padding is larger: place text on left side, reading upwards
                print(f"DEBUG: More horizontal padding - placing text on left side vertically")
                # Create text image (width x height) then rotate.
                # If rotated text is taller than the image, reduce font size until it fits.
                pad = 8
                max_height = new_h - 20
                attempt = 0
                max_attempts = 6
                cur_font_size = font_size
                while True:
                    attempt += 1
                    try:
                        tmp_font = ImageFont.truetype(resource_path(f"resources/fonts/{selected_detail_font}"), max(10, cur_font_size))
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

                print(f"DEBUG: Pasting rotated text at ({left_x}, {left_y}) size {text_img_rotated.size} after {attempt} attempts")
                new_img.paste(text_img_rotated, (left_x, left_y), text_img_rotated)
            else:
                # Vertical padding is larger or equal: place text at top-right of bottom padding
                print(f"DEBUG: More vertical padding - placing text at top-right of bottom padding")
                margin = 25
                x = new_w - text_width - margin
                y = h + bottom_padding + margin  # Top of bottom padding area with margin
                print(f"DEBUG: Drawing text at ({x}, {y})")
                draw.text((x, y), details_text, fill="black", font=font)

        out_path = OUTPUT_DIR / file.name
        new_img.save(out_path, "JPEG")

    status_label.config(text=f"Processed {len(filepaths)} images")

def drop_files(event):
    raw = event.data
    if raw.startswith("{"):
        files = [f.strip("{}") for f in raw.split("} {")]
    else:
        files = [raw]
    
    # Route to appropriate handler based on mode
    if mode_var.get():  # Stitch mode
        process_stitch(files)
    else:  # Ratio mode
        process_images(files)

# --- Image stitching ---
def process_stitch(filepaths):
    """Combine multiple images vertically with padding to achieve 4:5 ratio."""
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
        
        # Create a test canvas to calculate required padding
        target_ratio = 4 / 5  # width : height
        
        # Calculate what final dimensions should be to maintain 4:5 ratio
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
        out_path = OUTPUT_DIR / f"DSC_{highest_num}_Stacked.jpg"
        final_img.save(out_path, "JPEG")
        
        status_label.config(text=f"Stitched {len(filepaths)} images successfully")
    except Exception as e:
        messagebox.showerror("Stitch Error", f"Error stitching images: {e}")
        status_label.config(text="Error: Stitching failed")

# --- Match NEFs ---
def match_nefs():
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
    moved = 0
    for nef in WORK_DIR.glob("*.nef"):
        target = NEF_DIR / nef.name
        shutil.move(str(nef), target)
        moved += 1

    messagebox.showinfo("Move NEFs", f"Moved {moved} NEF files to {NEF_DIR}")
    status_label.config(text=f"Moved {moved} NEF files")

# -------------------------
# Window Setup
# -------------------------
root = TkinterDnD.Tk()
root.title("Aperture")
root.geometry("800x620")
root.minsize(750, 580)

# Center the window on the screen
root.update_idletasks()
screen_width = root.winfo_screenwidth()
screen_height = root.winfo_screenheight()
window_width = 800
window_height = 620
x = (screen_width - window_width) // 2
y = (screen_height - window_height) // 2
root.geometry(f"800x620+{x}+{y}")

# Load available fonts early
load_available_fonts()

# Initialize fonts after root window exists
init_fonts()

# Load Icons (after root window exists)
tray_icon = load_icon("tray.png", size=(32,32))
match_icon = load_icon("match.png")
move_icon = load_icon("move.png")

if sv_ttk:
    sv_ttk.set_theme("dark")
root.option_add("*Font", ("Arial", 11))

# Mode variable (False = Ratio, True = Stitch)
mode_var = tk.BooleanVar(value=False)

# --- Title Frame ---
title_frame = tk.Frame(root, bg="#1a1a1a", height=56)
title_frame.pack(fill="x", padx=0, pady=0)
title_frame.pack_propagate(False)

title_label = tk.Label(title_frame, text="RATIO", font=("Arial", 16, "bold"), 
                       bg="#1a1a1a", fg="#ffd900")
title_label.pack(pady=20)

# Add a cog icon button to the top-left corner of the title frame
cog_icon = load_icon("cog.png", size=(24, 24))
cog_button = tk.Button(title_frame, image=cog_icon, bg="#1a1a1a", activebackground="#1a1a1a", 
                        borderwidth=0, highlightthickness=0, command=lambda: open_settings_popup())
cog_button.image = cog_icon  # Keep a reference to avoid garbage collection
cog_button.place(x=16, y=16)

# Define the settings popup
selected_details = {
    "ISO": tk.BooleanVar(value=True),
    "Shutter Speed": tk.BooleanVar(value=True),
    "F-stop": tk.BooleanVar(value=True),
    "Focal Length": tk.BooleanVar(value=True),
    "Date": tk.BooleanVar(value=False),
    "Time": tk.BooleanVar(value=False),
    "Camera Model": tk.BooleanVar(value=False),
    "Divider": tk.BooleanVar(value=False)
}

def open_settings_popup():
    popup = tk.Toplevel(root)
    popup.title("Details Settings")
    popup.geometry("300x500")
    popup.configure(bg="#2b2b2b")

    tk.Label(popup, text="STAMP ELEMENTS:", font=FONT_LARGE, bg="#2b2b2b", fg="#ffd900").pack(pady=10)

    for detail, var in selected_details.items():
        checkbox = tk.Checkbutton(popup, text=detail, variable=var, font=FONT_NORMAL, bg="#2b2b2b", fg="#e6e6e6", 
                                  selectcolor="#444444", activebackground="#2b2b2b", activeforeground="#ffd900")
        checkbox.pack(anchor="w", padx=20, pady=5)

    tk.Button(popup, text="Save", command=popup.destroy, font=FONT_NORMAL, bg="#444444", fg="#e6e6e6", 
              activebackground="#555555", activeforeground="#ffffff").pack(pady=10)

# --- Drop Zone ---
drop_frame, drop_label, drop_inner = create_drop_zone(root, "Drag & Drop JPG Files Here", icon=tray_icon)
drop_frame.drop_target_register(DND_FILES)
drop_frame.dnd_bind("<<Drop>>", drop_files)

def update_mode_ui(*a):
    """Update UI colors and labels based on mode."""
    if mode_var.get():  # Stitch mode
        root.config(bg="#2a1a1a")
        title_frame.config(bg="#3a1a1a")
        title_label.config(text="STITCH", bg="#3a1a1a", fg="#ff6b6b")
        drop_label.config(text="Drag & Drop JPG Files Here", bg="#2b1a1a", fg="#e6e6e6")
        drop_frame.config(bg="#2b1a1a", highlightbackground="#6b3a3a")
        drop_inner.config(bg="#2b1a1a")
        # Update icon label background
        for child in drop_inner.winfo_children():
            if isinstance(child, tk.Label) and child.cget("image"):
                child.config(bg="#2b1a1a")
        # Update toggle frames and buttons backgrounds
        toggles_frame.config(bg="#2a1a1a")
        ratio_row.config(bg="#2a1a1a")
        mode_row.config(bg="#2a1a1a")
        details_row.config(bg="#2a1a1a")
        empty_row.config(bg="#2a1a1a")
    else:  # Ratio mode
        root.config(bg="#1a1a1a")
        title_frame.config(bg="#1a1a1a")
        title_label.config(text="RATIO", bg="#1a1a1a", fg="#ffd900")
        drop_label.config(text="Drag & Drop JPG Files Here", bg="#2b2b2b", fg="#e6e6e6")
        drop_frame.config(bg="#2b2b2b", highlightbackground="#5a5a5a")
        drop_inner.config(bg="#2b2b2b")
        # Update icon label background
        for child in drop_inner.winfo_children():
            if isinstance(child, tk.Label) and child.cget("image"):
                child.config(bg="#2b2b2b")
        # Update toggle frames and buttons backgrounds
        toggles_frame.config(bg="#1a1a1a")
        ratio_row.config(bg="#1a1a1a")
        mode_row.config(bg="#1a1a1a")
        details_row.config(bg="#1a1a1a")
        empty_row.config(bg="#1a1a1a")

mode_var.trace_add("write", update_mode_ui)

# --- Buttons ---
button_row = tk.Frame(root)
button_row.pack(pady=10)

btn_match = modern_button(button_row, "Match NEFs", match_nefs, icon=match_icon)
btn_match.grid(row=0, column=0, padx=8)

btn_move = modern_button(button_row, "Move NEFs", move_nefs, icon=move_icon)
btn_move.grid(row=0, column=1, padx=8)

# --- Declare toggle frames early for update_mode_ui ---
toggles_frame = tk.Frame(root)
ratio_row = tk.Frame(toggles_frame)
mode_row = tk.Frame(toggles_frame)
details_row = tk.Frame(toggles_frame)
empty_row = tk.Frame(toggles_frame)

# --- Toggles Grid (2x2) ---
toggles_frame.pack(pady=8)

# --- Row 1: Ratio Toggle ---
ratio_row.grid(row=0, column=0, padx=12, pady=6)

wide_var = tk.BooleanVar(value=False)

ratio_45 = tk.Label(ratio_row, text="4:5", font=FONT_LARGE)
ratio_45.pack(side="left", padx=6)

toggle = ToggleSwitch(ratio_row, variable=wide_var)
toggle.pack(side="left")

ratio_191 = tk.Label(ratio_row, text="1.91:1", font=FONT_LARGE)
ratio_191.pack(side="left", padx=6)

def update_ratio_colors(*a):
    if wide_var.get():
        ratio_45.config(fg="#888888")
        ratio_191.config(fg="#ffd900")
    else:
        ratio_45.config(fg="#ffd900")
        ratio_191.config(fg="#888888")

wide_var.trace_add("write", update_ratio_colors)
update_ratio_colors()

# --- Row 1: Mode Toggle (Ratio/Stitch) ---
mode_row.grid(row=0, column=1, padx=12, pady=6)

mode_ratio = tk.Label(mode_row, text="Ratio", font=FONT_LARGE)
mode_ratio.pack(side="left", padx=6)

mode_toggle = ToggleSwitch(mode_row, variable=mode_var)
mode_toggle.pack(side="left")

mode_stitch = tk.Label(mode_row, text="Stitch", font=FONT_LARGE)
mode_stitch.pack(side="left", padx=6)

def update_mode_colors(*a):
    if mode_var.get():
        mode_ratio.config(fg="#888888")
        mode_stitch.config(fg="#ff6b6b")
    else:
        mode_ratio.config(fg="#ffd900")
        mode_stitch.config(fg="#888888")

mode_var.trace_add("write", update_mode_colors)
update_mode_colors()

# --- Row 2: Photo Details Toggle ---
details_var = tk.BooleanVar(value=False)

details_row.grid(row=1, column=0, padx=12, pady=6)

details_off = tk.Label(details_row, text="Clean", font=FONT_LARGE)
details_off.pack(side="left", padx=6)

details_toggle = ToggleSwitch(details_row, variable=details_var)
details_toggle.pack(side="left")

details_on = tk.Label(details_row, text="Stamped", font=FONT_LARGE)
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

# Create a styled combobox using ttk if available, else use tk.OptionMenu
font_combo = None
font_menu = None
try:
    from tkinter import ttk
    # Configure ttk.Combobox style for disabled appearance
    style = ttk.Style()
    style.configure("Disabled.TCombobox", 
                   foreground="#888888",
                   fieldbackground="#2b2b2b")
    
    display_value = selected_detail_font.replace(".ttf", "")
    font_var = tk.StringVar(value=display_value)
    font_combo = ttk.Combobox(empty_row, textvariable=font_var, values=font_display_names, 
                               state="disabled", width=20, font=FONT_LARGE, style="Disabled.TCombobox")
    font_combo.pack(side="left", padx=6)
    font_combo.selection_clear()  # Remove blue selection highlight
    
    def on_font_change(*args):
        global selected_detail_font
        display_name = font_var.get()
        selected_detail_font = display_to_full.get(display_name, selected_detail_font)
        print(f"DEBUG: Selected font: {selected_detail_font}")
    
    font_var.trace_add("write", on_font_change)
except ImportError:
    # Fallback to tk.OptionMenu if ttk is not available
    display_value = selected_detail_font.replace(".ttf", "")
    font_var = tk.StringVar(value=display_value)
    font_menu = tk.OptionMenu(empty_row, font_var, *font_display_names, 
                               command=lambda x: globals().__setitem__('selected_detail_font', display_to_full.get(x, selected_detail_font)))
    font_menu.config(font=FONT_LARGE, state="disabled")
    font_menu.pack(side="left", padx=6)

# Update font selector state based on Details toggle
def update_font_selector_state(*a):
    if details_var.get():
        font_label.config(fg="#ffd900")
        if font_combo:
            font_combo.config(state="readonly", style="")  # Use default style when enabled
        if font_menu:
            font_menu.config(state="normal", fg="#e6e6e6")
    else:
        font_label.config(fg="#888888")
        if font_combo:
            font_combo.config(state="disabled", style="Disabled.TCombobox")  # Use disabled style
        if font_menu:
            font_menu.config(state="disabled", fg="#888888")

details_var.trace_add("write", update_font_selector_state)

# Hide/show details and font rows based on mode (keep space in layout)
def update_mode_visibility(*a):
    if mode_var.get():  # Stitch mode - hide children but keep row space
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
status_label = tk.Label(root, text="Waiting for files...", font=FONT_LARGE)
status_label.pack(pady=10)

root.mainloop()