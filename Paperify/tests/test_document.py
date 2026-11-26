import base64
import os
import tempfile
import shutil
import subprocess
import unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage, QColor
from PySide6.QtWidgets import QApplication
from paperify.document import export_pdf, image_geometry, make_document, register_urdu_font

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
        image = QImage(1000, 100, QImage.Format.Format_RGB32); image.fill(QColor('red'))
        buf = QBuffer(); buf.open(QIODevice.OpenModeFlag.WriteOnly); image.save(buf, 'PNG')
        exam = {'school': 'اردو اسکول', 'school_logo': base64.b64encode(bytes(buf.data())).decode(), 'sections': []}
        doc = make_document(exam)
        self.assertIn('school-logo', doc.toHtml())
        self.assertIn('width="90" height="9"', doc.toHtml())
        self.assertIn('اردو اسکول', doc.toPlainText())
        # The formal masthead keeps logo and school identity together above
        # the examination-record panel.
        masthead = doc.toHtml()[:doc.toHtml().find('TEST TITLE')]
        self.assertIn('school-logo', masthead)
        self.assertIn('اردو اسکول', masthead)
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
        layout = doc.documentLayout()
        rects = [layout.blockBoundingRect(doc.find(label).block())
                 for label in ['A. Red', 'B. Blue', 'C. Green', 'D. Amber',
                               'F. A longer', 'G. Other']]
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
        self.assertIn('src="equation0"', doc.toHtml())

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
            self.assertIn('Example Academy', page)
            self.assertIn('Final Assessment', page)
            self.assertIn(f'Page {i} of {len(pages)}', page)
        for i in range(18): self.assertEqual(text.count(f'UniqueQuestion{i:02d}'), 1)
