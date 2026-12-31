"""QML backend bridge for Paperify's modern Android mobile UI.

Exposes the complete Paperify exam builder feature set (SQLite library,
JSON/CSV import-export, nested sections/subsections, all 14 question types,
Urdu RTL, inline equations, table builder, activity/clocks designer, pixel-exact
A4 page preview provider, and off-thread PDF export) to Qt Quick / QML while
keeping desktop Qt Widgets completely unchanged.
"""

from __future__ import annotations

import base64
import copy
import html as _html
import os
import random
import re
import shutil
import tempfile
import traceback
from pathlib import Path
from typing import Any

from PySide6.QtCore import (
    Property,
    QBuffer,
    QIODevice,
    QObject,
    QRectF,
    QSizeF,
    QStandardPaths,
    QThread,
    QUrl,
    Qt,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QAbstractTextDocumentLayout,
    QColor,
    QDesktopServices,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QImage,
    QPainter,
    QPen,
)
from PySide6.QtQuick import QQuickImageProvider

from .document import (
    COUNTING_SYMBOLS,
    FIXED_SCHOOL_NAME,
    bundled_school_logo,
    clock_png,
    counting_symbol_icon,
    default_table_data,
    direction,
    export_pdf,
    is_branding_locked,
    keep_questions_together,
    make_answer_key_document,
    make_document,
    normalize_question_type,
    read_file_bytes,
    register_urdu_font,
    running_document,
    draw_running_document,
    write_file_bytes,
    _normalise_col_widths,
)
from .storage import (
    EXAM_FILE_EXT,
    Library,
    export_exam_json,
    import_csv,
    import_exam_json,
    sanitize_exam_filename,
)

# Canonical type catalogue matching Paperify desktop exactly (no em dashes).
TYPE_GROUPS = (
    (
        'Written & Reading',
        (
            'Short/Long Question',
            'Fill in the blanks',
            'Comprehension / Sub-questions',
            'Words / Sentences',
        ),
    ),
    (
        'Objective & Selection',
        (
            'Multiple choice',
            'True / False',
            'Match Columns',
            'Circle / tick',
            'Ordering / sorting',
        ),
    ),
    (
        'Visual, Data & Primary',
        (
            'Table',
            'Activity / Clocks',
            'Tracing / handwriting',
            'Draw / colour',
            'Counting',
        ),
    ),
)

TYPES = [t for _grp, items in TYPE_GROUPS for t in items]
ANSWER_STYLES = ['None', 'Lines', 'Four-line English', 'Blank space', 'Box']
OUTER_ANSWER_TYPES = frozenset({'Short/Long Question', 'Fill in the blanks'})
PROMPT_LABELS = {
    'Short/Long Question': 'Question',
    'Multiple choice': 'Question stem',
    'Fill in the blanks': 'Heading (optional)',
    'Comprehension / Sub-questions': 'Heading (optional)',
    'Words / Sentences': 'Instruction',
    'True / False': 'Heading (optional)',
    'Match Columns': 'Heading (optional)',
    'Circle / tick': 'Heading (optional)',
    'Ordering / sorting': 'Heading (optional)',
    'Table': 'Instruction (optional)',
    'Activity / Clocks': 'Instruction',
    'Tracing / handwriting': 'Heading (optional)',
    'Draw / colour': 'Drawing instruction',
    'Counting': 'Heading (optional)',
}

_SUPERSCRIPTS = str.maketrans('0123456789+-=()nijkxyz', '⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱʲᵏˣʸᶻ')
_SUBSCRIPTS = str.maketrans('0123456789+-=()aehijklmnoprstuvx', '₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ')
_LATEX_SYMBOLS = (
    ('\\times', '×'), ('\\cdot', '·'), ('\\div', '÷'), ('\\pm', '±'), ('\\mp', '∓'),
    ('\\leq', '≤'), ('\\le', '≤'), ('\\geq', '≥'), ('\\ge', '≥'), ('\\neq', '≠'),
    ('\\ne', '≠'), ('\\approx', '≈'), ('\\equiv', '≡'), ('\\infty', '∞'),
    ('\\alpha', 'α'), ('\\beta', 'β'), ('\\gamma', 'γ'), ('\\delta', 'δ'),
    ('\\theta', 'θ'), ('\\lambda', 'λ'), ('\\mu', 'μ'), ('\\pi', 'π'),
    ('\\sigma', 'σ'), ('\\phi', 'φ'), ('\\omega', 'ω'),
    ('\\Delta', 'Δ'), ('\\Sigma', 'Σ'), ('\\Omega', 'Ω'), ('\\Pi', 'Π'),
    ('\\sum', '∑'), ('\\prod', '∏'), ('\\int', '∫'),
    ('\\angle', '∠'), ('\\triangle', '△'), ('\\perp', '⊥'), ('\\parallel', '∥'),
    ('\\therefore', '∴'), ('\\because', '∵'),
    ('\\notin', '∉'), ('\\in', '∈'), ('\\subset', '⊂'), ('\\subseteq', '⊆'),
    ('\\cup', '∪'), ('\\cap', '∩'), ('\\emptyset', '∅'), ('\\forall', '∀'), ('\\exists', '∃'),
    ('\\degree', '°'), ('^\\circ', '°'),
    ('\\rightarrow', '→'), ('\\leftarrow', '←'), ('\\leftrightarrow', '↔'),
    ('\\Rightarrow', '⇒'), ('\\Leftarrow', '⇐'), ('\\Leftrightarrow', '⇔'),
    ('\\left', ''), ('\\right', ''), ('\\,', ' '), ('\\;', ' '), ('\\:', ' '), ('\\!', ''),
)


def _latex_atom(source: str, start: int) -> tuple[str, int]:
    while start < len(source) and source[start].isspace():
        start += 1
    if start >= len(source):
        return '', start
    if source[start] == '{':
        depth = 1
        for end in range(start + 1, len(source)):
            if source[end] == '{':
                depth += 1
            elif source[end] == '}':
                depth -= 1
                if not depth:
                    return source[start + 1 : end], end + 1
        return source[start + 1 :], len(source)
    if source[start] == '\\':
        end = start + 1
        while end < len(source) and source[end].isalpha():
            end += 1
        return source[start:end], end
    return source[start], start + 1


def pretty_math_text(source: str) -> str:
    """Pure-Python LaTeX -> readable Unicode math (no QtWidgets/matplotlib needed)."""
    text = (source or '').strip()
    if not text:
        return ''
    for cmd in ('\\dfrac', '\\tfrac'):
        text = text.replace(cmd, '\\frac')
    for cmd in ('\\operatorname', '\\mathbf', '\\mathrm', '\\mathit', '\\text'):
        while cmd in text:
            idx = text.find(cmd)
            arg, after = _latex_atom(text, idx + len(cmd))
            if not arg:
                break
            text = text[:idx] + arg + text[after:]
    while '\\frac' in text:
        idx = text.find('\\frac')
        num, after_num = _latex_atom(text, idx + 5)
        den, after_den = _latex_atom(text, after_num)
        if not num or not den:
            break
        n_disp = f'({num})' if any(c in num for c in ' +-') else num
        d_disp = f'({den})' if any(c in den for c in ' +-') else den
        text = text[:idx] + f'{n_disp}/{d_disp}' + text[after_den:]
    while '\\sqrt' in text:
        idx = text.find('\\sqrt')
        arg, after = _latex_atom(text, idx + 5)
        if not arg:
            break
        disp = f'({arg})' if len(arg) > 1 else arg
        text = text[:idx] + f'√{disp}' + text[after:]
    for token, repl in _LATEX_SYMBOLS:
        text = text.replace(token, repl)
    text = re.sub(r'\^\{([^{}]+)\}', lambda m: m.group(1).translate(_SUPERSCRIPTS), text)
    text = re.sub(r'\^([0-9a-zA-Z+-])', lambda m: m.group(1).translate(_SUPERSCRIPTS), text)
    text = re.sub(r'_\{([^{}]+)\}', lambda m: m.group(1).translate(_SUBSCRIPTS), text)
    text = re.sub(r'_([0-9a-zA-Z+-])', lambda m: m.group(1).translate(_SUBSCRIPTS), text)
    return text.replace('{', '').replace('}', '').strip()


def _equation_image_b64(source: str) -> str:
    """Render a crisp transparent 3x-DPI equation PNG using pure QtGui."""
    text = pretty_math_text(source) or 'Equation'
    font = QFont('DejaVu Sans', 32)
    metrics = QFontMetrics(font)
    width = min(2000, max(80, metrics.horizontalAdvance(text) + 28))
    height = max(56, metrics.height() + 18)
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    painter.setFont(font)
    painter.setPen(QColor('#142D4C'))
    painter.drawText(14, 9 + metrics.ascent(), text)
    painter.end()
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buf, 'PNG')
    return base64.b64encode(bytes(buf.data())).decode('ascii')


def blank_exam() -> dict[str, Any]:
    return {
        'school': '',
        'test': 'Untitled test',
        'code': '',
        'session': '',
        'paper_date': '',
        'syllabus': '',
        'class': '',
        'subject': '',
        'time': '',
        'marks': '',
        'instructions': '',
        'sections': [],
    }


def section_at(exam: dict[str, Any], path: tuple[int, ...] | list[int] | None) -> dict[str, Any] | None:
    if not path:
        return None
    node_list = exam.get('sections', [])
    node = None
    for idx in path:
        if not isinstance(node_list, list) or not (0 <= int(idx) < len(node_list)):
            return None
        node = node_list[int(idx)]
        node_list = node.get('subsections', [])
    return node


def _parent_list_for_path(exam: dict[str, Any], path: tuple[int, ...]) -> list[dict[str, Any]] | None:
    if not path:
        return None
    if len(path) == 1:
        return exam.setdefault('sections', [])
    parent = section_at(exam, path[:-1])
    return parent.setdefault('subsections', []) if parent is not None else None


def _parse_path(raw: Any) -> tuple[int, ...] | None:
    if raw is None or raw == '' or raw == []:
        return None
    if isinstance(raw, (list, tuple)):
        return tuple(int(x) for x in raw)
    if isinstance(raw, str):
        parts = [p.strip() for p in raw.split('.') if p.strip()]
        if not parts:
            return None
        return tuple(int(p) for p in parts)
    return (int(raw),)


def _fmt_path(path: tuple[int, ...]) -> str:
    return '.'.join(str(x) for x in path)


def _strip_local_url(raw_url: str) -> str:
    s = str(raw_url or '').strip()
    if s.startswith('content://'):
        return s
    if s.startswith('file://'):
        local = QUrl(s).toLocalFile()
        if local:
            return local
    return s


def _safe_export_dir() -> Path:
    for loc in (
        QStandardPaths.StandardLocation.DownloadLocation,
        QStandardPaths.StandardLocation.DocumentsLocation,
        QStandardPaths.StandardLocation.AppDataLocation,
    ):
        found = QStandardPaths.writableLocation(loc)
        if not found:
            continue
        candidate = Path(found)
        if loc == QStandardPaths.StandardLocation.AppDataLocation:
            candidate = candidate / 'exports'
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            probe = candidate / '.paperify_write_probe'
            probe.write_bytes(b'ok')
            probe.unlink(missing_ok=True)
            return candidate
        except OSError:
            continue
    return Path(tempfile.gettempdir())


