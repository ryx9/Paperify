# AGENT.md

Guide for agents working in the **Paperify** repository.

## Overview

Paperify (`v1.3.1`) is a cross-platform Python + PySide6 (Qt 6) exam and worksheet builder supporting English/Urdu (RTL + Jameel Noori Nastaleeq), inline LaTeX equations, resizable tables, clocks, images, multi-column activities, SQLite library persistence, and A4 PDF export.

- **Current version**: `1.3.1` (authoritative in `Paperify/pyproject.toml` and `Paperify/paperify/__init__.py`)
- **Targets**: Linux (`x86_64`), Windows (`x86_64`), Android (`arm64-v8a`, `armeabi-v7a`, `x86_64`, `x86`)
- **Desktop Python**: `>=3.12` (managed with `uv`)
- **Android Python**: pinned to **`3.11.15`** (must match `cp311` `PySide6==6.10.1` / `shiboken6==6.10.1` wheels)
- **Runtime dependencies**: `matplotlib>=3.10,<4`, `pyside6>=6.10.1`
- **Packaging group**: `pyinstaller>=6.17.0`

## Repository Layout

The Python project lives inside the `Paperify/` subdirectory, not at the git root.

```text
.
├── .github/workflows/build.yml        # CI build & release pipeline (Windows, Linux, 4 Android ABIs)
├── Paperify.exe                       # Legacy root binary — do not modify or remove
├── requirements.txt                   # Legacy root requirements — do not modify or remove
└── Paperify/
    ├── pyproject.toml                 # Package metadata, version, entry point (`paperify = "paperify.app:run"`)
    ├── main.py                        # Android / standalone entrypoint (sets PAPERIFY_ANDROID & LOCK_BRANDING)
    ├── paperify.spec                  # PyInstaller spec (Linux/Windows bundles + exclusions)
    ├── README.md                      # User-facing overview & install instructions
    ├── docs/OUTPUT_AUDIT.md           # Printable output & visual verification checklist
    ├── tools/render_output_audit.py   # Synthetic feature-matrix PDF generator for manual audit
    ├── tests/
    │   ├── test_document.py           # Document rendering, LaTeX, tables, pagination, branding
    │   ├── test_storage.py            # SQLite library & CSV import
    │   └── test_ui.py                 # Qt UI & mobile interaction tests
    ├── packaging/
    │   ├── linux/                     # build-linux-packages.sh, AppRun, paperify.desktop, install/uninstall.sh
    │   ├── windows/paperify.iss       # Inno Setup 6 installer script
    │   └── android/                   # build-android-apk.sh, build-android-wheels.sh
    └── paperify/
        ├── __init__.py                # `__version__`
        ├── __main__.py                # `python -m paperify`
        ├── app.py                     # Main window, dialogs, outline tree, CLI flags (`--version`, `--check`)
        ├── document.py                # HTML/Qt rich-text document builder, RTL, LaTeX, tables, PDF export
        ├── storage.py                 # SQLite persistence (`exams`, `settings`) & CSV import (`content://`-safe)
        ├── equations.py               # MathLive QWebEngineView editor (desktop) + pure-Qt fallback (Android)
        ├── mobile.py                  # Android touch UI helpers, auto-grow editors, MobileExportDialog
        ├── table_editor.py            # `TableQuestionEditor` (resizable, editable Table question widget)
        ├── paper_editor.py            # `PaperEditor` (rich-text body + running headers/footers)
        ├── activity_layout.py         # `ActivityGridCanvas` (1–4 column activity editor)
        ├── layout_editor.py           # `ImageLayout` (image placement & resizing)
        └── assets/
            ├── branding/school_logo.png
            ├── fonts/JameelNooriNastaleeq.ttf, Revue.ttf
            ├── icons/paperify.{ico,png,svg}
            └── mathlive/              # editor.html, mathlive.min.mjs, KaTeX_*.woff2 (excluded on Android)
