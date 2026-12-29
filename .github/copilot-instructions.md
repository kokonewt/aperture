# Aperture - AI Coding Instructions

## Project Overview
**Aperture** is a personal Windows desktop app for a Nikon Z50 II workflow: import RAW files (NEF) from the SD card, develop them (light, colour, crop, detail) without changing the original, frame (white border) and optionally stamp shooting details onto finished photos at Instagram ratios, stitch several photos into one, and edit EXIF shooting info. The camera's JPGs are not imported.

The UI is an HTML/CSS/JS front end in a **pywebview** window (WebView2 on Windows). The design is flat and minimal, following Apple's design principles without copying Apple's look. Python does all file and image work.

Layout, from left to right: **rail** (views) | **library panel** (photo list, resizable and collapsible) | **toolbar** over the **canvas** (the photo being worked on, always central) and the **inspector** (settings for the current mode). The primary action sits at the top right of the toolbar, and the Frame / Stitch / Info switch is centred in it. Develop uses the same layout, with the photo drawn by WebGL.

## Architecture

| File | Role |
|------|------|
| [core.py](../core.py) | All non-UI logic: folders, EXIF read/write, border/stamp/stitch rendering, settings, SD transfer, the RAW list, Recycle Bin. No UI imports, safe to import from tests and scripts. |
| [raw.py](../raw.py) | RAW files: reads the NEF header, decodes to linear 16-bit camera values (`load_half` for the preview, `load_full` for 100% and export), Nikon's lens-correction data, and the edits (`normalize_edits`, saved beside the photo). No look or colour work happens here. |
| [subject.py](../subject.py) | Finds the subject of a photo for masks, with BiRefNet (MIT, 490 MB). |
| [denoise.py](../denoise.py) | AI Denoise: takes the noise out of the sensor data, before demosaicing, with Okeinla (GPL-3.0, 117 MB). Returns full-size pixels in the layout of `raw.load_full`. |
| [models.py](../models.py) | What both models share: download on first use (after asking), ONNX Runtime on the graphics card or, failing that, the processor, and letting go of the memory after five idle minutes. |
| [fetch.py](../fetch.py) | Downloads with a known size and SHA-256, for the models and for updates. |
| [updates.py](../updates.py) | New versions of Aperture: reads `dist/latest.json` on GitHub, fetches the new exe and starts it in place of the running one. |
| [instagram.py](../instagram.py) | Posts the line-up to the owner's Instagram account through Meta's official API, and keeps the keys. The photos travel through the owner's own Cloudinary account. |
| [formats.py](../formats.py) | Print formats (postcard, instant, film, slide, postage, gallery, album): pure Pillow drawing, called by `core.render_ratio_image`. To add one, write `measure` and `paint`, register it in `FORMATS`, and add a `fmt_<name>` icon and `format_<name>` strings. Postcard (designs in `POSTCARDS`), instant and postage (`LOCATED`) also print where the photo was taken. |
| [places.py](../places.py) | Offline nearest-town lookup for photo coordinates, so locations never leave the computer. Reads `resources/places.tsv.gz` (GeoNames, CC BY 4.0; rebuilt with [tools/build_places.py](../tools/build_places.py)). |
| [app.py](../app.py) | pywebview entry point: local media HTTP server, the `Api` class exposed to JS, background tasks, folder/SD watchers, window events. |
| [ui/index.html](../ui/index.html) | App shell: rail, panel, toolbar, canvas, inspector, overlay and toast roots. Loads the scripts below in order. |
| [ui/js/base.js](../ui/js/base.js) | Shared state `S`, the `h()`/`add()`/`fill()` DOM helpers, i18n (`t`, `tn`), constants, `call()` to Python, motion helpers (`navigate()` view transitions, `leave()`). |
| [ui/js/controls.js](../ui/js/controls.js) | Reusable controls: segmented, section, switch/slider/nav rows, reveal and disclosure, ratio picker, dialogs, menus, toasts. |
| [ui/js/print.js](../ui/js/print.js) | Print effects (printer on export, scanner on import, developing photos) and the live sample prints in Settings. |
| [ui/js/lineup.js](../ui/js/lineup.js) | The line-up strip in Staging: picking, drag reordering, undo and "Save in Order". Holds file names only and never moves or deletes photos. |
| [ui/js/post.js](../ui/js/post.js) | The Staging canvas: the line-up as an Instagram-style carousel with push transitions and swiping, with the title and description below. |
| [ui/js/caption.js](../ui/js/caption.js) | Caption formats: text that writes itself into the description, with the camera and lens from the photos (`core.photo_gear`). |
| [ui/js/publish.js](../ui/js/publish.js) | Upload: the title and description, connecting Instagram, and posting by hand without a connection. State is in `POST`. |
| [ui/js/library.js](../ui/js/library.js) | Rail, library panel (tiles, selection, filter, zoom, resizer), list loading and deletion. |
| [ui/js/picker.js](../ui/js/picker.js) | The gallery window (`openPicker`): choose photos out of a long list, grouped by day. To Do uses it. |
| [ui/js/canvas.js](../ui/js/canvas.js) | Toolbar, the canvas stage (morphing frame, cross-fade, compare), live preview, empty-state guides, full-screen viewer. |
| [ui/js/gl.js](../ui/js/gl.js) | The RAW developer: a WebGL2 `Developer` that turns decoded values into the finished picture. Preview, thumbnails, histogram and export all use it, so they match. |
| [ui/js/auto.js](../ui/js/auto.js) | Auto (light) and Auto Level: pure calculations on small renders, no DOM. |
| [ui/js/develop.js](../ui/js/develop.js) | The Develop view: canvas with zoom, crop and white-balance tools, grouped sliders, colour mixer and colour wheel, curve, histogram with clipping warnings, presets, undo, copy/paste and export. State is in `D`. |
| [ui/js/ai.js](../ui/js/ai.js) | Asking for and following a model's download (`haveModel`), and AI Denoise: fetching the clean pixels and its controls. |
| [ui/js/masks.js](../ui/js/masks.js) | Masks in Develop: finding the subject, gradient handles, the brush, and their panel. |
| [ui/js/inspector.js](../ui/js/inspector.js) | Frame / Stitch / Info inspectors and the Staging panel (post and photo details), plus the map sheet. |
| [ui/js/updates.js](../ui/js/updates.js) | The check for a new version at every start, and the Updates section in Settings. State is in `U`. |
| [ui/js/pages.js](../ui/js/pages.js) | Full-width pages (Welcome, Import, Settings) and the first-run tour. |
| [ui/js/main.js](../ui/js/main.js) | Boot, theme and layout, view/mode switching, Python event handlers, keyboard shortcuts, drag and drop. |
| [ui/styles.css](../ui/styles.css) | Flat design system: surface tokens (`--bg`, `--panel`, `--raised*`, `--text*`), accent tokens set by `data-accent`, motion tokens (`--ease-out`, `--t1..3`). |
| [ui/icons.js](../ui/icons.js), [ui/map.js](../ui/map.js) | Inline SVG icons; the small tile map used by the Info tab. |
| [locales/en.json](../locales/en.json), [locales/jp.json](../locales/jp.json) | UI strings. Keys ending `_one` are English singular forms; `{name}` placeholders must match between languages. |

