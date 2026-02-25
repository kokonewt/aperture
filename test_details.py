#!/usr/bin/env python3
"""Quick test to verify photo details extraction and text rendering."""

import sys
import os
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

# Add current directory to path for imports
sys.path.insert(0, str(Path(__file__).parent))

from app import get_photo_details, resource_path

# Test with a sample image from the working directory
WORK_DIR = Path(r"C:\Users\Koshi\Pictures\Wireless Transmitter Utility\Z50_2 2024920\DCIM\100NZ502")

# Find first JPG file
jpg_files = list(WORK_DIR.glob("*.jpg"))
if not jpg_files:
    jpg_files = list(WORK_DIR.glob("*.JPG"))

if jpg_files:
    test_file = jpg_files[0]
    print(f"Testing with: {test_file.name}")
    
    # Test EXIF extraction
    iso, shutter, focal = get_photo_details(test_file)
    details_text = f"{iso}  {shutter}  {focal}"
    print(f"? Extracted details: {details_text}")
    
    # Test font loading
    font = None
    try:
        font_path = resource_path("resources/fonts/Righteous-Regular.ttf")
        print(f"? Font path: {font_path}")
        print(f"  Exists: {Path(font_path).exists()}")
        font = ImageFont.truetype(font_path, 20)
        print(f"? Successfully loaded TrueType font")
    except Exception as e:
        print(f"? Failed to load font: {e}")
        font = ImageFont.load_default()
        print(f"? Using default font")
    
    # Test text drawing
    try:
        test_img = Image.new("RGB", (400, 300), (255, 255, 255))
        draw = ImageDraw.Draw(test_img)
        bbox = draw.textbbox((0, 0), details_text, font=font)
        text_width = bbox[2] - bbox[0]
        text_height = bbox[3] - bbox[1]
        print(f"? Text dimensions - width: {text_width}, height: {text_height}")
        
        x = (400 - text_width) // 2
        y = 250
        draw.text((x, y), details_text, fill="black", font=font)
        
        # Save test image
        test_output = Path(__file__).parent / "test_details_output.jpg"
        test_img.save(test_output)
        print(f"? Test image saved to: {test_output}")
    except Exception as e:
        print(f"? Error drawing text: {e}")
else:
    print("? No JPG files found in work directory")