```

## Common Commands

Run from the repository root unless noted.

### Run the App
```sh
uv run --project Paperify paperify
```

CLI flags handled in `Paperify/paperify/app.py`:
- `--version` / `-V` — print `Paperify <version>` and exit
- `--check` — run `_self_check()` (registers Urdu font, exports a temporary PDF, verifies `%PDF` header)

### Run Tests
```sh
QT_QPA_PLATFORM=offscreen uv run --project Paperify python -m unittest discover -s Paperify/tests
```
For verbose output, append `-v`.

### Visual Output Audit
Per `Paperify/docs/OUTPUT_AUDIT.md`, run from `Paperify/`:
```sh
QT_QPA_PLATFORM=offscreen uv run python tools/render_output_audit.py /tmp/paperify-audit
pdftoppm -png -r 120 /tmp/paperify-audit/feature-matrix.pdf /tmp/paperify-audit/feature
```
Inspect rendered pages visually whenever modifying `document.py`, fonts, pagination, or question models.

### Desktop Build (PyInstaller)
```sh
uv run --project Paperify --group packaging pyinstaller --noconfirm --clean Paperify/paperify.spec
QT_QPA_PLATFORM=offscreen ./dist/Paperify/Paperify --check
```

### Linux Packages
From the repo root (expects `dist/Paperify/Paperify`):
```sh
./Paperify/packaging/linux/build-linux-packages.sh dist
```
Outputs:
- `Paperify-linux-x86_64.AppImage` (requires `appimagetool`)
- `paperify_<ver>_amd64.deb` (requires `dpkg-deb`)
- `paperify-<ver>-1.x86_64.rpm`
- `Paperify-linux-x86_64.tar.gz`

### Windows Installer
Built via PyInstaller + Inno Setup 6 using `Paperify/packaging/windows/paperify.iss` → `Paperify.exe` and `Paperify-windows-x86_64-setup.exe`.

### Android APKs
- `Paperify/packaging/android/build-android-apk.sh` — stages app (excluding `assets/mathlive/`), configures `buildozer` (`buildozer==1.5.0`, `cython==0.29.33`, `packaging==24.1`), SDK API 35, build-tools `35.0.0`, NDK `27.2.12479018` (r27c), JDK 17.
- `Paperify/packaging/android/build-android-wheels.sh` — cross-compiles `PySide6==6.10.1` and `shiboken6==6.10.1` (`cp311`) wheels using LLVM 18 for 32-bit ABIs without prebuilt Qt wheels (`PLAT_NAME=armv7a` → `armeabi-v7a`, `PLAT_NAME=i686` → `x86`). `arm64-v8a` and `x86_64` use prebuilt Qt wheels.

## Architecture & Module Map

- **`app.py`**: Defines `TYPES` (question types), `STYLES` (answer area styles), `blank_exam()`, `SectionDialog`, `SchoolBrandingDialog`, `App`, `_configure_runtime_env()`, `_load_app_icon()`, `_self_check()`, and `run()`. On Android, forces the Qt `Fusion` style and calls `window.showMaximized()`.
- **`document.py`**: Single source of truth for printable rendering:
  - Branding & platform helpers: `FIXED_SCHOOL_NAME`, `is_android()`, `is_branding_locked()`, `bundled_school_logo()`, `register_urdu_font()`, `register_brand_font()`
  - File I/O helpers: `read_file_bytes()`, `write_file_bytes()` (supports Android `content://` URIs)
  - Rendering: `esc()`, `direction()`, `block()`, `clock_png()`, `image_geometry()`, `answer_guide()`, `extract_rich_lines()`, `set_rich_lines()`, `render_inline_latex()`, `choice_grid()`, `activity_grid_html()`, `default_table_data()`, `table_question_html()`, `answer_blocks_html()`, `make_document()`
  - Pagination & export: `keep_questions_together()`, `export_pdf()`
- **`storage.py`**: SQLite database at `~/.local/share/Paperify/paperify.sqlite3` (on Android: `$ANDROID_PRIVATE/paperify.sqlite3` or Qt `AppDataLocation`). Tables: `exams(id, title, data, updated)` and `settings(key, value)`. Also provides `import_csv()` (supports `content://` URIs).
- **`equations.py`**: Desktop uses MathLive in `QWebEngineView` (`assets/mathlive/`); Android falls back to pure-Qt equation input/rendering (`pretty_latex_text`, `render_equation`, `EquationDialog`).
- **`mobile.py`**: Android-only UX layer (`enable_touch_scroll`, `configure_mobile_combo`, `bind_auto_grow_editor`, `fit_mobile_dialog`, `make_mobile_card`, `make_nav_icon`, `sanitize_pdf_filename`, `android_export_dir`, `unique_pdf_path`, `MobileExportDialog`).
- **`table_editor.py`**: `TableQuestionEditor` backing the `Table` question type (resizable rows/columns, editable cell content).
- **`paper_editor.py`**: `PaperEditor` for rich-text paper body and running headers/footers.
- **`activity_layout.py`**: `ActivityGridCanvas` for direct-manipulation 1–4 column activity grids.
- **`layout_editor.py`**: `ImageLayout` for positioning/resizing images inside a question.

