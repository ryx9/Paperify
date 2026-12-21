"""Printable document construction using Qt's Unicode shaping and pagination."""
import base64
import html
import math
import os
import re
import sys
from pathlib import Path
from functools import lru_cache
from PySide6.QtCore import Qt, QRectF, QBuffer, QIODevice, QSizeF, QUrl, QMarginsF, QFile
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QTextDocument, QPageSize, QPageLayout, QPdfWriter, QFontDatabase, QTextFormat, QTextCursor, QAbstractTextDocumentLayout, QFontMetricsF, QFontMetrics

FIXED_SCHOOL_NAME = 'DAR-E-ARQAM SCHOOLS'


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

def clock_png(time):
    image = QImage(300, 300, QImage.Format_ARGB32)
    image.fill(Qt.GlobalColor.white)
    p = QPainter(image); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor('black'), 3)); p.drawEllipse(QRectF(12, 12, 276, 276))
    p.setFont(QFont('DejaVu Sans', 15))
    for n in range(1, 13):
        a = math.radians(n * 30 - 90)
        p.drawText(QRectF(130 + 112*math.cos(a), 130 + 112*math.sin(a), 40, 40), Qt.AlignmentFlag.AlignCenter, str(n))
    match = re.fullmatch(r'\s*(\d{1,2}):(\d{2})\s*', time or '')
    if match:
        hour, minute = map(int, match.groups())
        if 1 <= hour <= 12 and minute < 60:
            for angle, length, width in [((hour % 12 + minute/60)*30, 65, 5), (minute*6, 96, 3)]:
                a = math.radians(angle - 90); p.setPen(QPen(QColor('black'), width)); p.drawLine(150, 150, round(150+length*math.cos(a)), round(150+length*math.sin(a)))
    p.end()
    data = QBuffer(); data.open(QIODevice.OpenModeFlag.WriteOnly); image.save(data, 'PNG')
    return bytes(data.data())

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
    """Draw rules as graphics so they never wrap or depend on font metrics."""
    width = 680
    height = 30 if kind == 'Lines' else 76
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    if kind == 'Lines':
        painter.setPen(QPen(QColor('#53616a'), 1.2))
        painter.drawLine(0, height - 4, width - 1, height - 4)
    else:
        # A spacious four-line English-writing band: firm top and baseline,
        # with lighter guides in between so handwriting remains legible.
        for index, y in enumerate((6, 27, 48, 69)):
            pen = QPen(QColor('#47657c') if index in (0, 3) else QColor('#9aaebb'),
                       1.8 if index in (0, 3) else 0.8)
            if index == 1: pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen); painter.drawLine(0, y, width - 1, y)
    painter.end()
    return image


def choice_grid(options, font, content_width):
    """Pack labelled choices into quarter-page slots in reading order."""
    metrics = QFontMetricsF(font)
    rows = []
    row = []
    used = 0
    for index, option in enumerate(options):
        if not option.strip():
            continue
        label = f'{chr(65 + index)}. {option}'
        width = max(metrics.horizontalAdvance(line) for line in label.splitlines())
        # Reserve cell padding and a gutter even for choices that nearly fit.
        span = min(4, max(1, math.ceil((width + 12) * 4 / content_width)))
        if used + span > 4:
            rows.append(row)
            row = []
            used = 0
        row.append((option, label, span))
        used += span
    if row:
        rows.append(row)
    if not rows:
        return ''

    parts = ['<table width="100%" cellspacing="0" cellpadding="2">']
    for row in rows:
        spare = 4 - sum(span for _, _, span in row)
        parts.append('<tr>')
        for index, (option, label, span) in enumerate(row):
            # Give spare slots to this row's choices, including a lone long answer.
            span += spare // len(row) + (index < spare % len(row))
            letter, _, rest = label.partition('. ')
            formatted = f'<b>{esc(letter)}.</b> {esc(rest)}' if rest else esc(label)
            parts.append(f'<td colspan="{span}" width="{span * 25}%" valign="top">'
                         f'<p dir="{direction(option)}" style="margin:0">{formatted}</p></td>')
        parts.append('</tr>')
    parts.append('</table>')
    return ''.join(parts)


