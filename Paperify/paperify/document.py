"""Printable document construction using Qt's Unicode shaping and pagination."""
import base64
import html
import math
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from functools import lru_cache
from PySide6.QtCore import Qt, QPointF, QRectF, QBuffer, QIODevice, QSizeF, QUrl, QMarginsF, QFile
from PySide6.QtGui import (
    QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPolygonF,
    QTextDocument, QPageSize, QPageLayout, QPdfWriter, QFontDatabase, QTextFormat,
    QTextCursor, QAbstractTextDocumentLayout, QFontMetricsF, QFontMetrics,
)

FIXED_SCHOOL_NAME = 'DAR-E-ARQAM SCHOOLS'

TYPE_ALIASES = {
    'MCQ': 'Multiple choice',
    'Picture prompt': 'Short/Long Question',
    'Sentence completion': 'Fill in the blanks',
    'Picture choice': 'Multiple choice',
    'Comprehension passage': 'Comprehension / Sub-questions',
    'Sub-questions (a, b, c…)': 'Comprehension / Sub-questions',
    'Clock': 'Activity / Clocks',
    'Multi-column activity': 'Activity / Clocks',
}


def normalize_question_type(raw_type):
    """Map legacy question type labels onto canonical Paperify types."""
    typ = str(raw_type or 'Short/Long Question').strip()
    return TYPE_ALIASES.get(typ, typ) or 'Short/Long Question'


def is_android():
    """Return True when running on Android (or simulated mobile mode for tests)."""
    return (
        sys.platform == 'android'
        or 'ANDROID_ARGUMENT' in os.environ
        or 'ANDROID_PRIVATE' in os.environ
        or os.environ.get('PAPERIFY_ANDROID') == '1'
    )


def is_branding_locked():
    """School branding (DAR-E-ARQAM SCHOOLS + logo + Revue font) is fixed and unalterable."""
    return True


def read_file_bytes(path):
    """Read local file or Android SAF content:// URI bytes."""
    text = str(path)
    if text.startswith('content://'):
        handle = QFile(text)
        if not handle.open(QIODevice.OpenModeFlag.ReadOnly):
            raise OSError(f'Could not open file: {text}')
        try:
            return bytes(handle.readAll())
        finally:
            handle.close()
    return Path(path).read_bytes()


def write_file_bytes(path, data):
    """Write bytes to a local file atomically or to an Android SAF content:// URI in one shot."""
    text = str(path)
    if text.startswith('content://'):
        handle = QFile(text)
        if not handle.open(QIODevice.OpenModeFlag.WriteOnly | QIODevice.OpenModeFlag.Truncate):
            raise OSError(f'Could not open destination for writing: {text}')
        try:
            written = handle.write(data)
            if written != len(data):
                raise OSError(f'Incomplete write to destination ({written} of {len(data)} bytes)')
            handle.flush()
        finally:
            handle.close()
        return
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix='.paperify_', suffix='.tmp', dir=str(dest.parent))
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
        shutil.move(tmp_name, str(dest))
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise



def esc(value):
    return html.escape(str(value or '')).replace('\n', '<br>')

def direction(text):
    # Follow the first strong character, leaving mixed Urdu/English to Qt's bidi engine.
    for c in str(text or ''):
        if '\u0590' <= c <= '\u08ff': return 'rtl'
        if c.isalpha(): return 'ltr'
    return 'ltr'

def block(text, tag='p'):
    return f'<{tag} dir="{direction(text)}" style="margin-top:4px; margin-bottom:4px">{esc(text)}</{tag}>'

BODY_PT = 10.5
URDU_BODY_PT = 12.5
CAPTION_PT = 9.0
URDU_CAPTION_PT = 11.0

_URDU_RUN_RE = re.compile(
    r'[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]'
    r'(?:[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF'
    r'\u200c\u200d\u0640\s]*'
    r'[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF])?'
)


def _equal_col_widths(count):
    """Return equal percentage widths summing strictly to 100.0."""
    count = max(1, int(count))
    base = round(100.0 / count, 2)
    widths = [base] * count
    widths[-1] = round(100.0 - sum(widths[:-1]), 2)
    return widths


def _qt_text_align(visual_align, cell_dir):
    """Map desired visual alignment to Qt QTextDocument CSS text-align.

    In Qt 6, QTextDocument mirrors left/right alignment inside dir="rtl"
    blocks (text-align:left renders visually right, text-align:right renders
    visually left). Flip when cell_dir == 'rtl' so visual placement matches.
    """
    align = visual_align if visual_align in ('left', 'center', 'right') else 'left'
    if cell_dir == 'rtl':
        if align == 'left':
            return 'right'
        if align == 'right':
            return 'left'
    return align


def _scale_urdu_runs(html_fragment, urdu_pt=URDU_BODY_PT):
    """Wrap contiguous Urdu/Arabic script runs in text nodes for balanced optical size."""
    source = str(html_fragment or '')
    if not source or not any('\u0600' <= ch <= '\u08ff' or '\ufb50' <= ch <= '\ufeff' for ch in source):
        return source
    pt_str = f'{urdu_pt:g}'
    segments = _HTML_TAG_RE.split(source)
    for idx in range(0, len(segments), 2):
        seg = segments[idx]
        if seg and any('\u0600' <= ch <= '\u08ff' or '\ufb50' <= ch <= '\ufeff' for ch in seg):
            segments[idx] = _URDU_RUN_RE.sub(
                lambda m: f'<span style="font-size:{pt_str}pt">{m.group(0)}</span>',
                seg,
            )
    return ''.join(segments)


def _body_font():
    """Return the tuned body QFont keeping bundled Jameel Noori Nastaleeq as family."""
    font = QFont(register_urdu_font())
    font.setPointSizeF(BODY_PT)
    return font


def _bidi_ltr_badge(text):
    """Keep short LTR markers like '1.' or '(a)' intact inside RTL paragraphs."""
    return f'\u200e{text}\u200e'


