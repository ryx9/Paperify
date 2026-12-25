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
     'options': ['The cat is sleeping.', 'The cat is running.', 'بلی کھیل رہی ہے۔'],
     'marks': 2, 'answer_key': 'B', 'mcq_columns': 0},
    {'type': 'Multiple choice', 'text': 'درست جواب کا انتخاب کریں۔',
     'options': ['پاکستان', 'بھارت', 'ایران', 'افغانستان'],
     'marks': 1, 'answer_key': 'الف (پاکستان)', 'mcq_columns': 2},
    {'type': 'Fill in the blanks', 'text': 'AUDIT BLANK · Fill in the blanks using the word bank.',
     'word_bank': ['east', 'blue', 'seven', 'water'],
     'blank_items': ['The sun rises in the ___.', 'The sky looks ___ on a clear day.', 'There are ___ days in a week.'],
     'marks': 3, 'answer_key': 'east, blue, seven'},
    {'type': 'True / False', 'text': 'AUDIT TRUE FALSE · Mark T (True) or F (False).',
     'tf_style': 'boxes',
     'tf_items': ['Water freezes at 0°C.', 'The earth is flat.', 'Plants need sunlight to grow.'],
     'marks': 3, 'answer_key': '1: T, 2: F, 3: T'},
    {'type': 'True / False', 'text': 'صحیح یا غلط پر دائرہ لگائیں۔',
     'tf_style': 'circles',
     'tf_items': ['پاکستان کا دارالحکومت اسلام آباد ہے۔', 'سورج مغرب سے نکلتا ہے۔'],
     'marks': 2, 'answer_key': '1: صحیح, 2: غلط'},
    {'type': 'Sentence completion', 'text': 'AUDIT SENTENCE · I am happy because ______.', 'answer_style': 'Four-line English', 'answer_lines': 2},
    {'type': 'Short/Long Question', 'text': 'AUDIT URDU · اپنے اسکول کے بارے میں دو جملے لکھیے۔', 'answer_style': 'Lines', 'answer_lines': 2, 'marks': 2},
    {'type': 'Short/Long Question', 'text': 'AUDIT OR · Write a short paragraph on your favourite season.', 'show_or': True, 'answer_style': 'Lines', 'answer_lines': 3, 'marks': 2},
    {'type': 'Match Columns', 'text': 'AUDIT MATCH · Match Column A with Column B.',
     'col_a_title': 'Word', 'col_b_title': 'Meaning / ترجمہ',
     'col_a': ['One', 'دو', 'Three'], 'col_b': ['تین', '1', 'Two'], 'marks': 3, 'answer_key': '1→2, 2→3, 3→1'},
    {'type': 'Circle / tick', 'text': 'AUDIT CIRCLE · Circle the vowels in each row.',
     'ct_mode': 'circle',
     'ct_items': ['Row 1: a / b / c / e', 'Row 2: i / k / m / o'], 'marks': 2, 'answer_key': 'a, e; i, o'},
    {'type': 'Circle / tick', 'text': 'AUDIT TICK · Tick the living things.',
     'ct_mode': 'tick',
     'ct_items': ['Tree / Stone / Cat / Chair'], 'marks': 2, 'answer_key': 'Tree, Cat'},
    {'type': 'Ordering / sorting', 'text': 'AUDIT ORDER BOXES · Number the steps in order (1–4).',
     'order_mode': 'boxes',
     'order_items': ['Serve the tea', 'Boil water', 'Add tea leaves', 'Pour into a cup'], 'marks': 2, 'answer_key': '4, 1, 2, 3'},
    {'type': 'Ordering / sorting', 'text': 'AUDIT ORDER SEQ · Arrange from smallest to largest.',
     'order_mode': 'sequence',
     'order_items': ['45', '12', '89', '27'], 'marks': 2, 'answer_key': '12, 27, 45, 89'},
    {'type': 'Ordering / sorting', 'text': 'AUDIT SORT TWO · Sort the items into the correct column.',
     'order_mode': 'sort_two', 'sort_col_a': 'Fruits', 'sort_col_b': 'Vegetables',
     'order_items': ['Apple', 'Carrot', 'Mango', 'Potato'], 'marks': 4, 'answer_key': 'Fruits: Apple, Mango | Veg: Carrot, Potato'},
    {'type': 'Picture prompt', 'text': 'AUDIT PORTRAIT · Complete the sentence about the picture.', 'image': portrait, 'image_x': 1, 'image_width': .8, 'answer_style': 'Blank space', 'answer_lines': 2},
    {'type': 'Multiple choice', 'mcq_mode': 'picture', 'mcq_columns': 3,
     'text': 'AUDIT PIC CHOICE · Choose the matching picture.',
     'picture_options': [
         {'image': picture(160, 120, '#9bd0c5'), 'label': 'Green'},
         {'image': picture(160, 120, '#f2b880'), 'label': 'Orange'},
         {'image': picture(160, 120, '#a4b8e8'), 'label': 'Blue'},
     ], 'marks': 2, 'answer_key': 'B'},
    {'type': 'Activity / Clocks', 'text': 'AUDIT SINGLE CLOCK · Write the time shown on the clock.',
     'activity_grid': {'columns': 1, 'items': [{'kind': 'clock', 'clock': '09:15', 'caption': 'What time is it?', 'answer': 'Box'}]},
     'marks': 1, 'answer_key': '9:15'},
    {'type': 'Clock', 'text': 'AUDIT LEGACY CLOCK · Legacy clock alias check.', 'clock': '07:45', 'answer_style': 'Box', 'answer_lines': 1, 'marks': 1, 'answer_key': '7:45'},
    {'type': 'Activity / Clocks', 'text': 'AUDIT ACTIVITY · Look, read and answer.', 'activity_grid': activity, 'marks': 4},
    {'type': 'Table', 'text': 'AUDIT TABLE · Complete the table below.', 'table_data': audit_table, 'marks': 4},
    {'type': 'Short/Long Question', 'text': 'AUDIT EQUATION · Solve the equation.', 'equation': r'\frac53+\frac48', 'answer_style': 'Lines', 'answer_lines': 1, 'marks': 3, 'answer_key': r'$\frac{13}{6}$'},
    {'type': 'Tracing / handwriting', 'text': 'AUDIT TRACING · Trace the letters and words neatly.',
     'trace_style': 'Four-line English', 'trace_repeats': 4, 'trace_items': ['Aa', 'Bb', 'sun'], 'marks': 3},
    {'type': 'Tracing / handwriting', 'text': 'خوشخطی کی مشق کیجیے۔',
     'trace_style': 'Lines', 'trace_repeats': 4, 'trace_items': ['کتاب', 'پاکستان'], 'marks': 2},
    {'type': 'Draw / colour', 'text': 'AUDIT DRAW · Draw a picture for each label and colour it.',
     'draw_size': 'medium', 'draw_boxes': 2, 'draw_labels': ['Day Sky', 'Night Sky'], 'marks': 4},
    {'type': 'Draw / colour', 'text': 'تصویر بنائیں اور رنگ بھریں۔',
     'draw_size': 'small', 'draw_boxes': 2, 'draw_labels': ['سورج', 'چاند'], 'marks': 2},
    {'type': 'Counting', 'text': 'AUDIT COUNTING · Count the objects and write the number.',
     'count_items': [
         {'symbol': 'apple', 'count': 5, 'label': 'Apples'},
         {'symbol': 'star', 'count': 8, 'label': 'Stars'},
         {'symbol': 'heart', 'count': 4, 'label': 'Hearts'},
         {'symbol': 'triangle', 'count': 6, 'label': 'Triangles'},
     ], 'marks': 4, 'answer_key': '5, 8, 4, 6'},
    {'type': 'Counting', 'text': 'اشکال گنیں اور درست عدد لکھیں۔',
     'count_items': [
         {'symbol': 'star', 'count': 4, 'label': 'ستارے'},
         {'symbol': 'apple', 'count': 6, 'label': 'سیب'},
     ], 'marks': 2, 'answer_key': '4, 6'},
    {'type': 'Comprehension / Sub-questions', 'text': 'AUDIT SUBQ · Answer all parts below.',
     'subquestions': [
         {'text': 'Define photosynthesis.', 'answer_style': 'Lines', 'answer_lines': 2, 'marks': 2, 'answer_key': 'Process by which plants make food using sunlight.'},
         {'text': 'Which gas do plants absorb?', 'options': ['Oxygen', 'Carbon dioxide', 'Nitrogen'], 'answer_style': 'None', 'answer_lines': 1, 'marks': 1, 'answer_key': 'B (Carbon dioxide)'},
     ], 'marks': 3},
]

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
        'type': 'Comprehension / Sub-questions',
        'text': 'AUDIT COMPREHENSION · Read the passage and answer the questions.',
        'passage': 'The library was quiet except for turning pages.\nAmina found an old map tucked inside a history book.',
        'passage_html': '<p style="margin-top:0px; margin-bottom:0px;">The library was <b>quiet</b> except for turning pages.</p><p style="margin-top:0px; margin-bottom:0px;">Amina found an <u>old map</u> tucked inside a <i>history book</i>.</p>',
        'subquestions': [
            {'text': 'Where was Amina?', 'answer_style': 'Lines', 'answer_lines': 1, 'marks': 2, 'answer_key': 'In the library.'},
            {'text': 'What did she find?', 'options': ['A key', 'An old map', 'A coin'], 'answer_style': 'None', 'answer_lines': 1, 'marks': 1, 'answer_key': 'B'},
        ],
    },
])

