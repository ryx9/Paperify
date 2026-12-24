"""Generate and validate a release-grade Paperify feature-matrix PDF.

Run from ``Paperify/``:
``QT_QPA_PLATFORM=offscreen uv run python tools/render_output_audit.py /tmp/paperify-audit``
"""
import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from paperify.document import export_pdf, make_document


app = QApplication([])
out = Path(sys.argv[1] if len(sys.argv) > 1 else '/tmp/paperify-audit')
out.mkdir(parents=True, exist_ok=True)


def picture(width, height, color):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    buffer = QBuffer(); buffer.open(QIODevice.OpenModeFlag.WriteOnly); image.save(buffer, 'PNG')
    return base64.b64encode(bytes(buffer.data())).decode()


portrait = picture(240, 900, '#b9d8d3')
landscape = picture(1000, 220, '#d9cfb9')
tile_image = picture(180, 120, '#c8d8ef')
activity = {
    'columns': 3,
    'items': [
        {'kind': 'clock', 'clock': '03:00', 'caption': 'Write the time', 'answer': 'Box'},
        {'kind': 'clock', 'clock': '04:30', 'caption': 'Write the time', 'answer': 'Lines'},
        {'kind': 'image', 'image': tile_image, 'caption': 'Name this picture', 'answer': 'Box'},
        {'kind': 'prompt', 'caption': 'Name a season of the year', 'answer': 'Lines'},
    ],
}

audit_table = {
    'rows': 3,
    'cols': 3,
    'header_row': True,
    'header_col': True,
    'borders': 'grid',
    'zebra': True,
    'rtl': False,
    'caption': 'Sample data table with Urdu and LaTeX',
    'col_widths': [34.0, 33.0, 33.0],
    'row_heights': [36, 38, 38],
    'align': ['left', 'center', 'left'],
    'cells': [
        [{'text': 'Topic'}, {'text': 'Formula'}, {'text': 'مثال'}],
        [{'text': 'Area'}, {'text': r'$A = l \times w$'}, {'text': 'مستطیل'}],
        [{'text': 'Perimeter'}, {'text': r'$P = 2(l + w)$'}, {'text': 'مربع'}],
    ],
}

questions = [
    {'type': 'Multiple choice', 'text': 'AUDIT MCQ · Choose the correct answer. درست جواب منتخب کریں۔',
     'options': ['The cat is sleeping.', 'The cat is running.', 'بلی کھیل رہی ہے۔']},
    {'type': 'Multiple choice', 'text': 'درست جواب کا انتخاب کریں۔',
     'options': ['پاکستان', 'بھارت', 'ایران', 'افغانستان']},
    {'type': 'Fill in the blanks', 'text': 'AUDIT BLANK · The sun rises in the ______.', 'answer_style': 'Lines', 'answer_lines': 1},
    {'type': 'True / False', 'text': 'AUDIT TRUE FALSE · Water freezes at 0°C.', 'answer_style': 'Box', 'answer_lines': 1},
    {'type': 'Sentence completion', 'text': 'AUDIT SENTENCE · I am happy because ______.', 'answer_style': 'Four-line English', 'answer_lines': 2},
    {'type': 'Short/Long Question', 'text': 'AUDIT URDU · اپنے اسکول کے بارے میں دو جملے لکھیے۔', 'answer_style': 'Lines', 'answer_lines': 2},
    {'type': 'Match Columns', 'text': 'AUDIT MATCH · Match the words.', 'col_a': ['One', 'دو', 'Three'], 'col_b': ['تین', '1', 'Two']},
    {'type': 'Picture prompt', 'text': 'AUDIT PORTRAIT · Complete the sentence about the picture.', 'image': portrait, 'image_x': 1, 'image_width': .8, 'answer_style': 'Blank space', 'answer_lines': 2},
    {'type': 'Picture choice', 'text': 'AUDIT WIDE IMAGE · Choose the matching picture.', 'image': landscape, 'image_x': .5, 'image_width': .7, 'options': ['A', 'B', 'C']},
    {'type': 'Clock', 'text': 'AUDIT CLOCK · What time is shown?', 'clock': '09:15', 'answer_style': 'Box', 'answer_lines': 1},
    {'type': 'Multi-column activity', 'text': 'AUDIT ACTIVITY · Look, read and answer.', 'activity_grid': activity},
    {'type': 'Table', 'text': 'AUDIT TABLE · Complete the table below.', 'table_data': audit_table},
    {'type': 'Short/Long Question', 'text': 'AUDIT EQUATION · Solve the equation.', 'equation': r'\frac53+\frac48', 'answer_style': 'Lines', 'answer_lines': 1},
]

for kind in ('Tracing / handwriting', 'Draw / colour', 'Ordering / sorting', 'Circle / tick', 'Counting'):
    questions.append({'type': kind, 'text': f'AUDIT {kind.upper()} · Complete this activity.', 'answer_style': 'Box', 'answer_lines': 2})