### Folder layout (derived from the user-chosen root)
- `ROOT/100NZ502/NEFs`: RAW files, with Aperture's edits beside them as `<name>.aperture.json`. `ROOT/100NZ502` itself may hold camera JPGs from earlier versions. The flagged photos of the folder are in `aperture-flags.json`, the To Do list in `aperture-todo.json` (`raw.MARK_FILES`).
- `ROOT/Edited`: finished photos from Develop or Lightroom; framed output in `ROOT/Edited/Bordered`; numbered post sets in `ROOT/Edited/Posts/<date>`
- The SD card is found by scanning removable drives for `DCIM/100NZ502`.

The AI models are in `models` and the subjects found for masks are in `subjects`, both beside `settings.json`. They can be deleted: the app gets them again when needed.

The keys for Instagram and Cloudinary are in `instagram.dat` beside `settings.json`, encrypted by Windows for this user (DPAPI). They never go to the page, into `settings.json` or into the log.

Settings live in `%USERPROFILE%/AppData/Local/Aperture/settings.json` (`core.load_settings` / `core.save_settings`, normalized by `core.normalize_settings`). Imported stamp fonts (TTF/OTF) go in the `fonts` folder beside it; resolve any stamp font with `core.font_path()`.

## How Python and JS talk
- JS calls Python through `window.pywebview.api.<method>()` (wrapped as `call()` in `ui/js/base.js`). Every public method of `Api` is exposed, so keep helpers and attributes private (leading underscore).
- Python pushes events to JS with `Api._emit(name, payload)`, which calls `window.Aperture.onEvent`. Events: `task` (progress and completion of printing, importing and posting: kinds `export`, `import`, `publish`), `folders` (a watched folder changed), `sd` (card inserted/removed), `dropped` (files dropped on the window), `model` (progress of an AI model's download), `denoise` (progress of AI Denoise on the photo on screen), `update` (progress of a new version's download).
- Images reach the page as URLs on the local `MediaServer` (`/thumb`, `/view`, `/preview`, `/raw`, `/subject`), never as base64. Develop posts pixels back the same way: `/drawn` (a list thumbnail), `/developed` (a full-size export) and `/subject` (a small copy to find the subject in).
- Long work (export, import, posting) runs through `Api._run_task` on a worker thread; only one task runs at a time and it can be cancelled.

