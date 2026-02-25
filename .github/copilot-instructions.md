# Aperture - AI Coding Instructions

## Project Overview
**Aperture** is a Windows desktop application for batch-processing camera images (JPGs) with aspect ratio normalization and managing raw Nikon NEF files. Built with Tkinter, it provides a modern dark-themed UI with drag-and-drop support for image processing workflows.

## Architecture

### Single-File Monolith with Clear Functional Layers
The entire application is in [app.py](app.py). Structure (top-to-bottom):
1. **UI Components** (lines 1-140): Custom widgets (`ToggleSwitch`, `modern_button`, `create_drop_zone`)
2. **Image Processing** (lines 190-225): `process_images()` - resizes JPGs to aspect ratios
3. **NEF Management** (lines 227-260): `match_nefs()` and `move_nefs()` - organizes raw files
4. **Window Setup** (lines 262-334): Tkinter root with drop zone, buttons, toggle switch

### Key Hardcoded Paths
- **Working directory**: `C:\Users\Koshi\Pictures\Wireless Transmitter Utility\Z50_2 2024920\DCIM\100NZ502`
- **NEF subdirectory**: `{WORK_DIR}/NEFs` (created if missing)
- **Output directory**: `{WORK_DIR.parent}/Edited/Bordered` (created if missing)

These are intentionally hardcoded in production for this specific camera/folder setup.

## Critical Patterns

### Resource Path Resolution
Use `resource_path()` for all image/font resources:
```python
icon_path = Path(resource_path("resources/icons/tray.png"))
```
This works in both dev mode and PyInstaller bundles (uses `sys._MEIPASS` when frozen).

### Image Processing Logic
Aspect ratio normalization in `process_images()`:
- Default: **4:5 ratio** (portrait Instagram format)
- Wide mode: **1.91:1 ratio** (Instagram stories)
- Algorithm: Adds white letterbox/pillarbox padding (never crops)
- Reads toggle state: `wide_var.get()` (BooleanVar synced to UI toggle)

### Custom Font System
Font initialization is deferred until root window exists. If `CUSTOM_FONT_NAME` font is unavailable:
- Falls back to Arial automatically
- Prints helpful console messages with installation instructions
- Fonts are stored in `resources/fonts/` and loaded at runtime

### Tkinter DnD Integration
Drop zone uses `tkinterdnd2` library:
- `event.data` can be `"{file1} {file2}"` format (curly-braced) or plain paths
- Parser: `files = [f.strip("{}") for f in raw.split("} {")]`
- Triggers `process_images()` directly on drop

### Custom Widget: ToggleSwitch
Animated toggle with rotating icon (`arrow.png`):
- `_animate()` uses `self.after()` for smooth 60fps animation
- Knob rotates 0Åã-360Åã and slides across track
- BooleanVar synchronization via `variable.trace_add()` with fallback to old `trace()` API

## Build & Deployment

### PyInstaller Build (Windows)
Run `buildApp.bat` - executes:
```batch
pyinstaller --noconsole --onefile --icon=icon.ico \
  --add-data "resources/icons;resources/icons" \
  --add-data "resources/fonts;resources/fonts" app.py
```

**Key flags**:
- `--noconsole`: No Windows console window
- `--onefile`: Single .exe (slower startup, easier distribution)
- `--add-data`: Bundles resource folders (icon/font paths must match in code)

**Generated artifacts** in `dist/`:
- `app.exe` - Final executable
- `build/` - Intermediate compilation files (app.spec references)

## Developer Workflows

### Running Locally
```powershell
python app.py  # Requires: tkinter, tkinterdnd2, PIL, sv-ttk (optional)
```

### Testing Image Processing
- Create dummy `resources/icons/` with PNG files (16x16 minimum)
- Use `resources/fonts/Righteous.ttf` if custom font enabled
- Image output goes to `{WORK_DIR.parent}/Edited/Bordered/` (modify hardcoded paths for testing)

### Common Modifications
1. **Change aspect ratios**: Edit line 215 (`target_ratio = 1.91 if use_wide else 4 / 5`)
2. **Add UI buttons**: Duplicate `modern_button()` call pattern
3. **Change folder paths**: Edit `WORK_DIR`, `NEF_DIR`, `OUTPUT_DIR` (lines 184-187)
4. **Customize colors**: Update hex values in `create_drop_zone()`, `ToggleSwitch`, `modern_button()`

## External Dependencies
- **tkinterdnd2**: Drag-and-drop support (Windows-specific)
- **Pillow (PIL)**: Image processing (`Image`, `ImageTk`, `ImageFont`)
- **sv-ttk**: Optional modern dark theme
- **tkinter**: Built-in Python GUI library

No database, API, or network dependencies. All operations are file-system local.

## Error Handling Patterns
- **Missing icons**: `load_icon()` returns `None`, UI renders without icons (graceful degradation)
- **Missing fonts**: Falls back to Arial with console log
- **Missing directories**: `Path.mkdir(exist_ok=True, parents=True)` used throughout
- **File operations**: No try-catch wrapping; errors will raise to user (intentional for debugging)

## Testing Considerations
- Mock hardcoded paths via environment variables if needed for CI/test
- Window-based testing requires Windows display (xvfb or similar for headless)
- Drag-and-drop testing requires actual file system
