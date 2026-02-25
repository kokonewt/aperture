import tkinter as tk
from tkinterdnd2 import DND_FILES, TkinterDnD
from tkinter import messagebox
from tkinter import font as tk_font
from PIL import Image, ImageTk, ImageFont
from pathlib import Path
import shutil
import sys
import os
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
title_frame = tk.Frame(root, bg="#1a1a1a", height=60)
title_frame.pack(fill="x", padx=0, pady=0)
title_frame.pack_propagate(False)

title_label = tk.Label(title_frame, text="RATIO MODE", font=("Arial", 16, "bold"), 
                       bg="#1a1a1a", fg="#ffd900")
title_label.pack(pady=8)

# --- Drop Zone ---
drop_frame, drop_label, drop_inner = create_drop_zone(root, "Drag & Drop JPG Files Here", icon=tray_icon)
drop_frame.drop_target_register(DND_FILES)
drop_frame.dnd_bind("<<Drop>>", drop_files)

def update_mode_ui(*a):
    """Update UI colors and labels based on mode."""
    if mode_var.get():  # Stitch mode
        root.config(bg="#2a1a1a")
        title_frame.config(bg="#3a1a1a")
        title_label.config(text="STITCH MODE", bg="#3a1a1a", fg="#ff6b6b")
        drop_label.config(text="Drag & Drop JPG Files Here", bg="#2b1a1a", fg="#e6e6e6")
        drop_frame.config(bg="#2b1a1a", highlightbackground="#6b3a3a")
        drop_inner.config(bg="#2b1a1a")
        # Update icon label background
        for child in drop_inner.winfo_children():
            if isinstance(child, tk.Label) and child.cget("image"):
                child.config(bg="#2b1a1a")
    else:  # Ratio mode
        root.config(bg="#1a1a1a")
        title_frame.config(bg="#1a1a1a")
        title_label.config(text="RATIO MODE", bg="#1a1a1a", fg="#ffd900")
        drop_label.config(text="Drag & Drop JPG Files Here", bg="#2b2b2b", fg="#e6e6e6")
        drop_frame.config(bg="#2b2b2b", highlightbackground="#5a5a5a")
        drop_inner.config(bg="#2b2b2b")
        # Update icon label background
        for child in drop_inner.winfo_children():
            if isinstance(child, tk.Label) and child.cget("image"):
                child.config(bg="#2b2b2b")

mode_var.trace_add("write", update_mode_ui)

# --- Buttons ---
button_row = tk.Frame(root)
button_row.pack(pady=10)

btn_match = modern_button(button_row, "Match NEFs", match_nefs, icon=match_icon)
btn_match.grid(row=0, column=0, padx=8)

btn_move = modern_button(button_row, "Move NEFs", move_nefs, icon=move_icon)
btn_move.grid(row=0, column=1, padx=8)

# --- Ratio Toggle ---
wide_var = tk.BooleanVar(value=False)

ratio_row = tk.Frame(root)
ratio_row.pack(pady=8)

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

# --- Mode Toggle ---
mode_row = tk.Frame(root)
mode_row.pack(pady=6)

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

# --- Status ---
status_label = tk.Label(root, text="Waiting for files...", font=FONT_LARGE)
status_label.pack(pady=10)

root.mainloop()