## Critical Patterns
- Use `core.resource_path()` for bundled files so paths work both in dev and in the PyInstaller bundle (`sys._MEIPASS`).
- Open photos with `core.open_image_upright()` so EXIF orientation is applied.
- Save JPEGs with `core.save_jpeg_with_metadata()` so EXIF carries over to output files.
- Output names are fixed: `{stem}{_45|_1191|_169|_11}[_Postcard|_Instant|...][_Stamped][_cmp]{ext}` and `DSC_{num}_Stacked[_cmp].jpg`. The Edited view's "exported" badges depend on them.
- SD import copies NEFs only, in order, and writes to `<name>.part` first, so an interrupted import leaves no half-copied photo and the next one carries on. New means numbered after the newest NEF or JPG on this PC.
- Deleting in Develop takes the NEF, its `.aperture.json` its flag and the camera's JPG of the same shot. Lightroom's files (`.xmp`, `.acr`) are never touched.
- Deleting goes to the Recycle Bin (`core.send_to_recycle_bin`); deleting permanently needs a second confirmation in the UI.
- Metadata editing only supports JPG/JPEG.

## Developing RAW files
- Never write to a NEF. Edits are sparse: only values that differ from the default are stored, and an unedited photo has no `.aperture.json`. Add a new setting to `raw.normalize_edits` and `raw.default_edits`, a shader uniform in `gl.js` and a slider in `developPanel()`.
- `GEOMETRY_KEYS` (crop, angle, turns, ratio) belong to one photo and are never pasted onto others.
- Decoding: Nikon's High Efficiency NEFs go through `ticoraw` (to an in-memory DNG), then `rawpy` rebuilds full colour. Other NEFs go straight to `rawpy`. Both load lazily, so the rest of the app works without them; [tools/install_raw.bat](../tools/install_raw.bat) installs them.
- Render steps in `gl.js`: `linear` once per photo (and when the strength of AI Denoise changes), then per view `detail()` (lens, crop, noise, sharpening; cached until one of them changes) and `finish` (white balance, texture, clarity, dehaze, vignette, tone, colour, mixer, grading, grain; every slider move). `weigh()` sits between them and keeps how much each mask covers each pixel. Clarity and dehaze compare with a blurred copy of the whole photo (`surroundings()`, `around()`), which is drawn only when they are used, so export tiles show no seams.
- The colour mixer is 24 flat keys, `mix_<colour>_<h|s|l>` (`MIX_COLORS` in `gl.js`, `EDIT_RANGES` in `raw.py`). A slider belongs to a group in `DEV_GROUPS`, which gives the group its dot and its reset button.
- Masks (`masks` in the edits, at most 8) add their own values to the global ones inside `finish`. `LOCAL_KEYS` in `gl.js` and `MASK_VALUES` in `raw.py` list them in the same order. Shapes and strokes use the sensor's own coordinates (`toMask`/`fromMask`), so crop, rotation and lens correction don't move them. "Background" is a subject mask turned around.
- A subject mask is stored without its outline; every photo looks up its own (`readyMasks`), so pasting it onto other photos works. An export waits for it and fails with a message rather than leaving it out. A photo without a clear subject skips the mask.
- AI Denoise is one edit, `ai_denoise` (strength in percent, missing = off), and takes the place of `nr_luma` and `nr_color`. Python takes out all the noise once per photo (about 2 s, two photos kept in memory). `linear` in `gl.js` blends that with the original, so the strength changes live and highlights are rebuilt from the recorded values. What is left of the noise only changes brightness.
- The network also drops some very fine detail. `lost` in `gl.js` compares what it removed with the noise the camera makes (`Developer.NOISE`, measured on the owner's photos), and `linear` puts back whatever noise can't explain.
- An export with AI Denoise waits for it and fails with a message rather than leaving it out. On screen, only the photo shown last is worked on (`MediaServer.on_screen`), and the next one is prepared ahead.
- The ordinary noise reduction replaces stray pixels only where their surroundings are flat. Without that condition it smears leaves, hair and other fine texture.
- The model's outline is used as it is: a guided filter that pulled it onto the photo's edges only made it frayed.
- Views drawn from a half-size decode are sharpened slightly more (`Developer.CRISP`), and its red and blue pixels are moved a quarter pixel into place (`linear`). Both were measured against exports shrunk to the same size.
- Grain is computed from the position on the photo, so previews and export tiles agree; shrunk views show less of it, as a shrunk export would.
- `LIGHT_GOAL` in `auto.js` is fitted to the owner's finished photos, so Auto is gentle on purpose. Auto Level measures twice and gives up when the turned photo still looks tilted: a wrong turn is worse than none.
- Flags (`raw.set_flags`, `library.js`) mark photos for a bulk export. Changing the filter deselects photos that drop out of the list. An unreadable flags file is never overwritten.
- Presets hold a look without crop, in `presets.json` beside `settings.json` (older versions drop settings they don't know). Applying one merges it into the photo's edits; pasting replaces them.
- Shrunk previews sample `clean()`, a copy with noise already reduced at the photo's own resolution. Reducing noise after shrinking would blur detail that the export keeps.
- Colours stay linear Rec. 2020 until the tone curve. Don't clip values below zero before noise reduction: that turns dark high-ISO areas magenta.
- TicoRAW is a patented format and `ticoraw` is published as source only. Don't commit its compiled package. The owner knows this and chose to publish the builds, which contain it.

## Performance
Camera JPEGs (~20 MP, 6-7 MB) cost about 70 ms just to entropy-decode, even at reduced scale, so avoid decoding the same file twice:
- Thumbnails are cached on disk in `%LOCALAPPDATA%/Aperture/thumbs` (`MediaServer._thumb_bytes`, pruned at startup).
- Previews render from `core.load_preview_source()`, an in-memory cache of the shrunk source. They are drawn at the size of the screen (`previewPx`), and at `PREVIEW_QUICK` while a slider moves. Settings changes re-render in 20 to 100 ms. `Api.prefetch_previews` warms it for the next and previous photos.
- `core.open_image_upright(path, max_side=...)` decodes JPEGs at 1/2, 1/4 or 1/8 scale. Exports always use full resolution.
- `Api.render_preview` renders one preview at a time, and superseded requests return `{"stale": True}`. Batch exports run on `EXPORT_WORKERS` threads.
- The photo list is virtualized (`renderWindow` in `ui/js/library.js`): only tiles near the viewport exist in the DOM. Don't query `.tile` elements to find photos; use `S.lists`, `S.ui.grid` and `revealPath()`.
- Develop shows the camera's embedded preview at once, swaps in the half-size decode (~0.3 s), and loads the full-size one only when zoomed in. Held arrow keys decode only the photo they stop on, and `Api.prefetch_raws` warms the neighbours.
- An export takes about 2 s per photo. The next photo decodes while the current one is saved, and pixels are uploaded as a `Blob`, which is twice as fast as a typed array.
- Put images into the page after `img.decode()`, inserting the decoded element itself, so large images don't stall the frame that paints them.

## Posting to Instagram
- Instagram's API takes no files. It fetches each photo from a public https address, so `instagram.publish` puts them into the owner's Cloudinary account and always deletes them there, also after a failure or when stopped.
- `_release` is the step that makes a post public. Never repeat it when the answer is unclear: `_release` asks what became of the post instead, because a second try could post twice.
- The API wants JPEG of at most 8 MB, shapes from 4:5 to 1.91:1, a caption of at most 2,200 characters, and a professional account. In a carousel, every photo is cut to the shape of the first. `SHAPES` in `instagram.py` and `POST_RATIOS` in `post.js` must match, so that the preview shows what is posted.
- There is one text per post: the title is its first line.
- A caption format (`caption_formats` in the settings, the chosen one in `caption_format`) may contain `{camera}`, `{lens}`, `#{camera}` and `#{lens}`. What it wrote is kept word for word in `POST.auto`. Only that part is ever replaced; text the user typed, edited or deleted is never touched.
- `gear_names` maps a camera or lens as the EXIF has it (`NIKON Z50_2`) to the owner's spelling (`NikonZ50II`). Without an entry, `core.gear_label` writes it the usual way. Finished photos from older versions have no EXIF: `core.photo_gear` then reads the original with the same number.
- Meta's app dashboard (`PAGES["meta"]`) answers "Page Not Found" to anyone who isn't signed in and registered as a developer, so the connect window sends people to the registration first.
- There are two kinds of access token (`login` in the keys, `HOSTS`): "Unified login" (`graph.facebook.com`, for apps made since autumn 2026, no expiry by default) and "Instagram login" (`graph.instagram.com`, 60 days; `instagram.renew` extends it at a start of the app, at most once a week). `connect` finds out which one it has.
- Never test against a real account: every post is public at once. `HOSTS`, `CLOUDINARY` and `DELIVERY` can point at a local stand-in.

## Running and building
```powershell
pip install pywebview pillow piexif geocoder
tools\install_raw.bat            # RAW support for Develop and its AI tools (rawpy, ticoraw, onnxruntime; needs Rust and Git)
python app.py                    # set APERTURE_DEVTOOLS=1 to open the web inspector
buildApp.bat                     # PyInstaller build from app.spec (bundles ui, locales, fonts, icon), then tools\release.py
python test_details.py <jpg>     # quick EXIF and stamp-font check
```

## Releasing a version
Every version from 6.5 on updates itself, so what is pushed to `main` reaches the people who use Aperture.
1. Raise `APP_VERSION` in `app.py` and describe the version in `release_notes.json` (`en` and `jp`; the app shows these lines).
2. Run `buildApp.bat`. `tools/release.py` names the exe `dist/ApertureV<version>.exe` and writes `dist/latest.json`.
3. Try the exe, then commit and push both files together. GitHub serves the new `latest.json` within about five minutes.

- Never change an exe that is out already: its checksum is in `latest.json`. Fix it in a new version.
- `updates.py` accepts downloads only from this repository (`SOURCES`). Versions already in use keep reading `dist/latest.json` on `main`, so that file has to stay there, with these fields. Its `url` may point at a GitHub release instead of `dist`.
- GitHub takes at most 100 MB per file.

## Conventions
- Single `main` branch; commit directly to it.
- Every new UI string goes in both locale files.
- The UI never says "export". RAW photos are **developed** (Develop), edited photos are **printed** or **stitched** (Edited), and finished photos are **uploaded** (Staging). In the code, Staging is still `exports` and its folder is still `Edited/Bordered`.
- Toolbar buttons keep their size (`flex: none`). When a bar gets narrow, the title is cut first, then texts in a `.txt` span disappear and only the icon stays, so give those buttons a `title`. The library panel gives way before the photo does (`--panel-w-fit`). Check new buttons in both languages at the smallest window, 980 x 660.
- Change colours through the CSS variables in `styles.css` (`--accent` and friends), not inline. Accents are chosen in Settings (`sun`, `coral`, `mint`, `sky`, `violet`, `graphite`; see `core.ACCENTS`).
- Motion: animate only `transform`/`opacity` (and the canvas frame's size), keep durations at or under `--t3` (280ms), ease out, and don't animate repeated keyboard actions. `prefers-reduced-motion` turns motion off globally. The print effects in `print.js` are the one exception to the duration limit: they are decoration, must never block input or work, and stop as soon as the canvas changes (`cancelPrint()`).
- Sliders show their effect while dragging: pass `onScrub` to `sliderRow` and call `scrubSetting()`, which renders with unsaved values; `onCommit` saves on release.
- Slider handles are 4 px wide everywhere (`KNOB` in `develop.js` must match `.slider` in `styles.css`). `editSlider` handles the pointer itself: Shift moves a fifth as far, and the number can be typed, dragged or stepped with the arrow keys.
- Never leave a pane blank: an empty list or empty selection shows a guide with the next step as a button.
- Develop, Edited and Dropped open on their first photo when none is selected (`selectFirstPhoto`); Esc still deselects.
- The photo list collapses with the tab on its edge (`#panel-tab`), the toolbar button or Ctrl+B; while it is hidden, all four arrow keys go one photo at a time.
- Develop shows photos on white by default (`dev_on_white`, key B).
- To Do in Develop is a list the user fills by hand (gallery window, T, or right-click); exporting a photo takes it off. To Do in Edited is something else: photos without an export in the current ratio.
- Use `h()`/`add()`/`fill()` to build DOM; they skip `null`/`false` children. `replaceChildren`/`append` would print them as text.
