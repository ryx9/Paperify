# Paperify

Paperify is an offline desktop test builder. Create tests with sections, reorder questions by dragging them, and export A4 PDFs. Papers save automatically in a local SQLite library at `~/.local/share/Paperify/paperify.sqlite3`. Back up that file to preserve your library. Images are stored inside the database, so moving the original image does not break the test.

## Install and run

Download the package for your system from [GitHub Releases](../../releases) (checksums are provided in `SHA256SUMS.txt`):

### Linux

- **Debian / Ubuntu (`.deb`)**:
  ```sh
  sudo apt install ./paperify_1.1.0_amd64.deb
  ```
- **Fedora / RHEL / openSUSE (`.rpm`)**:
  ```sh
  sudo dnf install ./paperify-1.1.0-1.x86_64.rpm
  ```
- **Portable AppImage** (`Paperify-linux-x86_64.AppImage`):
  ```sh
  chmod +x Paperify-linux-x86_64.AppImage
  ./Paperify-linux-x86_64.AppImage
  ```
- **Tarball installer** (`Paperify-linux-x86_64.tar.gz`) — installs the `paperify` command and adds **Paperify** to your desktop application menu on any distro:
  ```sh
  tar -xzf Paperify-linux-x86_64.tar.gz
  cd Paperify-linux-x86_64
  ./install.sh
  ```
  Pass `sudo ./install.sh --system` to install system-wide under `/opt/paperify`, or `./uninstall.sh` to remove it (preserving your saved papers database).

### Windows

- **Windows Installer (recommended)**: Download and run `Paperify-windows-x86_64-setup.exe` for Start Menu / Desktop shortcuts and clean uninstall support (installs per-user by default, with an option to install for all users).
- **Portable executable**: Download `Paperify.exe` and run it directly without installing.

### From source (Python 3.12+)

Install Python 3.12 and [uv](https://docs.astral.sh/uv/), then from this directory run:

```sh
uv run paperify
```

Or install into a Python environment with `pip install .` (or `uv tool install .`) and run `paperify`.

## Downloads and releases

Every push to `main` builds and verifies Windows (`Paperify-windows-x86_64-setup.exe`, `Paperify.exe`) and Linux (`Paperify-linux-x86_64.AppImage`, `.deb`, `.rpm`, and `.tar.gz`) packages in GitHub Actions. To publish a release, create and push a version tag such as `v1.1.0`; the workflow attaches all platform packages and `SHA256SUMS.txt` to the matching GitHub Release with generated notes.

## Saving and reopening papers

Paperify automatically reopens your last saved paper at startup. Use **File → Recent papers** for the ten most recently saved papers or **File → Open library** to open and delete papers. To edit a saved paper, open it and change its details, sections, or questions; double-click a question to edit it. Completed changes save automatically to the same paper. **Save** (Ctrl+S) also adds or updates a question currently in the editor. When switching papers or closing, an uncommitted editor draft prompts you before it is discarded.

## School branding

Select **School name and logo** in **Paper details** to save your school name and optional logo. Saving applies the branding to the current paper and uses it for new papers. Each paper keeps its own copy, so changing the saved school later does not alter earlier papers. The logo is embedded in the local database and scaled to fit the PDF header. You can override the school name in an individual paper's details; use **School name and logo** to change the saved default or logo.

## Build a test

1. Enter the details on the **Paper details** tab and add a section using **+ Section** in the outline. Use **+ Subsection** (or pick a **Parent section** in the section dialog) to nest sections arbitrarily deep—ideal for combined multi-subject papers (e.g., *Subject → Section → Subsection*). Top-level parent sections or sections marked **Subject / major part banner** render with a shaded subject header and automatically sum marks from their subsections, and can optionally start on a new page. Double-click a section to edit or reparent it.
2. Choose a section or subsection and question type, enter a prompt, and add options, matching columns, or an image where needed. Click **Add question**; double-click a saved question to edit it and click **Update question** to apply changes.
3. Choose lines, four-line English handwriting guides, a blank space, or a drawing box for the answer area. The size controls how many units are printed. Disable **Include answer space** for questions-only output.
4. Drag questions within or between sections/subsections, or drag sections to reorder, nest, or unnest them. Open **Paper editor** to see the saved paper, then export a PDF. The preview refreshes when opened; the PDF adds a running header, page numbers, and pagination.

The equation editor uses bundled MathLive for visual LaTeX editing. It supports fractions, roots, exponents, matrices, functions, symbols, and its built-in virtual maths keyboard. The general-purpose prompts cover fill-in, true/false, picture prompts, sentence completion, handwriting, drawing, counting, ordering, circle/tick activities, words/sentences worksheets, and comprehension passages with sub-questions. Attach a picture to any question. For a clock, enter a time such as `03:30` to print hands, or leave it empty for a blank clock. Text fields accept Urdu and mixed English/Urdu; the interface and PDF use bundled `paperify/assets/fonts/JameelNooriNastaleeq.ttf` for Urdu shaping. Use an Urdu keyboard/input method for entry.

**File → Import CSV** imports files saved by the previous version, including metadata. The old CSV format cannot represent the newer question features, so SQLite is the primary storage. Question editor changes are applied when you click Add, Update, or Save; completed changes save automatically. PDFs contain the question paper, not an answer key.

### Positioning images

In **Question editor**, drop an image file onto the white placement area, or use **Attach image**. Drag the image in either direction within the area below the prompt. Drag its lower-right handle to resize it. **Add question** or **Update question** saves the placement for preview and PDF export. You can also adjust saved images from **Paper editor**.

### Editing the printed paper

Open **Paper editor** and type directly in a heading, question, option, or table cell. Drag selected text to its new insertion point. Double-click an image to select it, then drag, delete, resize, or replace it. **Edit → Select paragraph or table** selects a whole element for moving or copying. Standard cut, paste, undo, and redo shortcuts work in the paper.

The first edit saves a custom version of the current view. The body with answer space and the questions-only body have independent layouts. Later changes in the outline feed the generated layout. Use **Edit → Restore generated layout** to replace the current custom view with that layout. Running headers and footers are shared by both versions. In either, `{page}` and `{pages}` print the current and total page numbers.
