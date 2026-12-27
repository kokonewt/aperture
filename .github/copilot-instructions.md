# Aperture - AI Coding Instructions

## Project Overview
**Aperture** is a personal Windows desktop app for a Nikon Z50 II workflow: import JPG+NEF pairs from the SD card, frame (white border) and optionally stamp shooting details onto Lightroom exports at Instagram ratios, stitch several photos into one, edit EXIF shooting info, and clean up RAW files whose JPG was culled.

The UI is an HTML/CSS/JS front end in a **pywebview** window (WebView2 on Windows). The design is flat and minimal, following Apple's design principles without copying Apple's look. Python does all file and image work.

Layout, from left to right: **rail** (views) | **library panel** (photo list, resizable and collapsible) | **toolbar** over the **canvas** (the photo being worked on, always central) and the **inspector** (settings for the current mode). The primary action sits at the top right of the toolbar, and the Frame / Stitch / Info switch is centred in it.

## Architecture

| File | Role |
|------|------|
| [core.py](../core.py) | All non-UI logic: folders, EXIF read/write, border/stamp/stitch rendering, settings, SD transfer, RAW matching, Recycle Bin. No UI imports, safe to import from tests and scripts. |
| [formats.py](../formats.py) | Print formats (postcard, instant, film, slide, postage, gallery, album): pure Pillow drawing, called by `core.render_ratio_image`. To add one, write `measure` and `paint`, register it in `FORMATS`, and add a `fmt_<name>` icon and `format_<name>` strings. Postcard (designs in `POSTCARDS`), instant and postage (`LOCATED`) also print where the photo was taken. |
| [places.py](../places.py) | Offline nearest-town lookup for photo coordinates, so locations never leave the computer. Reads `resources/places.tsv.gz` (GeoNames, CC BY 4.0; rebuilt with [tools/build_places.py](../tools/build_places.py)). |
| [app.py](../app.py) | pywebview entry point: local media HTTP server, the `Api` class exposed to JS, background tasks, folder/SD watchers, window events. |
| [ui/index.html](../ui/index.html) | App shell: rail, panel, toolbar, canvas, inspector, overlay and toast roots. Loads the scripts below in order. |
| [ui/js/base.js](../ui/js/base.js) | Shared state `S`, the `h()`/`add()`/`fill()` DOM helpers, i18n (`t`, `tn`), constants, `call()` to Python, motion helpers (`navigate()` view transitions, `leave()`). |
| [ui/js/controls.js](../ui/js/controls.js) | Reusable controls: segmented, section, switch/slider/nav rows, reveal and disclosure, ratio picker, dialogs, menus, toasts. |
| [ui/js/print.js](../ui/js/print.js) | Print effects (printer on export, scanner on import, developing photos) and the live sample prints in Settings. |
| [ui/js/lineup.js](../ui/js/lineup.js) | The line-up strip in Exports: picking, drag reordering, undo and "Save in Order". Holds file names only and never moves or deletes exports. |
| [ui/js/post.js](../ui/js/post.js) | The Exports canvas: the line-up as an Instagram-style carousel with push transitions and swiping. |
| [ui/js/library.js](../ui/js/library.js) | Rail, library panel (tiles, selection, filter, zoom, resizer), list loading and deletion. |
| [ui/js/canvas.js](../ui/js/canvas.js) | Toolbar, the canvas stage (morphing frame, cross-fade, compare), live preview, empty-state guides, full-screen viewer. |
| [ui/js/inspector.js](../ui/js/inspector.js) | Frame / Stitch / Info inspectors and the Captures/Exports details panel, plus the map sheet. |
| [ui/js/pages.js](../ui/js/pages.js) | Full-width pages (Welcome, Import, Settings) and the first-run tour. |
| [ui/js/main.js](../ui/js/main.js) | Boot, theme and layout, view/mode switching, Python event handlers, keyboard shortcuts, drag and drop. |
| [ui/styles.css](../ui/styles.css) | Flat design system: surface tokens (`--bg`, `--panel`, `--raised*`, `--text*`), accent tokens set by `data-accent`, motion tokens (`--ease-out`, `--t1..3`). |
| [ui/icons.js](../ui/icons.js), [ui/map.js](../ui/map.js) | Inline SVG icons; the small tile map used by the Info tab. |
| [locales/en.json](../locales/en.json), [locales/jp.json](../locales/jp.json) | UI strings. Keys ending `_one` are English singular forms; `{name}` placeholders must match between languages. |