def _sanitize_pdf_name(name: str) -> str:
    raw = str(name or '').strip()
    if raw.lower().endswith('.pdf'):
        raw = raw[:-4]
    cleaned = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', '-', raw)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip(' .-')
    if not cleaned:
        cleaned = 'paperify-test'
    return f'{cleaned[:80]}.pdf'


def _unique_pdf_path(directory: Path, filename: str) -> Path:
    safe = _sanitize_pdf_name(filename)
    base = safe[:-4]
    target = directory / safe
    counter = 1
    while target.exists():
        target = directory / f'{base} ({counter}).pdf'
        counter += 1
    return target


def _crash_log_path() -> Path:
    if sys_is_android():
        base = os.environ.get('ANDROID_PRIVATE')
        if base:
            return Path(base) / 'paperify-crash.log'
    loc = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
    base_dir = Path(loc) if loc else Path.home() / '.local' / 'share' / 'Paperify'
    base_dir.mkdir(parents=True, exist_ok=True)
    return base_dir / 'paperify-crash.log'


def sys_is_android() -> bool:
    import sys

    return (
        sys.platform == 'android'
        or os.environ.get('PAPERIFY_ANDROID') == '1'
        or 'ANDROID_PRIVATE' in os.environ
        or 'ANDROID_ARGUMENT' in os.environ
    )


def _format_updated_short(iso_str: str) -> str:
    s = str(iso_str or '').strip()
    if len(s) >= 10:
        return s[:10]
    return s


def _make_blank_draft(section_path: str = '', kind: str = 'Short/Long Question') -> dict[str, Any]:
    kind = normalize_question_type(kind)
    return {
        'section_path': section_path,
        'type': kind,
        'text': '',
        'text_html': '',
        'equation': '',
        'equation_image': '',
        'image': '',
        'image_x': 0.0,
        'image_y': 0.0,
        'image_width': 0.45,
        'marks': 0,
        'show_or': False,
        'page_break_before': False,
        'answer_style': 'Lines' if kind in OUTER_ANSWER_TYPES else 'None',
        'answer_lines': 3,
        'answer_key': '',
        # MCQ
        'mcq_mode': 'text',
        'mcq_columns': 0,
        'options': ['', '', '', ''],
        'picture_options': [],
        # Match Columns
        'col_a_title': '',
        'col_b_title': '',
        'col_a': ['', '', ''],
        'col_b': ['', '', ''],
        # Fill in the blanks
        'word_bank': [],
        'blank_items': ['', ''],
        # True / False
        'tf_style': 'boxes',
        'tf_items': ['', ''],
        # Circle / tick
        'ct_mode': 'circle',
        'ct_items': [''],
        # Ordering / sorting
        'order_mode': 'boxes',
        'sort_col_a': '',
        'sort_col_b': '',
        'order_items': ['', ''],
        # Tracing
        'trace_style': 'Four-line English',
        'trace_repeats': 4,
        'trace_items': [''],
        # Draw / colour
        'draw_size': 'medium',
        'draw_boxes': 1,
        'draw_labels': [],
        # Counting
        'count_items': [{'symbol': 'star', 'count': 4, 'label': ''}],
        # Words / Sentences
        'words': ['', '', ''],
        'words_layout': 'word_lines',
        'words_numbered': True,
        'words_line_style': 'Lines',
        'words_lines_per_word': 2,
        'words_columns': 4,
        # Comprehension
        'has_passage': True,
        'passage': '',
        'subquestions': [
            {
                'text': '',
                'mode': 'open',
                'options': ['', '', '', ''],
                'marks': 0,
                'answer_style': 'Lines',
                'answer_lines': 2,
                'answer_key': '',
            }
        ],
        # Table
        'table_data': default_table_data(3, 3),
        # Activity / Clocks
        'activity_grid': {
            'columns': 3,
            'items': [
                {'kind': 'clock', 'clock': '', 'caption': '', 'answer': 'Box', 'image': ''},
                {'kind': 'clock', 'clock': '', 'caption': '', 'answer': 'Box', 'image': ''},
                {'kind': 'clock', 'clock': '', 'caption': '', 'answer': 'Box', 'image': ''},
            ],
        },
    }


def _plain_to_html(text: str) -> str:
    """Convert plain text (preserving line breaks & RTL) to clean HTML for desktop compatibility."""
    if not text:
        return ''
    lines = text.split('\n')
    parts = []
    for ln in lines:
        d = direction(ln)
        align = 'right' if d == 'rtl' else 'left'
        escaped = _html.escape(ln)
        parts.append(f'<p dir="{d}" style="text-align:{align}; margin:0;">{escaped or "&nbsp;"}</p>')
    return ''.join(parts)


def _table_data_to_canonical(td: dict[str, Any]) -> dict[str, Any]:
    rows = max(1, min(30, int(td.get('rows') or 1)))
    cols = max(1, min(10, int(td.get('cols') or 1)))
    raw_cells = td.get('cells') or []
    cells = []
    for r in range(rows):
        src_r = raw_cells[r] if r < len(raw_cells) and isinstance(raw_cells[r], list) else []
        out_r = []
        for c in range(cols):
            cell = src_r[c] if c < len(src_r) else {}
            if isinstance(cell, dict):
                txt = str(cell.get('text') or '')
                align = str(cell.get('align') or '')
            else:
                txt = str(cell or '')
                align = ''
            out_r.append({'text': txt, 'html': '', 'align': align})
        cells.append(out_r)
    col_widths = _normalise_col_widths(td.get('col_widths') or [], cols)
    raw_rh = td.get('row_heights') or []
    row_heights = [
        max(26, min(220, int(raw_rh[r]))) if r < len(raw_rh) else (36 if r == 0 else 38)
        for r in range(rows)
    ]
    raw_align = td.get('align') or []
    aligns = [str(raw_align[c]) if c < len(raw_align) else 'left' for c in range(cols)]
    return {
        'rows': rows,
        'cols': cols,
        'header_row': bool(td.get('header_row', True)),
        'header_col': bool(td.get('header_col', False)),
        'borders': str(td.get('borders') or 'grid'),
        'zebra': bool(td.get('zebra', False)),
        'rtl': bool(td.get('rtl', False)),
        'caption': str(td.get('caption') or ''),
        'col_widths': col_widths,
        'row_heights': row_heights,
        'align': aligns,
        'cells': cells,
    }


