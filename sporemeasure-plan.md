# SporeMeasure – Project Plan

A cross-platform desktop application for measuring the size of spores in microscopy pictures.

---

## 1. Goals and scope

Load a microscopy picture, calibrate pixel size against a known length, then draw any number of measurement lines. The application converts every line to real-world units (µm) and keeps track of all measurements.

### Requirements (from the brief)

| # | Requirement |
|---|-------------|
| R1 | Calibrate by drawing a line over a known length in a picture (typically a calibration-slide image) |
| R2 | Save multiple named calibrations (e.g. 200X and 400X objectives) |
| R3 | Show a scale bar on the picture after calibration |
| R4 | Draw multiple lines; the app measures and tracks all lengths |
| R5 | Optional length label on each drawn line |
| R6 | Configurable line color and label font size |

### Out of scope for v1 (possible later)

- Automatic spore detection / segmentation
- Ellipse or polyline measurements, area measurement
- Batch processing of many images

---

## 2. Technology choices

| Area | Choice | Reason |
|------|--------|--------|
| Language | Python 3.11+ | Fast to develop, easy to maintain |
| GUI toolkit | **PySide6 (Qt 6)** | Mature on Linux, excellent 2D canvas via `QGraphicsView` (zoom, pan, selectable items) |
| Image loading | Qt `QImage` / Pillow | PNG, JPEG, TIFF, BMP; Pillow for EXIF/DPI and odd formats |
| Persistence | JSON files | Human-readable, easy to back up and edit |
| Export | CSV (measurements), PNG (annotated image) | Spreadsheet-friendly and shareable |
| Packaging | Proposed: PyInstaller bundles, with native release formats per OS | Users can run the app without installing Python |
| Testing | `pytest` + `pytest-qt` | Unit tests for math/storage, smoke tests for UI |

> Alternative considered: Tkinter (simpler, but weak zoom/pan and item handling) and a web app (unnecessary for a local desktop tool). Qt is the best fit.

---

## 3. Core concepts and data model

**Calibration**
- `id`, `name` (e.g. "Olympus 400X"), `pixels_per_unit` (px per µm), `unit` (µm default)
- `reference_length` (e.g. 100 µm) and `reference_pixels` (measured line length) – kept so the calibration can be audited
- `image_width`, `image_height` of the calibration image (used to warn if a later image has a different resolution)
- `created` timestamp, optional `notes`

**Measurement**
- `id` (running number), `p1`, `p2` (image pixel coordinates, floats), `length_px`
- `length_unit` is always *derived* from `length_px / pixels_per_unit`, never stored as the source of truth, so changing the calibration updates all measurements
- Optional per-line `color` override and `label_visible` flag

**Session (project) file** – `*.sporemeasure.json`
- Path to the image (relative where possible)
- Active calibration id (plus an embedded copy of the calibration, so the session is self-contained)
- List of measurements
- Display settings (line color, font size, scale bar settings, label visibility)

**Storage locations**
- Calibrations: `~/.config/sporemeasure/calibrations.json`
- App settings: `~/.config/sporemeasure/settings.json`
- Sessions: wherever the user saves them

**Key principle:** all geometry is stored in *image pixel coordinates*, independent of zoom level. Real-world lengths are always computed from the active calibration.

---

## 4. Feature design

### 4.1 Image viewing
- Open image (File → Open, drag-and-drop)
- Zoom (mouse wheel, fit-to-window, 100%), pan (middle mouse / space+drag)
- Status bar: cursor position in pixels and, once calibrated, in µm

### 4.2 Calibration (R1, R2)
1. User opens a calibration-slide image and chooses **Calibrate**.
2. User draws a line along a known distance (e.g. between two ruler ticks).
3. A dialog asks for the real length and unit, and a name for the calibration.
4. The app computes `pixels_per_unit` and stores it.
5. **Calibration manager** dialog: list, select, rename, delete, duplicate, and edit notes.
6. Quick-switch dropdown in the toolbar (e.g. "200X", "400X") so the user can load a spore picture and pick the matching calibration.
7. Safeguards:
   - Warn if the image resolution differs from the calibration's image resolution (calibration may not apply, e.g. different camera setting).
   - Warn if the calibration line is very short (<~50 px) since precision will be poor.
   - Allow the calibration line endpoints to be dragged and adjusted before confirming.