### Folder layout (derived from the user-chosen root)
- `ROOT/100NZ502`: camera captures (JPG); RAW files in `ROOT/100NZ502/NEFs`
- `ROOT/Edited`: Lightroom exports; framed output in `ROOT/Edited/Bordered`; numbered post sets in `ROOT/Edited/Posts/<date>`
- The SD card is found by scanning removable drives for `DCIM/100NZ502`.

Settings live in `%USERPROFILE%/AppData/Local/Aperture/settings.json` (`core.load_settings` / `core.save_settings`, normalized by `core.normalize_settings`). Imported stamp fonts (TTF/OTF) go in the `fonts` folder beside it; resolve any stamp font with `core.font_path()`.

## How Python and JS talk
- JS calls Python through `window.pywebview.api.<method>()` (wrapped as `call()` in `ui/js/base.js`). Every public method of `Api` is exposed, so keep helpers and attributes private (leading underscore).
- Python pushes events to JS with `Api._emit(name, payload)`, which calls `window.Aperture.onEvent`. Events: `task` (export/import progress and completion), `folders` (a watched folder changed), `sd` (card inserted/removed), `dropped` (files dropped on the window).
- Images reach the page as URLs on the local `MediaServer` (`/thumb`, `/view`, `/preview`), never as base64.
- Long work (export, import) runs through `Api._run_task` on a worker thread; only one task runs at a time and it can be cancelled.

## Critical Patterns
- Use `core.resource_path()` for bundled files so paths work both in dev and in the PyInstaller bundle (`sys._MEIPASS`).
- Open photos with `core.open_image_upright()` so EXIF orientation is applied.
- Save JPEGs with `core.save_jpeg_with_metadata()` so EXIF carries over to output files.
- Output names are fixed: `{stem}{_45|_1191|_169|_11}[_Postcard|_Instant|...][_Stamped][_cmp]{ext}` and `DSC_{num}_Stacked[_cmp].jpg`. The Edited view's "exported" badges depend on them.
- SD import copies each NEF before its JPG and writes to `<name>.part` first, so an interrupted import never leaves a JPG whose NEF is missing.
- Deleting goes to the Recycle Bin (`core.send_to_recycle_bin`); deleting permanently needs a second confirmation in the UI.
- Metadata editing only supports JPG/JPEG.

## Performance
Camera JPEGs (~20 MP, 6-7 MB) cost about 70 ms just to entropy-decode, even at reduced scale, so avoid decoding the same file twice:
- Thumbnails are cached on disk in `%LOCALAPPDATA%/Aperture/thumbs` (`MediaServer._thumb_bytes`, pruned at startup).
- Previews render from `core.load_preview_source()`, an in-memory cache of the shrunk source. Settings changes re-render in ~10 ms. `Api.prefetch_previews` warms it for the next and previous photos.
- `core.open_image_upright(path, max_side=...)` decodes JPEGs at 1/2, 1/4 or 1/8 scale. Exports always use full resolution.
- `Api.render_preview` renders one preview at a time, and superseded requests return `{"stale": True}`. Batch exports run on `EXPORT_WORKERS` threads.
- The photo list is virtualized (`renderWindow` in `ui/js/library.js`): only tiles near the viewport exist in the DOM. Don't query `.tile` elements to find photos; use `S.lists`, `S.ui.grid` and `revealPath()`.
- Put images into the page after `img.decode()`, inserting the decoded element itself, so large images don't stall the frame that paints them.

## Running and building
```powershell
pip install pywebview pillow piexif geocoder
python app.py                    # set APERTURE_DEVTOOLS=1 to open the web inspector
buildApp.bat                     # PyInstaller build from app.spec (bundles ui, locales, fonts, icon)
python test_details.py <jpg>     # quick EXIF and stamp-font check
```

## Conventions
- Single `main` branch; commit directly to it.
- Every new UI string goes in both locale files.
- Change colours through the CSS variables in `styles.css` (`--accent` and friends), not inline. Accents are chosen in Settings (`sun`, `coral`, `mint`, `sky`, `violet`, `graphite`; see `core.ACCENTS`).
- Motion: animate only `transform`/`opacity` (and the canvas frame's size), keep durations at or under `--t3` (280ms), ease out, and don't animate repeated keyboard actions. `prefers-reduced-motion` turns motion off globally. The print effects in `print.js` are the one exception to the duration limit: they are decoration, must never block input or work, and stop as soon as the canvas changes (`cancelPrint()`).
- Sliders show their effect while dragging: pass `onScrub` to `sliderRow` and call `scrubSetting()`, which renders with unsaved values; `onCommit` saves on release.
- Never leave a pane blank: an empty list or empty selection shows a guide with the next step as a button.
- Use `h()`/`add()`/`fill()` to build DOM; they skip `null`/`false` children. `replaceChildren`/`append` would print them as text.