def _draft_to_question_dict(draft: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """Validate and convert a QML draft dict into Paperify's exact canonical question dict."""
    kind = normalize_question_type(draft.get('type') or 'Short/Long Question')
    text = str(draft.get('text') or '').strip()
    eq = str(draft.get('equation') or '').strip()
    eq_img = str(draft.get('equation_image') or '')
    img = str(draft.get('image') or '')

    q: dict[str, Any] = {
        'type': kind,
        'text': text,
        'text_html': _plain_to_html(text) if text else '',
        'equation': eq,
        'equation_image': eq_img,
        'image': img,
        'image_x': float(draft.get('image_x') or 0.0),
        'image_y': float(draft.get('image_y') or 0.0),
        'image_width': float(draft.get('image_width') or 0.45),
        'marks': max(0, min(100, int(draft.get('marks') or 0))),
        'show_or': bool(draft.get('show_or', False)),
        'page_break_before': bool(draft.get('page_break_before', False)),
        'answer_style': str(draft.get('answer_style') or 'None'),
        'answer_lines': max(1, min(20, int(draft.get('answer_lines') or 3))),
        'answer_key': str(draft.get('answer_key') or '').strip(),
        'activity_grid': {},
    }

    if kind == 'Multiple choice':
        mcq_mode = str(draft.get('mcq_mode') or 'text')
        cols_val = int(draft.get('mcq_columns') or 0)
        q['mcq_mode'] = mcq_mode
        q['mcq_columns'] = cols_val if cols_val in (1, 2, 4) else 0
        if mcq_mode == 'picture':
            pic_opts = [
                {'image': str(it.get('image') or ''), 'label': str(it.get('label') or '').strip()}
                for it in (draft.get('picture_options') or [])
                if isinstance(it, dict) and (it.get('image') or str(it.get('label') or '').strip())
            ]
            if not pic_opts:
                return None, 'Add at least one picture option.'
            q['picture_options'] = pic_opts
            q['options'], q['options_html'] = [], []
        else:
            opts = [str(o).strip() for o in (draft.get('options') or []) if str(o).strip()]
            if not text and not img and not eq and not opts:
                return None, 'Enter a question stem or options.'
            q['options'] = opts
            q['options_html'] = [''] * len(opts)
    elif kind == 'Match Columns':
        col_a = [str(x) for x in (draft.get('col_a') or [])]
        col_b = [str(x) for x in (draft.get('col_b') or [])]
        while col_a and col_b and not col_a[-1].strip() and not col_b[-1].strip():
            col_a.pop()
            col_b.pop()
        if not any(s.strip() for s in col_a) and not any(s.strip() for s in col_b):
            return None, 'Add at least one pair.'
        q['col_a'] = col_a
        q['col_a_html'] = [''] * len(col_a)
        q['col_b'] = col_b
        q['col_b_html'] = [''] * len(col_b)
        q['col_a_title'] = str(draft.get('col_a_title') or '').strip()
        q['col_b_title'] = str(draft.get('col_b_title') or '').strip()
    elif kind == 'Fill in the blanks':
        wb = [str(w).strip() for w in (draft.get('word_bank') or []) if str(w).strip()]
        blanks = [str(b).strip() for b in (draft.get('blank_items') or []) if str(b).strip()]
        if not blanks and not text and not wb:
            return None, 'Enter a prompt or blank statement.'
        q['word_bank'] = wb
        q['word_bank_html'] = [''] * len(wb)
        q['blank_items'] = blanks
        q['blank_items_html'] = [''] * len(blanks)
    elif kind == 'True / False':
        items = [str(s).strip() for s in (draft.get('tf_items') or []) if str(s).strip()]
        if not items and not text:
            return None, 'Add at least one statement.'
        q['tf_items'] = items
        q['tf_items_html'] = [''] * len(items)
        q['tf_style'] = str(draft.get('tf_style') or 'boxes')
    elif kind == 'Circle / tick':
        items = [str(s).strip() for s in (draft.get('ct_items') or []) if str(s).strip()]
        if not items:
            return None, 'Add at least one row of choices.'
        q['ct_items'] = items
        q['ct_mode'] = str(draft.get('ct_mode') or 'circle')
    elif kind == 'Ordering / sorting':
        items = [str(s).strip() for s in (draft.get('order_items') or []) if str(s).strip()]
        if not items:
            return None, 'Add at least one item.'
        q['order_items'] = items
        q['order_mode'] = str(draft.get('order_mode') or 'boxes')
        q['sort_col_a'] = str(draft.get('sort_col_a') or '').strip()
        q['sort_col_b'] = str(draft.get('sort_col_b') or '').strip()
    elif kind == 'Tracing / handwriting':
        items = [str(s).strip() for s in (draft.get('trace_items') or []) if str(s).strip()]
        if not items:
            return None, 'Add at least one tracing row.'
        q['trace_items'] = items
        q['trace_style'] = str(draft.get('trace_style') or 'Four-line English')
        q['trace_repeats'] = max(1, min(8, int(draft.get('trace_repeats') or 4)))
    elif kind == 'Draw / colour':
        labels = [str(s).strip() for s in (draft.get('draw_labels') or []) if str(s).strip()]
        if not text and not labels:
            return None, 'Enter a drawing instruction or box label.'
        q['draw_size'] = str(draft.get('draw_size') or 'medium')
        q['draw_boxes'] = max(1, min(4, int(draft.get('draw_boxes') or 1)))
        q['draw_labels'] = labels
    elif kind == 'Counting':
        rows = []
        for it in (draft.get('count_items') or []):
            if not isinstance(it, dict):
                continue
            sym = str(it.get('symbol') or 'circle')
            if sym not in COUNTING_SYMBOLS:
                sym = 'circle'
            rows.append(
                {
                    'symbol': sym,
                    'count': max(1, min(20, int(it.get('count') or 1))),
                    'label': str(it.get('label') or '').strip(),
                }
            )
        if not rows:
            return None, 'Add at least one counting row.'
        q['count_items'] = rows
    elif kind == 'Words / Sentences':
        words = [str(w).strip() for w in (draft.get('words') or []) if str(w).strip()]
        if not words:
            return None, 'Add at least one word.'
        q['words'] = words
        q['words_html'] = [''] * len(words)
        q['words_layout'] = 'columns' if draft.get('words_layout') == 'columns' else 'word_lines'
        q['words_numbered'] = bool(draft.get('words_numbered', True))
        style = str(draft.get('words_line_style') or 'Lines')
        q['words_line_style'] = style if style in ('Lines', 'Four-line English') else 'Lines'
        q['words_lines_per_word'] = max(1, min(6, int(draft.get('words_lines_per_word') or 2)))
        q['words_columns'] = max(2, min(6, int(draft.get('words_columns') or 4)))
    elif kind == 'Comprehension / Sub-questions':
        has_passage = bool(draft.get('has_passage', True))
        passage = str(draft.get('passage') or '').strip()
        if has_passage and not passage:
            return None, 'Enter the reading passage or turn off passage.'
        subs = []
        for sq in (draft.get('subquestions') or []):
            if not isinstance(sq, dict):
                continue
            sq_txt = str(sq.get('text') or '').strip()
            sq_mode = 'mcq' if sq.get('mode') == 'mcq' else 'open'
            sq_opts = [str(o).strip() for o in (sq.get('options') or []) if str(o).strip()] if sq_mode == 'mcq' else []
            if not sq_txt and not sq_opts:
                continue
            subs.append(
                {
                    'text': sq_txt,
                    'text_html': _plain_to_html(sq_txt) if sq_txt else '',
                    'mode': sq_mode,
                    'options': sq_opts,
                    'options_html': [''] * len(sq_opts),
                    'marks': max(0, min(100, int(sq.get('marks') or 0))),
                    'answer_style': str(sq.get('answer_style') or 'Lines'),
                    'answer_lines': max(1, min(20, int(sq.get('answer_lines') or 2))),
                    'answer_key': str(sq.get('answer_key') or '').strip(),
                }
            )
        if not subs:
            return None, 'Add at least one sub-question part.'
        q['passage'] = passage if has_passage else ''
        q['passage_html'] = _plain_to_html(passage) if (has_passage and passage) else ''
        q['subquestions'] = subs
    elif kind == 'Table':
        td = _table_data_to_canonical(draft.get('table_data') or default_table_data(3, 3))
        if not td['rows']:
            return None, 'Add at least one row.'
        q['table_data'] = td
    elif kind == 'Activity / Clocks':
        grid = draft.get('activity_grid') or {}
        cols = max(1, min(4, int(grid.get('columns') or 3)))
        items = []
        for it in (grid.get('items') or []):
            if not isinstance(it, dict):
                continue
            it_kind = str(it.get('kind') or 'clock')
            clk = str(it.get('clock') or '').strip()
            if it_kind == 'clock' and clk:
                m = re.fullmatch(r'(\d{1,2}):(\d{2})', clk)
                if not m or not (1 <= int(m.group(1)) <= 12 and 0 <= int(m.group(2)) <= 59):
                    return None, 'Clock times must be 1:00 to 12:59 or blank.'
            items.append(
                {
                    'kind': it_kind,
                    'clock': clk,
                    'caption': str(it.get('caption') or ''),
                    'answer': str(it.get('answer') or 'Box'),
                    'image': str(it.get('image') or ''),
                }
            )
        if not items:
            return None, 'Add at least one activity tile.'
        q['activity_grid'] = {'columns': cols, 'items': items}
    else:
        if not text and not img and not eq:
            return None, 'Enter a question, equation, or image.'

    return q, ''


def _question_to_draft(data: dict[str, Any], sec_path: str) -> dict[str, Any]:
    raw_kind = data.get('type', 'Short/Long Question')
    kind = normalize_question_type(raw_kind)
    d = _make_blank_draft(sec_path, kind)
    d['text'] = str(data.get('text') or '')
    d['text_html'] = str(data.get('text_html') or '')
    d['equation'] = str(data.get('equation') or '')
    d['equation_image'] = str(data.get('equation_image') or '')
    d['image'] = str(data.get('image') or '')
    d['image_x'] = float(data.get('image_x') or 0.0)
    d['image_y'] = float(data.get('image_y') or 0.0)
    d['image_width'] = float(data.get('image_width') or 0.45)
    d['marks'] = max(0, min(100, int(data.get('marks') or 0)))
    d['show_or'] = bool(data.get('show_or', False))
    d['page_break_before'] = bool(data.get('page_break_before', False))
    d['answer_style'] = str(data.get('answer_style') or 'None')
    d['answer_lines'] = max(1, min(20, int(data.get('answer_lines') or 3)))
    d['answer_key'] = str(data.get('answer_key') or '')

    if kind == 'Multiple choice':
        mcq_mode = str(data.get('mcq_mode') or '').strip().lower()
        has_text = any(str(o).strip() for o in (data.get('options') or []))
        is_pic = mcq_mode == 'picture' or (not mcq_mode and raw_kind == 'Picture choice') or (not mcq_mode and bool(data.get('picture_options')) and not has_text)
        d['mcq_mode'] = 'picture' if is_pic else 'text'
        cols = int(data.get('mcq_columns') or 0)
        d['mcq_columns'] = cols if cols in (1, 2, 4) else 0
        opts = [str(o) for o in (data.get('options') or [])]
        d['options'] = opts if opts else ['', '', '', '']
        d['picture_options'] = [
            {'image': str(it.get('image') or ''), 'label': str(it.get('label') or '')}
            for it in (data.get('picture_options') or [])
            if isinstance(it, dict)
        ]
    elif kind == 'Match Columns':
        d['col_a_title'] = str(data.get('col_a_title') or '')
        d['col_b_title'] = str(data.get('col_b_title') or '')
        ca = [str(x) for x in (data.get('col_a') or [])]
        cb = [str(x) for x in (data.get('col_b') or [])]
        n = max(len(ca), len(cb), 2)
        d['col_a'] = ca + [''] * (n - len(ca))
        d['col_b'] = cb + [''] * (n - len(cb))
    elif kind == 'Fill in the blanks':
        d['word_bank'] = [str(w) for w in (data.get('word_bank') or []) if str(w).strip()]
        bi = [str(b) for b in (data.get('blank_items') or [])]
        d['blank_items'] = bi if bi else ['']
    elif kind == 'True / False':
        d['tf_style'] = str(data.get('tf_style') or 'boxes')
        tf = [str(s) for s in (data.get('tf_items') or [])]
        d['tf_items'] = tf if tf else ['']
    elif kind == 'Circle / tick':
        d['ct_mode'] = str(data.get('ct_mode') or 'circle')
        ct = [str(s) for s in (data.get('ct_items') or [])]
        d['ct_items'] = ct if ct else ['']
    elif kind == 'Ordering / sorting':
        d['order_mode'] = str(data.get('order_mode') or 'boxes')
        d['sort_col_a'] = str(data.get('sort_col_a') or '')
        d['sort_col_b'] = str(data.get('sort_col_b') or '')
        oi = [str(s) for s in (data.get('order_items') or [])]
        d['order_items'] = oi if oi else ['', '']
    elif kind == 'Tracing / handwriting':
        tr = str(data.get('trace_style') or 'Four-line English')
        d['trace_style'] = tr if tr in ('Four-line English', 'Lines') else 'Four-line English'
        d['trace_repeats'] = max(1, min(8, int(data.get('trace_repeats') or 4)))
        ti = [str(s) for s in (data.get('trace_items') or [])]
        d['trace_items'] = ti if ti else ['']
    elif kind == 'Draw / colour':
        d['draw_size'] = str(data.get('draw_size') or 'medium')
        d['draw_boxes'] = max(1, min(4, int(data.get('draw_boxes') or 1)))
        d['draw_labels'] = [str(s) for s in (data.get('draw_labels') or [])]
    elif kind == 'Counting':
        items = [
            {
                'symbol': str(it.get('symbol') or 'star') if str(it.get('symbol') or 'star') in COUNTING_SYMBOLS else 'star',
                'count': max(1, min(20, int(it.get('count') or 1))),
                'label': str(it.get('label') or ''),
            }
            for it in (data.get('count_items') or [])
            if isinstance(it, dict)
        ]
        d['count_items'] = items if items else [{'symbol': 'star', 'count': 4, 'label': ''}]
    elif kind == 'Words / Sentences':
        w = [str(x) for x in (data.get('words') or [])]
        d['words'] = w if w else ['', '']
        d['words_layout'] = 'columns' if data.get('words_layout') == 'columns' else 'word_lines'
        d['words_numbered'] = bool(data.get('words_numbered', True))
        ls = str(data.get('words_line_style') or 'Lines')
        d['words_line_style'] = ls if ls in ('Lines', 'Four-line English') else 'Lines'
        d['words_lines_per_word'] = max(1, min(6, int(data.get('words_lines_per_word') or 2)))
        d['words_columns'] = max(2, min(6, int(data.get('words_columns') or 4)))
    elif kind == 'Comprehension / Sub-questions':
        passage = str(data.get('passage') or '')
        if raw_kind == 'Sub-questions (a, b, c…)' and not passage:
            d['has_passage'] = False
        else:
            d['has_passage'] = bool(passage) or raw_kind != 'Sub-questions (a, b, c…)'
        d['passage'] = passage
        subs = []
        for sq in (data.get('subquestions') or []):
            if not isinstance(sq, dict):
                continue
            opts = [str(o) for o in (sq.get('options') or [])]
            subs.append(
                {
                    'text': str(sq.get('text') or ''),
                    'mode': 'mcq' if (sq.get('mode') == 'mcq' or opts) else 'open',
                    'options': opts if opts else ['', '', '', ''],
                    'marks': max(0, min(100, int(sq.get('marks') or 0))),
                    'answer_style': str(sq.get('answer_style') or 'Lines'),
                    'answer_lines': max(1, min(20, int(sq.get('answer_lines') or 2))),
                    'answer_key': str(sq.get('answer_key') or ''),
                }
            )
        d['subquestions'] = subs if subs else _make_blank_draft(sec_path, kind)['subquestions']
    elif kind == 'Table':
        d['table_data'] = _table_data_to_canonical(data.get('table_data') or default_table_data(3, 3))
    elif kind == 'Activity / Clocks':
        grid = data.get('activity_grid')
        if not (isinstance(grid, dict) and grid.get('items')) and (data.get('clock') or raw_kind == 'Clock'):
            tile_ans = d['answer_style'] if d['answer_style'] in ('Box', 'Lines', 'Blank space', 'None') else 'None'
            d['answer_style'] = 'None'
            grid = {'columns': 1, 'items': [{'kind': 'clock', 'clock': str(data.get('clock') or ''), 'caption': '', 'answer': tile_ans, 'image': ''}]}
        if isinstance(grid, dict) and grid.get('items'):
            d['activity_grid'] = {
                'columns': max(1, min(4, int(grid.get('columns') or 3))),
                'items': [
                    {
                        'kind': str(it.get('kind') or 'clock'),
                        'clock': str(it.get('clock') or ''),
                        'caption': str(it.get('caption') or ''),
                        'answer': str(it.get('answer') or 'Box'),
                        'image': str(it.get('image') or ''),
                    }
                    for it in grid['items']
                    if isinstance(it, dict)
                ],
            }
    return d


def render_exam_page_image(exam: dict[str, Any], page_index: int = 0, answers: bool = True, answer_key: bool = False, width_px: int = 794) -> tuple[QImage, int]:
    """Render a single A4 page from document.py's exact renderer to a crisp QImage."""
    width = max(360, min(1400, int(width_px or 794)))
    # Standard A4 ratio with 15mm margins matches export_pdf proportions.
    height = int(round(width * 297 / 210))
    pad = int(round(width * 15 / 210))
    inner_w = max(240, width - pad * 2)
    inner_h = max(320, height - pad * 2)
    header_h, footer_h = 28, 36
    body_h = max(200, inner_h - header_h - footer_h)

    doc = make_answer_key_document(exam, inner_w) if answer_key else make_document(exam, answers, inner_w)
    doc.setPageSize(QSizeF(inner_w, body_h))
    if not answer_key:
        keep_questions_together(doc, body_h)
    page_count = max(1, min(500, doc.pageCount()))
    page = max(0, min(page_count - 1, int(page_index or 0)))

    img = QImage(width, height, QImage.Format.Format_ARGB32)
    img.fill(QColor('#FFFFFF'))
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    painter.translate(pad, pad)

    blue = QColor('#143c79')
    gold = QColor('#efc52d')
    label_font = QFont(register_urdu_font(), 9)
    metrics = QFontMetrics(label_font)
    locked = is_branding_locked()
    school_raw = FIXED_SCHOOL_NAME if locked else (exam.get('school') or 'Question paper')
    school = metrics.elidedText(' '.join(str(school_raw).split()), Qt.TextElideMode.ElideRight, int(inner_w * 0.44))
    title = metrics.elidedText(' '.join(str(exam.get('test') or '').split()), Qt.TextElideMode.ElideRight, int(inner_w * 0.44))

    edits = exam.get('paper_edits', {})
    header = running_document(exam, 'header') if ('header' in edits and not locked) else None
    footer = running_document(exam, 'footer') if 'footer' in edits else None

    if page and header:
        draw_running_document(painter, header, QRectF(0, 0, inner_w, header_h), page + 1, page_count)
    elif page:
        painter.fillRect(QRectF(0, 0, inner_w, 1), blue)
        painter.fillRect(QRectF(0, 0, 46, 2), gold)
        painter.setFont(label_font)
        painter.setPen(blue)
        painter.drawText(QRectF(0, 8, inner_w * 0.44, 20), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), school)
        painter.drawText(QRectF(inner_w * 0.56, 8, inner_w * 0.44, 20), int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), title)

    if footer:
        draw_running_document(painter, footer, QRectF(0, inner_h - footer_h, inner_w, footer_h), page + 1, page_count)
    else:
        footer_label = ' - '.join(str(exam.get(k) or '').strip() for k in ('subject', 'class') if str(exam.get(k) or '').strip())
        footer_label = metrics.elidedText(footer_label, Qt.TextElideMode.ElideRight, int(inner_w * 0.65))
        painter.setPen(QPen(blue, 1))
        painter.drawLine(0, inner_h - 27, inner_w, inner_h - 27)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gold)
        painter.drawRect(QRectF(0, inner_h - 28, 50, 3))
        painter.setFont(label_font)
        painter.setPen(blue)
        painter.drawText(QRectF(0, inner_h - 23, inner_w * 0.68, 20), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), footer_label)
        painter.drawText(QRectF(inner_w * 0.68, inner_h - 23, inner_w * 0.32, 20), int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), f'Page {page + 1} of {page_count}')

    painter.save()
    painter.translate(0, header_h - page * body_h)
    ctx = QAbstractTextDocumentLayout.PaintContext()
    ctx.clip = QRectF(0, page * body_h, inner_w, body_h)
    doc.documentLayout().draw(painter, ctx)
    painter.restore()
    painter.end()
    return img, page_count