### 4.3 Scale bar (R3)
- Overlay a scale bar after calibration
- Automatic "nice" length selection (1, 2, 5, 10, 20, 50, 100 µm …) targeting ~15–25% of image width, or user-set fixed length
- Settings: position (four corners), color, thickness, label text on/off, font size
- Scale bar is drawn in the view and included in the exported image
- Scale bar stays at a constant on-image size relative to the image, not the screen, so it remains correct when zooming

### 4.4 Measurement lines (R4, R5, R6)
- **Measure** tool: click-drag (or click-click) to draw a line
- Endpoints can be dragged afterwards; lines can be selected, moved, deleted
- Undo / redo for add, move, delete
- Measurements panel (table): `#`, length (µm), length (px), optional note; selecting a row highlights the line and vice versa
- Optional label next to each line showing length (global toggle plus per-line toggle), with configurable decimals (default 2)
- **Style settings:** line color (color picker, applies to all or selected lines), line thickness, label font size; labels get an optional contrasting background/outline so they stay readable on busy images
- Lines drawn without a calibration show pixel lengths with a notice; once calibrated, values convert automatically

### 4.5 Statistics (small extra, high value for spore work)
- Summary under the table: count, mean, standard deviation, min, max
- Useful for reporting typical spore dimensions, e.g. length × width ranges

### 4.6 Save / export
- Save/open session file
- Export measurements to CSV (`#`, x1, y1, x2, y2, length_px, length_µm, calibration name)
- Export annotated image as PNG at full original resolution (lines, labels, scale bar burned in)
- Copy annotated image to clipboard

---

## 5. UI layout

```
┌──────────────────────────────────────────────────────────────┐
│ Menu: File  Edit  View  Calibration  Help                    │
│ Toolbar: [Open] [Pan] [Measure] [Calibrate] | Calibration ▾  │
│          Color ■  Font size ▾  [Labels ☑] [Scale bar ☑]      │
├───────────────────────────────────────┬──────────────────────┤
│                                       │ Measurements         │
│                                       │ # | µm  | px         │
│        Image canvas                   │ 1 | 5.2 | 104        │
│        (zoom / pan / lines /          │ 2 | 6.0 | 120        │
│         labels / scale bar)           │ ...                  │
│                                       │ ──────────────────── │
│                                       │ n, mean, SD, min,max │
├───────────────────────────────────────┴──────────────────────┤
│ Status: cursor px | cursor µm | active calibration | zoom    │
└──────────────────────────────────────────────────────────────┘
```

---

## 6. Software architecture

```
sporemeasure/
├── pyproject.toml
├── README.md
├── src/sporemeasure/
│   ├── __main__.py            # entry point
│   ├── app.py                 # QApplication setup
│   ├── models/
│   │   ├── calibration.py     # Calibration dataclass + math
│   │   ├── measurement.py     # Measurement dataclass
│   │   └── session.py         # Session (image, measurements, settings)
│   ├── storage/
│   │   ├── calibration_store.py   # load/save calibrations.json
│   │   ├── settings_store.py
│   │   └── session_io.py          # session JSON read/write
│   ├── ui/
│   │   ├── main_window.py
│   │   ├── canvas.py              # QGraphicsView/Scene: zoom, pan, tools
│   │   ├── items/                 # LineItem, LabelItem, ScaleBarItem
│   │   ├── tools/                 # PanTool, MeasureTool, CalibrateTool
│   │   ├── measurements_panel.py
│   │   ├── calibration_dialog.py
│   │   ├── calibration_manager.py
│   │   └── style_controls.py
│   ├── export/
│   │   ├── csv_export.py
│   │   └── image_export.py        # render scene to full-res PNG
│   └── util/
│       └── scalebar_math.py       # "nice number" selection
└── tests/
```

Design notes:
- **Model/view separation:** models contain no Qt dependencies, so calibration math and storage are easy to unit test.
- Qt signals connect the models to the panel and canvas (change a calibration → all labels update).
- Tools implement a small state machine (idle → drawing → committed), keeping input handling out of the canvas class.

---

## 7. Development phases and milestones

| Phase | Deliverable | Covers |
|-------|-------------|--------|
| **0. Setup** | Repo, `pyproject.toml`, virtualenv, CI (lint + tests), empty main window | – |
| **1. Viewer** | Open image, zoom/pan, status bar with cursor coordinates | – |
| **2. Measure lines** | Draw/edit/delete lines in pixels, measurements table, undo/redo | R4 |
| **3. Calibration** | Calibrate tool, dialog, store/load named calibrations, switcher, manager dialog, µm values everywhere | R1, R2 |
| **4. Scale bar** | Auto/fixed length scale bar with position and color options | R3 |
| **5. Labels and styling** | Length labels (global/per-line), line color, thickness, font size | R5, R6 |
| **6. Persistence and export** | Session save/open, CSV export, annotated PNG export, statistics | – |
| **7. Polish** | Keyboard shortcuts, error handling, resolution-mismatch warnings, HiDPI check, icons | – |
| **8. Packaging** | Build and test standalone Linux, Windows, and macOS releases; publish installation and platform-support instructions | – |