def activity_grid_html(grid, resources):
    """Build a printable multi-column activity from draggable tile data."""
    if not isinstance(grid, dict):
        return ''
    items = [item for item in grid.get('items', []) if isinstance(item, dict)]
    if not items:
        return ''
    columns = max(1, min(4, int(grid.get('columns', 3))))
    cell_width = 100 // columns
    parts = ['<table width="100%" cellspacing="4" cellpadding="4" style="border-collapse:collapse">']
    for row_start in range(0, len(items), columns):
        parts.append('<tr>')
        for item in items[row_start:row_start + columns]:
            parts.append(f'<td width="{cell_width}%" valign="top" align="center" style="border:1px solid #c3d0da">')
            kind = item.get('kind')
            if kind == 'clock':
                name = f'activity-clock-{len(resources)}'
                resources.append((name, QImage.fromData(clock_png(item.get('clock', '')))))
                parts.append(f'<p style="margin:0"><img src="{name}" alt="Clock: {esc(item.get("clock", ""))}" width="104" height="104"></p>')
            elif kind == 'image':
                try:
                    image = QImage.fromData(base64.b64decode(item.get('image', ''), validate=True))
                except (ValueError, TypeError):
                    image = QImage()
                if not image.isNull():
                    size = image.size(); size.scale(150, 104, Qt.AspectRatioMode.KeepAspectRatio)
                    name = f'activity-image-{len(resources)}'; resources.append((name, image))
                    parts.append(f'<p style="margin:0"><img src="{name}" width="{size.width()}" height="{size.height()}"></p>')
            caption = item.get('caption', '').strip()
            if caption:
                parts.append(f'<p dir="{direction(caption)}" style="font-size:9pt; margin:2px 0">{esc(caption)}</p>')
            answer = item.get('answer', 'Box')
            if answer == 'Box':
                parts.append('<table border="1" width="100%" cellspacing="0"><tr><td>&nbsp;<br>&nbsp;<br></td></tr></table>')
            elif answer == 'Lines':
                parts.append('<p style="border-bottom:1px solid #53616a; margin:12px 3px 4px"></p>')
            elif answer == 'Blank space':
                parts.append('<p style="margin:20px 0">&nbsp;</p>')
            parts.append('</td>')
        for _ in range(columns - len(items[row_start:row_start + columns])):
            parts.append(f'<td width="{cell_width}%"></td>')
        parts.append('</tr>')
    parts.append('</table>')
    return ''.join(parts)


def answer_blocks_html(style, count, resources, guide_width=680):
    """Build HTML answer-space blocks (lines, four-line guides, blank space, box)."""
    count = max(0, min(int(count or 0), 20))
    if style in ('Lines', 'Four-line English') and count:
        guide = answer_guide(style)
        name = f'image{len(resources)}'
        resources.append((name, guide))
        height = guide.height() if guide_width == 680 else max(1, round(guide.height() * max(.78, guide_width / 680)))
        return [
            f'<p style="margin-top:1px; margin-bottom:1px"><img src="{name}" width="{guide_width}" height="{height}"></p>'
            for _ in range(count)
        ]
    if style == 'Blank space' and count:
        return ['<p style="margin-top:0; margin-bottom:0">&nbsp;</p>' for _ in range(count * 2)]
    if style == 'Box':
        return ['<table border="1" width="100%" cellspacing="0"><tr><td>' + '<br>'.join('&nbsp;' for _ in range(max(1, count) * 2)) + '</td></tr></table>']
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


def question_markup(question, number, anchor=None, fallback_text=''):
    """Return saved rich question content with a bold number in the first line.

    Rich question HTML is generated by QTextEdit and can include an inline
    MathLive equation image as well as bold/italic/underline formatting.
    """
    anchor = anchor or number
    rich = str(question.get('text_html') or '')
    plain = str(question.get('text') or '')
    marker = f'<a name="question-{anchor}"><b>{number}.</b></a> '
    if not rich or (not plain.strip() and '<img' not in rich.lower()):
        text = plain or fallback_text
        return f'<p dir="{direction(text)}" style="margin-top:10px; margin-bottom:4px">{marker}{esc(text)}</p>'
    fragment = _extract_body_fragment(rich)
    return _inject_prefix_in_rich_fragment(fragment, marker, first_top=10, first_bottom=4)