def render_draft_question_image(draft: dict[str, Any], answers: bool = True, width_px: int = 620) -> QImage:
    q, _err = _draft_to_question_dict(draft)
    w = max(320, min(900, int(width_px or 620)))
    if not q:
        img = QImage(w, 80, QImage.Format.Format_ARGB32)
        img.fill(QColor('#FFFFFF'))
        p = QPainter(img)
        p.setPen(QColor('#64748B'))
        p.setFont(QFont('Sans', 11))
        p.drawText(QRectF(16, 0, w - 32, 80), int(Qt.AlignmentFlag.AlignCenter), 'Start typing to preview')
        p.end()
        return img
    mini_exam = {'sections': [{'name': '', 'questions': [q]}]}
    doc = make_document(mini_exam, answers=answers, content_width=w - 28, preview_only=True)
    doc.setTextWidth(w - 28)
    h = max(84, min(1800, int(round(doc.size().height())) + 24))
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(QColor('#FFFFFF'))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.translate(14, 12)
    doc.drawContents(p)
    p.end()
    return img


class PaperifyImageProvider(QQuickImageProvider):
    """Serves exact Qt-rendered A4 pages, draft previews, clock faces, and counting icons to QML."""

    def __init__(self, backend: PaperifyBackend):
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._backend = backend

    def requestImage(self, image_id: str, size, requested_size):
        parts = image_id.split('/')
        kind = parts[0] if parts else ''
        try:
            if kind == 'clock':
                time_str = '' if len(parts) < 2 or parts[1] == 'blank' else parts[1].replace('_', ':')
                img = QImage.fromData(clock_png(time_str))
            elif kind == 'count':
                sym = parts[1] if len(parts) > 1 else 'star'
                img = counting_symbol_icon(sym, 44)
            elif kind == 'logo':
                img = bundled_school_logo()
            elif kind == 'page':
                mode = parts[1] if len(parts) > 1 else 'body'
                answers = (parts[2] if len(parts) > 2 else '1') == '1'
                page_idx = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
                w_px = requested_size.width() if requested_size.isValid() and requested_size.width() >= 300 else 720
                exam_copy = copy.deepcopy(self._backend.exam)
                img, count = render_exam_page_image(exam_copy, page_idx, answers=answers, answer_key=(mode == 'answer_key'), width_px=w_px)
                self._backend._set_paper_page_count(count)
            elif kind == 'draft':
                answers = (parts[1] if len(parts) > 1 else '1') == '1'
                w_px = requested_size.width() if requested_size.isValid() and requested_size.width() >= 300 else 600
                img = render_draft_question_image(copy.deepcopy(self._backend._draft), answers=answers, width_px=w_px)
            elif kind == 'b64':
                # Not cached by key; callers should use data URIs for arbitrary user images.
                img = QImage(1, 1, QImage.Format.Format_ARGB32)
            else:
                img = QImage(1, 1, QImage.Format.Format_ARGB32)
                img.fill(Qt.GlobalColor.transparent)
        except Exception:
            traceback.print_exc()
            img = QImage(200, 60, QImage.Format.Format_ARGB32)
            img.fill(QColor('#FFFFFF'))
        if size is not None:
            size.setWidth(img.width())
            size.setHeight(img.height())
        return img


class _PdfExportWorker(QThread):
    finishedOk = Signal(str, str)
    failed = Signal(str)

    def __init__(self, exam_snapshot: dict[str, Any], dest_path: str, answers: bool, answer_key: bool, parent=None):
        super().__init__(parent)
        self._exam = exam_snapshot
        self._dest = dest_path
        self._answers = answers
        self._answer_key = answer_key

    def run(self):
        try:
            dest = Path(self._dest)
            export_pdf(self._exam, dest, answers=self._answers, answer_key=self._answer_key)
            size_kb = max(1, round(dest.stat().st_size / 1024))
            size_label = f'{size_kb / 1024:.2f} MB' if size_kb >= 1024 else f'{size_kb} KB'
            self.finishedOk.emit(str(dest), size_label)
        except Exception as exc:
            self.failed.emit(str(exc))