Each phase ends with a usable, testable build. Phases 1–3 give a working measuring tool; later phases add convenience and output.

---

## 8. Testing strategy

**Unit tests**
- Calibration math: known pixel length + known real length → correct `pixels_per_unit`
- Measurement conversion; recalibration updates existing measurements
- Scale bar "nice number" selection across a range of calibrations
- JSON round-trips for calibrations and sessions (including missing/corrupt files)

**UI / integration tests (pytest-qt)**
- Simulate drawing a line and verify the table entry
- Calibrate with a synthetic image containing a drawn ruler of known pixel length

**Manual accuracy validation**
- Image a stage micrometer at 200X and 400X, calibrate on one section, and measure a *different* section of the ruler; the error should be within roughly 1–2%
- Compare results against the microscope camera software, if available

---

## 9. Risks and mitigations

| Risk | Mitigation |
|------|------------|
| Calibration applied to an image with different resolution/crop | Store image size with calibration; warn on mismatch |
| Imprecise endpoint placement | Zoom support, draggable endpoints, optional sub-pixel (float) coordinates, optional "snap to magnified view" loupe in a later version |
| Labels unreadable on busy backgrounds | Label outline/background option |
| Very large TIFFs slow to render | Qt tiled rendering via `QGraphicsView`; load once, avoid re-scaling on each paint |
| User confusion about which calibration is active | Always show active calibration name in toolbar and status bar |
| Lost work | Autosave of the session to a temp file; prompt on close with unsaved changes |

---

## 10. Decisions

| Question | Decision |
|----------|----------|
| Language / toolkit | Python 3.11+ with PySide6 (as proposed) |
| Units | µm only (no mm/nm for v1) |
| Image format | JPEG (support TIFF/PNG loading as a bonus, but JPEG is the target) |
| Export | CSV only (no Excel/ODS) |
| Measurement types | Straight lines only; length and width are measured as separate lines |
| Distribution | Target Linux, Windows, and macOS; end users should not need Python installed |
| Packaging tool | PyInstaller, built natively on each target OS |
| Release formats | Linux AppImage, Windows portable ZIP, macOS `.app` in a DMG |

Consequences for the plan:
- Units are fixed to µm, so the calibration model can drop the unit selector. Keep the `unit` field only if it is cheap to keep.
- JPEG images mean EXIF metadata can be read for resolution and possibly objective info, which is a nice-to-have for the resolution-mismatch check.
- Packaging is no longer optional or Linux-only. Python and PySide6 must be bundled so a user can install and run the app without a system Python.
- Build separately on Linux, Windows, and macOS; PyInstaller output is not a cross-platform build artifact. Bundle and verify Qt plugins and other runtime dependencies on each OS.
- Replace the Linux-only config path with an OS-appropriate per-user application config location while preserving existing Linux calibration and settings files where possible.
- Choose and document supported OS versions and CPU architectures before release. A reasonable initial target is x86-64 on Linux and Windows, and both Apple Silicon and Intel Macs if build infrastructure permits.
- Code signing/notarization is a release-readiness decision: unsigned packages can be used for initial testing, but Windows SmartScreen and macOS Gatekeeper may warn users. Production distribution should use Windows signing and Apple Developer ID signing/notarization where credentials are available.

## 11. Suggested next step

The core application and CI packaging workflow are implemented. Validate the first native builds
with a tagged release or a manual workflow run, then adjust the supported OS/architecture matrix
based on those results.

---

## 12. Implementation status

Version 1.0.0 implements **Phases 0–7** of the plan and all six requirements (R1–R6). It lives in the
`sporemeasure/` project (see its `README.md`) and is covered by 54 automated tests, including
end-to-end tests that drive the real window with simulated mouse input.

