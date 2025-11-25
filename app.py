import tkinter as tk
from tkinterdnd2 import DND_FILES, TkinterDnD
from tkinter import messagebox
from PIL import Image
from pathlib import Path
import shutil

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
        target_ratio = 4 / 5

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

    status_label.config(text=f"Processed {len(filepaths)} images ✔")

def drop_files(event):
    raw = event.data
    if raw.startswith("{"):
        files = [f.strip("{}") for f in raw.split("} {")]
    else:
        files = [raw]
    process_images(files)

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

# --- UI Setup ---
root = TkinterDnD.Tk()
root.title("Aperture")
root.geometry("400x300")

label = tk.Label(root, text="Drag & drop JPG files here", relief="groove", width=40, height=5)
label.pack(pady=10)

label.drop_target_register(DND_FILES)
label.dnd_bind('<<Drop>>', drop_files)

btn_match = tk.Button(root, text="Match NEFs", command=match_nefs)
btn_match.pack(pady=5)

btn_move = tk.Button(root, text="Move NEFs", command=move_nefs)
btn_move.pack(pady=5)

status_label = tk.Label(root, text="Waiting for files...")
status_label.pack(pady=10)

root.mainloop()