exam = {
    'school': 'DAR-E-ARQAM SCHOOLS · GULSHAN CAMPUS', 'test': 'Feature Matrix Assessment',
    'code': 'QA-ALL-01', 'session': '2026–27', 'paper_date': '15 March 2027',
    'syllabus': 'Full feature audit', 'class': 'Grade 3', 'subject': 'English / اردو / Maths',
    'time': '60 minutes', 'marks': '55',
    'instructions': 'Read every question carefully before answering. Write neatly using blue ink. All marks are shown beside each question.',
    'sections': [
        {
            'name': 'Section A — Core questions',
            'desc': 'Answer all questions. تمام سوالات حل کریں۔',
            'marks_per_q': 0,
            'attempt_count': 0,
            'questions': questions,
        },
        {
            'name': 'Section B — Continued Numbering Check',
            'continue_numbering': True,
            'desc': 'Numbering continues from Section A.',
            'marks_per_q': 2,
            'attempt_count': 1,
            'questions': [
                {'type': 'Short/Long Question', 'text': 'AUDIT CONTINUE · Check question number continues cleanly.', 'answer_style': 'Lines', 'answer_lines': 2, 'marks': 2, 'answer_key': 'Expected Q.29'},
            ],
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
                        {'type': 'Short/Long Question', 'text': 'AUDIT NESTED · State one property of light.', 'answer_style': 'Lines', 'answer_lines': 2, 'marks': 2, 'answer_key': 'Light travels in a straight line.'},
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
required = [
    'AUDIT MCQ', 'AUDIT BLANK', 'AUDIT TRUE FALSE', 'AUDIT URDU', 'AUDIT OR',
    'AUDIT MATCH', 'AUDIT CIRCLE', 'AUDIT TICK', 'AUDIT ORDER BOXES', 'AUDIT ORDER SEQ',
    'AUDIT SORT TWO', 'AUDIT PIC CHOICE', 'AUDIT ACTIVITY', 'AUDIT EQUATION',
    'AUDIT TRACING', 'AUDIT DRAW', 'AUDIT COUNTING', 'AUDIT SUBQ',
    'AUDIT RICH', 'AUDIT WORDS LINES', 'AUDIT WORDS COLS', 'AUDIT COMPREHENSION',
    'AUDIT CONTINUE', 'Subject II: Science (Nested Audit)', 'AUDIT NESTED',
]
require_content(with_answers, required)
require_content(without_answers, required)
if with_answers.toHtml().count('height="76"') <= without_answers.toHtml().count('height="76"'):
    raise SystemExit('Four-line English guides are not correctly controlled by answer mode.')

export_pdf(exam, out / 'feature-matrix.pdf')
export_pdf(exam, out / 'feature-matrix-questions-only.pdf', False)
export_pdf(exam, out / 'answer-key.pdf', True, answer_key=True)
long_exam = dict(exam, sections=[{'name': 'Pagination audit', 'questions': [
    {'text': f'AUDIT PAGE {number:02d} · Explain your answer.', 'answer_style': 'Lines', 'answer_lines': 4}
    for number in range(1, 22)
]}])
export_pdf(long_exam, out / 'pagination-audit.pdf')

for path in out.glob('*.pdf'):
    if not path.read_bytes().startswith(b'%PDF'):
        raise SystemExit(f'Invalid PDF output: {path}')
print('Generated and validated:', ', '.join(path.name for path in sorted(out.glob('*.pdf'))))