| Phase | Status | Notes |
|-------|--------|-------|
| 0 Setup | Done | `pyproject.toml`, `src/` layout, `pip install -e .` gives a `sporemeasure` command |
| 1 Viewer | Done | Open JPEG/PNG/TIFF/BMP (EXIF orientation honoured), wheel zoom, pan, fit / 100 %, cursor position in px and µm |
| 2 Measure lines | Done | Draw, select, drag end points, delete, undo/redo, table with live selection sync |
| 3 Calibration | Done | Calibrate tool with live pixel length, adjustable end points, named calibrations, toolbar switcher, manager dialog (rename, notes, duplicate, delete) |
| 4 Scale bar | Done | Automatic 1-2-5 length or fixed length; corner, color, thickness, optional text |
| 5 Labels and styling | Done | Global and per-line label toggle, line color (selected or all), label font size, line width, decimals |
| 6 Persistence and export | Done | Session files with relative image path, CSV, full-resolution annotated PNG/JPEG, clipboard copy, statistics |
| 7 Polish | Mostly done | Shortcuts, resolution-mismatch warnings, short-calibration-line warning, unsaved-changes prompt, corrupt-config recovery |
| 8 Packaging | Linux verified; native CI configured | Linux AppImage built and smoke-tested locally; Windows ZIP and macOS DMG await the first hosted runner validation |

Deviations from the plan, kept deliberately small:
- The separate `tools/` package was folded into `canvas.py` (a `Mode` enum with Select, Measure and Calibrate); the graphics items are in one `items.py`.
- Sizes of lines, labels and the scale bar are stored in *image pixels* (0 = automatic, scaled to the image), so exports match the screen at any zoom.
- Each line also has its own note field (editable in the table) and is included in the CSV.

Not done yet (candidates for a next iteration): autosave of unsaved sessions, a magnifier loupe for
placing end points, reading the camera resolution from EXIF to auto-select a calibration, and
toolbar icons. Packaging is implemented but the first hosted native release build remains to be
validated.

---

## 13. Cross-platform packaging plan

The packaging goal is a downloadable application for Linux, Windows, and macOS that starts on a
clean supported computer without Python or a separately installed PySide6. Python remains a
build-time dependency only. Continue to support running from source for development.

### Proposed approach

- Use **PyInstaller** to collect the Python runtime, SporeMeasure modules, PySide6/Qt libraries,
  Qt platform plugins, and other required runtime files. Build a separate package on each target OS;
  do not expect one OS to produce another OS's runnable package.
- Prefer a **one-directory PyInstaller build** as the initial baseline because it is easier to
  diagnose and validate for a Qt application. Wrap it in the platform's familiar distribution
  format rather than optimizing first for a single-file executable.
- Produce a Linux **AppImage**, a Windows **installer** (or portable ZIP if installer scope is
  deferred), and a macOS **`.app` bundled in a DMG**.
- Use CI jobs on native OS runners to build, test, and attach platform-specific artifacts to a
  versioned release. Include architecture in artifact names. Define exact OS/architecture support
  and the oldest supported Linux baseline before implementation.

### Work required

1. **Make application data paths portable.** Replace the hard-coded Linux config-directory
   assumption with Qt's standard per-user application config location (or an equivalent
   OS-aware helper). Preserve the current XDG / `~/.config/sporemeasure` location on Linux and
   provide a one-time migration or fallback so existing calibrations and settings are not lost.
   Keep session files user-selected and portable.
2. **Prepare the app for freezing.** Add a PyInstaller spec/build configuration, explicitly include
   Qt platform plugins and any dynamically discovered resources, and set application name,
   version, and icon metadata. Verify command-line image/session opening still works when frozen.
3. **Create native packages.** Build AppImage on a compatible Linux baseline; build the Windows
   portable ZIP on Windows; create the macOS app and DMG on macOS. Verify image dialogs,
   clipboard access, fonts, and Qt platform plugins on each platform.
4. **Automate release builds.** Add a CI workflow that runs the existing test suite, creates
   platform/architecture artifacts, launches each packaged app in a smoke test, and uploads
   artifacts to a release. Keep signing credentials out of the repository. Add signing and
   macOS notarization when the required certificates and secrets are available.
5. **Update user documentation.** Document supported OS versions and architectures, download and
   installation steps, first-run security prompts, upgrades, and where settings/calibrations are
   stored. Keep the source-install instructions for contributors separate from end-user install
   instructions.

### Acceptance checks

- On a clean machine or VM for every supported OS/architecture, launch the packaged app with no
  system Python and no project dependencies installed.
- Open a supported image and an existing session, make and save a measurement, export results,
  and confirm calibrations/settings persist after closing and reopening the app.
- Confirm launch with an image/session path works, and verify Qt dialogs, clipboard export, and
  application icons/rendering work in the packaged build.
- Confirm packages install/run on the documented minimum OS versions, and publish checksums for
  release downloads.
