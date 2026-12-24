import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QBuffer, QIODevice, Qt, QPoint, QUrl, QMimeData
from PySide6.QtGui import QImage, QColor, QDragEnterEvent, QDropEvent
from PySide6.QtTest import QTest
import base64
import json
from paperify.storage import Library
import paperify.app as main

app = QApplication.instance() or QApplication([])

class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.library = Library(Path(self.tmp.name) / 'library.sqlite3')
        self.patch = patch.object(main, 'Library', return_value=self.library)
        self.library_factory = self.patch.start()
        self.window = main.App()

    def tearDown(self):
        self.window.close()
        self.patch.stop()
        self.tmp.cleanup()

    def test_question_workflow_and_preview(self):
        w = self.window
        w.exam['sections'].append({'name': 'Urdu', 'desc': '', 'marks_per_q': 1, 'attempt_count': 1, 'questions': []})
        w.rebuild()
        w.text.setPlainText('یہ کیا ہے؟')
        w.save_question()
        self.assertEqual(w.outline_summary.text(), '1 sections  ·  1 questions')
        self.assertEqual(w.exam['sections'][0]['questions'][0]['text'], 'یہ کیا ہے؟')
        w.tabs.setCurrentIndex(2)
        self.assertIn('یہ کیا ہے؟', w.preview.toPlainText())
        w.persist()
        self.assertEqual(self.library.load(w.exam_id)['sections'][0]['questions'][0]['text'], 'یہ کیا ہے؟')

    def test_new_question_regenerates_a_stale_paper_body(self):
        w = self.window
        w.exam['sections'].append({'name': 'A', 'questions': []})
        w.exam['paper_edits'] = {'with_answers': '<p>Stale preview</p>'}
        w.rebuild()
        w.text.setPlainText('This must appear in the paper')
        self.assertTrue(w.save_question())
        self.assertNotIn('with_answers', w.exam.get('paper_edits', {}))
        self.assertIn('This must appear in the paper', w.preview.toPlainText())

    def test_paper_detail_change_invalidates_stale_header_and_footer(self):
        w = self.window
        w.exam['paper_edits'] = {'header': '<p>Old header</p>', 'footer': '<p>Old footer</p>'}
        w.fields['test'].setText('Updated title')
        self.assertNotIn('header', w.exam['paper_edits'])
        self.assertNotIn('footer', w.exam['paper_edits'])

    def test_multi_column_clock_preset_is_reorderable_and_saved(self):
        w = self.window
        w.exam['sections'].append({'name': 'Time', 'questions': []})
        w.rebuild()
        w.kind.setCurrentText('Multi-column activity')
        w.activity_clock_preset()
        self.assertEqual(w.activity_columns.value(), 3)
        self.assertEqual(len(w.activity_items), 3)
        self.assertTrue(all(item['answer'] == 'Box' for item in w.activity_items))
        w.activity_items[0]['clock'] = '03:00'
        w.activity_items[1]['clock'] = '04:30'
        w.refresh_activity_canvas(); w.activity_canvas.show(); app.processEvents()
        cells = w.activity_canvas.cells()
        QTest.mousePress(w.activity_canvas, Qt.MouseButton.LeftButton, pos=cells[0].center().toPoint())
        QTest.mouseMove(w.activity_canvas, cells[2].center().toPoint())
        QTest.mouseRelease(w.activity_canvas, Qt.MouseButton.LeftButton, pos=cells[2].center().toPoint())
        self.assertEqual(w.activity_items[2]['clock'], '03:00')
        self.assertTrue(w.save_question())
        grid = w.exam['sections'][0]['questions'][0]['activity_grid']
        self.assertEqual(grid['columns'], 3)
        self.assertEqual(len(grid['items']), 3)
        self.assertIn('Time', w.preview.toPlainText())

    def test_paper_editor_preserves_rich_content_and_print_regions(self):
        from PySide6.QtGui import QTextCursor
        from paperify.document import export_pdf, make_document
        import shutil
        import subprocess

        w = self.window
        w.exam['sections'] = [{'name': 'Choices', 'questions': [
            {'type': 'MCQ', 'text': 'Original', 'options': ['Apple', 'Berry']},
            {'type': 'Clock', 'text': 'Tell time', 'clock': '03:00'}]}]
        w.rebuild()
        w.tabs.setCurrentIndex(2)
        editor = w.preview
        editor.setTextCursor(editor.document().find('Original'))
        editor.insertPlainText('Revised')
        editor.setTextCursor(editor.document().find('Apple'))
        editor.select_element()
        self.assertIn('Berry', editor.textCursor().selectedText())
        editor.cut()
        self.assertNotIn('Apple', editor.toPlainText())
        editor.moveCursor(QTextCursor.MoveOperation.End)
        editor.paste()
        self.assertGreater(editor.toPlainText().index('Apple'), editor.toPlainText().index('Tell time'))
        w.with_answers.setChecked(False)
        self.assertIn('Original', editor.toPlainText())
        w.with_answers.setChecked(True)
        self.assertIn('Revised', editor.toPlainText())
        w.paper_part.setCurrentIndex(w.paper_part.findData('footer'))
        editor.selectAll()
        editor.insertPlainText('Sheet {page} of {pages}')
        w.persist()
        saved = self.library.load(w.exam_id)
        doc = make_document(saved)
        self.assertIn('Revised', doc.toPlainText())
        self.assertIn('data:image/png;base64,', doc.toHtml())
        path = Path(self.tmp.name) / 'custom.pdf'
        export_pdf(saved, path)
        if shutil.which('pdftotext'):
            output = subprocess.check_output(['pdftotext', str(path), '-'], text=True)
            for expected in ('Revised', 'Apple', 'Sheet 1 of 1'):
                self.assertIn(expected, output)

    def test_paper_editor_accepts_a_direct_image_drop(self):
        from PySide6.QtCore import QByteArray, QPointF
        from paperify.paper_editor import PaperEditor

        editor = PaperEditor()
        editor.resize(500, 200)
        editor.setPlainText('Drop image here')
        image = QImage(80, 40, QImage.Format.Format_ARGB32)
        image.fill(QColor('blue'))
        mime = QMimeData()
        mime.setImageData(image)
        mime.setData(PaperEditor.IMAGE_MIME, QByteArray(json.dumps({
            'alt': 'Test image', 'width': 80, 'height': 40,
        }).encode()))
        event = QDropEvent(QPointF(10, 10), Qt.DropAction.CopyAction, mime,
                           Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        editor.dropEvent(event)
        self.assertIn('\ufffc', editor.toPlainText())
        editor.close()

    def test_paper_editor_resizes_an_image_from_its_canvas_handle(self):
        from paperify.paper_editor import PaperEditor

        editor = PaperEditor()
        editor.resize(500, 220)
        editor.show()
        image = QImage(100, 50, QImage.Format.Format_ARGB32)
        image.fill(QColor('blue'))
        editor.insert_image(image)
        app.processEvents()

        # Selecting an image reveals the frame, whose lower-right corner is a
        # direct manipulation handle rather than a separate edit control.
        QTest.mouseClick(editor.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(25, 20))
        app.processEvents()
        rect = editor._canvas_image_rect
        self.assertFalse(rect.isEmpty())
        before = editor._image_format(editor._canvas_image_cursor).width()
        handle = editor.resize_handle(rect).center().toPoint()
        QTest.mousePress(editor.viewport(), Qt.MouseButton.LeftButton, pos=handle)
        QTest.mouseMove(editor.viewport(), handle + QPoint(50, 25))
        QTest.mouseRelease(editor.viewport(), Qt.MouseButton.LeftButton, pos=handle + QPoint(50, 25))
        app.processEvents()
        self.assertGreater(editor._image_format(editor._canvas_image_cursor).width(), before)
        editor.close()

    def test_edit_selected_question(self):
        w = self.window
        w.exam['sections'].append({'name': 'A', 'questions': [{'type': 'Short/Long Question', 'text': 'Original'}]})
        w.rebuild()
        item = w.tree.topLevelItem(0).child(0)
        w.tree.setCurrentItem(item)
        w.edit_selected()
        self.assertEqual(w.tabs.currentIndex(), 1)
        w.text.setPlainText('Revised')
        w.save_question()
        self.assertEqual(w.exam['sections'][0]['questions'][0]['text'], 'Revised')

    def test_new_papers_enforce_fixed_school_branding(self):
        from paperify.document import FIXED_SCHOOL_NAME
        w = self.window
        self.assertIsNone(w.branding_button)
        self.assertTrue(w.fields['school'].isReadOnly())
        self.assertFalse(w.fields['school'].isEnabled())
        self.library.save_branding({'school': 'First school', 'school_logo': 'old-logo'})
        w.new_exam(); first_id = w.exam_id
        self.assertEqual(w.fields['school'].text(), FIXED_SCHOOL_NAME)
        self.assertEqual(w.exam['school'], FIXED_SCHOOL_NAME)
        self.assertEqual(w.exam.get('school_logo', ''), '')
        self.library.save_branding({'school': 'Second school', 'school_logo': 'new-logo'})
        w.new_exam()
        self.assertEqual(w.exam['school'], FIXED_SCHOOL_NAME)
        self.assertEqual(w.exam.get('school_logo', ''), '')
        self.assertEqual(self.library.load(first_id)['school'], FIXED_SCHOOL_NAME)

    def test_save_open_recent_and_restore_editable_paper(self):
        w = self.window
        w.fields['test'].setText('اردو Paper')
        w.exam['sections'].append({'name': 'A', 'questions': []}); w.rebuild()
        w.text.setPlainText('Original question')
        w.save_paper(); first_id = w.exam_id
        self.assertEqual(self.library.load(first_id)['sections'][0]['questions'][0]['text'], 'Original question')
        w.new_exam(); second_id = w.exam_id
        w.populate_recent()
        self.assertTrue(any('اردو Paper' in action.text() for action in w.recent_menu.actions()))
        w.open_recent(first_id)
        item = w.tree.topLevelItem(0).child(0); w.tree.setCurrentItem(item); w.edit_selected()
        w.text.setPlainText('Edited question'); w.save_paper()
        self.assertEqual(w.exam_id, first_id)
        self.assertEqual(len(self.library.list()), 2)
        w.close()
        self.library = Library(Path(self.tmp.name) / 'library.sqlite3')
        self.library_factory.return_value = self.library
        self.window = main.App()
        self.assertEqual(self.window.exam_id, first_id)
        self.assertEqual(self.window.exam['sections'][0]['questions'][0]['text'], 'Edited question')
        self.assertNotEqual(first_id, second_id)

    def test_drop_move_and_resize_image_in_question_editor(self):
        w = self.window
        w.exam['sections'].append({'name': 'A', 'questions': []})
        w.rebuild()
        w.tabs.setCurrentIndex(1)
        w.show()
        app.processEvents()
        canvas = w.draft_layout
        path = Path(self.tmp.name) / 'diagram.png'
        image = QImage(200, 120, QImage.Format.Format_RGB32)
        image.fill(QColor('red'))
        self.assertTrue(image.save(str(path)))
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(path))])
        point = canvas.paper_rect().center().toPoint()
        args = (Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        enter = QDragEnterEvent(point, *args)
        app.sendEvent(canvas, enter)
        self.assertTrue(enter.isAccepted())
        drop = QDropEvent(point, *args)
        app.sendEvent(canvas, drop)
        self.assertTrue(drop.isAccepted())
        rect = canvas.image_rect()
        self.assertLess((rect.topLeft() - point).manhattanLength(), 2)
        start = rect.center().toPoint()
        delta = QPoint(-24, -18)
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(canvas, start + delta)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=start + delta)
        moved = canvas.image_rect()
        self.assertLess((moved.topLeft() - rect.topLeft() - delta).manhattanLength(), 2)
        corner = moved.bottomRight().toPoint()
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=corner)
        QTest.mouseMove(canvas, corner + QPoint(12, 8))
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=corner + QPoint(12, 8))
        self.assertGreater(canvas.image_rect().width(), moved.width())
        placement = (canvas.x, canvas.y, canvas.width_ratio)
        self.assertTrue(w.save_question())
        q = w.exam['sections'][0]['questions'][0]
        self.assertEqual((q['image_x'], q['image_y'], q['image_width']), placement)
        w.tree.setCurrentItem(w.tree.topLevelItem(0).child(0))
        w.edit_selected()
        self.assertEqual((canvas.x, canvas.y, canvas.width_ratio), placement)
        w.clear_editor()

    def test_image_layout_drag_is_persisted(self):
        w = self.window
        image = QImage(100, 100, QImage.Format.Format_RGB32); image.fill(QColor('red'))
        buf = QBuffer(); buf.open(QIODevice.OpenModeFlag.WriteOnly); image.save(buf, 'PNG')
        q = {'type': 'Picture prompt', 'text': 'Picture', 'image': base64.b64encode(bytes(buf.data())).decode()}
        w.exam['sections'].append({'name': 'A', 'questions': [q]})
        w.rebuild(); w.tabs.setCurrentIndex(2); w.show(); app.processEvents()
        rect = w.image_layout.image_rect(); start = rect.center().toPoint()
        QTest.mousePress(w.image_layout, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(w.image_layout, start + QPoint(50, 0))
        QTest.mouseRelease(w.image_layout, Qt.MouseButton.LeftButton, pos=start + QPoint(50, 0))
        self.assertGreater(q['image_x'], 0)
        w.persist()
        saved = self.library.load(w.exam_id)['sections'][0]['questions'][0]
        self.assertAlmostEqual(saved['image_x'], q['image_x'])
        self.assertAlmostEqual(w.tree.topLevelItem(0).child(0).data(0, Qt.ItemDataRole.UserRole)['image_x'], q['image_x'])

    def test_equation_only_question_round_trip_and_export(self):
        from paperify.equations import EquationDialog
        from paperify.document import export_pdf
        w = self.window
        w.exam['sections'].append({'name': 'Algebra', 'questions': []})
        w.rebuild()
        source = r'\frac{x^{2}+1}{\sqrt{9}}=3'
        dialog = EquationDialog(w, source)
        self.assertEqual(dialog.latex, source)
        w.set_equation(dialog.latex)
        self.assertTrue(w.save_question())
        w.persist()
        exam = self.library.load(w.exam_id)
        self.assertEqual(exam['sections'][0]['questions'][0]['equation'], source)
        w.tree.setCurrentItem(w.tree.topLevelItem(0).child(0))
        w.edit_selected()
        self.assertEqual(w.equation, source)
        w.clear_editor()
        path = Path(self.tmp.name) / 'algebra.pdf'
        export_pdf(exam, path, False)
        self.assertTrue(path.read_bytes().startswith(b'%PDF'))

    def test_equation_is_saved_and_printed_inline_with_question_text(self):
        from paperify.document import make_document
        from PySide6.QtGui import QTextCursor

        w = self.window
        w.exam['sections'].append({'name': 'Algebra', 'questions': []})
        w.rebuild()
        w.text.setPlainText('Solve ')
        w.text.moveCursor(QTextCursor.MoveOperation.End)
        formula = QImage(90, 30, QImage.Format.Format_ARGB32)
        formula.fill(QColor('black'))
        w.text.insert_equation(r'x^2 + 1 = 10', formula)
        w.text.insertPlainText(' for x.')

        self.assertTrue(w.save_question())
        question = w.exam['sections'][0]['questions'][0]
        self.assertIn('Equation: x^2 + 1 = 10', question['text_html'])
        self.assertIn('Solve', question['text'])
        self.assertIn('for x.', question['text'])
        rendered = make_document(w.exam)
        self.assertIn('Solve', rendered.toPlainText())
        self.assertIn('for x.', rendered.toPlainText())
        self.assertIn('data:image/png;base64,', rendered.toHtml())

    def test_app_icon_and_self_check(self):
        self.assertFalse(main._load_app_icon().isNull())
        self.assertEqual(main._self_check(), 0)

    def test_bold_italic_underline_shortcuts_and_toolbar_in_question_and_paper_editor(self):
        from PySide6.QtGui import QFont, QTextCursor
        from paperify.document import make_document

        w = self.window
        w.exam['sections'].append({'name': 'Formatting', 'questions': []})
        w.rebuild()
        w.tabs.setCurrentIndex(1)
        w.show()
        app.processEvents()

        w.text.setFocus()
        w.text.setPlainText('bold italic underline')
        app.processEvents()

        # Bold via Ctrl+B shortcut
        cursor = w.text.textCursor()
        cursor.setPosition(0)
        cursor.setPosition(4, QTextCursor.MoveMode.KeepAnchor)
        w.text.setTextCursor(cursor)
        QTest.keyClick(w.text, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)

        # Italic via Ctrl+I shortcut
        cursor.setPosition(5)
        cursor.setPosition(11, QTextCursor.MoveMode.KeepAnchor)
        w.text.setTextCursor(cursor)
        QTest.keyClick(w.text, Qt.Key.Key_I, Qt.KeyboardModifier.ControlModifier)

        # Underline via toolbar button (clicking button must keep editor focus & apply underline)
        cursor.setPosition(12)
        cursor.setPosition(21, QTextCursor.MoveMode.KeepAnchor)
        w.text.setTextCursor(cursor)
        w.q_underline_btn.click()
        app.processEvents()

        self.assertTrue(w.save_question())
        doc = make_document(w.exam)

        def fmt_for(word):
            found = doc.find(word)
            self.assertFalse(found.isNull(), f'{word} not found in rendered doc')
            return found.charFormat()

        self.assertGreaterEqual(fmt_for('bold').fontWeight(), QFont.Weight.Bold)
        self.assertTrue(fmt_for('italic').fontItalic())
        self.assertTrue(fmt_for('underline').fontUnderline())

        # Paper editor Underline button also toggles underline cleanly
        w.tabs.setCurrentIndex(2)
        app.processEvents()
        found = w.preview.document().find('bold')
        self.assertFalse(found.isNull())
        w.preview.setTextCursor(found)
        w.p_underline_btn.click()
        self.assertTrue(w.preview.textCursor().charFormat().fontUnderline())

    def test_words_sentences_ui_round_trip(self):
        w = self.window
        w.exam['sections'].append({'name': 'Vocabulary', 'questions': []})
        w.rebuild()
        w.tabs.setCurrentIndex(1)
        w.kind.setCurrentText('Words / Sentences')
        w.text.setPlainText('Make sentences using each word:')
        w.words_input.setPlainText('honest\nbrave\ngarden\nschool')
        w.words_layout.setCurrentIndex(1)  # Compact word columns
        w.words_columns.setValue(4)
        w.words_numbered.setChecked(True)

        self.assertTrue(w.save_question())
        q = w.exam['sections'][0]['questions'][0]
        self.assertEqual(q['type'], 'Words / Sentences')
        self.assertEqual(q['words'], ['honest', 'brave', 'garden', 'school'])
        self.assertEqual(q['words_layout'], 'columns')
        self.assertEqual(q['words_columns'], 4)

        w.tabs.setCurrentIndex(2)
        for word in ('honest', 'brave', 'garden', 'school'):
            self.assertIn(word, w.preview.toPlainText())

        # Reload into editor, switch to word_lines + Four-line English, and re-save
        w.tree.setCurrentItem(w.tree.topLevelItem(0).child(0))
        w.edit_selected()
        self.assertEqual(w.kind.currentText(), 'Words / Sentences')
        self.assertEqual(w.words_layout.currentIndex(), 1)
        self.assertEqual(w.words_columns.value(), 4)
        w.words_layout.setCurrentIndex(0)
        w.words_line_style.setCurrentText('Four-line English')
        w.words_lines_per_word.setValue(3)
        self.assertTrue(w.save_question())
        updated = w.exam['sections'][0]['questions'][0]
        self.assertEqual(updated['words_layout'], 'word_lines')
        self.assertEqual(updated['words_line_style'], 'Four-line English')
        self.assertEqual(updated['words_lines_per_word'], 3)

    def test_comprehension_passage_ui_round_trip(self):
        from PySide6.QtGui import QTextCursor

        w = self.window
        w.exam['sections'].append({'name': 'Reading', 'questions': []})
        w.rebuild()
        w.tabs.setCurrentIndex(1)
        w.show()
        app.processEvents()

        w.kind.setCurrentText('Comprehension passage')
        w.text.setPlainText('Read the passage carefully.')
        w.comp_passage.setFocus()
        w.comp_passage.setPlainText('Amina visited the quiet library.')
        cursor = w.comp_passage.textCursor()
        cursor.setPosition(18)
        cursor.setPosition(23, QTextCursor.MoveMode.KeepAnchor)
        w.comp_passage.setTextCursor(cursor)
        w.q_bold_btn.click()

        # First sub-question (created by default or via add)
        w.comp_list.setCurrentRow(0)
        w.comp_q_text.setPlainText('Where did Amina go?')
        w.comp_q_answer_style.setCurrentText('Lines')
        w.comp_q_answer_lines.setValue(2)

        # Second sub-question with MCQ options
        w.add_comp_question()
        w.comp_q_text.setPlainText('How was the library?')
        w.comp_q_options.setPlainText('Quiet\nNoisy\nClosed')
        w.comp_q_answer_style.setCurrentText('None')

        self.assertTrue(w.save_question())
        q = w.exam['sections'][0]['questions'][0]
        self.assertEqual(q['type'], 'Comprehension passage')
        self.assertIn('Amina visited', q['passage'])
        self.assertIn('font-weight:700', q['passage_html'])
        self.assertEqual(len(q['subquestions']), 2)
        self.assertEqual(q['subquestions'][0]['answer_style'], 'Lines')
        self.assertEqual(q['subquestions'][1]['options'], ['Quiet', 'Noisy', 'Closed'])

        w.tabs.setCurrentIndex(2)
        plain = w.preview.toPlainText()
        preview_html = w.preview.toHtml()
        for expected in ('Amina visited', '(a) Where did Amina go?', '(b) How was the library?', 'Quiet', 'Noisy', 'Closed'):
            self.assertIn(expected, plain)
        for letter in ('A', 'B', 'C'):
            self.assertIn(f'alt="{letter}"', preview_html)

        # Reload into editor and confirm sub-questions & passage restore
        w.tree.setCurrentItem(w.tree.topLevelItem(0).child(0))
        w.edit_selected()
        self.assertEqual(w.kind.currentText(), 'Comprehension passage')
        self.assertEqual(w.comp_list.count(), 2)
        w.comp_list.setCurrentRow(1)
        self.assertEqual(w.comp_q_text.toPlainText(), 'How was the library?')
        self.assertEqual(w.comp_q_options.toPlainText().splitlines(), ['Quiet', 'Noisy', 'Closed'])
        w.clear_editor()

    def test_nested_sections_subsections_reparenting_dnd_and_persistence(self):
        w = self.window
        # Build Subject -> Section -> Subsection hierarchy
        w.exam['sections'] = [
            {
                'name': 'Subject I: Science',
                'is_subject': True,
                'desc': 'Attempt all sections.',
                'marks_per_q': 0,
                'attempt_count': 0,
                'questions': [],
                'sections': [
                    {
                        'name': 'Section A — Physics',
                        'desc': '',
                        'marks_per_q': 2,
                        'attempt_count': 1,
                        'questions': [],
                        'sections': [],
                    }
                ],
            },
            {
                'name': 'Subject II: Mathematics',
                'is_subject': True,
                'page_break': True,
                'desc': '',
                'marks_per_q': 0,
                'attempt_count': 0,
                'questions': [],
                'sections': [],
            },
        ]
        w.rebuild()
        self.assertEqual(w.outline_summary.text(), '3 sections  ·  0 questions')

        # Add a 3rd-level subsection under Section A — Physics via add_subsection()
        physics_item = w.tree.topLevelItem(0).child(0)
        w.tree.setCurrentItem(physics_item)

        def fake_exec(dialog):
            dialog.name.setText('Part 1 — Motion')
            dialog.desc.setText('Define clearly.')
            dialog.marks.setValue(3)
            dialog.count.setValue(1)
            return main.QDialog.DialogCode.Accepted

        with patch.object(main.SectionDialog, 'exec', fake_exec):
            w.add_subsection()

        self.assertEqual(len(w.exam['sections'][0]['sections'][0]['sections']), 1)
        part1 = w.exam['sections'][0]['sections'][0]['sections'][0]
        self.assertEqual(part1['name'], 'Part 1 — Motion')
        self.assertEqual(w.outline_summary.text(), '4 sections  ·  0 questions')

        # Save a question with an image into the 3rd-level subsection
        image = QImage(80, 80, QImage.Format.Format_RGB32)
        image.fill(QColor('green'))
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buf, 'PNG')
        w.text.setPlainText('State Newton’s first law of motion.')
        w.image = base64.b64encode(bytes(buf.data())).decode()
        self.assertTrue(w.save_question())
        self.assertEqual(len(part1['questions']), 1)
        self.assertEqual(w.outline_summary.text(), '4 sections  ·  1 questions')

        # Image layout drag on a nested question updates and persists its coordinates
        w.tabs.setCurrentIndex(2)
        w.show()
        app.processEvents()
        self.assertIn('Subject I: Science', w.preview.toPlainText())
        self.assertIn('Part 1 — Motion', w.preview.toPlainText())
        self.assertIn('Newton’s first law', w.preview.toPlainText())
        rect = w.image_layout.image_rect()
        start = rect.center().toPoint()
        QTest.mousePress(w.image_layout, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(w.image_layout, start + QPoint(40, 0))
        QTest.mouseRelease(w.image_layout, Qt.MouseButton.LeftButton, pos=start + QPoint(40, 0))
        self.assertGreater(part1['questions'][0]['image_x'], 0)

        # Reparent 'Part 1 — Motion' from Physics into Subject II: Mathematics via edit_section()
        part1_item = w.tree.topLevelItem(0).child(0).child(0)
        w.tree.setCurrentItem(part1_item)

        def reparent_exec(dialog):
            # Pick Subject II: Mathematics as the new parent
            for idx in range(dialog.parent_combo.count()):
                if 'Subject II: Mathematics' in dialog.parent_combo.itemText(idx):
                    dialog.parent_combo.setCurrentIndex(idx)
                    break
            return main.QDialog.DialogCode.Accepted

        with patch.object(main.SectionDialog, 'exec', reparent_exec):
            w.edit_section()

        self.assertEqual(len(w.exam['sections'][0]['sections'][0]['sections']), 0)
        self.assertEqual(len(w.exam['sections'][1]['sections']), 1)
        self.assertEqual(w.exam['sections'][1]['sections'][0]['name'], 'Part 1 — Motion')
        self.assertEqual(len(w.exam['sections'][1]['sections'][0]['questions']), 1)

        # Simulate drag-and-drop nesting via tree_moved(): move Section A — Physics under Subject II
        sec_a_item = w.tree.topLevelItem(0).takeChild(0)
        w.tree.topLevelItem(1).addChild(sec_a_item)
        w.tree_moved()
        self.assertEqual(len(w.exam['sections'][0].get('sections', [])), 0)
        self.assertEqual([s['name'] for s in w.exam['sections'][1]['sections']], ['Part 1 — Motion', 'Section A — Physics'])

        # Persist to SQLite and verify clean round-trip on fresh App launch
        w.persist()
        saved_id = w.exam_id
        w.close()
        self.library = Library(Path(self.tmp.name) / 'library.sqlite3')
        self.library_factory.return_value = self.library
        self.window = main.App()
        self.assertEqual(self.window.exam_id, saved_id)
        math_sec = self.window.exam['sections'][1]
        self.assertTrue(math_sec['is_subject'])
        self.assertTrue(math_sec['page_break'])
        self.assertEqual(math_sec['sections'][0]['name'], 'Part 1 — Motion')
        self.assertEqual(math_sec['sections'][0]['questions'][0]['text'], 'State Newton’s first law of motion.')

    def test_android_mode_locks_branding_and_uses_mobile_tabs(self):
        from paperify.document import FIXED_SCHOOL_NAME
        from paperify.equations import EquationDialog

        # Pre-seed custom branding in library to prove Android mode ignores it
        self.library.save_branding({'school': 'Custom School', 'school_logo': 'ZmFrZQ=='})

        with patch.dict(os.environ, {'PAPERIFY_ANDROID': '1'}):
            mobile_lib = Library(Path(self.tmp.name) / 'mobile.sqlite3')
            mobile_lib.save_branding({'school': 'Custom School', 'school_logo': 'ZmFrZQ=='})
            with patch.object(main, 'Library', return_value=mobile_lib):
                mw = main.App()
            try:
                # 4-tab mobile layout: 0=Details, 1=Question, 2=Paper, 3=Outline
                self.assertEqual(mw.tabs.count(), 4)
                self.assertIsNotNone(mw.navigation.button(3))
                mw.navigation.button(3).click()
                self.assertEqual(mw.tabs.currentIndex(), 3)
                mw.navigation.button(0).click()
                self.assertEqual(mw.tabs.currentIndex(), 0)

                # Branding is strictly fixed and unalterable
                self.assertIsNone(mw.branding_button)
                self.assertTrue(mw.fields['school'].isReadOnly())
                self.assertFalse(mw.fields['school'].isEnabled())
                self.assertEqual(mw.fields['school'].text(), FIXED_SCHOOL_NAME)
                self.assertEqual(mw.exam['school'], FIXED_SCHOOL_NAME)
                self.assertEqual(mw.exam.get('school_logo', ''), '')

                # Running header option is hidden when branding is locked
                parts = [mw.paper_part.itemData(i) for i in range(mw.paper_part.count())]
                self.assertEqual(parts, ['body', 'footer'])

                # edit_branding() must never open dialog
                with patch.object(main.SchoolBrandingDialog, 'exec') as mock_exec:
                    mw.edit_branding()
                    mock_exec.assert_not_called()

                # Importing an exam with another school name still enforces DAR-E-ARQAM SCHOOLS
                csv_path = Path(self.tmp.name) / 'other_school.csv'
                csv_path.write_text(
                    'META,Unauthorized Academy,Quiz 1,Grade 5,Math,30m,10\n'
                    'SEC,Part A,Solve all,5,2\n'
                    'Q,Short/Long Question,What is 2+2?\n',
                    encoding='utf-8',
                )
                with patch.object(main.QFileDialog, 'getOpenFileName', return_value=(str(csv_path), 'CSV files (*.csv)')):
                    mw.import_old()
                self.assertEqual(mw.exam['school'], FIXED_SCHOOL_NAME)
                self.assertEqual(mw.fields['school'].text(), FIXED_SCHOOL_NAME)
                self.assertEqual(mw.exam['test'], 'Quiz 1')

                # Paper editor preview displays DAR-E-ARQAM branding
                mw.tabs.setCurrentIndex(2)
                self.assertIn('DAR-E-ARQAM', mw.preview.toPlainText())
                self.assertNotIn('Unauthorized Academy', mw.preview.toPlainText())

                # EquationDialog works cleanly on Android without QWebEngineView
                with patch('paperify.equations.QWebEngineView', None):
                    dlg = EquationDialog(mw, r'\frac{3}{4}')
                    try:
                        dlg.save()
                        self.assertEqual(dlg.latex, r'\frac{3}{4}')
                        self.assertFalse(dlg.rendered_image.isNull())
                    finally:
                        dlg.close()
            finally:
                mw.close()

    def test_inline_equations_in_mcq_options_and_matching_survive_save_edit_and_preview(self):
        w = self.window
        w.exam['sections'] = [{'name': 'Math', 'questions': []}]
        w.rebuild()
        w.kind.setCurrentText('Multiple choice')
        w.text.setPlainText('Which fraction equals one half?')

        # Insert equation-only and mixed-text equations directly inside MCQ options
        w._active_q_editor = w.extra
        w.extra.insert_equation(r'\frac{1}{2}')
        w.extra.insertPlainText('\nValue: ')
        w.extra.insert_equation(r'\frac{3}{4}')
        w.extra.insertPlainText('\n')
        w.extra.insertPlainText(r'$\sqrt{4}$')
        w.extra.insertPlainText('\nNone of these')

        self.assertTrue(w.save_question())
        saved = w.exam['sections'][0]['questions'][0]
        self.assertEqual(len(saved['options']), 4)
        self.assertEqual(len(saved['options_html']), 4)
        self.assertIn('<img', saved['options_html'][0].lower())
        self.assertIn('<img', saved['options_html'][1].lower())
        self.assertIn(r'$\frac{1}{2}$', saved['options'][0])

        # Preview must preserve all 3 rendered equations AND all 4 option labels
        w.tabs.setCurrentIndex(2)
        preview_html = w.preview.toHtml()
        self.assertIn(r'Equation: \frac{1}{2}', preview_html)
        self.assertIn(r'Equation: \frac{3}{4}', preview_html)
        self.assertIn(r'Equation: \sqrt{4}', preview_html)
        for letter in ('A', 'B', 'C', 'D'):
            self.assertIn(f'alt="{letter}"', preview_html)
        for label in ('Value:', 'None of these'):
            self.assertIn(label, w.preview.toPlainText())

        # Reopening the saved MCQ for editing must restore inline equation images in self.extra
        q_item = w.tree.topLevelItem(0).child(0)
        w.tree.setCurrentItem(q_item)
        w.edit_selected()
        reloaded_html = w.extra.toHtml()
        self.assertIn(r'Equation: \frac{1}{2}', reloaded_html)
        self.assertIn(r'Equation: \frac{3}{4}', reloaded_html)
        self.assertIn('Value:', w.extra.toPlainText())
        self.assertIn('None of these', w.extra.toPlainText())

        # Re-saving after edit must keep every inline equation intact
        self.assertTrue(w.save_question())
        resaved = w.exam['sections'][0]['questions'][0]
        self.assertEqual(len(resaved['options']), 4)
        self.assertIn('<img', resaved['options_html'][0].lower())
        self.assertIn('<img', resaved['options_html'][1].lower())
        self.assertIn(r'$\sqrt{4}$', resaved['options'][2])

    def test_android_touch_scrolling_responsive_width_and_paper_edit_toggle(self):
        from PySide6.QtGui import QPointingDevice
        from PySide6.QtWidgets import QScroller

        with patch.dict(os.environ, {'PAPERIFY_ANDROID': '1'}):
            mobile_lib = Library(Path(self.tmp.name) / 'mobile_ux.sqlite3')
            with patch.object(main, 'Library', return_value=mobile_lib):
                mw = main.App()
            try:
                mw.resize(360, 640)
                mw.show()
                QTest.qWait(20)

                # All mobile scroll containers have kinetic QScroller attached
                for target in (mw.details_scroll.viewport(), mw.editor_scroll.viewport(), mw.tree.viewport(), mw.preview.viewport()):
                    self.assertTrue(QScroller.hasScroller(target))

                # Window fits a 360px phone viewport without forcing wider minimum width
                self.assertLessEqual(mw.minimumSizeHint().width(), 360)

                # Details tab scrolls smoothly via touch swipe
                dev = QTest.createTouchDevice(QPointingDevice.DeviceType.TouchScreen)
                mw.tabs.setCurrentIndex(0)
                QTest.qWait(20)
                wh = mw.windowHandle()
                self.assertGreater(mw.details_scroll.verticalScrollBar().maximum(), 0)
                QTest.touchEvent(wh, dev).press(0, QPoint(180, 460))
                QTest.qWait(16)
                for y in range(430, 120, -30):
                    QTest.touchEvent(wh, dev).move(0, QPoint(180, y))
                    QTest.qWait(16)
                QTest.touchEvent(wh, dev).release(0, QPoint(180, 120))
                QTest.qWait(40)
                self.assertGreater(mw.details_scroll.verticalScrollBar().value(), 0)

                # Question editor hides empty draft_layout canvas and auto-grows editors without nested scrollbars
                mw.tabs.setCurrentIndex(1)
                mw.kind.setCurrentText('Multiple choice')
                QTest.qWait(20)
                self.assertFalse(mw.draft_layout.isVisible())
                self.assertEqual(mw.text.verticalScrollBarPolicy(), Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                initial_h = mw.extra.height()
                mw.extra.setPlainText('\n'.join(f'Option {i}' for i in range(12)))
                QTest.qWait(20)
                self.assertGreater(mw.extra.height(), initial_h)
                mw.clear_editor()

                # Paper tab defaults to touch-scroll read-only mode; Edit toggle unlocks direct editing
                mw.tabs.setCurrentIndex(2)
                QTest.qWait(20)
                self.assertTrue(mw.preview.isReadOnly())
                self.assertFalse(mw.preview_toolbar_widget.isVisible())
                mw.mobile_edit_paper_btn.click()
                QTest.qWait(20)
                self.assertFalse(mw.preview.isReadOnly())
                self.assertTrue(mw.preview_toolbar_widget.isVisible())
                mw.mobile_edit_paper_btn.click()
                QTest.qWait(20)
                self.assertTrue(mw.preview.isReadOnly())
                self.assertFalse(mw.preview_toolbar_widget.isVisible())

                # SectionDialog does not enforce desktop 420px minimum width on phones
                sec_dlg = main.SectionDialog(mw)
                try:
                    self.assertLessEqual(sec_dlg.minimumWidth(), 360)
                finally:
                    sec_dlg.close()
            finally:
                mw.close()

    def test_table_question_editor_round_trip_and_preview(self):
        w = self.window
        w.exam['sections'] = [{'name': 'Data Section', 'questions': []}]
        w.rebuild()
        w.kind.setCurrentText('Table')
        w.text.setPlainText('Fill in the table:')
        te = w.table_editor

        # Add a row and a column
        self.assertEqual(te.table.rowCount(), 3)
        self.assertEqual(te.table.columnCount(), 3)
        te.add_row_btn.click()
        te.add_col_btn.click()
        self.assertEqual(te.table.rowCount(), 4)
        self.assertEqual(te.table.columnCount(), 4)

        # Edit cell via quick cell editor bar
        te.table.setCurrentCell(0, 0)
        te.cell_input.setText('Property')
        te.table.setCurrentCell(0, 1)
        te.cell_input.setText('Formula')
        te.table.setCurrentCell(1, 0)
        te.cell_input.setText('Energy')
        te.table.setCurrentCell(1, 1)
        te.cell_input.setText(r'$E = mc^2$')

        # Resize column width & row height and toggle styles
        te.table.setCurrentCell(1, 1)
        te.col_width_spin.setValue(40)
        te.row_height_spin.setValue(62)
        te.header_col_cb.setChecked(True)
        te.zebra_cb.setChecked(True)
        te.align_btns['center'].click()
        te.borders_combo.setCurrentIndex(te.borders_combo.findData('horizontal'))
        te.caption_input.setText('Physics Table')

        self.assertTrue(w.save_question())
        saved = w.exam['sections'][0]['questions'][0]
        self.assertEqual(saved['type'], 'Table')
        tdata = saved['table_data']
        self.assertEqual(tdata['rows'], 4)
        self.assertEqual(tdata['cols'], 4)
        self.assertEqual(tdata['cells'][0][0]['text'], 'Property')
        self.assertEqual(tdata['cells'][1][1]['text'], r'$E = mc^2$')
        self.assertEqual(tdata['row_heights'][1], 62)
        self.assertEqual(round(tdata['col_widths'][1]), 40)
        self.assertEqual(tdata['align'][1], 'center')
        self.assertEqual(tdata['borders'], 'horizontal')
        self.assertTrue(tdata['header_col'])
        self.assertTrue(tdata['zebra'])
        self.assertEqual(tdata['caption'], 'Physics Table')

        # Preview contains rendered table and equation
        w.tabs.setCurrentIndex(2)
        w.load_paper_part()
        preview_plain = w.preview.toPlainText()
        for expected in ('Fill in the table:', 'Property', 'Energy', 'Physics Table'):
            self.assertIn(expected, preview_plain)
        self.assertIn('Equation: E = mc^2', w.preview.toHtml())

        # Re-open saved question for editing
        w.tabs.setCurrentIndex(1)
        sec_item = w.tree.topLevelItem(0)
        q_item = sec_item.child(0)
        w.tree.setCurrentItem(q_item)
        w.select_item(q_item, 0)
        self.assertEqual(w.kind.currentText(), 'Table')
        self.assertEqual(w.table_editor.table.rowCount(), 4)
        self.assertEqual(w.table_editor.table.columnCount(), 4)
        self.assertEqual(w.table_editor.table.item(1, 0).text(), 'Energy')
        self.assertEqual(w.table_editor.caption_input.text(), 'Physics Table')
        w.clear_editor()

    def test_android_mobile_export_dialog_and_table_responsive_width(self):
        from paperify.mobile import MobileExportDialog

        with patch.dict(os.environ, {'PAPERIFY_ANDROID': '1'}):
            mobile_lib = Library(Path(self.tmp.name) / 'mobile_export.sqlite3')
            with patch.object(main, 'Library', return_value=mobile_lib):
                mw = main.App()
            try:
                mw.resize(360, 640)
                mw.show()
                QTest.qWait(20)
                mw.exam['sections'] = [{'name': 'Section A', 'questions': []}]
                mw.rebuild()
                mw.kind.setCurrentText('Table')
                QTest.qWait(20)
                self.assertLessEqual(mw.minimumSizeHint().width(), 360)
                mw.table_editor.table.setCurrentCell(0, 0)
                mw.table_editor.cell_input.setText('Item')
                self.assertTrue(mw.save_question())

                # Export on Android uses MobileExportDialog, never QFileDialog.getSaveFileName
                target_pdf = Path(self.tmp.name) / 'android_safe_export.pdf'
                with patch('PySide6.QtWidgets.QFileDialog.getSaveFileName') as mock_dialog:
                    dlg = MobileExportDialog(mw, mw.exam, include_answers=True)
                    try:
                        self.assertLessEqual(dlg.minimumWidth(), 360)
                        dlg.show()
                        dlg.run_export(target_path=target_pdf)
                        QTest.qWait(10)
                        self.assertTrue(target_pdf.is_file())
                        self.assertTrue(target_pdf.read_bytes().startswith(b'%PDF'))
                        self.assertIn('Saved successfully', dlg.status_label.text())
                        self.assertTrue(dlg.open_btn.isVisible())
                        self.assertTrue(dlg.copy_path_btn.isVisible())
                        self.assertTrue(dlg.save_as_btn.isVisible())
                        # Clicking Save PDF emits clicked(bool); must not pass bool as target_path
                        dlg.export_dir = Path(self.tmp.name) / 'btn_exports'
                        dlg.export_dir.mkdir(exist_ok=True)
                        dlg.name_input.setText('clicked_export.pdf')
                        dlg.export_btn.click()
                        QTest.qWait(10)
                        clicked_pdf = dlg.export_dir / 'clicked_export.pdf'
                        self.assertTrue(clicked_pdf.is_file())
                        self.assertTrue(clicked_pdf.read_bytes().startswith(b'%PDF'))
                        self.assertIn('Saved successfully', dlg.status_label.text())
                        mock_dialog.assert_not_called()
                    finally:
                        dlg.close()

                # Also verify mw.export() delegates to MobileExportDialog and never opens QFileDialog
                with patch('PySide6.QtWidgets.QFileDialog.getSaveFileName') as mock_dialog, \
                     patch.object(main, 'MobileExportDialog') as mock_dlg_cls:
                    mock_dlg_cls.return_value.exec.return_value = 1
                    mock_dlg_cls.return_value.answers_check.isChecked.return_value = True
                    mw.export()
                    mock_dlg_cls.assert_called_once()
                    mock_dlg_cls.return_value.exec.assert_called_once()
                    mock_dialog.assert_not_called()
            finally:
                mw.close()