### Question Types & Answer Styles (`Paperify/paperify/app.py`)
- **`TYPES` (18)**: `Short/Long Question`, `Multiple choice`, `Fill in the blanks`, `True / False`, `Match Columns`, `Table`, `Words / Sentences`, `Comprehension passage`, `Picture prompt`, `Picture choice`, `Clock`, `Multi-column activity`, `Tracing / handwriting`, `Draw / colour`, `Ordering / sorting`, `Circle / tick`, `Counting`, `Sentence completion`
- **`STYLES` (5)**: `None`, `Lines`, `Four-line English`, `Blank space`, `Box`

## Critical Invariants & Platform Gotchas

1. **Locked school branding**: `FIXED_SCHOOL_NAME = 'DAR-E-ARQAM SCHOOLS'` and `is_branding_locked()` in `document.py` enforce fixed branding when locked (including Android via `PAPERIFY_LOCK_BRANDING=1` in `main.py`). Keep `school_logo.png`, `Revue.ttf`, and `JameelNooriNastaleeq.ttf` bundled across all desktop packages and APKs.
2. **Qt `clicked(bool)` signal trap**: Never connect `QPushButton.clicked` directly to a handler whose first positional argument is a path or value. `clicked` emits `bool`, which caused `v1.3.1`'s Android fix (`expected str, bytes or os.PathLike object, not bool`). Always wrap with a `lambda _checked=False: ...` or accept `checked=False`.
3. **Android PDF export**: `export_pdf()` must write through a seekable local temporary file first before copying out via `write_file_bytes()` so `QPdfWriter` never hangs on Android SAF `content://` streams. `keep_questions_together()` enforces bounded passes and a monotonic deadline (`35` passes / `3.5s` on Android; `120` passes / `15.0s` on desktop).
4. **Android Python version pin**: Keep both `hostpython3` and `python3` in Android packaging pinned to `3.11.15` to match `cp311` `PySide6`/`shiboken6` wheels. Unpinning lets python-for-android pull a newer Python and causes `UnsatisfiedLinkError` at startup.
5. **MathLive / LaTeX split**: `assets/mathlive/` (including `KaTeX_*.woff2`) is bundled on desktop for `QWebEngineView`, and intentionally excluded during Android APK staging. Inline LaTeX across prompts, MCQ options, match columns, words, and comprehension is handled by `render_inline_latex()`.
6. **Linux PyInstaller exclusions**: `Paperify/paperify.spec` intentionally strips host-ABI-coupled `.so` libraries (glibc, Mesa/GPU, Wayland, fontconfig, harfbuzz, glib, GTK, etc.) and unused Qt modules while preserving bundled assets and leaf XCB/NSS libraries. Do not remove exclusions without testing the AppImage/deb across distros.
7. **Known bug — `keep_questions_together()` with RTL section page breaks**: In `Paperify/paperify/document.py`, `page-break-before:always` is placed on the section banner `<table>` rather than block format (line 953). For RTL sections (`dir="rtl"`), the spacer `marks_cell` precedes the `section-` anchor, so `keep_questions_together()` can walk into the next page's banner and push the preceding question onto an orphan page. Be aware when changing pagination or generating multi-language papers with `page_break: True`.

## CI / Release Workflow

`.github/workflows/build.yml` runs on pushes to `main`/`master`, `v*` tags, and `workflow_dispatch`:
- `build` matrix: `windows-latest` and `ubuntu-latest` (unit tests, PyInstaller bundle, platform verification/packaging, artifact upload)
- `build-android` matrix: `arm64-v8a`, `armeabi-v7a`, `x86_64`, `x86` (Python 3.11, JDK 17, NDK r27c, LLVM 18 for 32-bit cross-compile, APK verification & upload)
- `release`: publishes GitHub Release assets and `SHA256SUMS.txt` on version tags

### Release Checklist
1. Bump version in both `Paperify/pyproject.toml` and `Paperify/paperify/__init__.py` (and update `Paperify/README.md` if it pins a version string).
2. Run the full offscreen unit test suite and `tools/render_output_audit.py`.
3. Commit and push to `main`, then create and push tag `vX.Y.Z` to trigger the GitHub Release workflow.
4. Keep changes out of the legacy root `Paperify.exe`, `requirements.txt`, and user SQLite databases.
