import base64
import os
import tempfile
import shutil
import subprocess
import unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage, QColor, QFont
from PySide6.QtWidgets import QApplication
from paperify.document import export_pdf, image_geometry, make_document, register_urdu_font, running_document

app = QApplication.instance() or QApplication([])

class DocumentTests(unittest.TestCase):
    def test_tall_and_wide_images_fit_and_keep_proportions(self):
        for width, height in [(100, 2000), (2000, 100), (300, 300)]:
            image = QImage(width, height, QImage.Format.Format_RGB32)
            w, h, x = image_geometry(image, 1, 1)
            self.assertLessEqual(w, 680)
            self.assertLessEqual(h, 230)
            self.assertAlmostEqual(w / h, width / height)
            self.assertAlmostEqual(x + w, 680)

    def test_dynamic_image_sizes_for_print(self):
        def size(width, height, **kwargs):
            image = QImage(width, height, QImage.Format.Format_RGB32)
            return image_geometry(image, **kwargs)[:2]

        self.assertEqual(size(36, 24), (36, 24))
        self.assertEqual(size(1000, 1000), (170, 170))
        wide_w, wide_h = size(1200, 400)
        self.assertGreater(wide_w, 170)
        self.assertLess(wide_h, 170)
        self.assertEqual(size(400, 1200)[1], 170)
        self.assertEqual(size(1000, 1000, content_width=400), (100, 100))
        self.assertGreater(size(1000, 1000, width_ratio=.8)[0], 170)

    def test_font_urdu_and_image_export(self):
        image = QImage(40, 200, QImage.Format.Format_RGB32); image.fill(QColor('red'))
        buf = QBuffer(); buf.open(QIODevice.OpenModeFlag.WriteOnly); image.save(buf, 'PNG')
        q = {'text': 'یہ ایک سوال ہے', 'image': base64.b64encode(bytes(buf.data())).decode(), 'image_x': 1., 'image_width': .8}
        exam = {'test': 'اردو', 'sections': [{'name': 'سوالات', 'questions': [q]}]}
        doc = make_document(exam)
        self.assertEqual(register_urdu_font(), 'Jameel Noori Nastaleeq')
        self.assertEqual(doc.defaultFont().family(), register_urdu_font())
        self.assertIn('یہ ایک سوال ہے', doc.toPlainText())
        self.assertIn('height="230"', doc.toHtml())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'paper.pdf'; export_pdf(exam, path)
            self.assertTrue(path.read_bytes().startswith(b'%PDF'))

    def test_school_logo_is_bounded_and_included_in_pdf(self):
        from PySide6.QtCore import Qt
        from paperify.document import bundled_school_logo, register_brand_font
        image = QImage(1000, 100, QImage.Format.Format_RGB32); image.fill(QColor('red'))
        buf = QBuffer(); buf.open(QIODevice.OpenModeFlag.WriteOnly); image.save(buf, 'PNG')
        exam = {'school': 'اردو اسکول', 'school_logo': base64.b64encode(bytes(buf.data())).decode(), 'sections': []}
        doc = make_document(exam)
        self.assertIn('school-logo', doc.toHtml())
        # Fixed branding always embeds the official bundled Dar-e-Arqam logo (321x385 -> 50x60)
        bundled = bundled_school_logo()
        expected_size = bundled.size(); expected_size.scale(90, 60, Qt.AspectRatioMode.KeepAspectRatio)
        self.assertIn(f'width="{expected_size.width()}" height="{expected_size.height()}"', doc.toHtml())
        self.assertIn('DAR-E-ARQAM', doc.toPlainText())
        self.assertNotIn('اردو اسکول', doc.toPlainText())
        self.assertTrue(bool(register_brand_font()))
        # The formal masthead keeps logo and school identity together above
        # the examination-record panel.
        masthead = doc.toHtml()[:doc.toHtml().find('TEST TITLE')]
        self.assertIn('school-logo', masthead)
        self.assertIn('DAR-E-ARQAM', masthead)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'school.pdf'; export_pdf(exam, path)
            self.assertTrue(path.read_bytes().startswith(b'%PDF'))

    def test_all_answer_styles_and_questions_only(self):
        questions = [{'text': 'Question ' + style, 'answer_style': style, 'answer_lines': 2}
                     for style in ['None', 'Lines', 'Four-line English', 'Blank space', 'Box']]
        exam = {'sections': [{'name': 'A', 'questions': questions}]}
        with_answers = make_document(exam, True)
        without = make_document(exam, False)
        html_with, html_without = with_answers.toHtml(), without.toHtml()
        self.assertIn('height="30"', html_with)
        self.assertIn('height="76"', html_with)
        self.assertGreater(html_with.count('<table border="1"'), html_without.count('<table border="1"'))
        self.assertNotIn('height="30"', html_without)
        self.assertNotIn('height="76"', html_without)
        for q in questions:
            self.assertIn(q['text'], without.toPlainText())

    def test_choice_grid_packs_short_options_and_wraps_long_ones(self):
        options = ['Red', 'Blue', 'Green', 'Amber', '', 'A longer explanation ' * 12, 'Other']
        exam = {'sections': [{'questions': [{'type': 'MCQ', 'text': 'Pick', 'options': options}]}]}
        doc = make_document(exam)
        doc.setTextWidth(680)
        html_out = doc.toHtml()
        for letter in ('A', 'B', 'C', 'D', 'F', 'G'):
            self.assertIn(f'alt="{letter}"', html_out)
        self.assertNotIn('alt="E"', html_out)
        layout = doc.documentLayout()
        rects = [layout.blockBoundingRect(doc.find(label).block())
                 for label in ['Red', 'Blue', 'Green', 'Amber',
                               'A longer explanation', 'Other']]
        self.assertEqual(len({rect.top() for rect in rects[:4]}), 1)
        self.assertTrue(all(a.right() <= b.left() for a, b in zip(rects[:3], rects[1:4])))
        self.assertGreaterEqual(rects[4].top(), rects[0].bottom())
        self.assertGreater(rects[4].width(), 3 * rects[0].width())
        self.assertGreaterEqual(rects[5].top(), rects[4].bottom())

    def test_options_matching_clock_and_mixed_script(self):
        questions = [
            {'type': 'Multiple choice', 'text': 'Pick one', 'options': ['Apple', 'سیب']},
            {'type': 'Match Columns', 'text': 'Match', 'col_a': ['One', 'دو'], 'col_b': ['ایک', 'Two']},
            {'type': 'Clock', 'text': 'وقت کیا ہے؟', 'clock': '03:30'},
        ]
        doc = make_document({'sections': [{'name': 'Part A', 'questions': questions}]})
        for expected in ['Pick one', 'Apple', 'سیب', 'One', 'دو', 'ایک', 'Two', 'وقت کیا ہے؟']:
            self.assertIn(expected, doc.toPlainText())
        self.assertIn('width="150"', doc.toHtml())

    def test_saved_equation_image_is_used_for_printing(self):
        from paperify.equations import image_to_base64
        image = QImage(120, 40, QImage.Format.Format_ARGB32)
        image.fill(QColor('red'))
        exam = {'sections': [{'name': 'Maths', 'questions': [{
            'text': 'Solve',
            'equation': r'\begin{matrix}a&b\\c&d\end{matrix}',
            'equation_image': image_to_base64(image),
        }]}]}
        doc = make_document(exam)
        self.assertIn('src="equation', doc.toHtml())

    def test_mathlive_compact_fraction_has_a_safe_offline_render(self):
        from paperify.equations import normalise_mathlive_latex, render_equation

        source = r'\frac53+\frac48'
        self.assertEqual(normalise_mathlive_latex(source), r'\frac{5}{3}+\frac{4}{8}')
        image = render_equation(source)
        self.assertFalse(image.isNull())
        self.assertGreater(image.width(), 0)

    def test_stale_saved_body_cannot_hide_generated_questions(self):
        exam = {
            'paper_edits': {'with_answers': '<p>Old body snapshot</p>'},
            'sections': [{'name': 'A', 'questions': [{'text': 'VisibleQuestion'}]}],
        }
        doc = make_document(exam)
        self.assertIn('VisibleQuestion', doc.toPlainText())
        self.assertNotIn('Old body snapshot', doc.toPlainText())

    def test_multi_column_activity_prints_clock_tiles_and_boxes(self):
        items = [{'kind': 'clock', 'clock': value, 'answer': 'Box'} for value in ('03:00', '04:30', '')]
        exam = {'sections': [{'name': 'Time', 'questions': [{
            'type': 'Multi-column activity', 'text': 'Draw the times',
            'activity_grid': {'columns': 3, 'items': items},
        }]}]}
        doc = make_document(exam)
        self.assertEqual(doc.toHtml().count('activity-clock-'), 3)
        self.assertGreaterEqual(doc.toHtml().count('<table border="1"'), 4)

    def test_header_uses_each_paper_detail_once_without_generic_duplicates(self):
        exam = {
            'school': 'DAR-E-ARQAM SCHOOLS', 'test': 'Annual Assessment',
            'code': 'SCI-11', 'session': '2026–27', 'paper_date': '15 March 2027',
            'syllabus': 'Chapters 1–5', 'subject': 'Computer Science',
            'class': 'First Year', 'time': '1 Hour', 'marks': '30', 'sections': [],
        }
        plain = make_document(exam).toPlainText()
        for value in ('Annual Assessment', 'SCI-11', '2026–27', '15 March 2027', 'Chapters 1–5', 'Computer Science', 'First Year', '1 Hour', '30'):
            self.assertEqual(plain.count(value), 1)
        self.assertEqual(plain.count('DAR-E-ARQAM'), 1)

    def test_pagination_does_not_cascade_blank_pages(self):
        from PySide6.QtCore import QSizeF
        from paperify.document import keep_questions_together
        exam = {'test': 'Test', 'sections': [{'name': 'A', 'questions': [
            {'text': f'Q {i}', 'answer_style': 'Lines', 'answer_lines': 4} for i in range(8)]}]}
        doc = make_document(exam); doc.setPageSize(QSizeF(680, 1000)); keep_questions_together(doc, 1000)
        blocks = []; block = doc.begin()
        while block.isValid():
            if '. Q ' in block.text(): blocks.append(doc.documentLayout().blockBoundingRect(block).top())
            block = block.next()
        self.assertEqual(len(blocks), 8)
        self.assertLess(blocks[-1], 2000)
        self.assertGreaterEqual(blocks[5], 1000)

    @unittest.skipUnless(shutil.which('pdftotext'), 'pdftotext is needed to inspect PDF pages')
    def test_pdf_running_header_footer_and_all_questions(self):
        exam = {'school': 'Example Academy', 'test': 'Final Assessment', 'sections': [{'name': 'Questions', 'questions': [
            {'text': f'UniqueQuestion{i:02d}', 'answer_style': 'Lines', 'answer_lines': 4} for i in range(18)]}]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'multipage.pdf'
            export_pdf(exam, path)
            text = subprocess.check_output(['pdftotext', '-layout', str(path), '-'], text=True)
        pages = [page for page in text.split('\f') if page.strip()]
        self.assertGreater(len(pages), 1)
        for i, page in enumerate(pages, 1):
            self.assertIn('DAR-E-ARQAM', page)
            self.assertNotIn('Example Academy', page)
            self.assertIn('Final Assessment', page)
            self.assertIn(f'Page {i} of {len(pages)}', page)
        for i in range(18): self.assertEqual(text.count(f'UniqueQuestion{i:02d}'), 1)

    def test_section_layout_bold_markers_and_footer_separator(self):
        exam = {
            'school': 'Model School',
            'test': 'Midterm',
            'subject': 'English',
            'class': 'Grade 5',
            'sections': [{
                'name': 'Section A',
                'desc': 'Attempt any four questions.',
                'attempt_count': 4,
                'marks_per_q': 3,
                'questions': [
                    {'type': 'MCQ', 'text': 'Choose the noun.', 'options': ['Apple', 'Run']},
                ],
            }],
        }
        doc = make_document(exam)
        doc.setTextWidth(680)
        layout = doc.documentLayout()

        # Section instructions and marks breakdown sit side-by-side on the same row.
        desc_rect = layout.blockBoundingRect(doc.find('Attempt any four questions.').block())
        marks_rect = layout.blockBoundingRect(doc.find('4 × 3 = 12 marks').block())
        self.assertLess(abs(desc_rect.top() - marks_rect.top()), 4)
        self.assertLess(desc_rect.left(), marks_rect.left())

        # Question number is bold and preserves its pagination anchor.
        q_block = doc.find('Choose the noun.').block()
        q_frags = []
        it = q_block.begin()
        while not it.atEnd():
            q_frags.append(it.fragment())
            it += 1
        anchor_frags = [f for f in q_frags if 'question-0-1' in f.charFormat().anchorNames()]
        self.assertTrue(anchor_frags)
        self.assertGreaterEqual(anchor_frags[0].charFormat().fontWeight(), QFont.Weight.Bold)

        # Choice badge 'A' is rendered as a circular image while option text stays regular weight.
        self.assertIn('alt="A"', doc.toHtml())
        opt_cursor = doc.find('Apple')
        self.assertFalse(opt_cursor.isNull())
        self.assertLess(opt_cursor.charFormat().fontWeight(), QFont.Weight.Bold)

        # Running footer uses 'subject - class' instead of 'subject • class'.
        footer_text = running_document(exam, 'footer').toPlainText()
        self.assertIn('English - Grade 5', footer_text)
        self.assertNotIn('English • Grade 5', footer_text)

        if shutil.which('pdftotext'):
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / 'footer.pdf'
                export_pdf(exam, path)
                pdf_text = subprocess.check_output(['pdftotext', '-layout', str(path), '-'], text=True)
            self.assertIn('English - Grade 5', pdf_text)

    def test_words_sentences_lines_and_compact_columns(self):
        words = ['honest', 'brave', 'garden', 'school', 'friend', 'kind']
        exam = {'sections': [{'name': 'Words', 'questions': [
            {
                'type': 'Words / Sentences',
                'text': 'Make sentences:',
                'words': words[:2],
                'words_layout': 'word_lines',
                'words_numbered': True,
                'words_line_style': 'Four-line English',
                'words_lines_per_word': 2,
            },
            {
                'type': 'Words / Sentences',
                'text': 'Use these words:',
                'words': words,
                'words_layout': 'columns',
                'words_numbered': True,
                'words_columns': 4,
            },
        ]}]}
        with_answers = make_document(exam, answers=True)
        with_answers.setTextWidth(680)
        without_answers = make_document(exam, answers=False)

        # Four-line English guides appear for word_lines when answers=True, not when answers=False.
        self.assertIn('height="', with_answers.toHtml())
        self.assertGreaterEqual(with_answers.toHtml().count('<img src="image'), 4)
        self.assertNotIn('<img src="image', without_answers.toHtml())
        for w in words:
            self.assertIn(w, without_answers.toPlainText())

        # Compact 4-column grid places the first 4 words on the same horizontal row.
        layout = with_answers.documentLayout()
        # Find second question's words starting at '3. garden' and '4. school'
        c3 = with_answers.find('3. garden')
        c4 = with_answers.find('4. school')
        c5 = with_answers.find('5. friend')
        self.assertFalse(c3.isNull())
        self.assertFalse(c4.isNull())
        self.assertFalse(c5.isNull())
        r3 = layout.blockBoundingRect(c3.block())
        r4 = layout.blockBoundingRect(c4.block())
        r5 = layout.blockBoundingRect(c5.block())
        self.assertLess(abs(r3.top() - r4.top()), 2)
        self.assertLess(r3.left(), r4.left())
        self.assertGreater(r5.top(), r3.bottom())

    def test_comprehension_passage_and_subquestions(self):
        exam = {'sections': [{'name': 'Reading', 'questions': [{
            'type': 'Comprehension passage',
            'text': 'Read carefully:',
            'passage': 'The library was quiet and bright.',
            'passage_html': '<p>The library was <b>quiet</b> and <u>bright</u>.</p>',
            'subquestions': [
                {'text': 'How was the library?', 'text_html': '<p>How was the <i>library</i>?</p>', 'options': [], 'answer_style': 'Lines', 'answer_lines': 2},
                {'text': 'Pick the setting:', 'options': ['Library', 'Park', 'Market'], 'answer_style': 'None', 'answer_lines': 1},
            ],
        }]}]}
        with_answers = make_document(exam, answers=True)
        without_answers = make_document(exam, answers=False)

        plain = with_answers.toPlainText()
        html_with = with_answers.toHtml()
        for expected in ('The library was quiet and bright.', '(a) How was the library?', '(b) Pick the setting:', 'Library', 'Park', 'Market'):
            self.assertIn(expected, plain)
        for letter in ('A', 'B', 'C'):
            self.assertIn(f'alt="{letter}"', html_with)

        # Rich formatting inside passage and sub-question is preserved.
        self.assertGreaterEqual(with_answers.find('quiet').charFormat().fontWeight(), QFont.Weight.Bold)
        self.assertTrue(with_answers.find('bright').charFormat().fontUnderline())
        self.assertTrue(with_answers.find('library', with_answers.find('(a)')).charFormat().fontItalic())

        # Sub-question answer lines appear in answers mode and disappear in questions-only mode.
        self.assertGreaterEqual(with_answers.toHtml().count('<img src="image'), 2)
        self.assertNotIn('<img src="image', without_answers.toHtml())
        self.assertIn('The library was quiet and bright.', without_answers.toPlainText())

    def test_nested_sections_multi_subject_marks_anchors_rtl_and_page_break(self):
        from paperify.document import (
            body_edit_matches_outline,
            iter_sections,
            section_anchor_id,
            section_at,
            section_total_marks,
        )

        exam = {
            'school': 'Model Public School',
            'test': 'Combined Term Exam',
            'subject': 'English & Urdu',
            'class': 'Grade 8',
            'sections': [
                {
                    'name': 'Subject I: English',
                    'is_subject': True,
                    'desc': 'Read all passages carefully.',
                    'attempt_count': 2,
                    'marks_per_q': 2,
                    'questions': [
                        {'type': 'Short/Long Question', 'text': 'Define a metaphor.'},
                        {'type': 'Short/Long Question', 'text': 'Use resilient in a sentence.'},
                    ],
                    'sections': [
                        {
                            'name': 'Section A — Reading & Grammar',
                            'desc': 'Attempt all parts.',
                            'attempt_count': 0,
                            'marks_per_q': 0,
                            'questions': [],
                            'sections': [
                                {
                                    'name': 'Part I — Vocabulary',
                                    'desc': 'Choose the best option.',
                                    'attempt_count': 2,
                                    'marks_per_q': 1,
                                    'questions': [
                                        {'type': 'MCQ', 'text': 'Antonym of abundant:', 'options': ['Scarce', 'Rich']},
                                        {'type': 'MCQ', 'text': 'Synonym of rapid:', 'options': ['Slow', 'Swift']},
                                    ],
                                },
                                {
                                    'name': 'Part II — Composition',
                                    'desc': 'Write clearly.',
                                    'attempt_count': 1,
                                    'marks_per_q': 5,
                                    'questions': [
                                        {'type': 'Short/Long Question', 'text': 'Paragraph on libraries.'},
                                    ],
                                },
                            ],
                        },
                        {
                            'name': 'Section B — Literature',
                            'desc': 'Answer briefly.',
                            'attempt_count': 2,
                            'marks_per_q': 2,
                            'questions': [
                                {'type': 'Short/Long Question', 'text': 'Who narrates the poem?'},
                            ],
                        },
                    ],
                },
                {
                    'name': 'مضمون دوم: اردو',
                    'is_subject': True,
                    'page_break': True,
                    'desc': 'تمام حصے خوشخط حل کریں۔',
                    'attempt_count': 0,
                    'marks_per_q': 0,
                    'questions': [],
                    'sections': [
                        {
                            'name': 'حصہ اول — مختصر سوالات',
                            'desc': 'کوئی سے دو سوالات کے جوابات لکھیں۔',
                            'attempt_count': 2,
                            'marks_per_q': 5,
                            'questions': [
                                {'type': 'Short/Long Question', 'text': 'حمد کس نظم کو کہتے ہیں؟'},
                            ],
                        },
                    ],
                },
            ],
        }

        # Recursive helper checks
        paths = [path for path, _ in iter_sections(exam['sections'])]
        self.assertEqual(paths, [(0,), (0, 0), (0, 0, 0), (0, 0, 1), (0, 1), (1,), (1, 0)])
        self.assertEqual(section_at(exam, (0, 0, 0))['name'], 'Part I — Vocabulary')
        self.assertEqual(section_total_marks(exam['sections'][0]), 15)
        self.assertEqual(section_total_marks(exam['sections'][0]['sections'][0]), 7)
        self.assertEqual(section_total_marks(exam['sections'][1]), 10)
        self.assertEqual(section_anchor_id((0,), 1), '0-1')
        self.assertEqual(section_anchor_id((0, 0, 0), 2), '0.0.0-2')

        doc = make_document(exam)
        doc.setTextWidth(680)
        plain = doc.toPlainText()
        html = doc.toHtml()

        for expected in (
            'Subject I: English', '15 marks',
            'Section A — Reading & Grammar', '7 marks',
            'Part I — Vocabulary', '2 × 1 = 2 marks',
            'Part II — Composition', '1 × 5 = 5 marks',
            'Section B — Literature', '2 × 2 = 4 marks',
            'مضمون دوم: اردو', '10 marks',
            'حصہ اول — مختصر سوالات', '2 × 5 = 10 marks',
        ):
            self.assertIn(expected, plain)

        # Nested question anchors and outline validation
        for anchor in ('question-0-1', 'question-0.0.0-1', 'question-0.0.0-2', 'question-0.0.1-1', 'question-0.1-1', 'question-1.0-1'):
            self.assertIn(anchor, html)
        self.assertTrue(body_edit_matches_outline(exam, html))
        self.assertFalse(body_edit_matches_outline(exam, html.replace('question-0.0.0-2', 'removed-anchor')))

        # RTL Urdu subsection mirrors marks to the left of the Urdu instruction
        layout = doc.documentLayout()
        urdu_desc = layout.blockBoundingRect(doc.find('کوئی سے دو سوالات کے جوابات لکھیں۔').block())
        urdu_marks = layout.blockBoundingRect(doc.find('2 × 5 = 10 marks').block())
        self.assertLess(abs(urdu_desc.top() - urdu_marks.top()), 8)
        self.assertLess(urdu_marks.left(), urdu_desc.left())

        # page_break=True places Urdu subject on a new page in exported PDF
        if shutil.which('pdftotext'):
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / 'multi_subject.pdf'
                export_pdf(exam, path)
                pdf_text = subprocess.check_output(
                    ['pdftotext', '-enc', 'UTF-8', '-layout', str(path), '-'],
                    encoding='utf-8',
                    errors='replace',
                )
            pages = [page for page in pdf_text.split('\f') if page.strip()]
            self.assertGreaterEqual(len(pages), 2)
            self.assertIn('Subject I: English', pages[0])
            self.assertNotIn('10 marks', pages[0])
            self.assertIn('10 marks', pages[-1])
            self.assertIn('= 10 marks', pages[-1])

    def test_locked_branding_forces_dar_e_arqam_masthead_and_ignores_custom_logo(self):
        from unittest.mock import patch
        from paperify.document import FIXED_SCHOOL_NAME, body_edit_matches_outline, running_document

        logo = QImage(160, 160, QImage.Format_ARGB32)
        logo.fill(QColor('#123456'))
        buf = QBuffer(); buf.open(QIODevice.OpenModeFlag.WriteOnly); logo.save(buf, 'PNG')
        custom_logo = base64.b64encode(bytes(buf.data())).decode('ascii')

        exam = {
            'school': 'Some Other School',
            'school_logo': custom_logo,
            'test': 'Term Exam',
            'class': 'Grade 6',
            'subject': 'Science',
            'paper_edits': {
                'header': '<p>Tampered Custom Header</p>',
                'with_answers': '<p><a name="question-0-1"></a>Stripped brand body</p>',
            },
            'sections': [{'name': 'Section A', 'questions': [{'type': 'Short/Long Question', 'text': 'Define gravity.'}]}],
        }

        with patch.dict(os.environ, {'PAPERIFY_LOCK_BRANDING': '1'}):
            self.assertFalse(body_edit_matches_outline(exam, exam['paper_edits']['with_answers']))
            doc = make_document(exam)
            plain = doc.toPlainText()
            self.assertIn('DAR-E-ARQAM', plain)
            self.assertNotIn('Some Other School', plain)
            self.assertNotIn('Stripped brand body', plain)
            self.assertIn('Define gravity.', plain)
            # Custom school logo must be ignored when branding is locked
            self.assertNotIn(custom_logo[:32], doc.toHtml())

            header_doc = running_document(exam, 'header')
            header_text = header_doc.toPlainText()
            self.assertIn(FIXED_SCHOOL_NAME, header_text)
            self.assertNotIn('Tampered Custom Header', header_text)

            with tempfile.TemporaryDirectory() as tmp:
                pdf_path = Path(tmp) / 'locked.pdf'
                export_pdf(exam, pdf_path)
                self.assertTrue(pdf_path.read_bytes().startswith(b'%PDF'))

    def test_pure_qt_equation_fallback_renders_without_matplotlib(self):
        import builtins
        from unittest.mock import patch
        from paperify.equations import pretty_latex_text, render_equation

        pretty = pretty_latex_text(r'\frac{x^2 + 1}{2} \le \sqrt{\pi}')
        self.assertIn('x²', pretty)
        self.assertIn('≤', pretty)
        self.assertIn('√', pretty)
        self.assertIn('π', pretty)

        real_import = builtins.__import__
        def block_matplotlib(name, *args, **kwargs):
            if name == 'matplotlib' or name.startswith('matplotlib.'):
                raise ImportError('matplotlib unavailable on Android')
            return real_import(name, *args, **kwargs)

        with patch.object(builtins, '__import__', side_effect=block_matplotlib):
            img = render_equation(r'\frac{5}{3} + \sqrt{9}')
        self.assertFalse(img.isNull())
        self.assertGreater(img.width(), 20)
        self.assertGreater(img.height(), 10)

    def test_latex_and_inline_equations_in_mcq_options_matching_and_comprehension(self):
        from paperify.document import render_inline_latex

        # Inline LaTeX delimiters render to equation images while currency stays plain text
        currency = render_inline_latex('Costs $5 and $10 total.')
        self.assertNotIn('<img', currency)
        self.assertIn('$5 and $10', currency)

        mixed = render_inline_latex(r'Solve $x^2 + 1$ and \(\frac{3}{4}\) and \[\sqrt{16}\].')
        self.assertEqual(mixed.count('<img'), 3)
        self.assertIn(r'Equation: x^2 + 1', mixed)
        self.assertIn(r'Equation: \frac{3}{4}', mixed)
        self.assertIn(r'Equation: \sqrt{16}', mixed)

        # MCQ options with inline LaTeX + rich HTML equation-only options never disappear
        exam = {
            'test': 'Math MCQ & Matching',
            'sections': [{
                'name': 'Section A',
                'questions': [
                    {
                        'type': 'Multiple choice',
                        'text': r'Find the value of $\frac{1}{2} + \frac{1}{4}$:',
                        'options': [r'$\frac{3}{4}$', r'\(\frac{2}{4}\)', r'$x^2 + 1$', 'None of these'],
                    },
                    {
                        'type': 'Match Columns',
                        'text': 'Match each expression with its value:',
                        'col_a': [r'$\sqrt{9}$', r'$2^3$'],
                        'col_b': ['3', '8'],
                    },
                    {
                        'type': 'Comprehension passage',
                        'text': 'Read and solve:',
                        'passage': r'Given $f(x) = x^2$.',
                        'subquestions': [{
                            'text': r'What is $f(3)$?',
                            'options': [r'$3^2$', r'$\sqrt{9}$'],
                        }],
                    },
                ],
            }],
        }
        doc = make_document(exam, portable=True)
        html_out = doc.toHtml()
        # Every LaTeX expression must render as an inline image, not disappear
        self.assertIn(r'Equation: \frac{1}{2} + \frac{1}{4}', html_out)
        self.assertIn(r'Equation: \frac{3}{4}', html_out)
        self.assertIn(r'Equation: \frac{2}{4}', html_out)
        self.assertIn(r'Equation: x^2 + 1', html_out)
        self.assertIn(r'Equation: \sqrt{9}', html_out)
        self.assertIn(r'Equation: 2^3', html_out)
        self.assertIn(r'Equation: f(x) = x^2', html_out)
        self.assertIn(r'Equation: 3^2', html_out)
        self.assertIn('data:image/png;base64,', html_out)
        # All 4 MCQ circular badges A, B, C, D present
        for letter in ('A', 'B', 'C', 'D'):
            self.assertIn(f'alt="{letter}"', html_out)
        self.assertIn('None of these', doc.toPlainText())

        with tempfile.TemporaryDirectory() as tmp:
            pdf_path = Path(tmp) / 'math_mcq.pdf'
            export_pdf(exam, pdf_path)
            self.assertTrue(pdf_path.read_bytes().startswith(b'%PDF'))

    def test_table_question_html_styles_latex_rtl_and_pdf(self):
        from paperify.document import default_table_data, table_question_html

        tdata = default_table_data(rows=3, cols=3)
        tdata['col_widths'] = [20, 50, 30]
        tdata['row_heights'] = [42, 64, 30]
        tdata['header_row'] = True
        tdata['header_col'] = True
        tdata['zebra'] = True
        tdata['caption'] = 'Summary of forces'
        tdata['align'] = ['left', 'center', 'right']
        tdata['cells'] = [
            [{'text': 'Term'}, {'text': 'Formula'}, {'text': 'مثال'}],
            [{'text': 'Force'}, {'text': r'$F = ma$'}, {'text': 'طاقت'}],
            [{'text': 'Area'}, {'text': ''}, {'text': 'رقبہ'}],
        ]

        for style in ('grid', 'horizontal', 'outer', 'none'):
            tdata['borders'] = style
            html_out = table_question_html(tdata, content_width=680)
            self.assertIn('width="20%"', html_out)
            self.assertIn('width="50%"', html_out)
            self.assertIn('width="30%"', html_out)
            self.assertIn('height="64"', html_out)
            self.assertIn('Summary of forces', html_out)
            self.assertIn('dir="rtl"', html_out)
            self.assertIn('Equation: F = ma', html_out)
            self.assertIn('<img', html_out)
            self.assertIn('text-align:center', html_out)
            # Desired visual right-align on an RTL cell maps to Qt CSS text-align:left
            # (Qt mirrors left/right inside dir="rtl") while keeping align="right" on <td>.
            self.assertIn('align="right"', html_out)
            self.assertIn('dir="rtl" style="margin:0; color:#123d6d; text-align:left"', html_out)
            if style == 'none':
                self.assertIn('border:0', html_out)
            elif style == 'horizontal':
                self.assertIn('border-bottom:', html_out)

        # Explicit LTR right-alignment emits CSS text-align:right directly.
        ltr_right = default_table_data(rows=1, cols=1)
        ltr_right['align'] = ['right']
        ltr_right['cells'] = [[{'text': 'Value'}]]
        self.assertIn('text-align:right', table_question_html(ltr_right, content_width=680))

        tdata['borders'] = 'grid'
        exam = {
            'test': 'Table Question Test',
            'sections': [{
                'name': 'Section A',
                'questions': [{
                    'type': 'Table',
                    'text': 'Complete the table below:',
                    'table_data': tdata,
                }],
            }],
        }
        doc = make_document(exam, portable=True)
        plain = doc.toPlainText()
        for expected in ('Complete the table below:', 'Force', 'Summary of forces', 'طاقت'):
            self.assertIn(expected, plain)
        self.assertIn('Equation: F = ma', doc.toHtml())

        with tempfile.TemporaryDirectory() as tmp:
            pdf_path = Path(tmp) / 'table.pdf'
            export_pdf(exam, pdf_path)
            self.assertTrue(pdf_path.read_bytes().startswith(b'%PDF'))

    def test_export_pdf_uses_local_temp_file_and_bounded_pagination(self):
        from unittest.mock import patch
        from PySide6.QtCore import QSizeF
        from paperify.document import keep_questions_together, write_file_bytes

        exam = {
            'test': 'Safe Export Test',
            'sections': [{
                'name': 'Section A',
                'questions': [
                    {'type': 'Short/Long Question', 'text': f'Question {i}', 'answer_style': 'Lines', 'answer_lines': 4}
                    for i in range(1, 5)
                ],
            }],
        }
        doc = make_document(exam)
        doc.setPageSize(QSizeF(600, 900))
        # Early exit for short docs and tiny page_height
        keep_questions_together(doc, 0)
        keep_questions_together(doc, 900)

        # Simulate content:// destination to verify write_file_bytes is used instead of QPdfWriter(content://)
        captured = {}
        def fake_write(path, data):
            captured['path'] = path
            captured['data'] = data

        with patch('paperify.document.write_file_bytes', side_effect=fake_write):
            export_pdf(exam, 'content://com.android.providers.downloads/document/123')
        self.assertEqual(captured['path'], 'content://com.android.providers.downloads/document/123')
        self.assertTrue(captured['data'].startswith(b'%PDF'))

        # Local file atomic write helper works cleanly
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'nested' / 'out.bin'
            write_file_bytes(target, b'%PDF-test')
            self.assertEqual(target.read_bytes(), b'%PDF-test')

    def test_mcq_equal_three_columns_and_rtl_badge_mirroring(self):
        exam_3 = {'sections': [{'questions': [{'type': 'MCQ', 'text': 'Pick one', 'options': ['Lungs', 'Heart', 'Liver']}]}]}
        doc_3 = make_document(exam_3)
        doc_3.setTextWidth(680)
        lay = doc_3.documentLayout()
        xs = [lay.blockBoundingRect(doc_3.find(w).block()).left() for w in ('Lungs', 'Heart', 'Liver')]
        self.assertLess(abs((xs[1] - xs[0]) - (xs[2] - xs[1])), 12.0)

        exam_rtl = {'sections': [{'questions': [{'type': 'MCQ', 'text': 'درست جواب منتخب کریں', 'options': ['کراچی', 'لاہور', 'اسلام آباد', 'پشاور']}]}]}
        doc_rtl = make_document(exam_rtl)
        doc_rtl.setTextWidth(680)
        rlay = doc_rtl.documentLayout()
        rx = [rlay.blockBoundingRect(doc_rtl.find(w).block()).left() for w in ('کراچی', 'لاہور', 'اسلام آباد', 'پشاور')]
        # In RTL mode, option A sits on the right and D on the left.
        self.assertTrue(all(a > b for a, b in zip(rx, rx[1:])))
        for letter in ('A', 'B', 'C', 'D'):
            self.assertIn(f'alt="{letter}"', doc_rtl.toHtml())

    def test_match_columns_activity_lines_word_widths_and_table_rtl(self):
        from paperify.document import activity_grid_html, default_table_data, match_columns_html, table_question_html, words_sentences_html

        res = []
        match_en = match_columns_html({'col_a': ['Brave', 'Honest'], 'col_b': ['Truthful', 'Bold']}, 680, res)
        self.assertIn('Column A', match_en)
        self.assertIn('Column B', match_en)
        match_ur = match_columns_html({'col_a': ['دن', 'رات'], 'col_b': ['شام', 'صبح']}, 680, res)
        self.assertIn('کالم الف', match_ur)
        self.assertIn('کالم ب', match_ur)
        self.assertLess(match_ur.index('کالم ب'), match_ur.index('کالم الف'))

        grid = {
            'columns': 3,
            'items': [
                {'kind': 'clock', 'clock': '03:00', 'caption': 'Time', 'answer': 'Box'},
                {'kind': 'clock', 'clock': '04:30', 'caption': 'Time', 'answer': 'Lines'},
                {'kind': 'prompt', 'caption': 'Say hi', 'answer': 'Box'},
            ],
        }
        act_on = activity_grid_html(grid, [], content_width=680, answers=True)
        act_off = activity_grid_html(grid, [], content_width=680, answers=False)
        self.assertIn('activity-line-', act_on)
        self.assertNotIn('activity-line-', act_off)
        self.assertNotIn('border:1px solid #758899', act_off)

        words_3 = words_sentences_html({'words': ['a', 'b', 'c', 'd', 'e'], 'words_layout': 'columns', 'words_columns': 3}, 680, True, [])
        self.assertIn('33.33%', words_3)
        self.assertIn('33.34%', words_3)
        words_6 = words_sentences_html({'words': ['1', '2', '3', '4', '5', '6'], 'words_layout': 'columns', 'words_columns': 6}, 680, True, [])
        self.assertIn('16.67%', words_6)
        self.assertIn('16.65%', words_6)

        tdata = default_table_data(rows=2, cols=3)
        tdata['rtl'] = True
        tdata['cells'] = [[{'text': 'اول'}, {'text': 'دوم'}, {'text': 'سوم'}], [{'text': '1'}, {'text': '2'}, {'text': '3'}]]
        rtl_html = table_question_html(tdata, 680, [])
        self.assertLess(rtl_html.index('سوم'), rtl_html.index('دوم'))
        self.assertLess(rtl_html.index('دوم'), rtl_html.index('اول'))

    def test_keep_questions_together_stops_at_rtl_section_banner(self):
        from PySide6.QtCore import QSizeF
        from PySide6.QtGui import QTextFormat
        from paperify.document import keep_questions_together

        exam = {
            'test': 'RTL Break Test',
            'sections': [
                {'name': 'Section A', 'questions': [
                    {'text': 'First', 'answer_style': 'Lines', 'answer_lines': 8},
                ]},
                {'name': 'حصہ دوم', 'is_subject': True, 'page_break': True, 'questions': [
                    {'text': 'دوسرا سوال', 'answer_style': 'Lines', 'answer_lines': 3},
                ]},
            ],
        }
        doc = make_document(exam)
        doc.setPageSize(QSizeF(600, 420))
        keep_questions_together(doc, 420)
        q1_block = doc.find('First').block()
        self.assertFalse(q1_block.blockFormat().pageBreakPolicy() & QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore)

    def test_table_editor_rtl_and_cell_metadata_round_trip(self):
        from PySide6.QtWidgets import QApplication
        from paperify.table_editor import TableQuestionEditor

        QApplication.instance() or QApplication([])
        editor = TableQuestionEditor(mobile=True)
        editor.resize(360, 640)
        data = {
            'rows': 2,
            'cols': 2,
            'header_row': True,
            'header_col': False,
            'borders': 'grid',
            'zebra': False,
            'rtl': True,
            'caption': 'RTL cap',
            'col_widths': [50.0, 50.0],
            'row_heights': [36, 40],
            'align': ['left', 'center'],
            'cells': [
                [{'text': 'اول', 'html': '<b>اول</b>', 'align': 'right'}, {'text': 'دوم', 'html': '', 'align': ''}],
                [{'text': '1', 'html': '', 'align': ''}, {'text': '2', 'html': '', 'align': ''}],
            ],
        }
        editor.set_data(data)
        self.assertTrue(editor.rtl_cb.isChecked())
        out = editor.get_data()
        self.assertTrue(out['rtl'])
        self.assertEqual(out['cells'][0][0]['html'], '<b>اول</b>')
        self.assertEqual(out['cells'][0][0]['align'], 'right')
        self.assertLessEqual(editor.layout().itemAt(5).minimumSize().width(), 360)



