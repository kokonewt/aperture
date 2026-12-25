#!/usr/bin/env python3
"""Quick test to verify photo details extraction and text rendering.

Usage: python test_details.py [image-or-folder]
"""

import sys
from pathlib import Path
from PIL import Image, ImageDraw

# Add current directory to path for imports
sys.path.insert(0, str(Path(__file__).parent))

# core holds the image/EXIF logic with no UI, so importing it opens nothing.
import core as app  # noqa: E402

# Default: the camera's working directory
DEFAULT_DIR = Path(r"C:\Users\Koshi\Pictures\Wireless Transmitter Utility\Z50_2 2024920\DCIM\100NZ502")
target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DIR

jpg_files = [target] if target.is_file() else sorted(app.list_files_with_ext(target, app.JPEG_EXTENSIONS))

if jpg_files:
    test_file = jpg_files[0]
    print(f"Testing with: {test_file.name}")

    # Test EXIF extraction
    details = app.get_photo_details(test_file)
    details_text = f"ISO: {details['ISO']}  {details['Shutter Speed']}  {details['F-stop']}  {details['Focal Length']}"
    print(f"[ok] Extracted details: {details_text}")
    for key, value in details.items():
        print(f"     {key}: {value}")

    # Test font loading
    fonts = app.load_available_fonts()
    font_file = app.DEFAULT_DETAIL_FONT if app.DEFAULT_DETAIL_FONT in fonts else (fonts[0] if fonts else app.DEFAULT_DETAIL_FONT)
    font = app.load_detail_font(font_file, 20)
    print(f"[ok] Font {font_file}: {getattr(font, 'path', 'default font')}")

    # Test text drawing
    try:
        test_img = Image.new("RGB", (400, 300), (255, 255, 255))
        draw = ImageDraw.Draw(test_img)
        bbox = draw.textbbox((0, 0), details_text, font=font)
        text_width = bbox[2] - bbox[0]
        text_height = bbox[3] - bbox[1]
        print(f"[ok] Text dimensions - width: {text_width}, height: {text_height}")

        x = (400 - text_width) // 2
        y = 250
        draw.text((x, y), details_text, fill="black", font=font)

        # Save test image
        test_output = Path(__file__).parent / "test_details_output.jpg"
        test_img.save(test_output)
        print(f"[ok] Test image saved to: {test_output}")
    except Exception as e:
        print(f"[fail] Error drawing text: {e}")
else:
    print(f"[fail] No JPG files found in {target}")