def words_sentences_html(question, content_width, answers, resources):
    """Render word-and-lines rows or a compact multi-column word list."""
    words = [str(w).strip() for w in (question.get('words') or []) if str(w).strip()]
    if not words:
        return ''
    layout_mode = question.get('words_layout', 'word_lines')
    numbered = question.get('words_numbered', True)
    cols = max(2, min(6, int(question.get('words_columns', 4))))

    if layout_mode == 'word_lines' and answers:
        style = question.get('words_line_style', 'Lines')
        if style not in ('Lines', 'Four-line English'):
            style = 'Lines'
        lines_per_word = max(1, min(6, int(question.get('words_lines_per_word', 2))))
        guide_width = max(220, round(content_width * .72))
        parts = ['<table width="100%" cellspacing="0" cellpadding="6" style="border-collapse:collapse; margin-top:4px; margin-bottom:4px">']
        for idx, word in enumerate(words, 1):
            label = f'<b>{idx}.</b> {esc(word)}' if numbered else f'<b>{esc(word)}</b>'
            w_dir = direction(word)
            word_cell = f'<td width="24%" valign="top"><p dir="{w_dir}" style="margin:6px 0 2px">{label}</p></td>'
            guides = ''.join(answer_blocks_html(style, lines_per_word, resources, guide_width=guide_width))
            line_cell = f'<td width="76%" valign="top">{guides}</td>'
            parts.append(f'<tr>{line_cell}{word_cell}</tr>' if w_dir == 'rtl' else f'<tr>{word_cell}{line_cell}</tr>')
        parts.append('</table>')
        return ''.join(parts)

    col_count = min(cols, len(words))
    cell_width = 100 // col_count
    rtl_majority = sum(1 for w in words if direction(w) == 'rtl') > len(words) / 2
    parts = ['<table width="100%" cellspacing="0" cellpadding="5" bgcolor="#f8fafc" style="border-collapse:collapse; border:1px solid #c5d2dc; margin-top:4px; margin-bottom:6px">']
    for row_start in range(0, len(words), col_count):
        chunk = words[row_start:row_start + col_count]
        cells = []
        for offset, word in enumerate(chunk):
            idx = row_start + offset + 1
            label = f'<b>{idx}.</b> {esc(word)}' if numbered else esc(word)
            cells.append(f'<td width="{cell_width}%" valign="middle" style="border:1px solid #dce5ec"><p dir="{direction(word)}" style="margin:0">{label}</p></td>')
        for _ in range(col_count - len(chunk)):
            cells.append(f'<td width="{cell_width}%" style="border:1px solid #dce5ec">&nbsp;</td>')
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
    if passage_html.strip() and (passage_plain.strip() or '<img' in passage_html.lower()):
        passage_body = _extract_body_fragment(passage_html)
        passage_body = passage_body.replace('margin-top:0px', 'margin-top:3px').replace('margin-bottom:0px', 'margin-bottom:4px')
    elif passage_plain.strip():
        passage_body = ''.join(
            f'<p dir="{direction(line)}" style="margin:3px 0">{esc(line) if line.strip() else "&nbsp;"}</p>'
            for line in passage_plain.splitlines()
        )
    else:
        passage_body = ''

    if passage_body:
        parts.append(
            f'<table width="100%" cellspacing="0" cellpadding="10" bgcolor="#f7f9fb" '
            f'style="border-collapse:collapse; border:1px solid #b9c8d5; margin-top:4px; margin-bottom:8px">'
            f'<tr><td dir="{direction(passage_plain)}">{passage_body}</td></tr></table>'
        )

    subquestions = [sq for sq in (question.get('subquestions') or []) if isinstance(sq, dict)]
    sub_width = max(240, content_width - 24)
    for idx, sub in enumerate(subquestions):
        sub_plain = str(sub.get('text') or '')
        sub_html = str(sub.get('text_html') or '')
        sub_options = [str(o) for o in (sub.get('options') or []) if str(o).strip()]
        if not sub_plain.strip() and not sub_options and '<img' not in sub_html.lower():
            continue
        label = f'({chr(97 + idx)})' if idx < 26 else f'({idx + 1})'
        marker = f'<b>{label}</b> '
        if sub_html.strip() and (sub_plain.strip() or '<img' in sub_html.lower()):
            prompt_html = _inject_prefix_in_rich_fragment(_extract_body_fragment(sub_html), marker, first_top=4, first_bottom=3)
        else:
            prompt_html = f'<p dir="{direction(sub_plain)}" style="margin-top:4px; margin-bottom:3px">{marker}{esc(sub_plain)}</p>'

        inner = [prompt_html]
        if sub_options:
            inner.append(choice_grid(sub_options, font, sub_width))
        if answers:
            inner.extend(answer_blocks_html(sub.get('answer_style', 'None'), sub.get('answer_lines', 2), resources, guide_width=sub_width))

        sub_dir = direction(sub_plain)
        spacer = '<td width="18">&nbsp;</td>'
        body_cell = f'<td>{"".join(inner)}</td>'
        parts.append(
            '<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-top:2px; margin-bottom:3px"><tr>'
            + (f'{body_cell}{spacer}' if sub_dir == 'rtl' else f'{spacer}{body_cell}')
            + '</tr></table>'
        )
    return ''.join(parts)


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


