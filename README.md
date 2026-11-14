# SporeMeasure

A small cross-platform desktop application for measuring the size of spores in microscopy pictures.

Load a picture of a calibration slide, draw a line over a known length, and save that as a named
calibration (for example one per objective lens: *200X*, *400X*). Then open your spore pictures,
pick the matching calibration, and draw lines across the spores. Every length is measured in µm and
collected in a table with summary statistics.

## Download and run (no Python required)

Versioned releases contain standalone packages for supported systems:

- **Linux x86-64:** download and make the `.AppImage` executable, then run it. The AppImage is built
  on Ubuntu 22.04.
- **Windows x86-64:** extract the `.zip` and run `SporeMeasure.exe` from the extracted folder.
- **macOS:** open the `.dmg` and drag `SporeMeasure.app` to Applications. Use the artifact whose
  architecture matches your Mac.

Packages include Python and PySide6. They are currently unsigned; Windows SmartScreen or macOS
Gatekeeper may show a first-run warning.

## Run from source

Requires Python 3.10+ (developed on 3.12).

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e .            # installs PySide6 (Qt 6)
sporemeasure                # or: python -m sporemeasure [image.jpg | session.sporemeasure.json]
```

On a minimal install Qt may need a few system libraries
(Debian/Ubuntu: `sudo apt install libxcb-cursor0 libxkbcommon-x11-0`).

## How to use

**1. Calibrate** (once per lens / camera setup)
1. *File → Open image…* and open a picture of your calibration slide (stage micrometer).
2. Press **C** (or the *Calibrate* button). A small dialog opens.
3. Drag a line along a known distance. Zoom in (mouse wheel) first for precision; you can drag the
   end points afterwards to fine-tune. The dialog shows the line length in pixels.
4. Enter the real length in µm and a name such as `400X`, then *Save calibration*.

**2. Measure**
1. Open a spore picture and choose the calibration in the toolbar drop-down. A scale bar appears.
2. Press **M** (*Measure*) and drag across a spore. Repeat for as many spores as you like.
3. Press **S** (*Select*) to click a line, drag its end points, or press Delete to remove it.
   Everything is undoable (Ctrl+Z / Ctrl+Shift+Z).
4. Add a note per line in the table (double-click the *Note* cell). Drag a length label on the image
   to move it. Right-click a row in the measurements table to change its label background color,
   hide the label, change the line color, or delete it. Set the default label background in
   *View → Display settings…*; per-line background overrides can be reset to this default.
5. To group length and width measurements, select two rows and choose *Pair selected as length +
   width…* from the context menu. The table summary then shows the notation range, single or average
   length × width, and average Q for complete pairs.

**3. Save and export**
- *Save session* keeps image link, calibration and lines in a `*.sporemeasure.json` file.
- *Export measurements (CSV)* writes one row per line, including the lengths in px and µm.
- *Export annotated image* writes the picture at its **full original resolution** with lines, labels
  and scale bar drawn in (PNG or JPEG). Right-click the image and enable **Show measurement
  summary**, then drag the summary to position it; it is included in annotated-image exports.
  *Copy annotated image* puts it on the clipboard.

### Controls

| Action | How |
|---|---|
| Zoom | Mouse wheel (under the cursor), Ctrl+= / Ctrl+-, Ctrl+0 fit, Ctrl+1 100% |
| Pan | Drag the background in Select mode, or hold the **middle mouse button** in any mode |
| Tools | **S** select, **M** measure, **C** calibrate, **Esc** cancels a line being drawn |
| Labels / scale bar | **L** / **B** toggle; *View → Display settings…* for more options |
| Line color | Toolbar *Line color*: changes the selected lines, or all lines if none is selected |
| Label font size | Toolbar *Label font* (Auto scales with the image) |

Sizes of lines, labels and the scale bar are in **image pixels** (Auto = scaled to the image
height), so the exported picture looks the same as on screen regardless of zoom or resolution.

### Good to know

- **A calibration only fits images of the same pixel size.** The calibration remembers the size of
  the image it was made on and warns (status bar, and when you select it) if the current image has a
  different resolution, for instance after a camera setting or crop change.
- Lengths are always computed from the *active* calibration. Switch calibration and all lengths
  update; nothing is stored in µm inside a line.
- Calibrations and preferences live in the per-user application config directory. On Linux this
  remains `$XDG_CONFIG_HOME/sporemeasure` (usually `~/.config/sporemeasure`); on Windows and macOS
  it uses Qt's platform-specific application config directory. Back up `calibrations.json` to
  preserve named calibrations.
- Calibration precision depends on the reference line: use the longest clearly visible distance.
  Rule of thumb: a 1 px error on a 400 px line is 0.25 %, on a 40 px line 2.5 %.

## Development

```bash
pip install -e '.[dev]'
pytest                      # runs headless (QT_QPA_PLATFORM=offscreen is set by the tests)
```

### Build packages

The CI release workflow builds on native Linux, Windows, and macOS runners. To build locally on
the current OS, install the packaging extra and run:

```bash
pip install -e '.[packaging]'
pyinstaller --noconfirm --clean packaging/sporemeasure.spec
```

The frozen build is written to `dist/`. Linux AppImage creation and platform release archives are
handled by the CI workflow. To smoke-test a frozen build, launch it with `--smoke-test`.

```
src/sporemeasure/
├── models/      Calibration, Measurement, Session, DisplaySettings (no Qt dependency)
├── storage/     calibration store, settings, session files (atomic JSON writes)
├── util/        scale-bar "nice number" math
├── export/      CSV and annotated-image export
└── ui/
    ├── document.py          the session + undo stack; the only thing that changes data
    ├── canvas.py            zoom/pan view with Select / Measure / Calibrate tools
    ├── items.py             line (with handles), label and scale-bar graphics items
    ├── measurements_panel.py  table + statistics
    ├── dialogs.py           calibrate, manage calibrations, display settings
    └── main_window.py       menus, toolbar, file handling
tests/           unit tests plus end-to-end tests driving the real window with mouse events
```

All geometry is stored in image pixel coordinates; real-world lengths are derived from the active
calibration.