def clock_png(time):
    size = 360
    c = size / 2.0
    image = QImage(size, size, QImage.Format_ARGB32)
    image.fill(Qt.GlobalColor.white)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    # Outer dial rim
    p.setPen(QPen(QColor('#1b2e42'), 4.0))
    p.setBrush(Qt.GlobalColor.white)
    p.drawEllipse(QRectF(14, 14, size - 28, size - 28))
    # Subtle 12-hour tick marks
    for n in range(12):
        a = math.radians(n * 30 - 90)
        inner_r = 152 if n % 3 == 0 else 157
        outer_r = 165
        p.setPen(QPen(QColor('#2c4359') if n % 3 == 0 else QColor('#738799'), 3.2 if n % 3 == 0 else 1.8,
                      Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QRectF(c + inner_r * math.cos(a), c + inner_r * math.sin(a), 0, 0).topLeft(),
                   QRectF(c + outer_r * math.cos(a), c + outer_r * math.sin(a), 0, 0).topLeft())
    # Crisp numerals
    num_font = QFont('DejaVu Sans', 22)
    num_font.setBold(True)
    p.setFont(num_font)
    p.setPen(QColor('#17222c'))
    for n in range(1, 13):
        a = math.radians(n * 30 - 90)
        p.drawText(QRectF(c - 26 + 124 * math.cos(a), c - 24 + 124 * math.sin(a), 52, 48),
                   Qt.AlignmentFlag.AlignCenter, str(n))
    match = re.fullmatch(r'\s*(\d{1,2}):(\d{2})\s*', time or '')
    if match:
        hour, minute = map(int, match.groups())
        if 1 <= hour <= 12 and minute < 60:
            for angle, length, width in [((hour % 12 + minute / 60) * 30, 80, 7.5), (minute * 6, 114, 4.5)]:
                a = math.radians(angle - 90)
                p.setPen(QPen(QColor('#17222c'), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(round(c), round(c), round(c + length * math.cos(a)), round(c + length * math.sin(a)))
    # Center pivot hub
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor('#17222c'))
    p.drawEllipse(QRectF(c - 6.5, c - 6.5, 13, 13))
    p.end()
    data = QBuffer(); data.open(QIODevice.OpenModeFlag.WriteOnly); image.save(data, 'PNG')
    return bytes(data.data())


@lru_cache(maxsize=64)
def choice_badge_png(label, logical_size=18):
    """Draw a crisp printable circular MCQ bubble (e.g. (A), (B), (C), (D))."""
    scale = 4
    px = int(logical_size * scale)
    image = QImage(px, px, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    stroke = 1.3 * scale
    inset = stroke / 2 + 1.0
    p.setPen(QPen(QColor('#1a3552'), stroke))
    p.setBrush(QColor('#ffffff'))
    p.drawEllipse(QRectF(inset, inset, px - inset * 2, px - inset * 2))
    text = str(label or '').strip()
    font_px = round(px * (0.54 if len(text) <= 1 else 0.42))
    font = QFont('Liberation Sans')
    font.setFamilies(['Liberation Sans', 'Noto Sans', 'DejaVu Sans', 'Arial'])
    font.setPixelSize(max(10, font_px))
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor('#123d6d'))
    # Optical vertical centering (+0.5 logical px nudges cap height cleanly)
    p.drawText(QRectF(0, scale * 0.3, px, px), Qt.AlignmentFlag.AlignCenter, text)
    p.end()
    return image


@lru_cache(maxsize=1)
def register_urdu_font():
    """Register bundled Jameel Noori Nastaleeq for Urdu UI and print output."""
    path = Path(__file__).resolve().parent / 'assets' / 'fonts' / 'JameelNooriNastaleeq.ttf'
    font_id = QFontDatabase.addApplicationFont(str(path))
    families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
    if not families:
        raise RuntimeError('Could not load bundled JameelNooriNastaleeq.ttf')
    return families[0]


@lru_cache(maxsize=1)
def register_brand_font():
    """Register bundled Revue.ttf for the fixed Dar-e-Arqam masthead wordmark."""
    path = Path(__file__).resolve().parent / 'assets' / 'fonts' / 'Revue.ttf'
    if not path.is_file():
        raise RuntimeError(f'Missing bundled brand font: {path}')
    font_id = QFontDatabase.addApplicationFont(str(path))
    families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
    if not families:
        raise RuntimeError('Could not load bundled Revue.ttf')
    return families[0]


@lru_cache(maxsize=1)
def bundled_school_logo():
    """Load the bundled official Dar-e-Arqam school logo."""
    path = Path(__file__).resolve().parent / 'assets' / 'branding' / 'school_logo.png'
    if not path.is_file():
        raise RuntimeError(f'Missing bundled school logo: {path}')
    image = QImage(str(path))
    if image.isNull():
        raise RuntimeError(f'Could not load bundled school logo: {path}')
    return image


IMAGE_PLACEMENT_HEIGHT = 350


def image_geometry(image, width_ratio=.45, x_ratio=0., content_width=680., max_height=230.):
    """Fit a question image within width, height and printed-area budgets."""
    if image.isNull(): return 0., 0., 0.
    width_ratio = max(.1, min(1., float(width_ratio)))
    x_ratio = max(0., min(1., float(x_ratio)))
    # At the default handle setting a square occupies a quarter of the paper
    # width. Wider illustrations can use more width for the same printed area.
    resize = width_ratio / .45
    area_side = content_width * .25 * resize
    scale = min(
        content_width * width_ratio / image.width(),
        min(max_height, content_width * .25 * resize) / image.height(),
        area_side / math.sqrt(image.width() * image.height()),
        resize,
    )
    width = min(content_width * width_ratio, image.width() * scale)
    height = min(max_height, image.height() * scale)
    return width, height, (content_width - width) * x_ratio


def answer_guide(kind, count=1):
    """Draw rules at 3x resolution so printed lines stay razor-sharp."""
    scale = 3
    logical_w = 680
    logical_h = 30 if kind == 'Lines' else 76
    width = logical_w * scale
    height = logical_h * scale
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    if kind == 'Lines':
        pen = QPen(QColor('#647483'), 0.9 * scale)
        painter.setPen(pen)
        y = height - 4 * scale
        painter.drawLine(0, y, width, y)
    else:
        # Spacious four-line English handwriting band: crisp top and baseline,
        # fine dashed midline and light descender guide.
        for index, ly in enumerate((6, 27, 48, 69)):
            y = ly * scale
            pen = QPen(
                QColor('#46647a') if index in (0, 3) else QColor('#9ab0be'),
                (1.15 if index in (0, 3) else 0.7) * scale,
            )
            if index == 1:
                pen.setStyle(Qt.PenStyle.CustomDashLine)
                pen.setDashPattern([6, 4])
            painter.setPen(pen)
            painter.drawLine(0, y, width, y)
    painter.end()
    return image



_INLINE_LATEX_RE = re.compile(
    r'\$\$(.+?)\$\$'
    r'|\\\[(.+?)\\\]'
    r'|\\\((.+?)\\\)'
    r'|(?<!\\)\$(?!\s)((?:[^$\\]|\\.)+?)(?<!\s)\$',
    flags=re.DOTALL,
)
_HTML_TAG_RE = re.compile(r'(<[^>]+>)')
_IMG_WIDTH_RE = re.compile(r'<img\b[^>]*\bwidth=["\']?(\d+(?:\.\d+)?)', flags=re.IGNORECASE)


def _strip_html_tags(fragment):
    text = re.sub(r'<br\s*/?>', '\n', str(fragment or ''), flags=re.IGNORECASE)
    return html.unescape(_HTML_TAG_RE.sub('', text))


def _extract_inline_fragment(block_html):
    """Extract clean inline HTML (text, spans, inline <img>) from a single QTextEdit block."""
    raw = str(block_html or '')
    frag = re.search(r'<!--StartFragment-->(.*?)<!--EndFragment-->', raw, flags=re.DOTALL)
    if frag:
        inner = frag.group(1)
    else:
        body = re.search(r'<body[^>]*>(.*)</body>', raw, flags=re.IGNORECASE | re.DOTALL)
        inner = body.group(1) if body else raw
    inner = inner.strip()
    inner = re.sub(r'^<p(?:\s[^>]*)?>', '', inner, count=1, flags=re.IGNORECASE)
    inner = re.sub(r'</p>\s*$', '', inner, count=1, flags=re.IGNORECASE)
    inner = re.sub(r'^<br\s*/?>$', '', inner.strip(), flags=re.IGNORECASE)
    return inner.strip()


def _block_plain_with_equations(block):
    """Return a block's plain text with inline equation images preserved as $latex$."""
    parts = []
    it = block.begin()
    while not it.atEnd():
        frag = it.fragment()
        if frag.isValid():
            fmt = frag.charFormat()
            if fmt.isImageFormat():
                alt = fmt.toImageFormat().stringProperty(QTextFormat.Property.ImageAltText) or ''
                if alt.startswith('Equation: '):
                    parts.append(f'${alt.removeprefix("Equation: ")}$')
                elif alt:
                    parts.append(f'[{alt}]')
                else:
                    parts.append('[equation]')
            else:
                parts.append(frag.text().replace('\ufffc', '[equation]'))
        it += 1
    return ''.join(parts)


def extract_rich_lines(editor, drop_empty=True):
    """Extract per-line (plain_lines, html_lines) from a QTextEdit without losing inline equations."""
    plain_lines, html_lines = [], []
    block = editor.document().begin()
    while block.isValid():
        plain = _block_plain_with_equations(block)
        cursor = QTextCursor(block)
        cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        line_html = _extract_inline_fragment(cursor.selection().toHtml())
        has_content = bool(plain.strip()) or '<img' in line_html.lower()
        if has_content or not drop_empty:
            plain_lines.append(plain.strip() if drop_empty else plain)
            html_lines.append(line_html if has_content else '')
        block = block.next()
    if not drop_empty:
        while plain_lines and not plain_lines[-1].strip() and '<img' not in html_lines[-1].lower():
            plain_lines.pop()
            html_lines.pop()
    return plain_lines, html_lines


def set_rich_lines(editor, plain_lines, html_lines=None):
    """Restore per-line rich HTML (including inline equation images) into a QTextEdit."""
    plain_lines = list(plain_lines or [])
    html_lines = list(html_lines or [])
    if html_lines and any(str(item or '').strip() for item in html_lines):
        count = max(len(plain_lines), len(html_lines))
        paragraphs = []
        for idx in range(count):
            rich = str(html_lines[idx]) if idx < len(html_lines) else ''
            plain = str(plain_lines[idx]) if idx < len(plain_lines) else ''
            body = rich if (rich.strip() or '<img' in rich.lower()) else esc(plain)
            paragraphs.append(f'<p style="margin:0">{body or "<br />"}</p>')
        editor.setHtml('<html><body>' + ''.join(paragraphs) + '</body></html>')
    else:
        editor.setPlainText('\n'.join(plain_lines))


def render_inline_latex(html_fragment, resources=None):
    """Render inline LaTeX ($...$, $$...$$, \\(...\\), \\[...\\]) inside HTML text nodes to images."""
    source = str(html_fragment or '')
    if '$' not in source and '\\(' not in source and '\\[' not in source:
        return source

    from .equations import render_equation

    def replace_match(match):
        raw = next((grp for grp in match.groups() if grp is not None), '')
        latex = html.unescape(raw).strip()
        if not latex or '$' in latex:
            return match.group(0)
        try:
            formula = render_equation(latex)
        except Exception:
            return match.group(0)
        if formula.isNull():
            return match.group(0)
        scale = min(0.295, 680 / max(1, formula.width()), 210 / max(1, formula.height()))
        width = max(1, round(formula.width() * scale))
        height = max(1, round(formula.height() * scale))
        if resources is not None:
            name = f'inline-eq-{len(resources)}'
            resources.append((name, formula))
            src = name
        else:
            src = image_url(formula)
        return f'<img src="{src}" alt="Equation: {esc(latex)}" width="{width}" height="{height}">'

    segments = _HTML_TAG_RE.split(source)
    for idx in range(0, len(segments), 2):
        seg = segments[idx]
        if seg and ('$' in seg or '\\(' in seg or '\\[' in seg):
            segments[idx] = _INLINE_LATEX_RE.sub(replace_match, seg)
    return ''.join(segments)


def _ensure_choice_badge_resource(label, resources, logical_size=18):
    """Return an image src for a circular MCQ badge, deduplicating inside resources."""
    safe = re.sub(r'[^A-Za-z0-9_-]', '', str(label or '')) or 'x'
    name = f'choice-badge-{safe}'
    if resources is not None:
        if not any(existing == name for existing, _ in resources):
            resources.append((name, choice_badge_png(label, logical_size=logical_size)))
        return name
    return image_url(choice_badge_png(label, logical_size=logical_size))


def choice_grid(options, font, content_width, options_html=None, resources=None, rtl=None, max_cols=None):
    """Pack circular-badged MCQ choices into balanced, RTL-aware rows."""
    metrics = QFontMetricsF(font)
    options = list(options or [])
    options_html = list(options_html or [])
    count = max(len(options), len(options_html))
    badge_size = 18
    badge_slot = badge_size + 7  # circle width + clean gap before text

    try:
        forced_cols = int(max_cols) if max_cols else 0
    except (TypeError, ValueError):
        forced_cols = 0
    if forced_cols not in (1, 2, 4):
        forced_cols = 0

    entries = []
    for index in range(count):
        plain = str(options[index]) if index < len(options) else ''
        rich = str(options_html[index]) if index < len(options_html) else ''
        has_rich = bool(rich) and ('<img' in rich.lower() or bool(_strip_html_tags(rich).strip()))
        if not plain.replace('\ufffc', '').strip() and not has_rich:
            continue
        letter = chr(65 + index) if index < 26 else str(index + 1)
        rendered_html = render_inline_latex(rich if has_rich else esc(plain), resources)
        visible_text = _strip_html_tags(rendered_html)
        text_lines = visible_text.splitlines() or [visible_text]
        # Give Urdu text a slight width headroom because Nastaleeq is scaled up optically.
        width_factor = 1.18 if direction(visible_text) == 'rtl' else 1.0
        text_width = max((metrics.horizontalAdvance(line) * width_factor for line in text_lines), default=0.0)
        img_width = sum(float(w) + 4 for w in _IMG_WIDTH_RE.findall(rendered_html))
        total_width = badge_slot + text_width + img_width
        # Natural column span out of 4 slots, keeping generous padding & gutter.
        if forced_cols:
            span = 4 // forced_cols
        else:
            span = min(4, max(1, math.ceil((total_width + 16) * 4 / max(120, content_width))))
        entries.append((visible_text or plain, letter, rendered_html, span, total_width))

    if not entries:
        return ''

    if rtl is None:
        rtl_count = sum(1 for sample, *_ in entries if direction(sample) == 'rtl')
        rtl_mode = rtl_count > len(entries) / 2
    else:
        rtl_mode = bool(rtl)

    rows = []
    row = []
    used = 0
    for item in entries:
        span = item[3]
        if row and used + span > 4:
            rows.append(row)
            row = []
            used = 0
        row.append(item)
        used += span
    if row:
        rows.append(row)

    parts = ['<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-top:3px; margin-bottom:2px">']
    for r_idx, row in enumerate(rows):
        n = len(row)
        total_span = sum(item[3] for item in row)
        # Map every row onto a 12-track grid so 1, 2, 3, and 4-option rows in
        # the same MCQ table keep independent exact widths in Qt QTextDocument.
        all_single = all(item[3] == 1 for item in row)
        if all_single and n in (1, 2, 3, 4):
            widths = _equal_col_widths(n)
            colspans = [12 // n] * n
        elif n == 1:
            widths = [100.0]
            colspans = [12]
        elif n == 2 and total_span <= 4:
            max_w = max(item[4] for item in row)
            if max_w + 18 <= content_width * 0.5:
                widths = [50.0, 50.0]
                colspans = [6, 6]
            else:
                spare = 4 - total_span
                spans = [item[3] + spare // n + (i < spare % n) for i, item in enumerate(row)]
                colspans = [s * 3 for s in spans]
                widths = [round(s * 25.0, 2) for s in spans]
                widths[-1] = round(100.0 - sum(widths[:-1]), 2)
        else:
            spare = 4 - total_span
            spans = [item[3] + spare // n + (i < spare % n) for i, item in enumerate(row)]
            colspans = [s * 3 for s in spans]
            widths = [round(s * 25.0, 2) for s in spans]
            widths[-1] = round(100.0 - sum(widths[:-1]), 2)

        cells = []
        for (dir_sample, letter, rendered_html, _span, _w), pct, cspan in zip(row, widths, colspans):
            badge_src = _ensure_choice_badge_resource(letter, resources, logical_size=badge_size)
            badge_img = f'<img src="{badge_src}" alt="{esc(letter)}" width="{badge_size}" height="{badge_size}">'
            item_dir = direction(dir_sample)
            scaled_html = _scale_urdu_runs(rendered_html, URDU_BODY_PT)
            text_align = _qt_text_align('right' if rtl_mode else 'left', item_dir)
            badge_cell = (
                f'<td width="{badge_size + 5}" valign="top" align="{"right" if rtl_mode else "left"}" '
                f'style="padding-top:2px; padding-bottom:1px">{badge_img}</td>'
            )
            text_cell = (
                f'<td valign="middle" style="padding:1px {"4px" if rtl_mode else "6px"} 1px {"6px" if rtl_mode else "4px"}">'
                f'<p dir="{item_dir}" style="margin:0; text-align:{text_align}">{scaled_html}</p></td>'
            )
            inner_row = f'{text_cell}{badge_cell}' if rtl_mode else f'{badge_cell}{text_cell}'
            outer_pad = 'padding:3px 0 3px 8px' if rtl_mode else 'padding:3px 8px 3px 0'
            colspan_attr = f' colspan="{cspan}"' if cspan > 1 else ''
            cells.append(
                f'<td{colspan_attr} width="{pct:g}%" valign="top" style="{outer_pad}">'
                f'<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse"><tr>{inner_row}</tr></table>'
                f'</td>'
            )
        if rtl_mode:
            cells.reverse()
        parts.append('<tr>' + ''.join(cells) + '</tr>')
    parts.append('</table>')
    return ''.join(parts)


def match_columns_html(question, content_width=680, resources=None):
    """Render a crisp, aligned Match Columns table with headers, labels, and matching gap."""
    left = list(question.get('col_a') or [])
    right = list(question.get('col_b') or [])
    left_html = list(question.get('col_a_html') or [])
    right_html = list(question.get('col_b_html') or [])
    row_count = max(len(left), len(right), len(left_html), len(right_html))
    if row_count <= 0:
        return ''

    rows = []
    rtl_hits = 0
    total_non_empty = 0
    for i in range(row_count):
        a = str(left[i]) if i < len(left) else ''
        b = str(right[i]) if i < len(right) else ''
        ah = str(left_html[i]) if i < len(left_html) else ''
        bh = str(right_html[i]) if i < len(right_html) else ''
        a_has_rich = bool(ah) and ('<img' in ah.lower() or bool(_strip_html_tags(ah).strip()))
        b_has_rich = bool(bh) and ('<img' in bh.lower() or bool(_strip_html_tags(bh).strip()))
        a_cell = render_inline_latex(ah if a_has_rich else esc(a), resources)
        b_cell = render_inline_latex(bh if b_has_rich else esc(b), resources)
        a_vis = _strip_html_tags(a_cell).strip() or a.strip()
        b_vis = _strip_html_tags(b_cell).strip() or b.strip()
        if a_vis:
            total_non_empty += 1
            if direction(a_vis) == 'rtl':
                rtl_hits += 1
        if b_vis:
            total_non_empty += 1
            if direction(b_vis) == 'rtl':
                rtl_hits += 1
        rows.append((a_cell, a_vis, b_cell, b_vis))

    rtl_mode = total_non_empty > 0 and rtl_hits > total_non_empty / 2
    hdr_a = str(question.get('col_a_title') or '').strip() or ('کالم الف' if rtl_mode else 'Column A')
    hdr_b = str(question.get('col_b_title') or '').strip() or ('کالم ب' if rtl_mode else 'Column B')
    hdr_a_dir = direction(hdr_a) if question.get('col_a_title') else ('rtl' if rtl_mode else 'ltr')
    hdr_b_dir = direction(hdr_b) if question.get('col_b_title') else ('rtl' if rtl_mode else 'ltr')
    hdr_a_html = _scale_urdu_runs(esc(hdr_a), URDU_BODY_PT - 0.5)
    hdr_b_html = _scale_urdu_runs(esc(hdr_b), URDU_BODY_PT - 0.5)

    border_outer = '#96a8b7'
    border_inner = '#d8e2ea'
    hdr_bg = '#e7eef6'
    hdr_bottom = '#6b859c'

    def _hdr_td(label_html, lbl_dir, pct, align_vis):
        css_align = _qt_text_align(align_vis, lbl_dir)
        return (
            f'<td width="{pct}%" bgcolor="{hdr_bg}" valign="middle" '
            f'style="border:1px solid {border_outer}; border-bottom:2px solid {hdr_bottom}; padding:6px 10px">'
            f'<p dir="{lbl_dir}" style="margin:0; color:#123d6d; font-weight:bold; text-align:{css_align}"><b>{label_html}</b></p>'
            f'</td>'
        )

    gap_hdr = '<td width="16%" style="border:0">&nbsp;</td>'
    if rtl_mode:
        hdr_row = _hdr_td(hdr_b_html, hdr_b_dir, 42, 'right') + gap_hdr + _hdr_td(hdr_a_html, hdr_a_dir, 42, 'right')
    else:
        hdr_row = _hdr_td(hdr_a_html, hdr_a_dir, 42, 'left') + gap_hdr + _hdr_td(hdr_b_html, hdr_b_dir, 42, 'left')

    parts = [
        '<table width="100%" cellspacing="0" cellpadding="0" '
        'style="border-collapse:collapse; margin-top:5px; margin-bottom:6px">'
        f'<tr>{hdr_row}</tr>'
    ]

    for i, (a_cell, a_vis, b_cell, b_vis) in enumerate(rows):
        is_last = i == row_count - 1
        b_bot = f'1px solid {border_outer}' if is_last else f'1px solid {border_inner}'
        a_num = f'{i + 1}.'
        b_lbl = f'({chr(97 + i)})' if i < 26 else f'({i + 1})'
        row_bg = ' bgcolor="#f9fbfd"' if i % 2 == 1 else ''

        def _item_td(marker, content_html, vis_text, dot_side):
            has_text = bool(vis_text) or '<img' in content_html.lower()
            item_dir = direction(vis_text) if has_text else ('rtl' if rtl_mode else 'ltr')
            scaled = _scale_urdu_runs(content_html, URDU_BODY_PT) if has_text else '&nbsp;'
            visual_align = 'right' if rtl_mode else 'left'
            css_align = _qt_text_align(visual_align, item_dir)
            marker_html = f'<b style="color:#123d6d">{_bidi_ltr_badge(marker)}</b>' if has_text else '&nbsp;'
            dot_html = '<span style="color:#4b647a; font-size:10pt">•</span>' if has_text else '&nbsp;'
            idx_cell = (
                f'<td width="28" valign="middle" style="padding:0 4px 0 0">'
                f'<p dir="ltr" style="margin:0; color:#123d6d; text-align:{"right" if rtl_mode else "left"}">{marker_html}</p></td>'
            )
            txt_cell = (
                f'<td valign="middle" style="padding:0 4px">'
                f'<p dir="{item_dir}" style="margin:0; text-align:{css_align}">{scaled}</p></td>'
            )
            dot_cell = (
                f'<td width="14" valign="middle" align="center" style="padding:0">'
                f'<p style="margin:0; color:#4b647a; text-align:center">{dot_html}</p></td>'
            )
            if rtl_mode:
                if dot_side == 'right':
                    inner = txt_cell + idx_cell + dot_cell
                else:
                    inner = dot_cell + txt_cell + idx_cell
            elif dot_side == 'right':
                inner = idx_cell + txt_cell + dot_cell
            else:
                inner = dot_cell + idx_cell + txt_cell
            return (
                f'<td width="42%" valign="middle"{row_bg} '
                f'style="border-left:1px solid {border_outer}; border-right:1px solid {border_outer}; '
                f'border-top:0; border-bottom:{b_bot}; padding:6px 6px">'
                f'<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse"><tr>{inner}</tr></table>'
                f'</td>'
            )

        gap_td = '<td width="16%" style="border:0">&nbsp;</td>'
        if rtl_mode:
            tr_cells = (
                _item_td(b_lbl, b_cell, b_vis, dot_side='right')
                + gap_td
                + _item_td(a_num, a_cell, a_vis, dot_side='left')
            )
        else:
            tr_cells = (
                _item_td(a_num, a_cell, a_vis, dot_side='right')
                + gap_td
                + _item_td(b_lbl, b_cell, b_vis, dot_side='left')
            )
        parts.append(f'<tr>{tr_cells}</tr>')

    parts.append('</table>')
    return ''.join(parts)


def activity_grid_html(grid, resources, content_width=680, answers=True):
    """Build a crisp printable multi-column activity grid from tile data."""
    if not isinstance(grid, dict):
        return ''
    items = [item for item in grid.get('items', []) if isinstance(item, dict)]
    if not items:
        return ''
    columns = max(1, min(4, int(grid.get('columns', 3))))
    col_widths = _equal_col_widths(columns)
    rtl_captions = sum(1 for item in items if direction(str(item.get('caption') or '')) == 'rtl')
    rtl_mode = rtl_captions > len(items) / 2

    inner_tile_w = max(90, int((content_width / columns) - 22))
    media_max_w = max(72, min(220 if columns == 1 else 150, inner_tile_w - 6))
    media_max_h = 140 if columns == 1 else (104 if columns <= 3 else 88)

    parts = ['<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-top:4px; margin-bottom:6px">']
    for row_start in range(0, len(items), columns):
        chunk = items[row_start:row_start + columns]
        row_has_media = any(item.get('kind') in ('clock', 'image') for item in chunk)
        row_cells = []
        for idx, item in enumerate(chunk):
            pct = col_widths[idx]
            kind = item.get('kind', 'prompt')
            tile_parts = []
            if kind == 'clock':
                clock_val = item.get('clock', '')
                name = f'activity-clock-{len(resources)}'
                resources.append((name, QImage.fromData(clock_png(clock_val))))
                side = min(media_max_h, 140 if columns == 1 else media_max_w)
                media_td = f'<img src="{name}" alt="Clock: {esc(clock_val)}" width="{side}" height="{side}">'
                tile_parts.append(
                    f'<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse"><tr>'
                    f'<td height="{media_max_h + 4}" valign="middle" align="center" style="padding:2px 0">{media_td}</td></tr></table>'
                )
            elif kind == 'image':
                try:
                    image = QImage.fromData(base64.b64decode(item.get('image', ''), validate=True))
                except (ValueError, TypeError):
                    image = QImage()
                if not image.isNull():
                    sz = image.size()
                    sz.scale(media_max_w, media_max_h, Qt.AspectRatioMode.KeepAspectRatio)
                    name = f'activity-image-{len(resources)}'
                    resources.append((name, image))
                    media_td = f'<img src="{name}" width="{max(1, sz.width())}" height="{max(1, sz.height())}">'
                    tile_parts.append(
                        f'<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse"><tr>'
                        f'<td height="{media_max_h + 4}" valign="middle" align="center" style="padding:2px 0">{media_td}</td></tr></table>'
                    )
                elif row_has_media:
                    tile_parts.append(f'<table width="100%" cellspacing="0" cellpadding="0"><tr><td height="{media_max_h + 4}">&nbsp;</td></tr></table>')
            elif row_has_media:
                # Keep answer areas along a row aligned even when prompt & media tiles mix.
                tile_parts.append(f'<table width="100%" cellspacing="0" cellpadding="0"><tr><td height="{media_max_h + 4}" valign="middle" align="center">')
                caption = str(item.get('caption') or '').strip()
                if caption:
                    cap_html = _scale_urdu_runs(render_inline_latex(esc(caption), resources), URDU_CAPTION_PT + 0.5)
                    cap_dir = direction(caption)
                    tile_parts.append(f'<p dir="{cap_dir}" style="font-size:{CAPTION_PT + 0.5:g}pt; margin:4px 2px; text-align:center">{cap_html}</p>')
                else:
                    tile_parts.append('&nbsp;')
                tile_parts.append('</td></tr></table>')

            caption = str(item.get('caption') or '').strip()
            if caption and not (kind == 'prompt' and row_has_media):
                cap_html = _scale_urdu_runs(render_inline_latex(esc(caption), resources), URDU_CAPTION_PT)
                cap_dir = direction(caption)
                cap_top = 4 if row_has_media else 6
                if kind == 'prompt' and not row_has_media:
                    tile_parts.append(
                        f'<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse"><tr>'
                        f'<td height="36" valign="middle" align="center">'
                        f'<p dir="{cap_dir}" style="font-size:{CAPTION_PT:g}pt; margin:{cap_top}px 2px 4px; text-align:center">{cap_html}</p>'
                        f'</td></tr></table>'
                    )
                else:
                    tile_parts.append(
                        f'<p dir="{cap_dir}" style="font-size:{CAPTION_PT:g}pt; margin:{cap_top}px 2px 6px; text-align:center">{cap_html}</p>'
                    )
            elif kind != 'prompt' or not row_has_media:
                tile_parts.append('<p style="margin:2px 0; font-size:4pt">&nbsp;</p>')

            if answers:
                answer = item.get('answer', 'Box')
                if answer == 'Box':
                    tile_parts.append(
                        '<table width="100%" cellspacing="0" cellpadding="0" '
                        'style="border-collapse:collapse; border:1px solid #758899; margin-top:4px">'
                        '<tr><td height="36" style="padding:10px 4px">&nbsp;<br>&nbsp;</td></tr></table>'
                    )
                elif answer == 'Lines':
                    # Render a crisp 3x rule image aligned vertically with adjacent Box tiles.
                    guide = answer_guide('Lines')
                    name = f'activity-line-{len(resources)}'
                    resources.append((name, guide))
                    line_w = max(60, inner_tile_w + 4)
                    tile_parts.append(
                        '<table width="100%" cellspacing="0" cellpadding="0" '
                        'style="border-collapse:collapse; margin-top:4px"><tr>'
                        f'<td height="36" valign="bottom" align="center" style="padding:0 0 6px">'
                        f'<img src="{name}" width="{line_w}" height="20">'
                        '</td></tr></table>'
                    )
                elif answer == 'Blank space':
                    tile_parts.append('<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-top:4px"><tr><td height="36">&nbsp;</td></tr></table>')

            row_cells.append(
                f'<td width="{pct:g}%" valign="top" align="center" '
                f'style="border:1px solid #c3d0da; padding:8px 8px">'
                + ''.join(tile_parts)
                + '</td>'
            )

        for fill_idx in range(len(chunk), columns):
            pct = col_widths[fill_idx]
            row_cells.append(f'<td width="{pct:g}%" style="border:0; padding:8px">&nbsp;</td>')

        if rtl_mode:
            row_cells.reverse()
        parts.append('<tr>' + ''.join(row_cells) + '</tr>')
    parts.append('</table>')
    return ''.join(parts)


def default_table_data(rows=3, cols=3):
    """Return a clean default payload for a resizable editable Table question."""
    rows = max(1, min(30, int(rows)))
    cols = max(1, min(10, int(cols)))
    col_widths = _equal_col_widths(cols)
    return {
        'rows': rows,
        'cols': cols,
        'header_row': True,
        'header_col': False,
        'borders': 'grid',
        'zebra': False,
        'rtl': False,
        'caption': '',
        'col_widths': col_widths,
        'row_heights': [36] + [38] * (rows - 1),
        'align': ['left'] * cols,
        'cells': [
            [{'text': '', 'html': '', 'align': ''} for _ in range(cols)]
            for _ in range(rows)
        ],
    }


def _normalise_col_widths(widths, cols):
    vals = []
    for i in range(cols):
        try:
            v = float(widths[i]) if i < len(widths) else 0.0
        except (TypeError, ValueError):
            v = 0.0
        vals.append(max(4.0, v) if v > 0 else 0.0)
    if sum(vals) <= 0:
        vals = [100.0 / cols] * cols
    else:
        missing = [i for i, v in enumerate(vals) if v <= 0]
        if missing:
            avg = max(8.0, sum(vals) / max(1, cols - len(missing)))
            for i in missing:
                vals[i] = avg
    total = sum(vals)
    scaled = [round(v * 100.0 / total, 2) for v in vals]
    scaled[-1] = round(max(1.0, 100.0 - sum(scaled[:-1])), 2)
    return scaled


def table_question_html(table_data, content_width=680, resources=None):
    """Render a resizable, styled, editable Table question for preview and PDF export."""
    if not isinstance(table_data, dict):
        return ''
    raw_cells = table_data.get('cells') or []
    rows = max(len(raw_cells), int(table_data.get('rows') or 0))
    cols = max(
        (len(row) for row in raw_cells if isinstance(row, list)),
        default=int(table_data.get('cols') or 0),
    )
    cols = max(cols, int(table_data.get('cols') or 0))
    if rows <= 0 or cols <= 0:
        return ''
    rows = min(30, rows)
    cols = min(10, cols)

    header_row = bool(table_data.get('header_row', True))
    header_col = bool(table_data.get('header_col', False))
    zebra = bool(table_data.get('zebra', False))
    rtl_table = bool(table_data.get('rtl', False))
    border_style = str(table_data.get('borders') or 'grid')
    if border_style not in ('grid', 'horizontal', 'outer', 'none'):
        border_style = 'grid'

    col_widths = _normalise_col_widths(table_data.get('col_widths') or [], cols)
    raw_heights = list(table_data.get('row_heights') or [])
    col_aligns = list(table_data.get('align') or [])

    parts = [
        '<table width="100%" cellspacing="0" cellpadding="0" '
        'style="border-collapse:collapse; margin-top:6px; margin-bottom:6px">'
    ]
    for r in range(rows):
        row_data = raw_cells[r] if r < len(raw_cells) and isinstance(raw_cells[r], list) else []
        try:
            row_h = max(24, min(260, int(raw_heights[r]))) if r < len(raw_heights) else 36
        except (TypeError, ValueError):
            row_h = 36
        # Qt's QTextDocument ignores CSS height on <td> for empty rows, so translate
        # target row height into vertical padding + HTML height attribute so resized
        # rows visibly hold their height in both preview and PDF export.
        pad_v = max(4, min(90, round((row_h - 19) / 2)))

        col_order = list(range(cols))
        if rtl_table:
            col_order.reverse()

        row_tds = []
        for vis_idx, c in enumerate(col_order):
            cell_raw = row_data[c] if c < len(row_data) else ''
            if isinstance(cell_raw, dict):
                plain = str(cell_raw.get('text') or '')
                rich = str(cell_raw.get('html') or '')
                cell_align = str(cell_raw.get('align') or '')
            else:
                plain = str(cell_raw or '')
                rich = ''
                cell_align = ''

            has_rich = bool(rich.strip()) and ('<img' in rich.lower() or bool(_strip_html_tags(rich).strip()))
            if has_rich:
                inner_html = render_inline_latex(_extract_inline_fragment(rich), resources)
            elif plain.strip():
                inner_html = render_inline_latex(esc(plain), resources)
            else:
                inner_html = '&nbsp;'

            visible_sample = _strip_html_tags(inner_html).strip() or plain
            cell_dir = direction(visible_sample)

            raw_col_align = str(col_aligns[c]) if c < len(col_aligns) else 'left'
            if cell_align in ('left', 'center', 'right'):
                visual_align = cell_align
            elif raw_col_align in ('center', 'right'):
                visual_align = raw_col_align
            elif rtl_table or cell_dir == 'rtl':
                # Naturally right-align Urdu/RTL cells when using default 'left'.
                visual_align = 'right'
            else:
                visual_align = 'left'

            css_align = _qt_text_align(visual_align, cell_dir)

            is_hdr_r = header_row and r == 0
            is_hdr_c = header_col and c == 0
            styles = [f'padding:{pad_v}px 9px']
            if border_style == 'grid':
                b_bottom = '2px solid #5b7a96' if is_hdr_r else '1px solid #96a8b7'
                styles.append(f'border-top:1px solid #96a8b7; border-right:1px solid #96a8b7; border-left:1px solid #96a8b7; border-bottom:{b_bottom}')
            elif border_style == 'horizontal':
                b_top = '2px solid #123d6d' if r == 0 else '1px solid #c5d2dc'
                b_bottom = '2px solid #5b7a96' if is_hdr_r else ('2px solid #8ba0b1' if r == rows - 1 else '1px solid #c5d2dc')
                styles.append(f'border-top:{b_top}; border-bottom:{b_bottom}; border-left:0; border-right:0')
            elif border_style == 'outer':
                bt = '1px solid #8ba0b1' if r == 0 else '0'
                bb = '1px solid #8ba0b1' if r == rows - 1 else ('1px solid #9fb2c3' if is_hdr_r else '0')
                bl = '1px solid #8ba0b1' if vis_idx == 0 else '0'
                br = '1px solid #8ba0b1' if vis_idx == cols - 1 else '0'
                styles.append(f'border-top:{bt}; border-bottom:{bb}; border-left:{bl}; border-right:{br}')
            else:
                styles.append('border:0')

            bg = ''
            p_color = '#17222c'
            if is_hdr_r:
                bg = ' bgcolor="#e7eef6"'
                p_color = '#123d6d'
                styles.append('color:#123d6d; font-weight:bold')
            elif is_hdr_c:
                bg = ' bgcolor="#f1f5f9"'
                p_color = '#17222c'
                styles.append('color:#17222c; font-weight:bold')
            elif zebra and ((r - (1 if header_row else 0)) % 2 == 1):
                bg = ' bgcolor="#f7fafc"'

            width_attr = f'{col_widths[c]:g}%'
            scaled_inner = _scale_urdu_runs(inner_html, URDU_BODY_PT) if inner_html != '&nbsp;' else '&nbsp;'
            text_html = f'<b>{scaled_inner}</b>' if (is_hdr_r or is_hdr_c) and scaled_inner != '&nbsp;' else scaled_inner
            row_tds.append(
                f'<td width="{width_attr}" height="{row_h}" valign="middle" align="{visual_align}"{bg} '
                f'style="{"; ".join(styles)}">'
                f'<p dir="{cell_dir}" style="margin:0; color:{p_color}; text-align:{css_align}">{text_html}</p>'
                f'</td>'
            )
        parts.append('<tr>' + ''.join(row_tds) + '</tr>')
    parts.append('</table>')
    caption = str(table_data.get('caption') or '').strip()
    if caption:
        cap_dir = direction(caption)
        cap_html = _scale_urdu_runs(render_inline_latex(esc(caption), resources), URDU_CAPTION_PT)
        cap_align = _qt_text_align('right' if cap_dir == 'rtl' else 'left', cap_dir)
        parts.append(f'<p dir="{cap_dir}" style="color:#52667a; font-size:{CAPTION_PT:g}pt; margin:3px 0 6px; text-align:{cap_align}"><i>{cap_html}</i></p>')
    return ''.join(parts)


def answer_blocks_html(style, count, resources, guide_width=680):
    """Build HTML answer-space blocks (lines, four-line guides, blank space, box)."""
    count = max(0, min(int(count or 0), 20))
    if style in ('Lines', 'Four-line English') and count:
        guide = answer_guide(style)
        logical_h = 30 if style == 'Lines' else 76
        name = f'image{len(resources)}'
        resources.append((name, guide))
        height = logical_h if guide_width == 680 else max(1, round(logical_h * max(.78, guide_width / 680)))
        return [
            f'<p style="margin-top:1px; margin-bottom:1px"><img src="{name}" width="{guide_width}" height="{height}"></p>'
            for _ in range(count)
        ]
    if style == 'Blank space' and count:
        return ['<p style="margin-top:0; margin-bottom:0">&nbsp;</p>' for _ in range(count * 2)]
    if style == 'Box':
        inner = '<br>'.join('&nbsp;' for _ in range(max(1, count) * 2))
        return [
            '<table width="100%" cellspacing="0" cellpadding="0" '
            'style="border-collapse:collapse; border:1px solid #6b7e8e; margin-top:3px; margin-bottom:4px">'
            f'<tr><td style="padding:4px 8px">{inner}</td></tr></table>'
        ]
    return []


def image_url(image):
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, 'PNG')
    return 'data:image/png;base64,' + base64.b64encode(buffer.data()).decode('ascii')


def body_key(answers):
    return 'with_answers' if answers else 'questions_only'


def iter_sections(sections, prefix=()):
    """Yield (path_tuple, section_dict) depth-first across arbitrarily nested sections."""
    for index, section in enumerate(sections or ()):
        if not isinstance(section, dict):
            continue
        path = prefix + (index,)
        yield path, section
        yield from iter_sections(section.get('sections'), path)


def section_at(exam_or_sections, path):
    """Return the section dict at tuple path (e.g. (0,) or (0, 2, 1))."""
    if isinstance(path, int):
        path = (path,)
    sections = exam_or_sections.get('sections', []) if isinstance(exam_or_sections, dict) else exam_or_sections
    current = None
    for index in path:
        current = sections[index]
        sections = current.get('sections', [])
    return current


def section_anchor_id(path, question_index):
    """Return stable question anchor id: '0-1' for top-level, '0.1-1' for nested."""
    if isinstance(path, int):
        path = (path,)
    return f"{'.'.join(str(i) for i in path)}-{question_index}"


def section_total_marks(section):
    """Return own marks (attempt × marks_per_q) plus recursively summed child marks."""
    marks_per_q = int(section.get('marks_per_q') or 0)
    attempt_count = int(section.get('attempt_count') or 0)
    own = attempt_count * marks_per_q if marks_per_q > 0 and attempt_count > 0 else 0
    children_total = sum(
        section_total_marks(child)
        for child in (section.get('sections') or [])
        if isinstance(child, dict)
    )
    return own + children_total


def body_edit_matches_outline(exam, markup):
    """Guard against stale rich-body snapshots hiding generated questions."""
    if not isinstance(markup, str):
        return False
    if is_branding_locked() and 'DAR-E-ARQAM' not in markup:
        return False
    for path, section in iter_sections(exam.get('sections', [])):
        for question_index, _question in enumerate(section.get('questions', []), 1):
            anchor = f'question-{section_anchor_id(path, question_index)}'
            if not re.search(rf'{re.escape(anchor)}(?=["\'\s>])', markup):
                return False
    # The paper editor intentionally permits teachers to rewrite question
    # wording directly. Anchors, not text equality, establish that the saved
    # body still represents the same complete outline.
    return True


def _extract_body_fragment(rich_html):
    body = re.search(r'<body[^>]*>(.*)</body>', str(rich_html or ''), flags=re.IGNORECASE | re.DOTALL)
    return body.group(1).strip() if body else str(rich_html or '').strip()


def _inject_prefix_in_rich_fragment(fragment, prefix, first_top=10, first_bottom=4, para_top=None, para_bottom=None):
    first_paragraph = re.search(r'<p(?:\s[^>]*)?>', fragment, flags=re.IGNORECASE)
    if not first_paragraph:
        return f'<p style="margin-top:{first_top}px; margin-bottom:{first_bottom}px">{prefix}{fragment}</p>'
    tag = first_paragraph.group(0)
    if 'margin-top:0px' in tag:
        tag = tag.replace('margin-top:0px', f'margin-top:{first_top}px', 1)
    if 'margin-bottom:0px' in tag:
        tag = tag.replace('margin-bottom:0px', f'margin-bottom:{first_bottom}px', 1)
    head = fragment[:first_paragraph.start()] + tag + prefix + fragment[first_paragraph.end():]
    if para_top is not None or para_bottom is not None:
        if para_top is not None:
            head = head.replace('margin-top:0px', f'margin-top:{para_top}px')
        if para_bottom is not None:
            head = head.replace('margin-bottom:0px', f'margin-bottom:{para_bottom}px')
    return head


def question_markup(question, number, anchor=None, fallback_text='', resources=None):
    """Return saved rich question content with a bold number in the first line.

    Rich question HTML is generated by QTextEdit and can include an inline
    MathLive equation image as well as bold/italic/underline formatting.
    """
    anchor = anchor or number
    rich = str(question.get('text_html') or '')
    plain = str(question.get('text') or '')
    sample = plain or fallback_text or _strip_html_tags(rich)
    text_dir = direction(sample)
    num_label = _bidi_ltr_badge(f'{number}.') if text_dir == 'rtl' else f'{number}.'
    marker = f'<a name="question-{anchor}"><b>{num_label}</b></a> '
    if not rich or (not plain.strip() and '<img' not in rich.lower()):
        text = plain or fallback_text
        rendered = _scale_urdu_runs(render_inline_latex(esc(text), resources), URDU_BODY_PT)
        css_align = _qt_text_align('right' if text_dir == 'rtl' else 'left', text_dir)
        return f'<p dir="{text_dir}" style="margin-top:9px; margin-bottom:3px; text-align:{css_align}">{marker}{rendered}</p>'
    fragment = _scale_urdu_runs(render_inline_latex(_extract_body_fragment(rich), resources), URDU_BODY_PT)
    return _inject_prefix_in_rich_fragment(fragment, marker, first_top=9, first_bottom=3)


def words_sentences_html(question, content_width, answers, resources):
    """Render word-and-lines rows or a compact multi-column word list."""
    raw_words = list(question.get('words') or [])
    raw_html = list(question.get('words_html') or [])
    items = []
    for idx in range(max(len(raw_words), len(raw_html))):
        plain = str(raw_words[idx]).strip() if idx < len(raw_words) else ''
        rich = str(raw_html[idx]).strip() if idx < len(raw_html) else ''
        has_rich = bool(rich) and ('<img' in rich.lower() or bool(_strip_html_tags(rich).strip()))
        if not plain and not has_rich:
            continue
        rendered = render_inline_latex(rich if has_rich else esc(plain), resources)
        items.append((_strip_html_tags(rendered) or plain, rendered))
    if not items:
        return ''
    layout_mode = question.get('words_layout', 'word_lines')
    numbered = question.get('words_numbered', True)
    cols = max(2, min(6, int(question.get('words_columns', 4))))

    if layout_mode == 'word_lines' and answers:
        style = question.get('words_line_style', 'Lines')
        if style not in ('Lines', 'Four-line English'):
            style = 'Lines'
        lines_per_word = max(1, min(6, int(question.get('words_lines_per_word', 2))))
        # Size guide images to fill the 76% line column flush to the margin.
        guide_width = max(220, round(content_width * 0.76) - 10)
        parts = ['<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-top:4px; margin-bottom:5px">']
        for idx, (word_plain, word_html) in enumerate(items, 1):
            w_dir = direction(word_plain)
            is_last = idx == len(items)
            row_rule = '' if is_last else 'border-bottom:1px solid #e2eaf0; '
            scaled = _scale_urdu_runs(word_html, URDU_BODY_PT)
            num_txt = _bidi_ltr_badge(f'{idx}.') if w_dir == 'rtl' else f'{idx}.'
            label = f'<b style="color:#123d6d">{num_txt}</b> {scaled}' if numbered else f'<b>{scaled}</b>'
            css_align = _qt_text_align('right' if w_dir == 'rtl' else 'left', w_dir)
            word_pad = 'padding:8px 0 6px 10px' if w_dir == 'rtl' else 'padding:8px 10px 6px 0'
            line_pad = 'padding:4px 0 6px 0'
            word_cell = (
                f'<td width="24%" valign="top" style="{row_rule}{word_pad}">'
                f'<p dir="{w_dir}" style="margin:2px 0 0; text-align:{css_align}">{label}</p></td>'
            )
            guides = ''.join(answer_blocks_html(style, lines_per_word, resources, guide_width=guide_width))
            line_cell = (
                f'<td width="76%" valign="top" align="{"left" if w_dir == "rtl" else "right"}" style="{row_rule}{line_pad}">'
                f'{guides}</td>'
            )
            parts.append(f'<tr>{line_cell}{word_cell}</tr>' if w_dir == 'rtl' else f'<tr>{word_cell}{line_cell}</tr>')
        parts.append('</table>')
        return ''.join(parts)

    col_count = min(cols, len(items))
    col_widths = _equal_col_widths(col_count)
    rtl_majority = sum(1 for w_plain, _ in items if direction(w_plain) == 'rtl') > len(items) / 2
    parts = [
        '<table width="100%" cellspacing="0" cellpadding="0" bgcolor="#f7fafc" '
        'style="border-collapse:collapse; border:1px solid #9fb2c3; margin-top:5px; margin-bottom:6px">'
    ]
    for row_start in range(0, len(items), col_count):
        chunk = items[row_start:row_start + col_count]
        cells = []
        for offset, (word_plain, word_html) in enumerate(chunk):
            idx = row_start + offset + 1
            w_dir = direction(word_plain)
            pct = col_widths[offset]
            scaled = _scale_urdu_runs(word_html, URDU_BODY_PT)
            num_txt = _bidi_ltr_badge(f'{idx}.') if rtl_majority or w_dir == 'rtl' else f'{idx}.'
            label = f'<b style="color:#123d6d">{num_txt}</b> {scaled}' if numbered else scaled
            css_align = _qt_text_align('right' if rtl_majority else 'left', w_dir)
            cells.append(
                f'<td width="{pct:g}%" valign="middle" style="border:1px solid #d5e0e8; padding:6px 8px">'
                f'<p dir="{w_dir}" style="margin:0; text-align:{css_align}">{label}</p></td>'
            )
        for fill_offset in range(len(chunk), col_count):
            pct = col_widths[fill_offset]
            cells.append(f'<td width="{pct:g}%" style="border:1px solid #d5e0e8; padding:6px 8px">&nbsp;</td>')
        if rtl_majority:
            cells.reverse()
        parts.append('<tr>' + ''.join(cells) + '</tr>')
    parts.append('</table>')
    return ''.join(parts)


def comprehension_html(question, font, content_width, answers, resources):
    """Render a framed reading passage followed by formatted sub-questions."""
    parts = []
    passage_html = str(question.get('passage_html') or '')
    passage_plain = str(question.get('passage') or '')
    passage_dir = direction(passage_plain or _strip_html_tags(passage_html))
    if passage_html.strip() and (passage_plain.strip() or '<img' in passage_html.lower()):
        passage_body = _scale_urdu_runs(render_inline_latex(_extract_body_fragment(passage_html), resources), URDU_BODY_PT)
        passage_body = passage_body.replace('margin-top:0px', 'margin-top:3px').replace('margin-bottom:0px', 'margin-bottom:4px')
    elif passage_plain.strip():
        passage_body = ''.join(
            f'<p dir="{direction(line)}" style="margin:3px 0; text-align:{_qt_text_align("right" if direction(line) == "rtl" else "left", direction(line))}">'
            f'{_scale_urdu_runs(render_inline_latex(esc(line), resources), URDU_BODY_PT) if line.strip() else "&nbsp;"}</p>'
            for line in passage_plain.splitlines()
        )
    else:
        passage_body = ''

    if passage_body:
        if passage_dir == 'rtl':
            box_border = 'border-top:1px solid #c5d2dc; border-bottom:1px solid #c5d2dc; border-left:1px solid #c5d2dc; border-right:3px solid #123d6d'
        else:
            box_border = 'border-top:1px solid #c5d2dc; border-bottom:1px solid #c5d2dc; border-right:1px solid #c5d2dc; border-left:3px solid #123d6d'
        parts.append(
            f'<table width="100%" cellspacing="0" cellpadding="0" bgcolor="#f7f9fb" '
            f'style="border-collapse:collapse; margin-top:4px; margin-bottom:7px">'
            f'<tr><td dir="{passage_dir}" style="{box_border}; padding:8px 12px">{passage_body}</td></tr></table>'
        )

    subquestions = [sq for sq in (question.get('subquestions') or []) if isinstance(sq, dict)]
    if subquestions:
        parts.append(subquestions_html({'subquestions': subquestions}, font, content_width, answers, resources))
    return ''.join(parts)


def subquestions_html(question, font, content_width, answers, resources):
    """Render indented (a), (b), (c)... sub-questions with optional marks, MCQ choices, and answer space."""
    parts = []
    subquestions = [sq for sq in (question.get('subquestions') or []) if isinstance(sq, dict)]
    sub_width = max(240, content_width - 22)
    for idx, sub in enumerate(subquestions):
        sub_plain = str(sub.get('text') or '')
        sub_html = str(sub.get('text_html') or '')
        sub_options = list(sub.get('options') or [])
        sub_options_html = list(sub.get('options_html') or [])
        has_sub_options = any(str(o).strip() for o in sub_options) or any(
            '<img' in str(h).lower() or _strip_html_tags(h).strip() for h in sub_options_html
        )
        if not sub_plain.strip() and not has_sub_options and '<img' not in sub_html.lower():
            continue
        sub_dir = direction(sub_plain or _strip_html_tags(sub_html))
        label = f'({chr(97 + idx)})' if idx < 26 else f'({idx + 1})'
        marker_text = _bidi_ltr_badge(label) if sub_dir == 'rtl' else label
        marker = f'<b style="color:#123d6d">{marker_text}</b> '
        try:
            sub_marks = int(sub.get('marks') or 0)
        except (TypeError, ValueError):
            sub_marks = 0
        if sub_html.strip() and (sub_plain.strip() or '<img' in sub_html.lower()):
            prompt_html = _inject_prefix_in_rich_fragment(
                _scale_urdu_runs(render_inline_latex(_extract_body_fragment(sub_html), resources), URDU_BODY_PT),
                marker, first_top=4, first_bottom=2,
            )
        else:
            css_align = _qt_text_align('right' if sub_dir == 'rtl' else 'left', sub_dir)
            prompt_html = (
                f'<p dir="{sub_dir}" style="margin-top:4px; margin-bottom:2px; text-align:{css_align}">'
                f'{marker}{_scale_urdu_runs(render_inline_latex(esc(sub_plain), resources), URDU_BODY_PT)}</p>'
            )

        if sub_marks > 0:
            badge = f'<p style="margin:4px 0 2px; color:#123d6d; font-size:9pt; font-weight:bold; text-align:{"left" if sub_dir == "rtl" else "right"}"><b>[{sub_marks}]</b></p>'
            p_cell = f'<td width="90%" valign="top">{prompt_html}</td>'
            m_cell = f'<td width="10%" valign="top" align="{"left" if sub_dir == "rtl" else "right"}">{badge}</td>'
            prompt_html = (
                '<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse"><tr>'
                + (f'{m_cell}{p_cell}' if sub_dir == 'rtl' else f'{p_cell}{m_cell}')
                + '</tr></table>'
            )

        inner = [prompt_html]
        if has_sub_options:
            inner.append(choice_grid(sub_options, font, sub_width, options_html=sub_options_html, resources=resources, rtl=(sub_dir == 'rtl')))
        if answers:
            inner.extend(answer_blocks_html(sub.get('answer_style', 'None'), sub.get('answer_lines', 2), resources, guide_width=sub_width))

        spacer = '<td width="18">&nbsp;</td>'
        body_cell = f'<td>{"".join(inner)}</td>'
        parts.append(
            '<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-top:2px; margin-bottom:3px"><tr>'
            + (f'{body_cell}{spacer}' if sub_dir == 'rtl' else f'{spacer}{body_cell}')
            + '</tr></table>'
        )
    return ''.join(parts)


_BLANK_RUN_RE = re.compile(r'_{2,}')


def _render_blanks_in_html(html_fragment):
    """Replace 2+ underscore runs in text nodes with crisp uniform writing blanks."""
    segments = _HTML_TAG_RE.split(str(html_fragment or ''))
    for idx in range(0, len(segments), 2):
        seg = segments[idx]
        if '__' in seg:
            segments[idx] = _BLANK_RUN_RE.sub(
                lambda m: f'<span style="color:#4a6073"><u>{"&nbsp;" * max(10, min(28, len(m.group(0)) * 2))}</u></span>',
                seg,
            )
    return ''.join(segments)


def _word_bank_box_html(words, words_html, resources, title_override=''):
    """Render a compact framed Word Bank box suitable for Fill in the Blanks and Sorting."""
    items = []
    words = list(words or [])
    words_html = list(words_html or [])
    for idx in range(max(len(words), len(words_html))):
        plain = str(words[idx]).strip() if idx < len(words) else ''
        rich = str(words_html[idx]).strip() if idx < len(words_html) else ''
        has_rich = bool(rich) and ('<img' in rich.lower() or bool(_strip_html_tags(rich).strip()))
        if not plain and not has_rich:
            continue
        rendered = render_inline_latex(rich if has_rich else esc(plain), resources)
        items.append((_strip_html_tags(rendered) or plain, rendered))
    if not items:
        return ''
    rtl_majority = sum(1 for p, _ in items if direction(p) == 'rtl') > len(items) / 2
    cols = min(len(items), 5 if len(items) >= 5 else max(2, len(items)))
    col_widths = _equal_col_widths(cols)
    title = title_override or ('ذخیرہ الفاظ' if rtl_majority else 'Word Bank')
    title_dir = direction(title)
    title_align = _qt_text_align('center', title_dir)
    parts = [
        '<table width="100%" cellspacing="0" cellpadding="0" bgcolor="#f4f8fb" '
        'style="border-collapse:collapse; border:1px solid #8ba0b1; margin-top:4px; margin-bottom:6px">'
        f'<tr><td colspan="{cols}" bgcolor="#e7eef6" align="center" '
        'style="border-bottom:1px solid #b4c4d2; padding:4px 8px">'
        f'<p dir="{title_dir}" style="margin:0; color:#123d6d; font-size:9pt; font-weight:bold; text-align:{title_align}">'
        f'<b>{_scale_urdu_runs(esc(title), URDU_CAPTION_PT)}</b></p></td></tr>'
    ]
    for start in range(0, len(items), cols):
        chunk = items[start:start + cols]
        cells = []
        for offset, (plain, rich_html) in enumerate(chunk):
            w_dir = direction(plain)
            pct = col_widths[offset]
            css_align = _qt_text_align('center', w_dir)
            cells.append(
                f'<td width="{pct:g}%" align="center" valign="middle" '
                'style="border:1px solid #dce6ee; padding:5px 6px">'
                f'<p dir="{w_dir}" style="margin:0; font-weight:bold; text-align:{css_align}">'
                f'<b>{_scale_urdu_runs(rich_html, URDU_BODY_PT)}</b></p></td>'
            )
        for fill in range(len(chunk), cols):
            cells.append(f'<td width="{col_widths[fill]:g}%" style="border:1px solid #dce6ee; padding:5px 6px">&nbsp;</td>')
        if rtl_majority:
            cells.reverse()
        parts.append('<tr>' + ''.join(cells) + '</tr>')
    parts.append('</table>')
    return ''.join(parts)


def fill_blanks_html(question, content_width, resources):
    """Render optional Word Bank plus numbered fill-in-the-blank statements."""
    parts = []
    wb_html = _word_bank_box_html(question.get('word_bank'), question.get('word_bank_html'), resources)
    if wb_html:
        parts.append(wb_html)
    raw_items = list(question.get('blank_items') or [])
    raw_html = list(question.get('blank_items_html') or [])
    rows = []
    for idx in range(max(len(raw_items), len(raw_html))):
        plain = str(raw_items[idx]).strip() if idx < len(raw_items) else ''
        rich = str(raw_html[idx]).strip() if idx < len(raw_html) else ''
        has_rich = bool(rich) and ('<img' in rich.lower() or bool(_strip_html_tags(rich).strip()))
        if not plain and not has_rich:
            continue
        rendered = _render_blanks_in_html(render_inline_latex(rich if has_rich else esc(plain), resources))
        rows.append((_strip_html_tags(rendered) or plain, rendered))
    if rows:
        parts.append('<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-top:2px; margin-bottom:4px">')
        for idx, (plain, rendered) in enumerate(rows, 1):
            item_dir = direction(plain)
            num_txt = _bidi_ltr_badge(f'({chr(96 + idx)})') if idx <= 26 else _bidi_ltr_badge(f'({idx})')
            css_align = _qt_text_align('right' if item_dir == 'rtl' else 'left', item_dir)
            idx_cell = (
                f'<td width="28" valign="top" style="padding:4px 4px 4px 0">'
                f'<p dir="ltr" style="margin:0; color:#123d6d; font-weight:bold; text-align:{"right" if item_dir == "rtl" else "left"}"><b>{num_txt}</b></p></td>'
            )
            txt_cell = (
                f'<td valign="top" style="padding:4px 2px">'
                f'<p dir="{item_dir}" style="margin:0; text-align:{css_align}">{_scale_urdu_runs(rendered, URDU_BODY_PT)}</p></td>'
            )
            parts.append('<tr>' + (f'{txt_cell}{idx_cell}' if item_dir == 'rtl' else f'{idx_cell}{txt_cell}') + '</tr>')
        parts.append('</table>')
    return ''.join(parts)


@lru_cache(maxsize=8)
def _tf_box_png(label, width=32, height=22, circular=False):
    """Draw a crisp printable True/False response box or circle badge."""
    scale = 4
    img = QImage(int(width * scale), int(height * scale), QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    stroke = 1.2 * scale
    inset = stroke / 2 + 1.0
    p.setPen(QPen(QColor('#1a3552'), stroke))
    p.setBrush(QColor('#ffffff'))
    rect = QRectF(inset, inset, img.width() - inset * 2, img.height() - inset * 2)
    if circular:
        p.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
    else:
        p.drawRoundedRect(rect, 3 * scale, 3 * scale)
    text = str(label or '').strip()
    is_urdu = any('\u0600' <= ch <= '\u08ff' for ch in text)
    font = QFont(register_urdu_font() if is_urdu else 'Liberation Sans')
    if not is_urdu:
        font.setFamilies(['Liberation Sans', 'Noto Sans', 'DejaVu Sans', 'Arial'])
    font.setPixelSize(max(10, round(img.height() * (0.58 if is_urdu else 0.50))))
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor('#123d6d'))
    p.drawText(QRectF(0, 0, img.width(), img.height()), Qt.AlignmentFlag.AlignCenter, text)
    p.end()
    return img


def _ensure_ui_badge(cache_name, image, resources):
    if resources is not None:
        if not any(existing == cache_name for existing, _ in resources):
            resources.append((cache_name, image))
        return cache_name
    return image_url(image)


def true_false_html(question, content_width, resources):
    """Render True / False statements with [ T ] [ F ] boxes, circles, or blank lines."""
    tf_style = str(question.get('tf_style') or 'boxes')
    if tf_style not in ('boxes', 'circles', 'blank'):
        tf_style = 'boxes'
    raw_items = list(question.get('tf_items') or [])
    raw_html = list(question.get('tf_items_html') or [])
    items = []
    for idx in range(max(len(raw_items), len(raw_html))):
        plain = str(raw_items[idx]).strip() if idx < len(raw_items) else ''
        rich = str(raw_html[idx]).strip() if idx < len(raw_html) else ''
        has_rich = bool(rich) and ('<img' in rich.lower() or bool(_strip_html_tags(rich).strip()))
        if not plain and not has_rich:
            continue
        rendered = render_inline_latex(rich if has_rich else esc(plain), resources)
        items.append((_strip_html_tags(rendered) or plain, rendered))

    q_rtl = direction(str(question.get('text') or '')) == 'rtl'
    rtl_mode = (sum(1 for p, _ in items if direction(p) == 'rtl') > len(items) / 2) if items else q_rtl

    def _response_cell():
        if tf_style == 'blank':
            return (
                '<td width="92" valign="middle" align="center" style="padding:4px 6px">'
                '<p style="margin:0; color:#4a6073; text-align:center"><u>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;</u></p></td>'
            )
        circular = tf_style == 'circles'
        if rtl_mode:
            t_lbl, f_lbl = 'صحیح', 'غلط'
            w, h = (44, 24) if not circular else (48, 24)
        else:
            t_lbl, f_lbl = ('True', 'False') if circular else ('T', 'F')
            w, h = (46, 22) if circular else (26, 22)
        t_src = _ensure_ui_badge(f'tf-{tf_style}-{"ur" if rtl_mode else "en"}-t', _tf_box_png(t_lbl, w, h, circular=circular), resources)
        f_src = _ensure_ui_badge(f'tf-{tf_style}-{"ur" if rtl_mode else "en"}-f', _tf_box_png(f_lbl, w, h, circular=circular), resources)
        col_w = (w * 2) + 28
        imgs = (
            f'<img src="{t_src}" alt="{esc(t_lbl)}" width="{w}" height="{h}">'
            '&nbsp;&nbsp;'
            f'<img src="{f_src}" alt="{esc(f_lbl)}" width="{w}" height="{h}">'
        )
        return f'<td width="{col_w}" valign="middle" align="center" style="padding:4px 4px"><p style="margin:0; text-align:center">{imgs}</p></td>'

    if not items:
        return (
            '<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-top:3px; margin-bottom:4px"><tr>'
            + (_response_cell() + '<td>&nbsp;</td>' if rtl_mode else '<td>&nbsp;</td>' + _response_cell())
            + '</tr></table>'
        )

    parts = ['<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-top:4px; margin-bottom:6px">']
    for idx, (plain, rendered) in enumerate(items, 1):
        is_last = idx == len(items)
        b_bot = '1px solid #96a8b7' if is_last else '1px solid #dce6ee'
        b_top = 'border-top:1px solid #96a8b7; ' if idx == 1 else ''
        bg = ' bgcolor="#f9fbfd"' if idx % 2 == 0 else ''
        item_dir = direction(plain)
        num_txt = _bidi_ltr_badge(f'{idx}.') if rtl_mode or item_dir == 'rtl' else f'{idx}.'
        css_align = _qt_text_align('right' if rtl_mode else 'left', item_dir)
        idx_td = (
            f'<td width="28" valign="middle"{bg} style="{b_top}border-bottom:{b_bot}; padding:6px 4px 6px 8px">'
            f'<p dir="ltr" style="margin:0; color:#123d6d; font-weight:bold; text-align:{"right" if rtl_mode else "left"}"><b>{num_txt}</b></p></td>'
        )
        txt_td = (
            f'<td valign="middle"{bg} style="{b_top}border-bottom:{b_bot}; padding:6px 8px">'
            f'<p dir="{item_dir}" style="margin:0; text-align:{css_align}">{_scale_urdu_runs(rendered, URDU_BODY_PT)}</p></td>'
        )
        resp_td = _response_cell().replace('<td ', f'<td{bg} ', 1).replace('style="padding:', f'style="{b_top}border-bottom:{b_bot}; padding:', 1)
        row_html = f'{resp_td}{txt_td}{idx_td}' if rtl_mode else f'{idx_td}{txt_td}{resp_td}'
        parts.append(f'<tr>{row_html}</tr>')
    parts.append('</table>')
    return ''.join(parts)


@lru_cache(maxsize=2)
def _checkbox_png(logical_size=14):
    scale = 4
    px = int(logical_size * scale)
    img = QImage(px, px, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    stroke = 1.3 * scale
    inset = stroke / 2 + 1.0
    p.setPen(QPen(QColor('#1a3552'), stroke))
    p.setBrush(QColor('#ffffff'))
    p.drawRoundedRect(QRectF(inset, inset, px - inset * 2, px - inset * 2), 2.5 * scale, 2.5 * scale)
    p.end()
    return img


def circle_tick_html(question, content_width, resources):
    """Render rows of selectable choices for circling or ticking checkboxes."""
    mode = str(question.get('ct_mode') or 'circle')
    if mode not in ('circle', 'tick'):
        mode = 'circle'
    raw_items = list(question.get('ct_items') or [])
    rows = []
    for raw in raw_items:
        line = str(raw or '').strip()
        if not line:
            continue
        label = ''
        choices_str = line
        if ':' in line and not line.startswith('http'):
            head, tail = line.split(':', 1)
            if tail.strip():
                label, choices_str = head.strip(), tail.strip()
        if '/' in choices_str:
            choices = [c.strip() for c in choices_str.split('/') if c.strip()]
        elif '|' in choices_str:
            choices = [c.strip() for c in choices_str.split('|') if c.strip()]
        elif ',' in choices_str:
            choices = [c.strip() for c in choices_str.split(',') if c.strip()]
        else:
            choices = [choices_str]
        rows.append((label, choices))
    if not rows:
        return ''

    sample_all = ' '.join(f'{lbl} {" ".join(ch)}' for lbl, ch in rows)
    rtl_mode = direction(sample_all) == 'rtl'
    cb_src = _ensure_ui_badge('ct-checkbox-14', _checkbox_png(14), resources) if mode == 'tick' else ''

    parts = ['<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-top:4px; margin-bottom:6px">']
    for idx, (label, choices) in enumerate(rows, 1):
        is_last = idx == len(rows)
        b_bot = '1px solid #d5e0e8' if not is_last else '1px solid #96a8b7'
        num_txt = _bidi_ltr_badge(f'{idx}.') if rtl_mode else f'{idx}.'
        chip_cells = []
        if label:
            l_dir = direction(label)
            lbl_html = f'<b dir="{l_dir}">{_scale_urdu_runs(render_inline_latex(esc(label), resources), URDU_BODY_PT)}:</b>'
            chip_cells.append(
                f'<td valign="middle" style="padding:3px 10px 3px 2px">'
                f'<p dir="{l_dir}" style="margin:0">{lbl_html}</p></td>'
            )
        for choice in choices:
            c_dir = direction(choice)
            c_html = _scale_urdu_runs(render_inline_latex(esc(choice), resources), URDU_BODY_PT)
            if mode == 'tick':
                cb_img = f'<img src="{cb_src}" alt="[ ]" width="14" height="14">'
                chip_cells.append(
                    f'<td valign="middle" style="padding:3px 14px 3px 2px">'
                    f'<p dir="{c_dir}" style="margin:0">{c_html}&nbsp;{cb_img}</p></td>'
                    if rtl_mode else
                    f'<td valign="middle" style="padding:3px 16px 3px 2px">'
                    f'<p dir="{c_dir}" style="margin:0">{cb_img}&nbsp;{c_html}</p></td>'
                )
            else:
                chip_cells.append(
                    f'<td valign="middle" style="padding:3px 12px">'
                    f'<p dir="{c_dir}" style="margin:0; text-align:center">&nbsp;{c_html}&nbsp;</p></td>'
                )
        if rtl_mode:
            chip_cells.reverse()
        inner_chips = '<table cellspacing="0" cellpadding="0" style="border-collapse:collapse"><tr>' + ''.join(chip_cells) + '</tr></table>'
        idx_td = (
            f'<td width="28" valign="middle" style="border-bottom:{b_bot}; padding:6px 4px">'
            f'<p dir="ltr" style="margin:0; color:#123d6d; font-weight:bold; text-align:{"right" if rtl_mode else "left"}"><b>{num_txt}</b></p></td>'
        )
        body_td = (
            f'<td valign="middle" align="{"right" if rtl_mode else "left"}" style="border-bottom:{b_bot}; padding:5px 6px">'
            f'{inner_chips}</td>'
        )
        parts.append('<tr>' + (f'{body_td}{idx_td}' if rtl_mode else f'{idx_td}{body_td}') + '</tr>')
    parts.append('</table>')
    return ''.join(parts)


@lru_cache(maxsize=8)
def _ordering_box_png(width=30, height=24):
    scale = 4
    w, h = int(width * scale), int(height * scale)
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    stroke = 1.3 * scale
    inset = stroke / 2 + 1.0
    p.setPen(QPen(QColor('#1a3552'), stroke))
    p.setBrush(QColor('#ffffff'))
    p.drawRoundedRect(QRectF(inset, inset, w - inset * 2, h - inset * 2), 2.5 * scale, 2.5 * scale)
    p.end()
    return img


def ordering_html(question, content_width, answers, resources):
    """Render Ordering / Sorting items as number boxes, sequence slots, or a 2-column sort table."""
    mode = str(question.get('order_mode') or 'boxes')
    if mode not in ('boxes', 'sequence', 'sort_two'):
        mode = 'boxes'
    raw_items = [str(x).strip() for x in (question.get('order_items') or []) if str(x).strip()]
    if not raw_items:
        return ''
    rtl_mode = sum(1 for x in raw_items if direction(x) == 'rtl') > len(raw_items) / 2

    if mode == 'sort_two':
        parts = [_word_bank_box_html(raw_items, None, resources, title_override=('الفاظ / اشیاء' if rtl_mode else 'Items to Sort'))]
        col_a = str(question.get('sort_col_a') or '').strip() or ('گروپ الف' if rtl_mode else 'Category A')
        col_b = str(question.get('sort_col_b') or '').strip() or ('گروپ ب' if rtl_mode else 'Category B')
        row_count = max(3, math.ceil(len(raw_items) / 2))
        a_dir, b_dir = direction(col_a), direction(col_b)
        parts.append(
            '<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-top:4px; margin-bottom:6px">'
            '<tr>'
        )
        hdr_a = (
            f'<td width="50%" bgcolor="#e7eef6" style="border:1px solid #8ba0b1; border-bottom:2px solid #5b7a96; padding:6px 8px">'
            f'<p dir="{a_dir}" style="margin:0; color:#123d6d; font-weight:bold; text-align:center"><b>{_scale_urdu_runs(esc(col_a), URDU_BODY_PT)}</b></p></td>'
        )
        hdr_b = (
            f'<td width="50%" bgcolor="#e7eef6" style="border:1px solid #8ba0b1; border-bottom:2px solid #5b7a96; padding:6px 8px">'
            f'<p dir="{b_dir}" style="margin:0; color:#123d6d; font-weight:bold; text-align:center"><b>{_scale_urdu_runs(esc(col_b), URDU_BODY_PT)}</b></p></td>'
        )
        parts.append((hdr_b + hdr_a) if rtl_mode else (hdr_a + hdr_b))
        parts.append('</tr>')
        if answers:
            for r in range(row_count):
                bg = ' bgcolor="#f9fbfd"' if r % 2 == 1 else ''
                parts.append(
                    f'<tr><td height="32"{bg} style="border:1px solid #96a8b7; padding:6px 8px">&nbsp;</td>'
                    f'<td height="32"{bg} style="border:1px solid #96a8b7; padding:6px 8px">&nbsp;</td></tr>'
                )
        parts.append('</table>')
        return ''.join(parts)

    if mode == 'sequence':
        parts = [_word_bank_box_html(raw_items, None, resources, title_override=('ترتیب دیں' if rtl_mode else 'Put in Order'))]
        if answers:
            cols = min(len(raw_items), 4)
            col_widths = _equal_col_widths(cols)
            parts.append('<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-top:4px; margin-bottom:6px">')
            for start in range(0, len(raw_items), cols):
                chunk = raw_items[start:start + cols]
                cells = []
                for offset in range(len(chunk)):
                    num = start + offset + 1
                    pct = col_widths[offset]
                    cells.append(
                        f'<td width="{pct:g}%" style="padding:6px 6px">'
                        f'<p dir="ltr" style="margin:0; color:#123d6d; font-weight:bold"><b>{num}.</b> '
                        '<span style="color:#4a6073"><u>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;</u></span></p></td>'
                    )
                for fill in range(len(chunk), cols):
                    cells.append(f'<td width="{col_widths[fill]:g}%">&nbsp;</td>')
                if rtl_mode:
                    cells.reverse()
                parts.append('<tr>' + ''.join(cells) + '</tr>')
            parts.append('</table>')
        return ''.join(parts)

    # Default 'boxes' mode: each item with a crisp vector numbering box beside it.
    box_src = _ensure_ui_badge('order-box-30x24', _ordering_box_png(30, 24), resources)
    parts = ['<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-top:4px; margin-bottom:6px">']
    for idx, item in enumerate(raw_items, 1):
        i_dir = direction(item)
        css_align = _qt_text_align('right' if rtl_mode else 'left', i_dir)
        b_bot = '1px solid #d5e0e8' if idx < len(raw_items) else '1px solid #96a8b7'
        b_top = 'border-top:1px solid #96a8b7; ' if idx == 1 else ''
        box_td = (
            f'<td width="46" valign="middle" align="center" style="{b_top}border-bottom:{b_bot}; padding:5px 4px">'
            f'<p style="margin:0; text-align:center"><img src="{box_src}" alt="[ ]" width="30" height="24"></p></td>'
        )
        txt_td = (
            f'<td valign="middle" style="{b_top}border-bottom:{b_bot}; padding:6px 8px">'
            f'<p dir="{i_dir}" style="margin:0; text-align:{css_align}">{_scale_urdu_runs(render_inline_latex(esc(item), resources), URDU_BODY_PT)}</p></td>'
        )
        parts.append('<tr>' + (f'{txt_td}{box_td}' if rtl_mode else f'{box_td}{txt_td}') + '</tr>')
    parts.append('</table>')
    return ''.join(parts)


@lru_cache(maxsize=64)
def tracing_row_png(text, style='Four-line English', repeats=4, logical_w=680):
    """Draw a razor-sharp 3x tracing strip with faint guide letters inside ruled lines."""
    scale = 3
    logical_h = 76 if style == 'Four-line English' else 40
    width = int(logical_w * scale)
    height = int(logical_h * scale)
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)

    if style == 'Four-line English':
        for index, ly in enumerate((6, 27, 48, 69)):
            y = ly * scale
            pen = QPen(
                QColor('#46647a') if index in (0, 3) else QColor('#9ab0be'),
                (1.15 if index in (0, 3) else 0.7) * scale,
            )
            if index == 1:
                pen.setStyle(Qt.PenStyle.CustomDashLine)
                pen.setDashPattern([6, 4])
            p.setPen(pen)
            p.drawLine(0, y, width, y)
    else:
        pen = QPen(QColor('#647483'), 0.9 * scale)
        p.setPen(pen)
        y = height - 6 * scale
        p.drawLine(0, y, width, y)

    sample = str(text or '').strip()
    if sample:
        repeats = max(1, min(8, int(repeats or 1)))
        is_urdu = any('\u0600' <= ch <= '\u08ff' for ch in sample)
        font = QFont(register_urdu_font() if is_urdu else 'Liberation Sans')
        if not is_urdu:
            font.setFamilies(['Liberation Sans', 'Noto Sans', 'DejaVu Sans', 'Arial'])
        font_px = round((34 if style == 'Four-line English' else 24) * scale * (0.95 if not is_urdu else 1.0))
        font.setPixelSize(max(12, font_px))
        slot_w = width / repeats
        avail_w = max(24 * scale, slot_w - 10 * scale)
        adv = QFontMetrics(font).horizontalAdvance(sample)
        if adv > avail_w and adv > 0:
            font_px = max(12 * scale, int(font_px * (avail_w / adv)))
            font.setPixelSize(font_px)
        p.setFont(font)
        # First copy slightly darker as a clear model (rightmost for Urdu RTL, leftmost for LTR);
        # subsequent copies light grey for tracing.
        top_y = (8 if style == 'Four-line English' else 2) * scale
        box_h = (44 if style == 'Four-line English' else 32) * scale
        for i in range(repeats):
            slot_idx = (repeats - 1 - i) if is_urdu else i
            p.setPen(QColor('#6b7f91') if i == 0 else QColor('#c3cfd9'))
            slot = QRectF(slot_idx * slot_w + 4 * scale, top_y, slot_w - 8 * scale, box_h)
            align = Qt.AlignmentFlag.AlignRight if is_urdu else Qt.AlignmentFlag.AlignLeft
            p.drawText(slot, int(align | Qt.AlignmentFlag.AlignBottom), sample)
    p.end()
    return image


def tracing_html(question, content_width, resources):
    """Render traceable handwriting practice rows."""
    raw_items = [str(x).strip() for x in (question.get('trace_items') or []) if str(x).strip()]
    if not raw_items:
        return ''
    style = str(question.get('trace_style') or 'Four-line English')
    if style not in ('Four-line English', 'Lines'):
        style = 'Four-line English'
    try:
        repeats = max(1, min(8, int(question.get('trace_repeats') or 4)))
    except (TypeError, ValueError):
        repeats = 4
    logical_h = 76 if style == 'Four-line English' else 40
    parts = []
    for item in raw_items:
        img = tracing_row_png(item, style=style, repeats=repeats, logical_w=max(240, int(content_width)))
        name = f'trace-{len(resources)}'
        resources.append((name, img))
        parts.append(f'<p style="margin:3px 0"><img src="{name}" alt="{esc(item)}" width="{int(content_width)}" height="{logical_h}"></p>')
    return ''.join(parts)


def draw_colour_html(question, content_width, resources):
    """Render 1–4 framed drawing/colouring boxes with configurable size and optional labels."""
    size_map = {'small': 90, 'medium': 140, 'large': 210, 'full': 280}
    box_h = size_map.get(str(question.get('draw_size') or 'medium'), 140)
    try:
        count = max(1, min(4, int(question.get('draw_boxes') or 1)))
    except (TypeError, ValueError):
        count = 1
    labels = [str(x).strip() for x in (question.get('draw_labels') or [])]
    nonempty_labels = [lbl for lbl in labels if lbl]
    rtl_mode = (
        sum(1 for lbl in nonempty_labels if direction(lbl) == 'rtl') > len(nonempty_labels) / 2
        if nonempty_labels
        else direction(str(question.get('text') or '')) == 'rtl'
    )
    col_widths = _equal_col_widths(count)
    cells = []
    for idx in range(count):
        pct = col_widths[idx]
        lbl = labels[idx] if idx < len(labels) else ''
        lbl_html = ''
        if lbl:
            l_dir = direction(lbl)
            lbl_html = (
                f'<p dir="{l_dir}" style="margin:0 0 4px; color:#123d6d; font-size:{CAPTION_PT:g}pt; font-weight:bold; text-align:center">'
                f'<b>{_scale_urdu_runs(esc(lbl), URDU_CAPTION_PT)}</b></p>'
            )
        # Use spacer lines matching target box height so Qt holds vertical size reliably in PDF.
        spacer_lines = max(2, round(box_h / 18))
        spacer = '<br>'.join('&nbsp;' for _ in range(spacer_lines))
        cells.append(
            f'<td width="{pct:g}%" valign="top" style="border:1.5px solid #5f768a; background:#ffffff; padding:6px 8px">'
            f'{lbl_html}'
            f'<table width="100%" cellspacing="0" cellpadding="0"><tr><td height="{box_h}" valign="middle">{spacer}</td></tr></table>'
            '</td>'
        )
    if rtl_mode:
        cells.reverse()
    parts = ['<table width="100%" cellspacing="6" cellpadding="0" style="border-collapse:separate; margin-top:4px; margin-bottom:6px"><tr>']
    parts.extend(cells)
    parts.append('</tr></table>')
    return ''.join(parts)


COUNTING_SYMBOLS = ('circle', 'star', 'heart', 'square', 'triangle', 'diamond', 'apple')


def _draw_counting_shape(painter, symbol, cx, cy, r):
    painter.save()
    colors = {
        'circle': ('#2f6fa7', '#123d6d'),
        'star': ('#f0c43d', '#9e7811'),
        'heart': ('#d95f6f', '#8c2635'),
        'square': ('#3d9b8f', '#195e55'),
        'triangle': ('#e58f48', '#8f4d18'),
        'diamond': ('#6e78c9', '#31397d'),
        'apple': ('#d64f4f', '#7e2222'),
    }
    fill_hex, stroke_hex = colors.get(symbol, ('#2f6fa7', '#123d6d'))
    painter.setBrush(QBrush(QColor(fill_hex)))
    painter.setPen(QPen(QColor(stroke_hex), max(1.5, r * 0.14)))
    if symbol == 'circle':
        painter.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))
    elif symbol == 'square':
        s = r * 1.72
        painter.drawRoundedRect(QRectF(cx - s / 2, cy - s / 2, s, s), r * 0.2, r * 0.2)
    elif symbol == 'triangle':
        poly = QPolygonF([
            QPointF(cx, cy - r * 1.05),
            QPointF(cx + r * 1.05, cy + r * 0.85),
            QPointF(cx - r * 1.05, cy + r * 0.85),
        ])
        painter.drawPolygon(poly)
    elif symbol == 'diamond':
        poly = QPolygonF([
            QPointF(cx, cy - r * 1.05),
            QPointF(cx + r * 0.9, cy),
            QPointF(cx, cy + r * 1.05),
            QPointF(cx - r * 0.9, cy),
        ])
        painter.drawPolygon(poly)
    elif symbol == 'star':
        pts = []
        for i in range(10):
            angle = math.radians(i * 36 - 90)
            rad = r * 1.1 if i % 2 == 0 else r * 0.48
            pts.append(QPointF(cx + rad * math.cos(angle), cy + rad * math.sin(angle)))
        painter.drawPolygon(QPolygonF(pts))
    elif symbol == 'heart':
        path = QPainterPath()
        path.moveTo(cx, cy + r * 0.9)
        path.cubicTo(cx - r * 1.35, cy + r * 0.05, cx - r * 1.1, cy - r * 1.05, cx, cy - r * 0.3)
        path.cubicTo(cx + r * 1.1, cy - r * 1.05, cx + r * 1.35, cy + r * 0.05, cx, cy + r * 0.9)
        painter.drawPath(path)
    elif symbol == 'apple':
        painter.drawEllipse(QRectF(cx - r * 0.92, cy - r * 0.65, r * 1.84, r * 1.6))
        painter.setPen(QPen(QColor('#4d331d'), max(2.0, r * 0.16), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(cx, cy - r * 0.65), QPointF(cx + r * 0.15, cy - r * 1.08))
        painter.setBrush(QBrush(QColor('#3c9956')))
        painter.setPen(QPen(QColor('#1e5c2f'), max(1.0, r * 0.08)))
        leaf = QPolygonF([
            QPointF(cx + r * 0.1, cy - r * 0.85),
            QPointF(cx + r * 0.65, cy - r * 1.05),
            QPointF(cx + r * 0.42, cy - r * 0.62),
        ])
        painter.drawPolygon(leaf)
    painter.restore()


@lru_cache(maxsize=64)
def counting_symbols_png(symbol, count, max_w=460):
    """Render a crisp 3x grid of countable shapes."""
    count = max(1, min(20, int(count or 1)))
    per_row = min(count, 10)
    rows = math.ceil(count / per_row)
    cell = 38
    logical_w = max(80, min(max_w, per_row * cell + 16))
    logical_h = rows * cell + 10
    scale = 3
    img = QImage(int(logical_w * scale), int(logical_h * scale), QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for i in range(count):
        r, c = divmod(i, per_row)
        cx = (8 + c * cell + cell / 2) * scale
        cy = (5 + r * cell + cell / 2) * scale
        _draw_counting_shape(p, symbol, cx, cy, 12.5 * scale)
    p.end()
    return img


@lru_cache(maxsize=32)
def counting_symbol_icon(symbol, size=22):
    """Render a single counting shape icon for UI selectors."""
    side = max(16, int(size))
    img = QImage(side * 2, side * 2, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    _draw_counting_shape(p, symbol, side, side, side * 0.72)
    p.end()
    return img


def counting_html(question, content_width, resources):
    """Render printable counting rows with crisp vector shapes and an answer box."""
    raw_items = [item for item in (question.get('count_items') or []) if isinstance(item, dict)]
    if not raw_items:
        return ''
    labels_nonempty = [str(item.get('label') or '').strip() for item in raw_items if str(item.get('label') or '').strip()]
    rtl_mode = (
        sum(1 for l in labels_nonempty if direction(l) == 'rtl') > len(labels_nonempty) / 2
        if labels_nonempty
        else direction(str(question.get('text') or '')) == 'rtl'
    )
    box_src = _ensure_ui_badge('order-box-46x32', _ordering_box_png(46, 32), resources)
    parts = ['<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-top:4px; margin-bottom:6px">']
    for idx, item in enumerate(raw_items, 1):
        symbol = str(item.get('symbol') or 'circle')
        if symbol not in COUNTING_SYMBOLS:
            symbol = 'circle'
        try:
            count = max(1, min(20, int(item.get('count') or 1)))
        except (TypeError, ValueError):
            count = 1
        label = str(item.get('label') or '').strip()
        img = counting_symbols_png(symbol, count, max_w=max(260, int(content_width * 0.72)))
        per_row = min(count, 10)
        rows = math.ceil(count / per_row)
        logical_w = max(80, min(int(content_width * 0.72), per_row * 38 + 16))
        logical_h = rows * 38 + 10
        name = f'count-{len(resources)}'
        resources.append((name, img))
        b_bot = '1px solid #d5e0e8' if idx < len(raw_items) else '1px solid #96a8b7'
        b_top = 'border-top:1px solid #96a8b7; ' if idx == 1 else ''
        bg = ' bgcolor="#f9fbfd"' if idx % 2 == 0 else ''
        lbl_html = ''
        if label:
            l_dir = direction(label)
            l_align = _qt_text_align('right' if rtl_mode else 'left', l_dir)
            lbl_html = f'<p dir="{l_dir}" style="margin:2px 0 0; font-size:{CAPTION_PT:g}pt; color:#4b6073; text-align:{l_align}">{_scale_urdu_runs(esc(label), URDU_CAPTION_PT)}</p>'
        num_txt = _bidi_ltr_badge(f'{idx}.') if rtl_mode else f'{idx}.'
        idx_td = (
            f'<td width="28" valign="middle"{bg} style="{b_top}border-bottom:{b_bot}; padding:6px 4px 6px 8px">'
            f'<p dir="ltr" style="margin:0; color:#123d6d; font-weight:bold; text-align:{"right" if rtl_mode else "left"}"><b>{num_txt}</b></p></td>'
        )
        shapes_align = 'right' if rtl_mode else 'left'
        shapes_td = (
            f'<td valign="middle" align="{shapes_align}"{bg} style="{b_top}border-bottom:{b_bot}; padding:6px 8px">'
            f'<p style="margin:0; text-align:{shapes_align}"><img src="{name}" alt="{count} {symbol}" width="{logical_w}" height="{logical_h}"></p>{lbl_html}</td>'
        )
        eq_cell = '<td valign="middle" style="padding:0 6px"><p style="margin:0; font-size:13pt; font-weight:bold; color:#123d6d"><b>=</b></p></td>'
        box_cell = f'<td valign="middle" align="center"><p style="margin:0"><img src="{box_src}" alt="[ ]" width="46" height="32"></p></td>'
        ans_inner = f'{box_cell}{eq_cell}' if rtl_mode else f'{eq_cell}{box_cell}'
        ans_td = (
            f'<td width="110" valign="middle" align="center"{bg} style="{b_top}border-bottom:{b_bot}; padding:6px 8px">'
            f'<table cellspacing="0" cellpadding="0" style="border-collapse:collapse"><tr>{ans_inner}</tr></table></td>'
        )
        row_html = f'{ans_td}{shapes_td}{idx_td}' if rtl_mode else f'{idx_td}{shapes_td}{ans_td}'
        parts.append(f'<tr>{row_html}</tr>')
    parts.append('</table>')
    return ''.join(parts)


def picture_choice_html(question, content_width, resources, rtl=None, max_cols=None):
    """Render per-option image cards with circular (A)(B)(C)(D) badges and optional captions."""
    pic_opts = [item for item in (question.get('picture_options') or []) if isinstance(item, dict) and (item.get('image') or str(item.get('label') or '').strip())]
    if not pic_opts:
        return ''
    count = len(pic_opts)
    try:
        requested = int(max_cols if max_cols is not None else (question.get('mcq_columns') or 0))
    except (TypeError, ValueError):
        requested = 0
    if requested in (1, 2, 3, 4):
        cols = min(count, requested) if count > 0 else 1
    else:
        cols = min(4, max(2, count)) if count > 1 else 1
    col_widths = _equal_col_widths(cols)
    inner_w = max(80, int(content_width / cols) - 24)
    media_h = 112 if cols == 1 else (96 if cols <= 3 else 82)
    badge_size = 18
    if rtl is None:
        rtl_mode = direction(str(question.get('text') or '')) == 'rtl'
    else:
        rtl_mode = bool(rtl)

    parts = ['<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-top:4px; margin-bottom:6px">']
    for start in range(0, count, cols):
        chunk = pic_opts[start:start + cols]
        cells = []
        for offset, item in enumerate(chunk):
            idx = start + offset
            letter = chr(65 + idx) if idx < 26 else str(idx + 1)
            badge_src = _ensure_choice_badge_resource(letter, resources, logical_size=badge_size)
            badge_img = f'<img src="{badge_src}" alt="{esc(letter)}" width="{badge_size}" height="{badge_size}">'
            img_html = '&nbsp;'
            raw_b64 = item.get('image', '')
            if raw_b64:
                try:
                    img = QImage.fromData(base64.b64decode(raw_b64, validate=True))
                except (ValueError, TypeError):
                    img = QImage()
                if not img.isNull():
                    sz = img.size()
                    sz.scale(inner_w, media_h, Qt.AspectRatioMode.KeepAspectRatio)
                    name = f'pic-opt-{len(resources)}'
                    resources.append((name, img))
                    img_html = f'<img src="{name}" width="{max(1, sz.width())}" height="{max(1, sz.height())}">'
            label = str(item.get('label') or '').strip()
            lbl_html = ''
            if label:
                l_dir = direction(label)
                lbl_html = f'<p dir="{l_dir}" style="margin:4px 0 0; font-size:{CAPTION_PT:g}pt; text-align:center">{_scale_urdu_runs(esc(label), URDU_CAPTION_PT)}</p>'
            pct = col_widths[offset]
            cells.append(
                f'<td width="{pct:g}%" valign="top" align="center" style="border:1px solid #c3d0da; padding:6px 6px">'
                f'<p style="margin:0 0 4px; text-align:{"right" if rtl_mode else "left"}">{badge_img}</p>'
                f'<table width="100%" cellspacing="0" cellpadding="0"><tr>'
                f'<td height="{media_h + 2}" valign="middle" align="center">{img_html}</td></tr></table>'
                f'{lbl_html}</td>'
            )
        for fill in range(len(chunk), cols):
            cells.append(f'<td width="{col_widths[fill]:g}%" style="border:0; padding:6px">&nbsp;</td>')
        if rtl_mode:
            cells.reverse()
        parts.append('<tr>' + ''.join(cells) + '</tr>')
    parts.append('</table>')
    return ''.join(parts)


def exam_total_marks(exam):
    """Return total marks computed from sections (falling back to per-question / sub-question marks)."""
    def _question_marks(q):
        if not isinstance(q, dict):
            return 0
        try:
            q_m = max(0, int(q.get('marks') or 0))
        except (TypeError, ValueError):
            q_m = 0
        if q_m > 0:
            return q_m
        sub_total = 0
        for sub in (q.get('subquestions') or []):
            if isinstance(sub, dict):
                try:
                    sub_total += max(0, int(sub.get('marks') or 0))
                except (TypeError, ValueError):
                    pass
        return sub_total

    def _section_effective_marks(sec):
        if not isinstance(sec, dict):
            return 0
        marks_per_q = int(sec.get('marks_per_q') or 0)
        attempt_count = int(sec.get('attempt_count') or 0)
        own = attempt_count * marks_per_q if marks_per_q > 0 and attempt_count > 0 else 0
        if own == 0:
            own = sum(_question_marks(q) for q in (sec.get('questions') or []))
        children = sum(_section_effective_marks(child) for child in (sec.get('sections') or []) if isinstance(child, dict))
        return own + children

    return sum(_section_effective_marks(sec) for sec in (exam.get('sections') or []) if isinstance(sec, dict))


def running_document(exam, part):
    doc = QTextDocument()
    doc.setDocumentMargin(0)
    doc.setDefaultFont(QFont(register_urdu_font(), 9))
    locked = is_branding_locked()
    saved = exam.get('paper_edits', {}).get(part)
    if saved is not None and not (locked and part == 'header'):
        doc.setHtml(saved)
        return doc
    if part == 'header':
        left = FIXED_SCHOOL_NAME if locked else (exam.get('school') or 'Question paper')
        right = exam.get('test', '')
    else:
        left = ' - '.join(str(exam.get(k) or '').strip() for k in ('subject', 'class') if str(exam.get(k) or '').strip())
        right = 'Page {page} of {pages}'
    doc.setHtml(f'<table width="100%" cellpadding="0" cellspacing="0"><tr>'
                f'<td width="50%">{esc(left)}</td><td align="right">{esc(right)}</td></tr></table>')
    return doc


def draw_running_document(painter, template, rect, page, pages):
    doc = template.clone()
    for field, value in (('{page}', page), ('{pages}', pages)):
        cursor = doc.find(field)
        while not cursor.isNull():
            cursor.insertText(str(value))
            cursor = doc.find(field, cursor)
    doc.setTextWidth(rect.width())
    scale = min(1., rect.height() / max(1., doc.size().height()))
    painter.save()
    painter.translate(rect.left(), rect.top())
    painter.scale(scale, scale)
    doc.drawContents(painter)
    painter.restore()


def make_document(exam, answers=True, content_width=680, portable=False, preview_only=False):
    doc = QTextDocument()
    doc.setDefaultFont(_body_font()); doc.setDocumentMargin(0)
    if not preview_only:
        saved = exam.get('paper_edits', {}).get(body_key(answers))
        if saved is not None and body_edit_matches_outline(exam, saved):
            doc.setHtml(saved)
            return doc
    resources = []
    parts = ['<html><body style="color:#17222c">']
    if not preview_only:
        # The first-page masthead is deliberately part of the body document: it
        # remains editable in the paper editor, survives saved layouts, and is
        # rendered identically in the preview and PDF.
        locked = is_branding_locked()
        logo_html = ''
        logo = QImage()
        if locked:
            logo = bundled_school_logo()
        else:
            logo_data = exam.get('school_logo', '')
            if logo_data:
                try:
                    logo = QImage.fromData(base64.b64decode(logo_data, validate=True))
                except (ValueError, TypeError):
                    logo = QImage()
        if not logo.isNull():
            size = logo.size(); size.scale(90, 60, Qt.AspectRatioMode.KeepAspectRatio)
            resources.append(('school-logo', logo))
            logo_html = f'<img src="school-logo" width="{size.width()}" height="{size.height()}">'
        school = FIXED_SCHOOL_NAME if locked else ' '.join(str(exam.get('school') or '').split())
        title = exam.get('test', '')
        # Keep the brand wordmark and a campus name distinct. A saved school name
        # such as "DAR-E-ARQAM SCHOOLS" must not repeat the masthead wordmark.
        display_school = re.sub(r'^\s*DAR[\s-]*E[\s-]*ARQAM(?:\s+SCHOOLS?)?\s*[,·\-–—]*\s*', '', school, flags=re.IGNORECASE).strip()
        # Qt's rich-text engine uses Revue automatically on installations where
        # the school has supplied it; the display fallbacks keep exported PDFs
        # professional without weakening Urdu support in the document body.
        revue = f"'{register_brand_font().replace(chr(39), '')}', 'Noto Sans', 'DejaVu Sans'"
        navy, blue, gold, mist, line = '#123d6d', '#2f6fa7', '#d9ad36', '#f6f8fa', '#8ba0b1'
        subject, grade = str(exam.get('subject') or '—'), str(exam.get('class') or '—')
        duration, marks = str(exam.get('time') or '—'), str(exam.get('marks') or '—')
        code, session = str(exam.get('code') or '').strip(), str(exam.get('session') or '').strip()
        paper_date, syllabus = str(exam.get('paper_date') or '').strip(), str(exam.get('syllabus') or '').strip()

        # Formal school letterhead, intentionally modelled as one compact
        # examination record rather than separate "dashboard" cards. It prints
        # cleanly in grayscale and remains legible on lower-quality printers.
        parts.append('<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse"><tr>')
        if logo_html:
            parts.append(f'<td width="72" valign="middle" align="center">{logo_html}</td>')
        else:
            parts.append(f'<td width="72" valign="middle" align="center"><p style="color:{navy}; font-family:{revue}; font-size:15pt; font-weight:bold; margin:0">DA</p></td>')
        parts.append('<td valign="middle">')
        parts.append(f'<p style="color:{navy}; font-family:{revue}; font-size:16pt; font-weight:bold; letter-spacing:1px; margin:0">DAR-E-ARQAM</p>')
        if display_school:
            parts.append(f'<p dir="{direction(display_school)}" style="color:#273c4d; font-size:9pt; font-weight:bold; letter-spacing:1px; margin:1px 0 0">{esc(display_school)}</p>')
        parts.append('</td>')
        parts.append(f'<td width="145" align="right" valign="middle">')
        if code:
            parts.append(f'<p style="color:{blue}; font-size:7pt; font-weight:bold; letter-spacing:1px; margin:0">PAPER CODE · {esc(code)}</p>')
        if session:
            parts.append(f'<p style="color:{gold}; font-size:7pt; font-weight:bold; letter-spacing:1px; margin:2px 0 0">{esc(session)}</p>')
        if not code and not session:
            parts.append(f'<p style="color:{blue}; font-size:7pt; font-weight:bold; letter-spacing:1px; margin:0">EXAMINATION PAPER</p>')
        parts.append('</td>')
        parts.append(f'</tr></table><p style="border-bottom:2px solid {navy}; margin:2px 0 3px"></p>')
        parts.append(f'<table width="100%" cellspacing="0" cellpadding="3" style="border-collapse:collapse; border:1px solid {line}" bgcolor="{mist}">')
        parts.append('<tr>')
        parts.append(f'<td width="30%" valign="top"><p style="font-size:8pt; margin:0"><b>Subject:</b> {esc(subject)}</p><p style="font-size:8pt; margin:2px 0 0"><b>Duration:</b> {esc(duration)}</p></td>')
        parts.append(f'<td width="40%" valign="middle" align="center" style="border-left:1px solid {line}; border-right:1px solid {line}"><p style="color:#5c7181; font-size:7pt; font-weight:bold; letter-spacing:1px; margin:0">TEST TITLE</p><p style="color:{navy}; font-size:11pt; font-weight:bold; margin:2px 0 0">{esc(title or "QUESTION PAPER")}</p>')
        if paper_date or syllabus:
            details = '  •  '.join(filter(None, (f'Paper date: {paper_date}' if paper_date else '', f'Syllabus: {syllabus}' if syllabus else '')))
            parts.append(f'<p style="color:#5c7181; font-size:7pt; margin:2px 0 0">{esc(details)}</p>')
        parts.append('</td>')
        parts.append(f'<td width="30%" valign="top" align="right"><p style="font-size:8pt; margin:0"><b>Class:</b> {esc(grade)}</p><p style="font-size:8pt; margin:2px 0 0"><b>Total Marks:</b> {esc(marks)}</p></td>')
        parts.append(f'</tr><tr><td colspan="3" style="border-top:1px solid {line}"><table width="100%" cellspacing="0" cellpadding="0"><tr>')
        for width, label, value in ((48, 'Name', '________________________________'), (27, 'Roll no.', '____________'), (25, 'Date', '____________')):
            parts.append(f'<td width="{width}%"><p style="font-size:8pt; margin:2px 0"><b>{label}:</b> {value}</p></td>')
        parts.append('</tr></table></td></tr></table><p style="margin:4px 0 2px"></p>')
        instructions = str(exam.get('instructions') or '').strip()
        if instructions:
            inst_dir = direction(instructions)
            inst_align = _qt_text_align('right' if inst_dir == 'rtl' else 'left', inst_dir)
            inst_label = 'ہدایات:' if inst_dir == 'rtl' else 'Instructions:'
            inst_border = 'border-right:3px solid #123d6d; border-top:1px solid #cbd7e2; border-bottom:1px solid #cbd7e2; border-left:1px solid #cbd7e2' if inst_dir == 'rtl' else 'border-left:3px solid #123d6d; border-top:1px solid #cbd7e2; border-bottom:1px solid #cbd7e2; border-right:1px solid #cbd7e2'
            inst_body = _scale_urdu_runs(esc(instructions), URDU_CAPTION_PT)
            parts.append(
                f'<table width="100%" cellspacing="0" cellpadding="0" bgcolor="#f8fafc" style="border-collapse:collapse; margin-top:2px; margin-bottom:6px">'
                f'<tr><td dir="{inst_dir}" style="{inst_border}; padding:5px 10px">'
                f'<p dir="{inst_dir}" style="margin:0; font-size:{CAPTION_PT:g}pt; color:#273c4d; text-align:{inst_align}">'
                f'<b style="color:#123d6d">{_scale_urdu_runs(esc(inst_label), URDU_CAPTION_PT)}</b> {inst_body}</p></td></tr></table>'
            )
    rendered_sections = [0]
    running_q_number = [0]

    def append_section(section, path):
        if not isinstance(section, dict):
            return
        depth = len(path) - 1
        is_first = rendered_sections[0] == 0
        rendered_sections[0] += 1
        continue_num = bool(section.get('continue_numbering', False))
        if not continue_num:
            running_q_number[0] = 0

        title = str(section.get('name') or '')
        title_dir = direction(title)
        desc = str(section.get('desc') or '').strip()
        children = [child for child in (section.get('sections') or []) if isinstance(child, dict)]
        is_subject_banner = depth == 0 and (bool(section.get('is_subject')) or bool(children))
        page_break = 'page-break-before:always; ' if section.get('page_break') and not is_first else ''

        marks_text = ''
        marks_per_q = int(section.get('marks_per_q') or 0)
        attempt_count = int(section.get('attempt_count') or 0)
        own_total = attempt_count * marks_per_q if marks_per_q > 0 and attempt_count > 0 else 0
        child_total = sum(section_total_marks(child) for child in children)
        if child_total > 0:
            marks_text = f'{own_total + child_total} marks'
        elif own_total > 0:
            marks_text = f'{attempt_count} × {marks_per_q} = {own_total} marks'

        sec_anchor = f"section-{'.'.join(str(i) for i in path)}"
        desc_dir = direction(desc)
        title_align = _qt_text_align('right' if title_dir == 'rtl' else 'left', title_dir)
        desc_align = _qt_text_align('right' if desc_dir == 'rtl' else 'left', desc_dir)

        if is_subject_banner:
            banner_title = _scale_urdu_runs(esc(title), 14.5) if title else '&nbsp;'
            title_markup = f'<a name="{sec_anchor}"><b>{banner_title}</b></a>'
            accent = 'border-right:4px solid #123d6d' if title_dir == 'rtl' else 'border-left:4px solid #123d6d'
            title_cell = (
                f'<td width="72%" valign="middle" style="border-top:2px solid #123d6d; border-bottom:1px solid #8ba0b1; {accent}; padding:6px 10px">'
                f'<p dir="{title_dir}" style="font-size:12.5pt; color:#123d6d; font-weight:bold; margin:0; text-align:{title_align}">{title_markup}</p>'
                + (
                    f'<p dir="{desc_dir}" style="color:#273c4d; font-size:9pt; margin:2px 0 0 0; text-align:{desc_align}">'
                    f'{_scale_urdu_runs(esc(desc), 11)}</p>' if desc else ''
                )
                + '</td>'
            )
            marks_align = 'left' if title_dir == 'rtl' else 'right'
            marks_cell = (
                f'<td width="28%" valign="middle" align="{marks_align}" style="border-top:2px solid #123d6d; border-bottom:1px solid #8ba0b1; padding:6px 10px">'
                f'<p style="color:#123d6d; font-size:9.5pt; font-weight:bold; margin:0; text-align:{marks_align}">{esc(marks_text) if marks_text else "&nbsp;"}</p></td>'
            )
            row_cells = f'{marks_cell}{title_cell}' if title_dir == 'rtl' else f'{title_cell}{marks_cell}'
            parts.append(
                f'<table width="100%" cellspacing="0" cellpadding="0" bgcolor="#eef3f8" '
                f'style="{page_break}border-collapse:collapse; margin-top:12px; margin-bottom:6px"><tr>{row_cells}</tr></table>'
            )
        else:
            if depth == 0:
                title_size, urdu_title_pt, title_color, top_margin, rule_color, meta_size, urdu_meta_pt, marks_size = '11.5pt', 13.5, '#123d6d', 12, '#b8c8d6', '9pt', 11, '9.5pt'
            elif depth == 1:
                title_size, urdu_title_pt, title_color, top_margin, rule_color, meta_size, urdu_meta_pt, marks_size = '11pt', 13, '#1b4d80', 10, '#c8d5e0', '9pt', 11, '9pt'
            else:
                title_size, urdu_title_pt, title_color, top_margin, rule_color, meta_size, urdu_meta_pt, marks_size = '10.5pt', 12.5, '#273c4d', 8, '#dae3eb', '8.5pt', 10.5, '8.5pt'

            sec_title = _scale_urdu_runs(esc(title), urdu_title_pt) if title else '&nbsp;'
            title_markup = f'<a name="{sec_anchor}"><b>{sec_title}</b></a>'
            desc_html = _scale_urdu_runs(esc(desc), urdu_meta_pt) if desc else ''
            marks_align = 'left' if title_dir == 'rtl' else 'right'
            accent_pad = ''
            if depth >= 2:
                accent_pad = 'border-right:2px solid #9ab0c1; padding-right:7px; ' if title_dir == 'rtl' else 'border-left:2px solid #9ab0c1; padding-left:7px; '

            if desc:
                if depth >= 2:
                    main_cell = (
                        f'<td width="68%" valign="top" style="{accent_pad}border-bottom:1px solid {rule_color}; padding-bottom:4px">'
                        f'<p dir="{title_dir}" style="font-size:{title_size}; color:{title_color}; font-weight:bold; margin:0; text-align:{title_align}">{title_markup}</p>'
                        f'<p dir="{desc_dir}" style="color:#273c4d; font-size:{meta_size}; margin:2px 0 0 0; text-align:{desc_align}">{desc_html}</p></td>'
                    )
                    marks_cell = (
                        f'<td width="32%" valign="bottom" align="{marks_align}" style="border-bottom:1px solid {rule_color}; padding-bottom:4px">'
                        f'<p style="color:{title_color}; font-size:{marks_size}; font-weight:bold; margin:0; text-align:{marks_align}">{esc(marks_text) if marks_text else "&nbsp;"}</p></td>'
                    )
                    row_cells = f'{marks_cell}{main_cell}' if title_dir == 'rtl' else f'{main_cell}{marks_cell}'
                    parts.append(
                        f'<table width="100%" cellspacing="0" cellpadding="0" style="{page_break}border-collapse:collapse; margin-top:{top_margin}px; margin-bottom:5px"><tr>{row_cells}</tr></table>'
                    )
                else:
                    parts.append(
                        f'<p dir="{title_dir}" style="{page_break}font-size:{title_size}; color:{title_color}; font-weight:bold; margin-top:{top_margin}px; margin-bottom:2px; text-align:{title_align}">{title_markup}</p>'
                    )
                    desc_cell = (
                        f'<td width="68%" valign="top" style="border-bottom:1px solid {rule_color}; padding-bottom:4px">'
                        f'<p dir="{desc_dir}" style="color:#273c4d; font-size:{meta_size}; margin:0; text-align:{desc_align}">{desc_html}</p></td>'
                    )
                    marks_cell = (
                        f'<td width="32%" valign="top" align="{marks_align}" style="border-bottom:1px solid {rule_color}; padding-bottom:4px">'
                        f'<p style="color:{title_color}; font-size:{marks_size}; font-weight:bold; margin:0; text-align:{marks_align}">{esc(marks_text) if marks_text else "&nbsp;"}</p></td>'
                    )
                    row_cells = f'{marks_cell}{desc_cell}' if title_dir == 'rtl' else f'{desc_cell}{marks_cell}'
                    parts.append(
                        f'<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-top:1px; margin-bottom:5px"><tr>{row_cells}</tr></table>'
                    )
            elif marks_text:
                title_cell = (
                    f'<td width="68%" valign="bottom" style="{accent_pad}border-bottom:1px solid {rule_color}; padding-bottom:4px">'
                    f'<p dir="{title_dir}" style="font-size:{title_size}; color:{title_color}; font-weight:bold; margin:0; text-align:{title_align}">{title_markup}</p></td>'
                )
                marks_cell = (
                    f'<td width="32%" valign="bottom" align="{marks_align}" style="border-bottom:1px solid {rule_color}; padding-bottom:4px">'
                    f'<p style="color:{title_color}; font-size:{marks_size}; font-weight:bold; margin:0; text-align:{marks_align}">{esc(marks_text)}</p></td>'
                )
                row_cells = f'{marks_cell}{title_cell}' if title_dir == 'rtl' else f'{title_cell}{marks_cell}'
                parts.append(
                    f'<table width="100%" cellspacing="0" cellpadding="0" style="{page_break}border-collapse:collapse; margin-top:{top_margin}px; margin-bottom:5px"><tr>{row_cells}</tr></table>'
                )
            elif not (preview_only and not title and not desc and not marks_text):
                parts.append(
                    f'<p dir="{title_dir}" style="{page_break}font-size:{title_size}; color:{title_color}; font-weight:bold; margin-top:{top_margin}px; margin-bottom:4px; text-align:{title_align}">{title_markup}</p>'
                )

        fallbacks = {
            'Fill in the blanks': 'Fill in the blanks:',
            'True / False': 'Write True or False:',
            'Match Columns': 'Match Column A with Column B:',
            'Circle / tick': 'Circle or tick the correct option:',
            'Ordering / sorting': 'Arrange or sort the items below:',
            'Tracing / handwriting': 'Trace and write neatly:',
            'Draw / colour': 'Draw and colour in the box below:',
            'Counting': 'Count the objects and write the number:',
        }

        for index, q in enumerate(section.get('questions', []), 1):
            question_id = section_anchor_id(path, index)
            raw_typ = q.get('type', '')
            typ = normalize_question_type(raw_typ)
            if q.get('page_break_before'):
                parts.append('<p style="page-break-before:always; margin:0; font-size:1pt">&nbsp;</p>')
            if q.get('show_or'):
                or_rtl = direction(str(q.get('text') or '') or title) == 'rtl'
                or_label = '— یا —' if or_rtl else '— OR —'
                parts.append(
                    f'<p dir="{"rtl" if or_rtl else "ltr"}" style="margin:6px 0 2px; color:#52667a; font-size:9pt; font-weight:bold; text-align:center">'
                    f'<b>{_scale_urdu_runs(esc(or_label), URDU_CAPTION_PT)}</b></p>'
                )
            running_q_number[0] += 1
            display_num = running_q_number[0]
            if typ == 'Comprehension / Sub-questions':
                has_passage = bool(str(q.get('passage') or '').strip()) or '<img' in str(q.get('passage_html') or '').lower()
                fallback = (
                    'Read the passage and answer the questions below:'
                    if (has_passage or raw_typ == 'Comprehension passage')
                    else 'Answer the following parts:'
                )
            else:
                fallback = fallbacks.get(typ, '')
            q_html = question_markup(q, display_num, question_id, fallback_text=fallback, resources=resources)
            if typ == 'Fill in the blanks':
                q_html = _render_blanks_in_html(q_html)
            try:
                q_marks = int(q.get('marks') or 0)
            except (TypeError, ValueError):
                q_marks = 0
            if q_marks > 0:
                q_dir = direction(str(q.get('text') or '') or fallback)
                m_align = 'left' if q_dir == 'rtl' else 'right'
                m_badge = f'<p style="margin:9px 0 3px; color:#123d6d; font-size:9pt; font-weight:bold; text-align:{m_align}"><b>[{q_marks}]</b></p>'
                p_cell = f'<td width="90%" valign="top">{q_html}</td>'
                m_cell = f'<td width="10%" valign="top" align="{m_align}">{m_badge}</td>'
                parts.append(
                    '<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse"><tr>'
                    + (f'{m_cell}{p_cell}' if q_dir == 'rtl' else f'{p_cell}{m_cell}')
                    + '</tr></table>'
                )
            else:
                parts.append(q_html)
            # Legacy papers stored formulae separately. New papers have them
            # in text_html and must not be duplicated below the question.
            if q.get('equation') and 'Equation:' not in q.get('text_html', ''):
                try:
                    formula = QImage.fromData(base64.b64decode(q.get('equation_image', ''), validate=True))
                except (ValueError, TypeError):
                    formula = QImage()
                if formula.isNull():
                    from .equations import render_equation
                    formula = render_equation(q['equation'])
                name = f'equation{len(resources)}'
                resources.append((name, formula))
                scale = min(0.295, content_width / max(1, formula.width()), 210 / max(1, formula.height()))
                equation_alt = esc(q['equation'])
                parts.append(f'<p dir="ltr" style="margin:3px 0"><img src="{name}" alt="Equation: {equation_alt}" width="{max(1, round(formula.width() * scale))}" height="{max(1, round(formula.height() * scale))}"></p>')
            if q.get('image'):
                try:
                    data = base64.b64decode(q['image'], validate=True)
                    img = QImage.fromData(data)
                    if not img.isNull():
                        name = f'image{len(resources)}'; resources.append((name, img))
                        width, height, offset = image_geometry(img, q.get('image_width', .45), q.get('image_x', 0.), content_width)
                        y = max(0., min(1., float(q.get('image_y', 0.)))) * (IMAGE_PLACEMENT_HEIGHT - height)
                        parts.append(f'<p style="margin-top:{y:.0f}px; margin-left:{offset:.0f}px"><img src="{name}" width="{max(1, round(width))}" height="{max(1, round(height))}"></p>')
                except (ValueError, TypeError): pass
            q_text = str(q.get('text') or '')
            q_rtl = True if direction(q_text) == 'rtl' else (False if q_text.strip() else None)
            if typ == 'Multiple choice':
                mcq_mode = str(q.get('mcq_mode') or '').strip().lower()
                has_text_opts = any(str(o).strip() for o in (q.get('options') or [])) or any(
                    '<img' in str(h).lower() or _strip_html_tags(h).strip() for h in (q.get('options_html') or [])
                )
                use_picture = (
                    mcq_mode == 'picture'
                    or (not mcq_mode and raw_typ == 'Picture choice')
                    or (not mcq_mode and bool(q.get('picture_options')) and not has_text_opts)
                )
                if use_picture and q.get('picture_options'):
                    parts.append(picture_choice_html(q, content_width, resources, rtl=q_rtl, max_cols=q.get('mcq_columns')))
                else:
                    parts.append(choice_grid(q.get('options', []), doc.defaultFont(), content_width, options_html=q.get('options_html'), resources=resources, rtl=q_rtl, max_cols=q.get('mcq_columns')))
            elif typ == 'Fill in the blanks':
                parts.append(fill_blanks_html(q, content_width, resources))
            elif typ == 'True / False':
                parts.append(true_false_html(q, content_width, resources))
            elif typ == 'Circle / tick':
                parts.append(circle_tick_html(q, content_width, resources))
            elif typ == 'Ordering / sorting':
                parts.append(ordering_html(q, content_width, answers, resources))
            elif typ == 'Tracing / handwriting':
                parts.append(tracing_html(q, content_width, resources))
            elif typ == 'Draw / colour':
                parts.append(draw_colour_html(q, content_width, resources))
            elif typ == 'Counting':
                parts.append(counting_html(q, content_width, resources))
            elif typ == 'Words / Sentences':
                parts.append(words_sentences_html(q, content_width, answers, resources))
            elif typ == 'Comprehension / Sub-questions':
                parts.append(comprehension_html(q, doc.defaultFont(), content_width, answers, resources))
            elif typ == 'Activity / Clocks':
                grid = q.get('activity_grid')
                if isinstance(grid, dict) and grid.get('items'):
                    parts.append(activity_grid_html(grid, resources, content_width=content_width, answers=answers))
                elif q.get('clock') or raw_typ == 'Clock':
                    clock = q.get('clock', '')
                    img = QImage.fromData(clock_png(clock))
                    name = f'image{len(resources)}'
                    resources.append((name, img))
                    parts.append(f'<p style="margin:4px 0"><img src="{name}" alt="Clock: {esc(clock)}" width="150" height="150"></p>')
            elif typ == 'Table':
                parts.append(table_question_html(q.get('table_data'), content_width, resources))
            elif typ == 'Match Columns':
                parts.append(match_columns_html(q, content_width, resources))
            if answers:
                parts.extend(answer_blocks_html(q.get('answer_style', 'None'), q.get('answer_lines', 3), resources, guide_width=content_width))

        for sub_index, child in enumerate(children):
            append_section(child, path + (sub_index,))

    for section_index, section in enumerate(exam.get('sections', [])):
        append_section(section, (section_index,))
    parts.append('</body></html>')
    markup = ''.join(parts)
    if portable:
        urls = {name: image_url(img) for name, img in resources}
        # Inline question equations already use data URLs; only rewrite the
        # named resources constructed by this module.
        markup = re.sub(r'<img src="([^"]+)"', lambda m: f'<img src="{urls.get(m[1], m[1])}"', markup)
    else:
        for name, img in resources:
            doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(name), img)
    doc.setHtml(markup)
    return doc

def keep_questions_together(doc, page_height):
    """Move questions starting near a page bottom when their content continues.

    Very long questions can still span pages. The conservative threshold avoids
    forcing most of a page of blank space before a long answer. Bounded passes
    and a wall-clock guard prevent sluggish pagination on mobile devices.
    """
    if page_height <= 10 or doc.pageCount() <= 1:
        return

    def block_anchor_prefix(blk, prefix):
        it = blk.begin()
        while not it.atEnd():
            frag = it.fragment()
            if frag.isValid() and any(name.startswith(prefix) for name in frag.charFormat().anchorNames()):
                return True
            it += 1
        return False

    def is_section_boundary(blk, table_cache):
        if block_anchor_prefix(blk, 'section-'):
            return True
        if blk.blockFormat().pageBreakPolicy() & QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore:
            return True
        # RTL section banners place marks_cell before title_cell, so inspect
        # the whole enclosing table to avoid absorbing the next section's banner.
        table = QTextCursor(blk).currentTable()
        if table is not None:
            key = table.firstPosition()
            if key not in table_cache:
                found = bool(table.format().pageBreakPolicy() & QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore)
                if not found:
                    for r in range(table.rows()):
                        for c in range(table.columns()):
                            it = table.cellAt(r, c).begin()
                            while not it.atEnd():
                                cell_blk = it.currentBlock()
                                if cell_blk.isValid() and block_anchor_prefix(cell_blk, 'section-'):
                                    found = True
                                    break
                                it += 1
                            if found:
                                break
                        if found:
                            break
                table_cache[key] = found
            if table_cache[key]:
                return True
        return False

    mobile = is_android()
    max_passes = 35 if mobile else 120
    deadline = time.monotonic() + (3.5 if mobile else 15.0)
    moved_positions = set()

    for _ in range(max_passes):
        if time.monotonic() > deadline:
            break
        layout = doc.documentLayout()
        layout.documentSize()
        starts = []
        seen_tables = set()
        block = doc.begin()
        while block.isValid():
            if block_anchor_prefix(block, 'question-'):
                enclosing = QTextCursor(block).currentTable()
                if enclosing is not None:
                    tkey = enclosing.firstPosition()
                    if tkey in seen_tables:
                        block = block.next()
                        continue
                    seen_tables.add(tkey)
                    first_blk = doc.findBlock(enclosing.cellAt(0, 0).firstPosition())
                    if not first_blk.isValid():
                        first_blk = block
                    starts.append((first_blk, enclosing, layout.blockBoundingRect(first_blk).top()))
                else:
                    starts.append((block, None, layout.blockBoundingRect(block).top()))
            block = block.next()
        if not starts:
            break
        table_cache = {}
        changed = False
        for i in range(len(starts)):
            block, tbl, y = starts[i]
            pos = tbl.firstPosition() if tbl is not None else block.position()
            if pos in moved_positions:
                continue
            limit = starts[i + 1][0] if i + 1 < len(starts) else None
            last = block
            nxt = block.next()
            while nxt.isValid() and nxt != limit:
                if is_section_boundary(nxt, table_cache):
                    break
                last = nxt
                nxt = nxt.next()
            end = layout.blockBoundingRect(last).bottom()
            page = int(y // page_height)
            if y % page_height > page_height * .62 and end > (page + 1) * page_height + 5:
                if tbl is not None:
                    tfmt = tbl.format()
                    if not (tfmt.pageBreakPolicy() & QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore):
                        tfmt.setPageBreakPolicy(tfmt.pageBreakPolicy() | QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore)
                        tbl.setFormat(tfmt)
                        moved_positions.add(pos)
                        changed = True
                        break
                else:
                    fmt = block.blockFormat()
                    if not (fmt.pageBreakPolicy() & QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore):
                        fmt.setPageBreakPolicy(fmt.pageBreakPolicy() | QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore)
                        cursor = QTextCursor(block)
                        cursor.setBlockFormat(fmt)
                        moved_positions.add(pos)
                        changed = True
                        break
        if not changed:
            break


def make_answer_key_document(exam, content_width=680):
    """Build a clean teacher Answer Key / Marking Guide document."""
    doc = QTextDocument()
    doc.setDefaultFont(_body_font())
    doc.setDocumentMargin(0)
    navy, line, mist = '#123d6d', '#8ba0b1', '#f6f8fa'
    title = str(exam.get('test') or 'Untitled test').strip()
    subject = str(exam.get('subject') or '—').strip()
    grade = str(exam.get('class') or '—').strip()
    total_marks = str(exam.get('marks') or exam_total_marks(exam) or '—').strip()

    parts = [
        '<html><body style="color:#17222c">',
        f'<table width="100%" cellspacing="0" cellpadding="6" style="border-collapse:collapse; border:1px solid {line}" bgcolor="{mist}">'
        '<tr>'
        f'<td width="72%" valign="middle" style="border-left:4px solid {navy}">'
        f'<p style="color:{navy}; font-size:13pt; font-weight:bold; margin:0"><b>ANSWER KEY / MARKING GUIDE</b></p>'
        f'<p style="color:#273c4d; font-size:9.5pt; margin:2px 0 0">{esc(title)}  ·  {esc(subject)}  ·  Class: {esc(grade)}</p></td>'
        f'<td width="28%" valign="middle" align="right">'
        f'<p style="color:{navy}; font-size:9.5pt; font-weight:bold; margin:0"><b>Total Marks: {esc(total_marks)}</b></p></td>'
        '</tr></table><p style="margin:6px 0 4px"></p>',
    ]

    resources = []
    running_q = 0
    has_any_key = False
    for path, section in iter_sections(exam.get('sections', [])):
        sec_questions = section.get('questions') or []
        if not sec_questions:
            continue
        if not section.get('continue_numbering', False):
            running_q = 0
        sec_name = str(section.get('name') or 'Section')
        sec_dir = direction(sec_name)
        sec_align = _qt_text_align('right' if sec_dir == 'rtl' else 'left', sec_dir)
        parts.append(
            f'<p dir="{sec_dir}" style="font-size:11pt; color:{navy}; font-weight:bold; '
            f'border-bottom:1px solid #b8c8d6; margin-top:10px; margin-bottom:4px; padding-bottom:2px; text-align:{sec_align}">'
            f'<b>{_scale_urdu_runs(esc(sec_name), 13)}</b></p>'
        )
        parts.append('<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-bottom:4px">')
        for idx, q in enumerate(sec_questions, 1):
            running_q += 1
            prompt = str(q.get('text') or '').replace('\ufffc', '').replace('\n', ' ').strip()
            if not prompt:
                prompt = normalize_question_type(q.get('type') or 'Question')
            short_prompt = (prompt[:90] + '…') if len(prompt) > 90 else prompt
            key_text = str(q.get('answer_key') or '').strip()
            if key_text:
                has_any_key = True
            marks = int(q.get('marks') or 0)
            marks_label = f'[{marks}]' if marks > 0 else '—'
            bg = ' bgcolor="#f9fbfd"' if idx % 2 == 0 else ''
            sub_has_key = any(
                isinstance(sub, dict) and str(sub.get('answer_key') or '').strip()
                for sub in (q.get('subquestions') or [])
            )
            if key_text:
                k_dir = direction(key_text)
                k_align = _qt_text_align('right' if k_dir == 'rtl' else 'left', k_dir)
                rendered_key = _scale_urdu_runs(render_inline_latex(esc(key_text), resources), URDU_BODY_PT)
            else:
                k_dir = 'ltr'
                k_align = 'left'
                placeholder = 'See parts below' if sub_has_key else '(No answer key entered)'
                rendered_key = f'<span style="color:#8a9aab"><i>{placeholder}</i></span>'
            parts.append(
                f'<tr>'
                f'<td width="8%" valign="top"{bg} style="border:1px solid #cbd7e2; padding:5px 6px"><p style="margin:0; color:{navy}; font-weight:bold"><b>Q.{running_q}</b></p></td>'
                f'<td width="34%" valign="top"{bg} style="border:1px solid #cbd7e2; padding:5px 6px"><p dir="{direction(short_prompt)}" style="margin:0; font-size:9pt; color:#4b6073">{_scale_urdu_runs(esc(short_prompt), 10.5)}</p></td>'
                f'<td width="48%" valign="top"{bg} style="border:1px solid #cbd7e2; padding:5px 8px"><p dir="{k_dir}" style="margin:0; text-align:{k_align}">{rendered_key}</p></td>'
                f'<td width="10%" valign="top" align="center"{bg} style="border:1px solid #cbd7e2; padding:5px 4px"><p style="margin:0; color:{navy}; font-weight:bold"><b>{marks_label}</b></p></td>'
                f'</tr>'
            )
            # Include sub-question answer keys when present
            for s_idx, sub in enumerate(q.get('subquestions') or []):
                if not isinstance(sub, dict):
                    continue
                sub_key = str(sub.get('answer_key') or '').strip()
                sub_marks = int(sub.get('marks') or 0)
                if sub_key or sub_marks > 0:
                    has_any_key = has_any_key or bool(sub_key)
                    s_lbl = f'({chr(97 + s_idx)})' if s_idx < 26 else f'({s_idx + 1})'
                    s_txt = str(sub.get('text') or '').replace('\n', ' ').strip()[:70]
                    s_dir = direction(s_txt)
                    sk_dir = direction(sub_key or s_txt)
                    sk_align = _qt_text_align('right' if sk_dir == 'rtl' else 'left', sk_dir)
                    s_key_html = _scale_urdu_runs(render_inline_latex(esc(sub_key), resources), URDU_BODY_PT) if sub_key else '<span style="color:#8a9aab"><i>—</i></span>'
                    parts.append(
                        f'<tr>'
                        f'<td width="8%" valign="top"{bg} style="border:1px solid #dce6ee; padding:4px 6px"><p style="margin:0; color:#4b6073; font-size:8.5pt">&nbsp;&nbsp;{s_lbl}</p></td>'
                        f'<td width="34%" valign="top"{bg} style="border:1px solid #dce6ee; padding:4px 6px"><p dir="{s_dir}" style="margin:0; font-size:8.5pt; color:#64748b">{_scale_urdu_runs(esc(s_txt), 10)}</p></td>'
                        f'<td width="48%" valign="top"{bg} style="border:1px solid #dce6ee; padding:4px 8px"><p dir="{sk_dir}" style="margin:0; font-size:9.5pt; text-align:{sk_align}">{s_key_html}</p></td>'
                        f'<td width="10%" valign="top" align="center"{bg} style="border:1px solid #dce6ee; padding:4px 4px"><p style="margin:0; font-size:8.5pt; color:{navy}">{f"[{sub_marks}]" if sub_marks > 0 else "—"}</p></td>'
                        f'</tr>'
                    )
        parts.append('</table>')

    if not has_any_key and running_q == 0:
        parts.append('<p style="color:#617486; margin-top:12px">No questions added yet.</p>')
    parts.append('</body></html>')
    for name, img in resources:
        doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(name), img)
    doc.setHtml(''.join(parts))
    return doc


def export_pdf(exam, path, answers=True, answer_key=False):
    """Render A4 pages with reserved running headers and numbered footers.

    Always writes through a seekable local temp file first so QPdfWriter never
    blocks or stalls on Android SAF content:// streams.
    """
    target = str(path)
    tmp_dir = None
    if not target.startswith('content://'):
        parent = Path(target).parent
        try:
            parent.mkdir(parents=True, exist_ok=True)
            tmp_dir = str(parent)
        except OSError:
            tmp_dir = None
    fd, tmp_pdf = tempfile.mkstemp(prefix='.paperify_export_', suffix='.pdf', dir=tmp_dir)
    os.close(fd)
    try:
        writer = QPdfWriter(tmp_pdf)
        writer.setResolution(96)
        writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        writer.setPageMargins(QMarginsF(15, 15, 15, 15), QPageLayout.Unit.Millimeter)
        width = max(200, writer.width())
        height = max(300, writer.height())
        header_height, footer_height = 28, 36
        body_height = max(200, height - header_height - footer_height)
        doc = make_answer_key_document(exam, width) if answer_key else make_document(exam, answers, width)
        doc.setPageSize(QSizeF(width, body_height))
        if not answer_key:
            keep_questions_together(doc, body_height)
        page_count = max(1, min(500, doc.pageCount()))
        painter = QPainter()
        if not painter.begin(writer):
            raise OSError(f'Could not create PDF: {path}')
        try:
            locked = is_branding_locked()
            label_font = QFont(register_urdu_font(), 9)
            metrics = QFontMetrics(label_font)
            school_raw = FIXED_SCHOOL_NAME if locked else (exam.get('school') or 'Question paper')
            school = ' '.join(str(school_raw).split())
            title = ' '.join(str(exam.get('test') or '').split())
            school = metrics.elidedText(school, Qt.TextElideMode.ElideRight, int(width * .44))
            title = metrics.elidedText(title, Qt.TextElideMode.ElideRight, int(width * .44))
            context = QAbstractTextDocumentLayout.PaintContext()
            edits = exam.get('paper_edits', {})
            header = running_document(exam, 'header') if ('header' in edits and not locked) else None
            footer = running_document(exam, 'footer') if 'footer' in edits else None
            for page in range(page_count):
                if page and not writer.newPage():
                    raise OSError('Could not create a new PDF page')
                painter.save()
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                blue = QColor('#143c79'); gold = QColor('#efc52d')
                painter.setPen(Qt.PenStyle.NoPen)
                if page and header:
                    draw_running_document(painter, header, QRectF(0, 0, width, header_height), page + 1, page_count)
                elif page:
                    painter.fillRect(QRectF(0, 0, width, 1), blue)
                    painter.fillRect(QRectF(0, 0, 46, 2), gold)
                    painter.setFont(label_font); painter.setPen(blue)
                    painter.drawText(QRectF(0, 10, width * .44, 22), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), school)
                    painter.drawText(QRectF(width * .56, 10, width * .44, 22), int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), title)
                if footer:
                    draw_running_document(painter, footer, QRectF(0, height - footer_height, width, footer_height), page + 1, page_count)
                else:
                    footer_label = ' - '.join(str(exam.get(key) or '').strip() for key in ('subject', 'class') if str(exam.get(key) or '').strip())
                    footer_label = metrics.elidedText(footer_label, Qt.TextElideMode.ElideRight, int(width * .65))
                    painter.setPen(QPen(blue, 1)); painter.drawLine(0, height - 27, width, height - 27)
                    painter.setPen(Qt.PenStyle.NoPen); painter.setBrush(gold); painter.drawRect(QRectF(0, height - 28, 50, 3))
                    painter.setFont(label_font); painter.setPen(blue)
                    painter.drawText(QRectF(0, height - 23, width * .68, 20), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), footer_label)
                    painter.drawText(QRectF(width * .68, height - 23, width * .32, 20), int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), f'Page {page + 1} of {page_count}')
                painter.restore()
                painter.save()
                body_top = header_height if page else 0
                painter.setClipRect(QRectF(0, body_top, width, body_height))
                painter.translate(0, body_top - page * body_height)
                context.clip = QRectF(0, page * body_height, width, body_height)
                doc.documentLayout().draw(painter, context)
                painter.restore()
        finally:
            painter.end()
            del writer

        pdf_bytes = Path(tmp_pdf).read_bytes()
        if not pdf_bytes.startswith(b'%PDF'):
            raise OSError('Generated PDF file is empty or invalid')
        if target.startswith('content://'):
            write_file_bytes(target, pdf_bytes)
        else:
            dest = Path(target)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(tmp_pdf, str(dest))
            tmp_pdf = None
    finally:
        if tmp_pdf is not None:
            try:
                os.unlink(tmp_pdf)
            except OSError:
                pass