def make_document(exam, answers=True, content_width=680, portable=False):
    doc = QTextDocument()
    doc.setDefaultFont(QFont(register_urdu_font(), 12)); doc.setDocumentMargin(0)
    saved = exam.get('paper_edits', {}).get(body_key(answers))
    if saved is not None and body_edit_matches_outline(exam, saved):
        doc.setHtml(saved)
        return doc
    resources = []
    parts = ['<html><body style="color:#17222c">']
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
    rendered_sections = [0]

    def append_section(section, path):
        if not isinstance(section, dict):
            return
        depth = len(path) - 1
        is_first = rendered_sections[0] == 0
        rendered_sections[0] += 1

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
        title_markup = f'<a name="{sec_anchor}"><b>{esc(title)}</b></a>' if title else f'<a name="{sec_anchor}"><b>&nbsp;</b></a>'

        if is_subject_banner:
            accent = 'border-right:4px solid #123d6d' if title_dir == 'rtl' else 'border-left:4px solid #123d6d'
            title_cell = (
                f'<td width="72%" valign="middle" style="border-top:2px solid #123d6d; border-bottom:1px solid #8ba0b1; {accent}; padding:6px 8px">'
                f'<p dir="{title_dir}" style="font-size:14pt; color:#123d6d; font-weight:bold; margin:0">{title_markup}</p>'
                + (f'<p dir="{direction(desc)}" style="color:#273c4d; font-size:9.5pt; margin:2px 0 0 0">{esc(desc)}</p>' if desc else '')
                + '</td>'
            )
            marks_align = 'left' if title_dir == 'rtl' else 'right'
            marks_cell = (
                f'<td width="28%" valign="middle" align="{marks_align}" style="border-top:2px solid #123d6d; border-bottom:1px solid #8ba0b1; padding:6px 8px">'
                f'<p style="color:#123d6d; font-size:10.5pt; font-weight:bold; margin:0">{esc(marks_text) if marks_text else "&nbsp;"}</p></td>'
            )
            row_cells = f'{marks_cell}{title_cell}' if title_dir == 'rtl' else f'{title_cell}{marks_cell}'
            parts.append(
                f'<table width="100%" cellspacing="0" cellpadding="0" bgcolor="#eef3f8" '
                f'style="{page_break}border-collapse:collapse; margin-top:14px; margin-bottom:6px"><tr>{row_cells}</tr></table>'
            )
        else:
            if depth == 0:
                title_size, title_color, top_margin, rule_color, meta_size = '13.5pt', '#123d6d', 14, '#c5d2dc', '10.5pt'
            elif depth == 1:
                title_size, title_color, top_margin, rule_color, meta_size = '12pt', '#1b4d80', 10, '#cbd6e0', '10pt'
            else:
                title_size, title_color, top_margin, rule_color, meta_size = '11pt', '#273c4d', 8, '#dce5ec', '9.5pt'

            marks_align = 'left' if title_dir == 'rtl' else 'right'
            accent_pad = ''
            if depth >= 2:
                accent_pad = 'border-right:2px solid #9ab0c1; padding-right:6px; ' if title_dir == 'rtl' else 'border-left:2px solid #9ab0c1; padding-left:6px; '

            if desc:
                if depth >= 2:
                    main_cell = (
                        f'<td width="68%" valign="top" style="{accent_pad}border-bottom:1px solid {rule_color}; padding-bottom:4px">'
                        f'<p dir="{title_dir}" style="font-size:{title_size}; color:{title_color}; font-weight:bold; margin:0">{title_markup}</p>'
                        f'<p dir="{direction(desc)}" style="color:#273c4d; font-size:{meta_size}; margin:2px 0 0 0">{esc(desc)}</p></td>'
                    )
                    marks_cell = (
                        f'<td width="32%" valign="bottom" align="{marks_align}" style="border-bottom:1px solid {rule_color}; padding-bottom:4px">'
                        f'<p style="color:{title_color}; font-size:{meta_size}; font-weight:bold; margin:0">{esc(marks_text) if marks_text else "&nbsp;"}</p></td>'
                    )
                    row_cells = f'{marks_cell}{main_cell}' if title_dir == 'rtl' else f'{main_cell}{marks_cell}'
                    parts.append(
                        f'<table width="100%" cellspacing="0" cellpadding="0" style="{page_break}border-collapse:collapse; margin-top:{top_margin}px; margin-bottom:6px"><tr>{row_cells}</tr></table>'
                    )
                else:
                    parts.append(
                        f'<p dir="{title_dir}" style="{page_break}font-size:{title_size}; color:{title_color}; font-weight:bold; margin-top:{top_margin}px; margin-bottom:2px">{title_markup}</p>'
                    )
                    desc_cell = f'<td width="68%" valign="top" style="border-bottom:1px solid {rule_color}; padding-bottom:4px"><p dir="{direction(desc)}" style="color:#273c4d; font-size:{meta_size}; margin:0">{esc(desc)}</p></td>'
                    marks_cell = f'<td width="32%" valign="top" align="{marks_align}" style="border-bottom:1px solid {rule_color}; padding-bottom:4px"><p style="color:{title_color}; font-size:{meta_size}; font-weight:bold; margin:0">{esc(marks_text) if marks_text else "&nbsp;"}</p></td>'
                    row_cells = f'{marks_cell}{desc_cell}' if title_dir == 'rtl' else f'{desc_cell}{marks_cell}'
                    parts.append(
                        f'<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-top:1px; margin-bottom:6px"><tr>{row_cells}</tr></table>'
                    )
            elif marks_text:
                title_cell = f'<td width="68%" valign="bottom" style="{accent_pad}border-bottom:1px solid {rule_color}; padding-bottom:4px"><p dir="{title_dir}" style="font-size:{title_size}; color:{title_color}; font-weight:bold; margin:0">{title_markup}</p></td>'
                marks_cell = f'<td width="32%" valign="bottom" align="{marks_align}" style="border-bottom:1px solid {rule_color}; padding-bottom:4px"><p style="color:{title_color}; font-size:{meta_size}; font-weight:bold; margin:0">{esc(marks_text)}</p></td>'
                row_cells = f'{marks_cell}{title_cell}' if title_dir == 'rtl' else f'{title_cell}{marks_cell}'
                parts.append(
                    f'<table width="100%" cellspacing="0" cellpadding="0" style="{page_break}border-collapse:collapse; margin-top:{top_margin}px; margin-bottom:6px"><tr>{row_cells}</tr></table>'
                )
            else:
                parts.append(
                    f'<p dir="{title_dir}" style="{page_break}font-size:{title_size}; color:{title_color}; font-weight:bold; margin-top:{top_margin}px; margin-bottom:4px">{title_markup}</p>'
                )

        for index, q in enumerate(section.get('questions', []), 1):
            question_id = section_anchor_id(path, index)
            typ = q.get('type', '')
            fallback = 'Read the passage and answer the questions below:' if typ == 'Comprehension passage' else ''
            parts.append(question_markup(q, index, question_id, fallback_text=fallback))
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
                scale = min(1 / 3, content_width / max(1, formula.width()), 210 / max(1, formula.height()))
                equation_alt = esc(q['equation'])
                parts.append(f'<p dir="ltr"><img src="{name}" alt="Equation: {equation_alt}" width="{max(1, round(formula.width() * scale))}" height="{max(1, round(formula.height() * scale))}"></p>')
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
            if typ in ('MCQ', 'Multiple choice', 'Picture choice'):
                parts.append(choice_grid(q.get('options', []), doc.defaultFont(), content_width))
            elif typ == 'Words / Sentences':
                parts.append(words_sentences_html(q, content_width, answers, resources))
            elif typ == 'Comprehension passage':
                parts.append(comprehension_html(q, doc.defaultFont(), content_width, answers, resources))
            elif typ == 'Multi-column activity':
                parts.append(activity_grid_html(q.get('activity_grid'), resources))
            elif typ == 'Match Columns':
                left, right = q.get('col_a', []), q.get('col_b', [])
                parts.append('<table width="100%" cellspacing="8">')
                for i in range(max(len(left), len(right))):
                    a = left[i] if i < len(left) else ''; b = right[i] if i < len(right) else ''
                    parts.append(f'<tr><td width="44%" dir="{direction(a)}">{esc(a)}</td><td width="12%">&nbsp;</td><td width="44%" dir="{direction(b)}">{esc(b)}</td></tr>')
                parts.append('</table>')
            elif typ == 'Clock':
                clock = q.get('clock', '')
                img = QImage.fromData(clock_png(clock))
                name = f'image{len(resources)}'
                resources.append((name, img))
                parts.append(f'<p><img src="{name}" alt="Clock: {esc(clock)}" width="150" height="150"></p>')
            if answers:
                parts.extend(answer_blocks_html(q.get('answer_style', 'None'), q.get('answer_lines', 3), resources))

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
    forcing most of a page of blank space before a long answer.
    """
    def block_anchor_prefix(blk, prefix):
        it = blk.begin()
        while not it.atEnd():
            frag = it.fragment()
            if frag.isValid() and any(name.startswith(prefix) for name in frag.charFormat().anchorNames()):
                return True
            it += 1
        return False

    for _ in range(500):
        layout = doc.documentLayout(); layout.documentSize()
        starts = []
        block = doc.begin()
        while block.isValid():
            if block_anchor_prefix(block, 'question-'):
                starts.append((block, layout.blockBoundingRect(block).top()))
            block = block.next()
        changed = False
        for i in range(len(starts)):
            block, y = starts[i]
            limit = starts[i + 1][0] if i + 1 < len(starts) else None
            last = block
            nxt = block.next()
            while nxt.isValid() and nxt != limit:
                if block_anchor_prefix(nxt, 'section-'):
                    break
                if nxt.blockFormat().pageBreakPolicy() & QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore:
                    break
                last = nxt
                nxt = nxt.next()
            end = layout.blockBoundingRect(last).bottom()
            page = int(y // page_height)
            if y % page_height > page_height * .62 and end > (page + 1) * page_height + 5:
                fmt = block.blockFormat()
                if not (fmt.pageBreakPolicy() & QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore):
                    fmt.setPageBreakPolicy(fmt.pageBreakPolicy() | QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore)
                    cursor = QTextCursor(block); cursor.setBlockFormat(fmt); changed = True
                    break
        if not changed: break


def export_pdf(exam, path, answers=True):
    """Render A4 pages with reserved running headers and numbered footers."""
    target = str(path)
    qfile = None
    if target.startswith('content://'):
        qfile = QFile(target)
        if not qfile.open(QIODevice.OpenModeFlag.WriteOnly):
            raise OSError(f'Could not create PDF: {target}')
        writer = QPdfWriter(qfile)
    else:
        writer = QPdfWriter(target)
    writer.setResolution(96)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(15, 15, 15, 15), QPageLayout.Unit.Millimeter)
    width, height = writer.width(), writer.height()
    header_height, footer_height = 28, 36
    body_height = height - header_height - footer_height
    doc = make_document(exam, answers, width)
    doc.setPageSize(QSizeF(width, body_height))
    keep_questions_together(doc, body_height)
    page_count = max(1, doc.pageCount())
    painter = QPainter()
    if not painter.begin(writer):
        if qfile is not None:
            qfile.close()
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
        if qfile is not None:
            qfile.close()