class PaperifyBackend(QObject):
    """Reactive Python bridge consumed by QML as `backend`."""

    examChanged = Signal()
    outlineChanged = Signal()
    libraryChanged = Signal()
    draftChanged = Signal()
    previewChanged = Signal()
    saveStateChanged = Signal()
    exportStateChanged = Signal()
    toastRequested = Signal(str, bool)  # message, isError
    errorOccurred = Signal(str, str)    # title, detail

    def __init__(self, library: Library | None = None, locked_branding: bool | None = None, parent=None):
        super().__init__(parent)
        self.library = library or Library()
        self._locked_branding = is_branding_locked() if locked_branding is None else bool(locked_branding)
        self.exam: dict[str, Any] = blank_exam()
        self.exam_id: int | None = None
        self._save_state = 'Saved'
        self._edit_target: tuple[tuple[int, ...], int] | None = None
        self._draft: dict[str, Any] = _make_blank_draft('')
        self._draft_dirty = False
        self._paper_page_count = 1
        self._paper_rev = 0
        self._draft_rev = 0
        self._exporting = False
        self._export_status = ''
        self._last_export_path = ''
        self._export_worker: _PdfExportWorker | None = None
        self._active_tab = 0
        self._enforce_branding()
        self._restore_last_exam()

    def _enforce_branding(self, exam: dict[str, Any] | None = None) -> None:
        target = self.exam if exam is None else exam
        if self._locked_branding:
            target['school'] = FIXED_SCHOOL_NAME
            logo_path = Path(__file__).resolve().parent / 'assets' / 'branding' / 'school_logo.png'
            if logo_path.is_file():
                target['school_logo'] = base64.b64encode(logo_path.read_bytes()).decode('ascii')
            else:
                target.pop('school_logo', None)
            edits = target.get('paper_edits')
            if isinstance(edits, dict) and 'header' in edits:
                edits.pop('header', None)

    def _restore_last_exam(self) -> None:
        try:
            exam_id = self.library.last_exam_id()
            if exam_id is not None:
                loaded = self.library.load(exam_id)
                self.exam = {**blank_exam(), **loaded}
                self.exam_id = exam_id
                self._enforce_branding()
        except Exception:
            self.exam = blank_exam()
            self.exam_id = None
            self._enforce_branding()
        self._sync_default_section_path()

    def _sync_default_section_path(self) -> None:
        if not self._draft.get('section_path') and self.exam.get('sections'):
            self._draft['section_path'] = '0'

    def _persist(self) -> None:
        try:
            self._enforce_branding()
            self.exam_id = self.library.save(self.exam, self.exam_id)
            self._save_state = 'Saved'
            self.saveStateChanged.emit()
            self.libraryChanged.emit()
        except Exception as exc:
            self._save_state = 'Unsaved'
            self.saveStateChanged.emit()
            self._record_error('Save failed', exc)

    def _record_error(self, title: str, exc: Exception) -> None:
        detail = f'{exc}\n\n{traceback.format_exc()}'
        try:
            _crash_log_path().write_text(detail, encoding='utf-8')
        except OSError:
            pass
        self.errorOccurred.emit(title, str(exc))

    def _bump_preview(self) -> None:
        self._paper_rev += 1
        self.previewChanged.emit()

    def _bump_draft_preview(self) -> None:
        self._draft_rev += 1
        self.draftChanged.emit()

    def _set_paper_page_count(self, count: int) -> None:
        count = max(1, int(count or 1))
        if count != self._paper_page_count:
            self._paper_page_count = count
            self.previewChanged.emit()

    # --- Properties ---
    @Property(bool, constant=True)
    def lockedBranding(self) -> bool:
        return self._locked_branding

    @Property(str, constant=True)
    def fixedSchoolName(self) -> str:
        return FIXED_SCHOOL_NAME

    @Property(str, constant=True)
    def urduFontFamily(self) -> str:
        return register_urdu_font()

    @Property(str, notify=examChanged)
    def examTitle(self) -> str:
        return str(self.exam.get('test') or '').strip() or 'Untitled test'

    @Property(str, notify=saveStateChanged)
    def saveState(self) -> str:
        return self._save_state

    @Property('QVariantMap', notify=examChanged)
    def paperMeta(self) -> dict[str, Any]:
        return {
            'school': str(self.exam.get('school') or ''),
            'test': str(self.exam.get('test') or ''),
            'code': str(self.exam.get('code') or ''),
            'session': str(self.exam.get('session') or ''),
            'paper_date': str(self.exam.get('paper_date') or ''),
            'syllabus': str(self.exam.get('syllabus') or ''),
            'class': str(self.exam.get('class') or ''),
            'subject': str(self.exam.get('subject') or ''),
            'time': str(self.exam.get('time') or ''),
            'marks': str(self.exam.get('marks') or ''),
            'instructions': str(self.exam.get('instructions') or ''),
        }

    @Property('QVariantList', constant=True)
    def typeGroups(self) -> list[dict[str, Any]]:
        return [{'group': grp, 'types': list(items)} for grp, items in TYPE_GROUPS]

    @Property('QStringList', constant=True)
    def questionTypes(self) -> list[str]:
        return list(TYPES)

    @Property('QStringList', constant=True)
    def answerStyles(self) -> list[str]:
        return list(ANSWER_STYLES)

    @Property('QStringList', constant=True)
    def countingSymbols(self) -> list[str]:
        return list(COUNTING_SYMBOLS)

    @Property('QVariantList', notify=outlineChanged)
    def outlineItems(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []

        def walk(sections: list[dict[str, Any]], prefix: tuple[int, ...], depth: int) -> None:
            for i, sec in enumerate(sections):
                path = prefix + (i,)
                path_str = _fmt_path(path)
                qs = sec.get('questions') or []
                subs = sec.get('subsections') or []
                marks_pq = int(sec.get('marks_per_q') or 0)
                attempt = int(sec.get('attempt_count') or 0)
                meta_parts = []
                if marks_pq > 0:
                    meta_parts.append(f'{marks_pq}m')
                if attempt > 0:
                    meta_parts.append(f'attempt {attempt}')
                if len(qs):
                    meta_parts.append(f'{len(qs)}q')
                rows.append(
                    {
                        'kind': 'section',
                        'path': path_str,
                        'qIndex': -1,
                        'depth': depth,
                        'title': str(sec.get('name') or 'Untitled section'),
                        'subtitle': ' · '.join(meta_parts),
                        'desc': str(sec.get('desc') or ''),
                        'marks_per_q': marks_pq,
                        'attempt_count': attempt,
                        'is_subject': bool(sec.get('is_subject', False)),
                        'page_break': bool(sec.get('page_break_before', False)),
                        'continue_numbering': bool(sec.get('continue_numbering', False)),
                        'canMoveUp': i > 0,
                        'canMoveDown': i < len(sections) - 1,
                    }
                )
                for qi, q in enumerate(qs):
                    q_kind = normalize_question_type(q.get('type') or 'Short/Long Question')
                    preview_txt = (str(q.get('text') or '').replace('\n', ' ').strip())
                    if not preview_txt:
                        if q_kind == 'Match Columns':
                            preview_txt = f"{len(q.get('col_a') or [])} pairs"
                        elif q_kind == 'Counting':
                            preview_txt = f"{len(q.get('count_items') or [])} shape rows"
                        elif q_kind == 'Table':
                            td = q.get('table_data') or {}
                            preview_txt = f"{td.get('rows', 0)}×{td.get('cols', 0)} table"
                        elif q_kind == 'Activity / Clocks':
                            ag = q.get('activity_grid') or {}
                            preview_txt = f"{len(ag.get('items') or [])} tiles"
                        elif q_kind == 'Words / Sentences':
                            preview_txt = f"{len(q.get('words') or [])} words"
                        elif q_kind == 'Comprehension / Sub-questions':
                            preview_txt = f"{len(q.get('subquestions') or [])} parts"
                        else:
                            preview_txt = q_kind
                    if len(preview_txt) > 72:
                        preview_txt = preview_txt[:71] + '…'
                    q_marks = int(q.get('marks') or 0)
                    rows.append(
                        {
                            'kind': 'question',
                            'path': path_str,
                            'qIndex': qi,
                            'depth': depth + 1,
                            'title': preview_txt,
                            'subtitle': q_kind,
                            'marks': q_marks,
                            'typeName': q_kind,
                            'canMoveUp': qi > 0,
                            'canMoveDown': qi < len(qs) - 1,
                        }
                    )
                if subs:
                    walk(subs, path, depth + 1)

        walk(self.exam.get('sections') or [], (), 0)
        return rows

    @Property('QVariantList', notify=outlineChanged)
    def sectionChoices(self) -> list[dict[str, str]]:
        choices: list[dict[str, str]] = []

        def walk(sections: list[dict[str, Any]], prefix: tuple[int, ...], depth: int) -> None:
            for i, sec in enumerate(sections):
                path = prefix + (i,)
                indent = '  ' * depth
                choices.append(
                    {
                        'path': _fmt_path(path),
                        'label': f"{indent}{sec.get('name') or 'Untitled section'}",
                    }
                )
                if sec.get('subsections'):
                    walk(sec['subsections'], path, depth + 1)

        walk(self.exam.get('sections') or [], (), 0)
        return choices

    @Property(int, notify=outlineChanged)
    def totalSections(self) -> int:
        def count(sections):
            return sum(1 + count(s.get('subsections') or []) for s in sections)

        return count(self.exam.get('sections') or [])

    @Property(int, notify=outlineChanged)
    def totalQuestions(self) -> int:
        def count(sections):
            return sum(len(s.get('questions') or []) + count(s.get('subsections') or []) for s in sections)

        return count(self.exam.get('sections') or [])

    @Property('QVariantList', notify=libraryChanged)
    def libraryItems(self) -> list[dict[str, Any]]:
        return [
            {
                'id': int(row[0]),
                'title': str(row[1] or 'Untitled test'),
                'updated': _format_updated_short(row[2]),
                'isCurrent': int(row[0]) == self.exam_id,
            }
            for row in self.library.list()
        ]

    @Property('QVariantMap', notify=draftChanged)
    def draft(self) -> dict[str, Any]:
        return copy.deepcopy(self._draft)

    @Property(bool, notify=draftChanged)
    def isEditingExisting(self) -> bool:
        return self._edit_target is not None

    @Property(int, notify=draftChanged)
    def draftRevision(self) -> int:
        return self._draft_rev

    @Property(int, notify=previewChanged)
    def paperRevision(self) -> int:
        return self._paper_rev

    @Property(int, notify=previewChanged)
    def paperPageCount(self) -> int:
        return self._paper_page_count

    @Property(bool, notify=exportStateChanged)
    def exporting(self) -> bool:
        return self._exporting

    @Property(str, notify=exportStateChanged)
    def exportStatus(self) -> str:
        return self._export_status

    @Property(str, notify=exportStateChanged)
    def lastExportPath(self) -> str:
        return self._last_export_path

    @Property(str, constant=True)
    def exportDir(self) -> str:
        return str(_safe_export_dir())

    @Property(str, notify=examChanged)
    def defaultPdfFilename(self) -> str:
        parts = [str(self.exam.get(k) or '').strip() for k in ('subject', 'test') if str(self.exam.get(k) or '').strip()]
        return _sanitize_pdf_name(' - '.join(parts) or 'paperify-test')

    @Slot(str, result=str)
    def promptLabelFor(self, kind: str) -> str:
        return PROMPT_LABELS.get(normalize_question_type(kind), 'Question')

    @Slot(str, result=bool)
    def usesOuterAnswerArea(self, kind: str) -> bool:
        return normalize_question_type(kind) in OUTER_ANSWER_TYPES

    @Slot(str, result=str)
    def mathPreviewText(self, latex: str) -> str:
        return pretty_math_text(latex)

    @Slot(str, result=str)
    def mathPreviewDataUri(self, latex: str) -> str:
        src = (latex or '').strip()
        if not src:
            return ''
        try:
            return f'data:image/png;base64,{_equation_image_b64(src)}'
        except Exception:
            return ''

    @Slot(str, result=bool)
    def isRtlText(self, text: str) -> bool:
        return direction(str(text or '')) == 'rtl'

    @Slot(str, result=str)
    def base64ImageUri(self, b64: str) -> str:
        s = str(b64 or '').strip()
        if not s:
            return ''
        if s.startswith('data:'):
            return s
        return f'data:image/png;base64,{s}'

    # --- Paper / Library operations ---
    @Slot(str, str)
    def setPaperField(self, key: str, value: str) -> None:
        if key == 'school' and self._locked_branding:
            return
        if self.exam.get(key, '') == value:
            return
        self.exam[key] = value
        edits = self.exam.get('paper_edits')
        if isinstance(edits, dict):
            edits.pop('header', None)
            edits.pop('footer', None)
            edits.pop('with_answers', None)
            edits.pop('questions_only', None)
        self._persist()
        self.examChanged.emit()
        self._bump_preview()

    @Slot()
    def savePaper(self) -> None:
        self._persist()
        self.toastRequested.emit('Saved', False)

    @Slot()
    def newExam(self) -> None:
        self.exam = blank_exam()
        self.exam_id = None
        self._edit_target = None
        self._enforce_branding()
        self._draft = _make_blank_draft('')
        self._persist()
        self.examChanged.emit()
        self.outlineChanged.emit()
        self._bump_draft_preview()
        self._bump_preview()
        self.toastRequested.emit('New paper created', False)

    @Slot(int)
    def openExam(self, exam_id: int) -> None:
        try:
            loaded = self.library.load(int(exam_id))
            self.exam = {**blank_exam(), **loaded}
            self.exam_id = int(exam_id)
            self._enforce_branding()
            self._edit_target = None
            default_sec = '0' if self.exam.get('sections') else ''
            self._draft = _make_blank_draft(default_sec)
            self._persist()
            self.examChanged.emit()
            self.outlineChanged.emit()
            self._bump_draft_preview()
            self._bump_preview()
            self.toastRequested.emit('Opened paper', False)
        except Exception as exc:
            self._record_error('Open failed', exc)

    @Slot(int)
    def deleteExam(self, exam_id: int) -> None:
        try:
            self.library.delete(int(exam_id))
            if self.exam_id == int(exam_id):
                self.exam_id = None
                self.exam = blank_exam()
                self._enforce_branding()
                self.examChanged.emit()
                self.outlineChanged.emit()
                self._bump_preview()
            self.libraryChanged.emit()
            self.toastRequested.emit('Deleted paper', False)
        except Exception as exc:
            self._record_error('Delete failed', exc)

    @Slot(str)
    def importJsonFile(self, raw_url: str) -> None:
        src = _strip_local_url(raw_url)
        if not src:
            return
        try:
            imported = import_exam_json(src)
            self.exam = {**blank_exam(), **imported}
            self.exam_id = None
            self._edit_target = None
            self._enforce_branding()
            default_sec = '0' if self.exam.get('sections') else ''
            self._draft = _make_blank_draft(default_sec)
            self._persist()
            self.examChanged.emit()
            self.outlineChanged.emit()
            self._bump_draft_preview()
            self._bump_preview()
            self.toastRequested.emit('Imported JSON paper', False)
        except Exception as exc:
            self._record_error('Import JSON failed', exc)

    @Slot(str)
    def exportJsonFile(self, raw_url: str) -> None:
        dst = _strip_local_url(raw_url)
        if not dst:
            return
        try:
            if not dst.startswith('content://') and not dst.lower().endswith('.json'):
                dst += EXAM_FILE_EXT
            export_exam_json(self.exam, dst)
            self.toastRequested.emit('Exported JSON paper', False)
        except Exception as exc:
            self._record_error('Export JSON failed', exc)

    @Slot(result=str)
    def exportJsonDefault(self) -> str:
        try:
            fname = sanitize_exam_filename(self.exam.get('test') or 'paperify-paper')
            target = _safe_export_dir() / fname
            export_exam_json(self.exam, target)
            self.toastRequested.emit(f'Saved {target.name}', False)
            return str(target)
        except Exception as exc:
            self._record_error('Export JSON failed', exc)
            return ''

    @Slot(str)
    def importCsvFile(self, raw_url: str) -> None:
        src = _strip_local_url(raw_url)
        if not src:
            return
        try:
            imported = import_csv(src)
            self.exam = {**blank_exam(), **imported}
            self.exam_id = None
            self._edit_target = None
            self._enforce_branding()
            default_sec = '0' if self.exam.get('sections') else ''
            self._draft = _make_blank_draft(default_sec)
            self._persist()
            self.examChanged.emit()
            self.outlineChanged.emit()
            self._bump_draft_preview()
            self._bump_preview()
            self.toastRequested.emit('Imported CSV paper', False)
        except Exception as exc:
            self._record_error('Import CSV failed', exc)

    # --- Section & Question outline operations ---
    @Slot('QVariantMap', result=str)
    def addSection(self, data: dict[str, Any]) -> str:
        parent_path = _parse_path(data.get('parentPath'))
        name = str(data.get('name') or '').strip() or 'New section'
        sec = {
            'name': name,
            'desc': str(data.get('desc') or '').strip(),
            'marks_per_q': max(0, int(data.get('marks_per_q') or 0)),
            'attempt_count': max(0, int(data.get('attempt_count') or 0)),
            'is_subject': bool(data.get('is_subject', False)),
            'page_break_before': bool(data.get('page_break', False)),
            'continue_numbering': bool(data.get('continue_numbering', False)),
            'questions': [],
            'subsections': [],
        }
        if parent_path is not None:
            parent_sec = section_at(self.exam, parent_path)
            if parent_sec is None:
                return ''
            target_list = parent_sec.setdefault('subsections', [])
            new_path = parent_path + (len(target_list),)
        else:
            target_list = self.exam.setdefault('sections', [])
            new_path = (len(target_list),)
        target_list.append(sec)
        if not self._draft.get('section_path'):
            self._draft['section_path'] = _fmt_path(new_path)
            self.draftChanged.emit()
        self._invalidate_body_edits()
        self._persist()
        self.outlineChanged.emit()
        self._bump_preview()
        return _fmt_path(new_path)

    @Slot(str, 'QVariantMap')
    def updateSection(self, path_str: str, data: dict[str, Any]) -> None:
        path = _parse_path(path_str)
        sec = section_at(self.exam, path)
        if sec is None:
            return
        sec['name'] = str(data.get('name') or '').strip() or sec.get('name', 'Section')
        sec['desc'] = str(data.get('desc') or '').strip()
        sec['marks_per_q'] = max(0, int(data.get('marks_per_q') or 0))
        sec['attempt_count'] = max(0, int(data.get('attempt_count') or 0))
        sec['is_subject'] = bool(data.get('is_subject', False))
        sec['page_break_before'] = bool(data.get('page_break', False))
        sec['continue_numbering'] = bool(data.get('continue_numbering', False))
        self._invalidate_body_edits()
        self._persist()
        self.outlineChanged.emit()
        self._bump_preview()

    @Slot(str)
    def deleteSection(self, path_str: str) -> None:
        path = _parse_path(path_str)
        plist = _parent_list_for_path(self.exam, path) if path else None
        if plist is None or not (0 <= path[-1] < len(plist)):
            return
        del plist[path[-1]]
        self._edit_target = None
        if not section_at(self.exam, _parse_path(self._draft.get('section_path'))):
            self._draft['section_path'] = '0' if self.exam.get('sections') else ''
            self.draftChanged.emit()
        self._invalidate_body_edits()
        self._persist()
        self.outlineChanged.emit()
        self._bump_preview()

    @Slot(str, int)
    def moveSection(self, path_str: str, delta: int) -> None:
        path = _parse_path(path_str)
        plist = _parent_list_for_path(self.exam, path) if path else None
        if plist is None:
            return
        idx = path[-1]
        new_idx = idx + int(delta)
        if not (0 <= idx < len(plist) and 0 <= new_idx < len(plist)):
            return
        plist[idx], plist[new_idx] = plist[new_idx], plist[idx]
        self._invalidate_body_edits()
        self._persist()
        self.outlineChanged.emit()
        self._bump_preview()

    @Slot(str, int)
    def duplicateQuestion(self, path_str: str, q_index: int) -> None:
        sec = section_at(self.exam, _parse_path(path_str))
        if sec is None:
            return
        qs = sec.get('questions') or []
        if not (0 <= q_index < len(qs)):
            return
        qs.insert(q_index + 1, copy.deepcopy(qs[q_index]))
        self._invalidate_body_edits()
        self._persist()
        self.outlineChanged.emit()
        self._bump_preview()
        self.toastRequested.emit('Duplicated question', False)

    @Slot(str, int)
    def deleteQuestion(self, path_str: str, q_index: int) -> None:
        path = _parse_path(path_str)
        sec = section_at(self.exam, path)
        if sec is None:
            return
        qs = sec.get('questions') or []
        if not (0 <= q_index < len(qs)):
            return
        del qs[q_index]
        if self._edit_target == (path, q_index):
            self._edit_target = None
            self._draft = _make_blank_draft(path_str)
            self._bump_draft_preview()
        self._invalidate_body_edits()
        self._persist()
        self.outlineChanged.emit()
        self._bump_preview()

    @Slot(str, int, int)
    def moveQuestion(self, path_str: str, q_index: int, delta: int) -> None:
        sec = section_at(self.exam, _parse_path(path_str))
        if sec is None:
            return
        qs = sec.get('questions') or []
        new_idx = q_index + int(delta)
        if not (0 <= q_index < len(qs) and 0 <= new_idx < len(qs)):
            return
        qs[q_index], qs[new_idx] = qs[new_idx], qs[q_index]
        self._invalidate_body_edits()
        self._persist()
        self.outlineChanged.emit()
        self._bump_preview()

    def _invalidate_body_edits(self) -> None:
        edits = self.exam.get('paper_edits')
        if isinstance(edits, dict):
            edits.pop('with_answers', None)
            edits.pop('questions_only', None)

    # --- Draft Question Editor operations ---
    @Slot(str)
    def newQuestion(self, section_path: str = '') -> None:
        sec_p = section_path or (self._draft.get('section_path') if section_at(self.exam, _parse_path(self._draft.get('section_path'))) else '')
        if not sec_p and self.exam.get('sections'):
            sec_p = '0'
        self._edit_target = None
        self._draft = _make_blank_draft(sec_p, 'Short/Long Question')
        self._draft_dirty = False
        self._bump_draft_preview()

    @Slot(str, int)
    def loadQuestion(self, path_str: str, q_index: int) -> None:
        path = _parse_path(path_str)
        sec = section_at(self.exam, path)
        if sec is None:
            return
        qs = sec.get('questions') or []
        if not (0 <= q_index < len(qs)):
            return
        self._edit_target = (path, q_index)
        self._draft = _question_to_draft(qs[q_index], path_str)
        self._draft_dirty = False
        self._bump_draft_preview()

    @Slot()
    def clearDraft(self) -> None:
        sec_p = self._draft.get('section_path') or ('0' if self.exam.get('sections') else '')
        cur_type = self._draft.get('type') or 'Short/Long Question'
        self._edit_target = None
        self._draft = _make_blank_draft(sec_p, cur_type)
        self._draft_dirty = False
        self._bump_draft_preview()

    @Slot(str, 'QVariant')
    def setDraftField(self, key: str, value: Any) -> None:
        if key == 'type':
            new_kind = normalize_question_type(str(value or 'Short/Long Question'))
            self._draft['type'] = new_kind
            if new_kind in OUTER_ANSWER_TYPES and self._draft.get('answer_style') == 'None':
                self._draft['answer_style'] = 'Lines'
            elif new_kind not in OUTER_ANSWER_TYPES:
                self._draft['answer_style'] = 'None'
        else:
            self._draft[key] = value
        self._draft_dirty = True
        self._bump_draft_preview()

    @Slot(str, int, 'QVariant')
    def setDraftListItem(self, key: str, index: int, value: Any) -> None:
        items = list(self._draft.get(key) or [])
        if 0 <= index < len(items):
            items[index] = value
            self._draft[key] = items
            self._draft_dirty = True
            self._bump_draft_preview()

    @Slot(str, 'QVariant')
    def appendDraftListItem(self, key: str, value: Any) -> None:
        items = list(self._draft.get(key) or [])
        items.append(value)
        self._draft[key] = items
        self._draft_dirty = True
        self._bump_draft_preview()

    @Slot(str, int)
    def removeDraftListItem(self, key: str, index: int) -> None:
        items = list(self._draft.get(key) or [])
        if 0 <= index < len(items):
            del items[index]
            self._draft[key] = items
            self._draft_dirty = True
            self._bump_draft_preview()

    @Slot(str, int, int)
    def moveDraftListItem(self, key: str, index: int, delta: int) -> None:
        items = list(self._draft.get(key) or [])
        new_idx = index + int(delta)
        if 0 <= index < len(items) and 0 <= new_idx < len(items):
            items[index], items[new_idx] = items[new_idx], items[index]
            self._draft[key] = items
            self._draft_dirty = True
            self._bump_draft_preview()

    @Slot(str)
    def shuffleDraftList(self, key: str) -> None:
        items = list(self._draft.get(key) or [])
        non_empty = [x for x in items if (str(x).strip() if not isinstance(x, dict) else (x.get('image') or str(x.get('label') or '').strip()))]
        if len(non_empty) < 2:
            return
        random.shuffle(non_empty)
        self._draft[key] = non_empty
        self._draft_dirty = True
        self._bump_draft_preview()

    # Match pairs helpers (keeps col_a & col_b aligned)
    @Slot()
    def addMatchPair(self) -> None:
        ca = list(self._draft.get('col_a') or [])
        cb = list(self._draft.get('col_b') or [])
        ca.append('')
        cb.append('')
        self._draft['col_a'] = ca
        self._draft['col_b'] = cb
        self._bump_draft_preview()

    @Slot(int)
    def removeMatchPair(self, index: int) -> None:
        ca = list(self._draft.get('col_a') or [])
        cb = list(self._draft.get('col_b') or [])
        if len(ca) <= 1:
            return
        if 0 <= index < len(ca):
            del ca[index]
        if 0 <= index < len(cb):
            del cb[index]
        self._draft['col_a'] = ca
        self._draft['col_b'] = cb
        self._bump_draft_preview()

    @Slot(int, int)
    def moveMatchPair(self, index: int, delta: int) -> None:
        ca = list(self._draft.get('col_a') or [])
        cb = list(self._draft.get('col_b') or [])
        new_idx = index + int(delta)
        if 0 <= index < len(ca) and 0 <= new_idx < len(ca) and index < len(cb) and new_idx < len(cb):
            ca[index], ca[new_idx] = ca[new_idx], ca[index]
            cb[index], cb[new_idx] = cb[new_idx], cb[index]
            self._draft['col_a'] = ca
            self._draft['col_b'] = cb
            self._bump_draft_preview()

    @Slot(int, str, str)
    def setMatchPair(self, index: int, side: str, value: str) -> None:
        key = 'col_a' if side == 'a' else 'col_b'
        items = list(self._draft.get(key) or [])
        while len(items) <= index:
            items.append('')
        items[index] = value
        self._draft[key] = items
        self._bump_draft_preview()

    @Slot()
    def shuffleMatchColumnB(self) -> None:
        cb = list(self._draft.get('col_b') or [])
        non_empty = [x for x in cb if str(x).strip()]
        if len(non_empty) < 2:
            return
        random.shuffle(non_empty)
        self._draft['col_b'] = non_empty + [''] * max(0, len(cb) - len(non_empty))
        self._bump_draft_preview()

    # True / False answer-key helper with Urdu auto-detection
    @Slot(int, str)
    def setTrueFalseKey(self, index: int, choice: str) -> None:
        tf_items = [str(x).strip() for x in (self._draft.get('tf_items') or []) if str(x).strip()]
        is_urdu = any(direction(s) == 'rtl' for s in tf_items)
        t_lbl, f_lbl = ('صحیح', 'غلط') if is_urdu else ('T', 'F')
        cur_map: dict[int, str] = {}
        for m in re.finditer(r'(\d+)\s*[.):-]?\s*(T|F|True|False|صحیح|غلط)', str(self._draft.get('answer_key') or ''), flags=re.IGNORECASE):
            idx_num = int(m.group(1))
            val = m.group(2).lower()
            cur_map[idx_num] = t_lbl if val in ('t', 'true', 'صحیح') else f_lbl
        row_num = index + 1
        if choice == 'T':
            cur_map[row_num] = t_lbl
        elif choice == 'F':
            cur_map[row_num] = f_lbl
        else:
            cur_map.pop(row_num, None)
        self._draft['answer_key'] = ', '.join(f'{k}. {v}' for k, v in sorted(cur_map.items()))
        self._bump_draft_preview()

    # Word bank CSV/line parser
    @Slot(str)
    def addWordBankEntry(self, raw: str) -> None:
        parts = [w.strip() for w in re.split(r'[,\n]+', str(raw or '')) if w.strip()]
        if not parts:
            return
        cur = list(self._draft.get('word_bank') or [])
        cur.extend(parts)
        self._draft['word_bank'] = cur
        self._bump_draft_preview()

    # Tracing preset helper
    @Slot(str)
    def applyTracingPreset(self, preset: str) -> None:
        presets = {
            'english': ['A  a', 'B  b', 'C  c', 'D  d'],
            'numbers': ['1  2  3', '4  5  6', '7  8  9'],
            'urdu': ['ا   ب   پ', 'ت   ٹ   ث', 'ج   چ   ح'],
        }
        self._draft['trace_items'] = list(presets.get(preset, presets['english']))
        self._bump_draft_preview()

    # Draw boxes count helper
    @Slot(int)
    def setDrawBoxCount(self, count: int) -> None:
        c = max(1, min(4, int(count or 1)))
        self._draft['draw_boxes'] = c
        labels = list(self._draft.get('draw_labels') or [])
        if len(labels) < c:
            labels.extend([''] * (c - len(labels)))
        else:
            labels = labels[:c]
        self._draft['draw_labels'] = labels
        self._bump_draft_preview()

    # Counting helpers
    @Slot(str, int, str)
    def addCountingRow(self, symbol: str = 'star', count: int = 4, label: str = '') -> None:
        sym = symbol if symbol in COUNTING_SYMBOLS else 'star'
        items = list(self._draft.get('count_items') or [])
        items.append({'symbol': sym, 'count': max(1, min(20, int(count or 1))), 'label': label})
        self._draft['count_items'] = items
        self._bump_draft_preview()

    @Slot(int, str, 'QVariant')
    def updateCountingRow(self, index: int, field: str, value: Any) -> None:
        items = [dict(it) for it in (self._draft.get('count_items') or [])]
        if not (0 <= index < len(items)):
            return
        if field == 'count':
            items[index]['count'] = max(1, min(20, int(value or 1)))
        elif field == 'symbol':
            items[index]['symbol'] = str(value) if str(value) in COUNTING_SYMBOLS else 'star'
        else:
            items[index][field] = str(value or '')
        self._draft['count_items'] = items
        self._bump_draft_preview()

    # Comprehension sub-questions helpers
    @Slot()
    def addSubquestion(self) -> None:
        subs = [copy.deepcopy(s) for s in (self._draft.get('subquestions') or [])]
        subs.append(
            {
                'text': '',
                'mode': 'open',
                'options': ['', '', '', ''],
                'marks': 0,
                'answer_style': 'Lines',
                'answer_lines': 2,
                'answer_key': '',
            }
        )
        self._draft['subquestions'] = subs
        self._bump_draft_preview()

    @Slot(int, str, 'QVariant')
    def updateSubquestion(self, index: int, field: str, value: Any) -> None:
        subs = [copy.deepcopy(s) for s in (self._draft.get('subquestions') or [])]
        if 0 <= index < len(subs):
            subs[index][field] = value
            self._draft['subquestions'] = subs
            self._bump_draft_preview()

    @Slot(int, int, str)
    def updateSubquestionOption(self, sub_idx: int, opt_idx: int, value: str) -> None:
        subs = [copy.deepcopy(s) for s in (self._draft.get('subquestions') or [])]
        if 0 <= sub_idx < len(subs):
            opts = list(subs[sub_idx].get('options') or [])
            while len(opts) <= opt_idx:
                opts.append('')
            opts[opt_idx] = value
            subs[sub_idx]['options'] = opts
            self._draft['subquestions'] = subs
            self._bump_draft_preview()

    # Table helpers
    @Slot(int, int, str)
    def tableSetCell(self, row: int, col: int, text: str) -> None:
        td = _table_data_to_canonical(self._draft.get('table_data') or default_table_data(3, 3))
        if 0 <= row < td['rows'] and 0 <= col < td['cols']:
            td['cells'][row][col]['text'] = str(text or '')
            self._draft['table_data'] = td
            self._bump_draft_preview()

    @Slot(str, 'QVariant')
    def tableSetOption(self, key: str, value: Any) -> None:
        td = _table_data_to_canonical(self._draft.get('table_data') or default_table_data(3, 3))
        td[key] = value
        self._draft['table_data'] = td
        self._bump_draft_preview()

    @Slot(int, str)
    def tableSetColAlign(self, col: int, align: str) -> None:
        td = _table_data_to_canonical(self._draft.get('table_data') or default_table_data(3, 3))
        if 0 <= col < td['cols']:
            td['align'][col] = align if align in ('left', 'center', 'right') else 'left'
            self._draft['table_data'] = td
            self._bump_draft_preview()

    @Slot(int, int)
    def tableSetColWidth(self, col: int, pct: int) -> None:
        td = _table_data_to_canonical(self._draft.get('table_data') or default_table_data(3, 3))
        if 0 <= col < td['cols'] and td['cols'] > 1:
            p = max(8, min(90, int(pct)))
            others = max(1, td['cols'] - 1)
            rem = max(others, 100 - p)
            widths = [round(rem / others, 2)] * td['cols']
            widths[col] = float(p)
            td['col_widths'] = _normalise_col_widths(widths, td['cols'])
            self._draft['table_data'] = td
            self._bump_draft_preview()

    @Slot()
    def tableAddRow(self) -> None:
        td = _table_data_to_canonical(self._draft.get('table_data') or default_table_data(3, 3))
        if td['rows'] >= 30:
            return
        td['rows'] += 1
        td['cells'].append([{'text': '', 'html': '', 'align': ''} for _ in range(td['cols'])])
        td['row_heights'].append(38)
        self._draft['table_data'] = td
        self._bump_draft_preview()

    @Slot()
    def tableRemoveRow(self) -> None:
        td = _table_data_to_canonical(self._draft.get('table_data') or default_table_data(3, 3))
        if td['rows'] <= 1:
            return
        td['rows'] -= 1
        td['cells'].pop()
        td['row_heights'].pop()
        self._draft['table_data'] = td
        self._bump_draft_preview()

    @Slot()
    def tableAddCol(self) -> None:
        td = _table_data_to_canonical(self._draft.get('table_data') or default_table_data(3, 3))
        if td['cols'] >= 10:
            return
        td['cols'] += 1
        for r in td['cells']:
            r.append({'text': '', 'html': '', 'align': ''})
        td['align'].append('left')
        td['col_widths'] = _normalise_col_widths([], td['cols'])
        self._draft['table_data'] = td
        self._bump_draft_preview()

    @Slot()
    def tableRemoveCol(self) -> None:
        td = _table_data_to_canonical(self._draft.get('table_data') or default_table_data(3, 3))
        if td['cols'] <= 1:
            return
        td['cols'] -= 1
        for r in td['cells']:
            r.pop()
        td['align'].pop()
        td['col_widths'] = _normalise_col_widths([], td['cols'])
        self._draft['table_data'] = td
        self._bump_draft_preview()

    @Slot()
    def tableEqualize(self) -> None:
        td = _table_data_to_canonical(self._draft.get('table_data') or default_table_data(3, 3))
        td['col_widths'] = _normalise_col_widths([], td['cols'])
        self._draft['table_data'] = td
        self._bump_draft_preview()

    # Activity / Clocks helpers
    @Slot(str)
    def applyActivityPreset(self, preset: str) -> None:
        if preset == '1clock':
            grid = {'columns': 1, 'items': [{'kind': 'clock', 'clock': '', 'caption': '', 'answer': 'Box', 'image': ''}]}
        elif preset == '3clocks':
            grid = {'columns': 3, 'items': [{'kind': 'clock', 'clock': t, 'caption': '', 'answer': 'Box', 'image': ''} for t in ('3:00', '6:30', '9:15')]}
        elif preset == '4boxes':
            grid = {'columns': 2, 'items': [{'kind': 'prompt', 'clock': '', 'caption': f'Item {i + 1}', 'answer': 'Box', 'image': ''} for i in range(4)]}
        else:
            grid = {'columns': 2, 'items': [{'kind': 'prompt', 'clock': '', 'caption': f'Prompt {i + 1}', 'answer': 'Lines', 'image': ''} for i in range(4)]}
        self._draft['activity_grid'] = grid
        self._bump_draft_preview()

    @Slot(int)
    def setActivityColumns(self, cols: int) -> None:
        grid = copy.deepcopy(self._draft.get('activity_grid') or {'columns': 3, 'items': []})
        grid['columns'] = max(1, min(4, int(cols or 3)))
        self._draft['activity_grid'] = grid
        self._bump_draft_preview()

    @Slot(str)
    def addActivityTile(self, kind: str = 'clock') -> None:
        grid = copy.deepcopy(self._draft.get('activity_grid') or {'columns': 3, 'items': []})
        grid.setdefault('items', []).append({'kind': kind, 'clock': '', 'caption': '', 'answer': 'Box', 'image': ''})
        self._draft['activity_grid'] = grid
        self._bump_draft_preview()

    @Slot(int, str, str)
    def updateActivityTile(self, index: int, field: str, value: str) -> None:
        grid = copy.deepcopy(self._draft.get('activity_grid') or {'columns': 3, 'items': []})
        items = grid.get('items') or []
        if 0 <= index < len(items):
            items[index][field] = str(value or '')
            grid['items'] = items
            self._draft['activity_grid'] = grid
            self._bump_draft_preview()

    @Slot(int)
    def removeActivityTile(self, index: int) -> None:
        grid = copy.deepcopy(self._draft.get('activity_grid') or {'columns': 3, 'items': []})
        items = grid.get('items') or []
        if len(items) <= 1 or not (0 <= index < len(items)):
            return
        del items[index]
        grid['items'] = items
        self._draft['activity_grid'] = grid
        self._bump_draft_preview()

    @Slot(int, int)
    def moveActivityTile(self, index: int, delta: int) -> None:
        grid = copy.deepcopy(self._draft.get('activity_grid') or {'columns': 3, 'items': []})
        items = grid.get('items') or []
        ni = index + int(delta)
        if 0 <= index < len(items) and 0 <= ni < len(items):
            items[index], items[ni] = items[ni], items[index]
            grid['items'] = items
            self._draft['activity_grid'] = grid
            self._bump_draft_preview()

    # Media & Equation helpers
    @Slot(str)
    def attachDraftImage(self, raw_url: str) -> None:
        src = _strip_local_url(raw_url)
        if not src:
            return
        try:
            raw = read_file_bytes(src)
            if QImage.fromData(raw).isNull():
                raise ValueError('Unsupported image file')
            self._draft['image'] = base64.b64encode(raw).decode('ascii')
            self._bump_draft_preview()
            self.toastRequested.emit('Image attached', False)
        except Exception as exc:
            self._record_error('Image error', exc)

    @Slot()
    def removeDraftImage(self) -> None:
        self._draft['image'] = ''
        self._bump_draft_preview()

    @Slot(int, str)
    def attachPictureOptionImage(self, index: int, raw_url: str) -> None:
        src = _strip_local_url(raw_url)
        if not src:
            return
        try:
            raw = read_file_bytes(src)
            if QImage.fromData(raw).isNull():
                raise ValueError('Unsupported image file')
            items = [dict(it) for it in (self._draft.get('picture_options') or [])]
            if 0 <= index < len(items):
                items[index]['image'] = base64.b64encode(raw).decode('ascii')
                self._draft['picture_options'] = items
                self._bump_draft_preview()
        except Exception as exc:
            self._record_error('Image error', exc)

    @Slot(int, str)
    def attachActivityTileImage(self, index: int, raw_url: str) -> None:
        src = _strip_local_url(raw_url)
        if not src:
            return
        try:
            raw = read_file_bytes(src)
            if QImage.fromData(raw).isNull():
                raise ValueError('Unsupported image file')
            grid = copy.deepcopy(self._draft.get('activity_grid') or {'columns': 3, 'items': []})
            items = grid.get('items') or []
            if 0 <= index < len(items):
                items[index]['kind'] = 'image'
                items[index]['image'] = base64.b64encode(raw).decode('ascii')
                grid['items'] = items
                self._draft['activity_grid'] = grid
                self._bump_draft_preview()
        except Exception as exc:
            self._record_error('Image error', exc)

    @Slot(result=bool)
    def saveDraftQuestion(self) -> bool:
        sec_path = _parse_path(self._draft.get('section_path'))
        if sec_path is None or section_at(self.exam, sec_path) is None:
            self.toastRequested.emit('Add a section first', True)
            return False
        q, err = _draft_to_question_dict(self._draft)
        if q is None:
            self.toastRequested.emit(err, True)
            return False
        target_qs = section_at(self.exam, sec_path).setdefault('questions', [])
        if self._edit_target is not None:
            old_path, old_idx = self._edit_target
            old_sec = section_at(self.exam, old_path)
            if old_sec is not None and 0 <= old_idx < len(old_sec.get('questions') or []):
                del old_sec['questions'][old_idx]
            if old_path == sec_path:
                target_qs.insert(min(old_idx, len(target_qs)), q)
            else:
                target_qs.append(q)
            msg = 'Question updated'
        else:
            target_qs.append(q)
            msg = 'Question added'
        self._edit_target = None
        self._draft = _make_blank_draft(_fmt_path(sec_path), q['type'])
        self._draft_dirty = False
        self._invalidate_body_edits()
        self._persist()
        self.outlineChanged.emit()
        self._bump_draft_preview()
        self._bump_preview()
        self.toastRequested.emit(msg, False)
        return True

    @Slot(str, bool)
    def applyEquation(self, latex: str, to_stem_inline: bool = True) -> None:
        src = (latex or '').strip()
        if not src:
            self._draft['equation'] = ''
            self._draft['equation_image'] = ''
            self._bump_draft_preview()
            return
        if to_stem_inline:
            cur = str(self._draft.get('text') or '')
            sep = ' ' if cur and not cur.endswith((' ', '\n')) else ''
            self._draft['text'] = f'{cur}{sep}${src}$'
        else:
            self._draft['equation'] = src
            self._draft['equation_image'] = _equation_image_b64(src)
        self._bump_draft_preview()

    # --- Off-thread PDF Export (never freezes Android UI!) ---
    @Slot(str, bool, bool)
    def exportPdf(self, filename: str, include_answers: bool = True, answer_key: bool = False) -> None:
        if self._exporting:
            return
        dest = _unique_pdf_path(_safe_export_dir(), filename or self.defaultPdfFilename)
        self._exporting = True
        self._export_status = 'Building PDF...'
        self.exportStateChanged.emit()

        snapshot = copy.deepcopy(self.exam)
        worker = _PdfExportWorker(snapshot, str(dest), bool(include_answers), bool(answer_key), self)
        worker.finishedOk.connect(self._on_export_ok)
        worker.failed.connect(self._on_export_fail)
        self._export_worker = worker
        worker.start()

    def _on_export_ok(self, path: str, size_label: str) -> None:
        self._exporting = False
        self._last_export_path = path
        self._export_status = f'Saved ({size_label})'
        self._export_worker = None
        self.exportStateChanged.emit()
        self.toastRequested.emit(f'PDF saved ({size_label})', False)

    def _on_export_fail(self, error: str) -> None:
        self._exporting = False
        self._export_status = f'Failed: {error}'
        self._export_worker = None
        self.exportStateChanged.emit()
        self.toastRequested.emit('PDF export failed', True)

    @Slot()
    def openExportedPdf(self) -> None:
        if not self._last_export_path:
            return
        ok = QDesktopServices.openUrl(QUrl.fromLocalFile(self._last_export_path))
        if not ok:
            self.toastRequested.emit('No PDF viewer found', True)

    @Slot()
    def copyExportedPath(self) -> None:
        if not self._last_export_path:
            return
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(self._last_export_path)
        self.toastRequested.emit('Path copied', False)

    @Slot(str)
    def savePdfCopy(self, raw_url: str) -> None:
        if not self._last_export_path:
            return
        src_pdf = Path(self._last_export_path)
        if not src_pdf.is_file():
            self.toastRequested.emit('Export file missing', True)
            return
        dst = _strip_local_url(raw_url)
        if not dst:
            return
        try:
            if not dst.startswith('content://') and not dst.lower().endswith('.pdf'):
                dst += '.pdf'
            if dst.startswith('content://'):
                write_file_bytes(dst, src_pdf.read_bytes())
            else:
                shutil.copyfile(src_pdf, dst)
            self._last_export_path = dst
            self._export_status = 'Copy saved'
            self.exportStateChanged.emit()
            self.toastRequested.emit('Copy saved', False)
        except Exception as exc:
            self._record_error('Save copy failed', exc)