questions.extend([
    {
        'type': 'Short/Long Question',
        'text': 'AUDIT RICH · Identify the bold, italic, and underlined words.',
        'text_html': '<p style="margin-top:0px; margin-bottom:0px;">AUDIT RICH · Identify the <b>bold</b>, <i>italic</i>, and <u>underlined</u> words.</p>',
        'answer_style': 'Lines',
        'answer_lines': 1,
    },
    {
        'type': 'Words / Sentences',
        'text': 'AUDIT WORDS LINES · Make sentences using each word.',
        'words': ['honest', 'brave', 'garden'],
        'words_layout': 'word_lines',
        'words_line_style': 'Lines',
        'words_lines_per_word': 2,
        'words_numbered': True,
    },
    {
        'type': 'Words / Sentences',
        'text': 'AUDIT WORDS COLS · Use the words in sentences on your sheet.',
        'words': ['honest', 'brave', 'garden', 'school', 'friend', 'kind', 'library', 'peace'],
        'words_layout': 'columns',
        'words_columns': 4,
        'words_numbered': True,
    },
    {
        'type': 'Comprehension passage',
        'text': 'AUDIT COMPREHENSION · Read the passage and answer the questions.',
        'passage': 'The library was quiet except for turning pages.\nAmina found an old map tucked inside a history book.',
        'passage_html': '<p style="margin-top:0px; margin-bottom:0px;">The library was <b>quiet</b> except for turning pages.</p><p style="margin-top:0px; margin-bottom:0px;">Amina found an <u>old map</u> tucked inside a <i>history book</i>.</p>',
        'subquestions': [
            {'text': 'Where was Amina?', 'answer_style': 'Lines', 'answer_lines': 1},
            {'text': 'What did she find?', 'options': ['A key', 'An old map', 'A coin'], 'answer_style': 'None', 'answer_lines': 1},
        ],
    },
])

exam = {
    'school': 'DAR-E-ARQAM SCHOOLS · GULSHAN CAMPUS', 'test': 'Feature Matrix Assessment',
    'code': 'QA-ALL-01', 'session': '2026–27', 'paper_date': '15 March 2027',
    'syllabus': 'Full feature audit', 'class': 'Grade 3', 'subject': 'English / اردو / Maths',
    'time': '60 minutes', 'marks': '40',
    'sections': [
        {
            'name': 'Section A — Core questions',
            'desc': 'Answer all questions. تمام سوالات حل کریں۔',
            'marks_per_q': 2,
            'attempt_count': 10,
            'questions': questions,
        },
        {
            'name': 'Subject II: Science (Nested Audit)',
            'is_subject': True,
            'page_break': True,
            'desc': 'Attempt all subsections.',
            'marks_per_q': 0,
            'attempt_count': 0,
            'questions': [],
            'sections': [
                {
                    'name': 'Subsection 1 — Short Answers',
                    'desc': 'Answer briefly.',
                    'marks_per_q': 2,
                    'attempt_count': 2,
                    'questions': [
                        {'type': 'Short/Long Question', 'text': 'AUDIT NESTED · State one property of light.', 'answer_style': 'Lines', 'answer_lines': 2},
                    ],
                },
            ],
        },
    ],
}


def require_content(document, expected):
    plain = document.toPlainText()
    missing = [item for item in expected if item not in plain]
    if missing:
        raise SystemExit(f'Generated document is missing: {missing}')


with_answers = make_document(exam, True)
without_answers = make_document(exam, False)
required = ['AUDIT MCQ', 'AUDIT URDU', 'AUDIT ACTIVITY', 'AUDIT EQUATION', 'AUDIT COUNTING', 'AUDIT RICH', 'AUDIT WORDS LINES', 'AUDIT WORDS COLS', 'AUDIT COMPREHENSION', 'Subject II: Science (Nested Audit)', 'AUDIT NESTED']
require_content(with_answers, required)
require_content(without_answers, required)
if 'height="76"' not in with_answers.toHtml() or 'height="76"' in without_answers.toHtml():
    raise SystemExit('Four-line English guides are not correctly controlled by answer mode.')

export_pdf(exam, out / 'feature-matrix.pdf')
export_pdf(exam, out / 'feature-matrix-questions-only.pdf', False)
long_exam = dict(exam, sections=[{'name': 'Pagination audit', 'questions': [
    {'text': f'AUDIT PAGE {number:02d} · Explain your answer.', 'answer_style': 'Lines', 'answer_lines': 4}
    for number in range(1, 22)
]}])
export_pdf(long_exam, out / 'pagination-audit.pdf')

for path in out.glob('*.pdf'):
    if not path.read_bytes().startswith(b'%PDF'):
        raise SystemExit(f'Invalid PDF output: {path}')
print('Generated and validated:', ', '.join(path.name for path in sorted(out.glob('*.pdf'))))
