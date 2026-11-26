"""Printable document construction using Qt's Unicode shaping and pagination."""
import base64
import html
import math
import re
from pathlib import Path
from functools import lru_cache
from PySide6.QtCore import Qt, QRectF, QBuffer, QIODevice, QSizeF, QUrl, QMarginsF
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QTextDocument, QPageSize, QPageLayout, QPdfWriter, QFontDatabase, QTextFormat, QTextCursor, QAbstractTextDocumentLayout, QFontMetricsF, QFontMetrics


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
    """Use the school's licensed Revue file when it is supplied locally.

    Revue is not bundled because its licence is school-specific. Dropping the
    licensed `Revue.ttf` in assets/fonts makes it available to both preview
    and PDF export; the generic family request below remains a safe fallback.
    """
    path = Path(__file__).resolve().parent / 'assets' / 'fonts' / 'Revue.ttf'
    if not path.exists():
        return 'Revue'
    font_id = QFontDatabase.addApplicationFont(str(path))
    families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
    return families[0] if families else 'Revue'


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
            parts.append(f'<td colspan="{span}" width="{span * 25}%" valign="top">'
                         f'<p dir="{direction(option)}" style="margin:0">{esc(label)}</p></td>')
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


def image_url(image):
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, 'PNG')
    return 'data:image/png;base64,' + base64.b64encode(buffer.data()).decode('ascii')


def body_key(answers):
    return 'with_answers' if answers else 'questions_only'


def body_edit_matches_outline(exam, markup):
    """Guard against stale rich-body snapshots hiding generated questions."""
    if not isinstance(markup, str):
        return False
    questions = [q for section in exam.get('sections', []) for q in section.get('questions', [])]
    if not questions:
        return True
    for section_index, section in enumerate(exam.get('sections', [])):
        for question_index, question in enumerate(section.get('questions', []), 1):
            if f'question-{section_index}-{question_index}' not in markup:
                return False
    # The paper editor intentionally permits teachers to rewrite question
    # wording directly. Anchors, not text equality, establish that the saved
    # body still represents the same complete outline.
    return True


def question_markup(question, number, anchor=None):
    """Return saved rich question content with its number in the first line.

    Rich question HTML is generated by QTextEdit and can include an inline
    MathLive equation image. Keeping that fragment intact preserves equations
    between words, rather than moving them to a separate block on export.
    """
    anchor = anchor or number
    rich = str(question.get('text_html') or '')
    if not rich:
        text = question.get('text', '')
        return f'<p dir="{direction(text)}" style="margin-top:10px; margin-bottom:4px"><a name="question-{anchor}">{number}. {esc(text)}</a></p>'
    body = re.search(r'<body[^>]*>(.*)</body>', rich, flags=re.IGNORECASE | re.DOTALL)
    fragment = body.group(1) if body else rich
    marker = f'<a name="question-{anchor}">{number}. </a>'
    first_paragraph = re.search(r'<p(?:\s[^>]*)?>', fragment, flags=re.IGNORECASE)
    if first_paragraph:
        at = first_paragraph.end()
        return fragment[:at] + marker + fragment[at:]
    return f'<p style="margin-top:10px; margin-bottom:4px">{marker}{fragment}</p>'


def running_document(exam, part):
    doc = QTextDocument()
    doc.setDocumentMargin(0)
    doc.setDefaultFont(QFont(register_urdu_font(), 9))
    saved = exam.get('paper_edits', {}).get(part)
    if saved is not None:
        doc.setHtml(saved)
        return doc
    if part == 'header':
        left, right = exam.get('school') or 'Question paper', exam.get('test', '')
    else:
        left = '  •  '.join(str(exam[k]) for k in ('subject', 'class') if exam.get(k))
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
    logo_html = ''
    logo_data = exam.get('school_logo', '')
    if logo_data:
        try:
            logo = QImage.fromData(base64.b64decode(logo_data, validate=True))
            if not logo.isNull():
                size = logo.size(); size.scale(90, 60, Qt.AspectRatioMode.KeepAspectRatio)
                resources.append(('school-logo', logo))
                logo_html = f'<img src="school-logo" width="{size.width()}" height="{size.height()}">'
        except (ValueError, TypeError):
            pass
    school = ' '.join(str(exam.get('school') or '').split())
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
    for section_index, section in enumerate(exam.get('sections', [])):
        title = section.get('name', '')
        parts.append(f'<p dir="{direction(title)}" style="font-size:14pt; color:#173d72; font-weight:bold; margin-top:14px; margin-bottom:3px">{esc(title)}</p>')
        if section.get('desc'): parts.append(block(section['desc']))
        if section.get('marks_per_q') and section.get('attempt_count'):
            parts.append(block(f"{section['attempt_count']} × {section['marks_per_q']} = {section['attempt_count'] * section['marks_per_q']} marks"))
        for index, q in enumerate(section.get('questions', []), 1):
            question = q.get('text', '')
            question_id = f'{section_index}-{index}'
            parts.append(question_markup(q, index, question_id))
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
            typ = q.get('type', '')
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
                style = q.get('answer_style', 'None'); count = int(q.get('answer_lines', 3))
                if style in ('Lines', 'Four-line English'):
                    guide = answer_guide(style)
                    name = f'image{len(resources)}'; resources.append((name, guide))
                    height = guide.height()
                    for _ in range(max(0, min(count, 20))):
                        parts.append(f'<p style="margin-top:1px; margin-bottom:1px"><img src="{name}" width="680" height="{height}"></p>')
                elif style == 'Blank space':
                    parts.extend('<p style="margin-top:0; margin-bottom:0">&nbsp;</p>' for _ in range(max(0, min(count, 20)) * 2))
                elif style == 'Box':
                    # Keep each box small enough to fit within an A4 page.
                    parts.append('<table border="1" width="100%" cellspacing="0"><tr><td>' + '<br>'.join('&nbsp;' for _ in range(max(1, min(count, 20)) * 2)) + '</td></tr></table>')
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
    for _ in range(500):
        layout = doc.documentLayout(); layout.documentSize()
        starts = []
        block = doc.begin()
        while block.isValid():
            iterator = block.begin()
            while not iterator.atEnd():
                fragment = iterator.fragment()
                if fragment.isValid() and any(name.startswith('question-') for name in fragment.charFormat().anchorNames()):
                    starts.append((block, layout.blockBoundingRect(block).top()))
                    break
                iterator += 1
            block = block.next()
        changed = False
        for i in range(len(starts)):
            block, y = starts[i]
            last = starts[i + 1][0].previous() if i + 1 < len(starts) else doc.lastBlock()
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
    writer = QPdfWriter(str(path))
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
        raise OSError(f'Could not create PDF: {path}')
    try:
        label_font = QFont(register_urdu_font(), 9)
        metrics = QFontMetrics(label_font)
        school = ' '.join(str(exam.get('school') or 'Question paper').split())
        title = ' '.join(str(exam.get('test') or '').split())
        school = metrics.elidedText(school, Qt.TextElideMode.ElideRight, int(width * .44))
        title = metrics.elidedText(title, Qt.TextElideMode.ElideRight, int(width * .44))
        context = QAbstractTextDocumentLayout.PaintContext()
        edits = exam.get('paper_edits', {})
        header = running_document(exam, 'header') if 'header' in edits else None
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
                footer_label = '  •  '.join(str(exam.get(key) or '').strip() for key in ('subject', 'class') if str(exam.get(key) or '').strip())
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
