import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('QT_QUICK_BACKEND', 'software')

import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QEventLoop, QSize, QTimer, QUrl, qInstallMessageHandler
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication

from paperify.mobile_backend import PaperifyBackend, PaperifyImageProvider, TYPES
from paperify.storage import Library, export_exam_json, import_exam_json

app = QApplication.instance() or QApplication([])


class MobileQmlTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lib = Library(Path(self.tmp.name) / 'mobile.sqlite3')
        self.backend = PaperifyBackend(library=self.lib, locked_branding=True)

    def tearDown(self):
        self.lib.db.close()
        self.tmp.cleanup()

    def test_qml_and_mobile_backend_have_zero_em_dashes(self):
        qml_dir = Path(__file__).resolve().parents[1] / 'paperify' / 'qml'
        files = sorted(qml_dir.glob('*.qml'))
        self.assertGreaterEqual(len(files), 14)
        for path in files:
            text = path.read_text(encoding='utf-8')
            self.assertNotIn('\u2014', text, f'Em dash found in {path.name}')
        for py_name in ('mobile_backend.py', 'mobile_qml.py'):
            py_path = qml_dir.parent / py_name
            self.assertNotIn('\u2014', py_path.read_text(encoding='utf-8'), f'Em dash found in {py_name}')

    def test_locked_branding_and_sections_crud(self):
        b = self.backend
        self.assertTrue(b.lockedBranding)
        self.assertEqual(b.exam['school'], b.fixedSchoolName)
        # school_logo must be JSON-serializable string, never a QImage
        self.assertIsInstance(b.exam.get('school_logo', ''), str)
        b.setPaperField('school', 'Should Not Change')
        self.assertEqual(b.exam['school'], b.fixedSchoolName)
        b.setPaperField('test', 'Mobile Exam')
        self.assertEqual(b.examTitle, 'Mobile Exam')

        p0 = b.addSection({'name': 'Section A', 'marks_per_q': 2, 'attempt_count': 0})
        self.assertEqual(p0, '0')
        p_sub = b.addSection({'parentPath': p0, 'name': 'Part I', 'marks_per_q': 1})
        self.assertEqual(p_sub, '0.0')
        b.addSection({'name': 'Section B', 'marks_per_q': 5})
        self.assertEqual(b.totalSections, 3)

        b.moveSection('1', -1)
        self.assertEqual(b.exam['sections'][0]['name'], 'Section B')
        b.updateSection('0', {'name': 'Section B Renamed', 'marks_per_q': 4, 'is_subject': True})
        self.assertEqual(b.exam['sections'][0]['name'], 'Section B Renamed')
        b.deleteSection('0')
        self.assertEqual(b.totalSections, 2)

    def test_all_14_question_types_round_trip_and_helpers(self):
        b = self.backend
        sec = b.addSection({'name': 'All Types', 'marks_per_q': 2})

        # 1. Short/Long
        b.newQuestion(sec)
        b.setDraftField('type', 'Short/Long Question')
        b.setDraftField('text', 'Define gravity.')
        b.setDraftField('answer_style', 'Lines')
        b.setDraftField('answer_lines', 4)
        self.assertTrue(b.saveDraftQuestion())

        # 2. Multiple choice (text + shuffle)
        b.newQuestion(sec)
        b.setDraftField('type', 'Multiple choice')
        b.setDraftField('text', 'Capital of Pakistan?')
        b.setDraftField('options', ['Lahore', 'Islamabad', 'Karachi', 'Quetta'])
        b.setDraftField('mcq_columns', 2)
        b.setDraftField('answer_key', 'B')
        self.assertTrue(b.saveDraftQuestion())

        # 3. Multiple choice (picture)
        b.newQuestion(sec)
        b.setDraftField('type', 'Multiple choice')
        b.setDraftField('mcq_mode', 'picture')
        b.setDraftField('picture_options', [{'image': '', 'label': 'Cat'}, {'image': '', 'label': 'Dog'}])
        self.assertTrue(b.saveDraftQuestion())

        # 4. Match Columns
        b.newQuestion(sec)
        b.setDraftField('type', 'Match Columns')
        b.setDraftField('col_a_title', 'A')
        b.setDraftField('col_b_title', 'B')
        b.setMatchPair(0, 'a', 'Sun')
        b.setMatchPair(0, 'b', 'Day')
        b.setMatchPair(1, 'a', 'Moon')
        b.setMatchPair(1, 'b', 'Night')
        b.shuffleMatchColumnB()
        self.assertTrue(b.saveDraftQuestion())

        # 5. Fill in the blanks + word bank
        b.newQuestion(sec)
        b.setDraftField('type', 'Fill in the blanks')
        b.addWordBankEntry('east, west, north')
        b.setDraftField('blank_items', ['The sun rises in the ___.'])
        self.assertTrue(b.saveDraftQuestion())

        # 6. True / False with Urdu auto-label
        b.newQuestion(sec)
        b.setDraftField('type', 'True / False')
        b.setDraftField('tf_items', ['سورج مشرق سے نکلتا ہے۔'])
        b.setTrueFalseKey(0, 'T')
        self.assertIn('صحیح', b.draft['answer_key'])
        self.assertTrue(b.saveDraftQuestion())

        # 7. Circle / tick
        b.newQuestion(sec)
        b.setDraftField('type', 'Circle / tick')
        b.setDraftField('ct_items', ['a / b / e'])
        self.assertTrue(b.saveDraftQuestion())

        # 8. Ordering / sorting
        b.newQuestion(sec)
        b.setDraftField('type', 'Ordering / sorting')
        b.setDraftField('order_mode', 'sort_two')
        b.setDraftField('sort_col_a', 'Living')
        b.setDraftField('sort_col_b', 'Non-living')
        b.setDraftField('order_items', ['Tree', 'Rock'])
        self.assertTrue(b.saveDraftQuestion())

        # 9. Tracing preset
        b.newQuestion(sec)
        b.setDraftField('type', 'Tracing / handwriting')
        b.applyTracingPreset('english')
        self.assertEqual(len(b.draft['trace_items']), 4)
        self.assertTrue(b.saveDraftQuestion())

        # 10. Draw / colour
        b.newQuestion(sec)
        b.setDraftField('type', 'Draw / colour')
        b.setDrawBoxCount(2)
        b.setDraftField('draw_labels', ['Morning', 'Night'])
        self.assertTrue(b.saveDraftQuestion())

        # 11. Counting
        b.newQuestion(sec)
        b.setDraftField('type', 'Counting')
        b.setDraftField('count_items', [])
        b.addCountingRow('star', 5, 'Stars')
        self.assertTrue(b.saveDraftQuestion())

        # 12. Words / Sentences
        b.newQuestion(sec)
        b.setDraftField('type', 'Words / Sentences')
        b.setDraftField('words', ['Honest', 'Brave'])
        self.assertTrue(b.saveDraftQuestion())

        # 13. Comprehension / Sub-questions
        b.newQuestion(sec)
        b.setDraftField('type', 'Comprehension / Sub-questions')
        b.setDraftField('passage', 'Ali reads every day.')
        b.updateSubquestion(0, 'text', 'Who reads?')
        b.updateSubquestion(0, 'mode', 'mcq')
        b.updateSubquestionOption(0, 0, 'Ali')
        b.updateSubquestionOption(0, 1, 'Sara')
        self.assertTrue(b.saveDraftQuestion())

        # 14. Table
        b.newQuestion(sec)
        b.setDraftField('type', 'Table')
        b.tableSetCell(0, 0, 'State')
        b.tableSetCell(1, 0, 'Solid')
        b.tableAddRow()
        b.tableAddCol()
        b.tableSetColAlign(0, 'center')
        b.tableEqualize()
        self.assertEqual(b.draft['table_data']['rows'], 4)
        self.assertEqual(b.draft['table_data']['cols'], 4)
        self.assertTrue(b.saveDraftQuestion())

        # 15. Activity / Clocks
        b.newQuestion(sec)
        b.setDraftField('type', 'Activity / Clocks')
        b.applyActivityPreset('3clocks')
        self.assertTrue(b.saveDraftQuestion())

        self.assertEqual(b.totalQuestions, 15)

        # Duplicate, move, reload, delete
        b.duplicateQuestion(sec, 0)
        self.assertEqual(b.totalQuestions, 16)
        b.moveQuestion(sec, 1, -1)
        b.loadQuestion(sec, 0)
        self.assertEqual(b.draft['type'], 'Short/Long Question')
        b.deleteQuestion(sec, 0)
        self.assertEqual(b.totalQuestions, 15)

        # JSON export/import round-trip
        json_path = Path(self.tmp.name) / 'roundtrip.paperify.json'
        b.exportJsonFile(str(json_path))
        self.assertTrue(json_path.is_file())
        reloaded = import_exam_json(json_path)
        self.assertEqual(len(reloaded['sections'][0]['questions']), 15)

        # Re-check image provider works across logo, clock, count, page, draft
        provider = PaperifyImageProvider(b)
        for req in ('logo/main', 'clock/3_00', 'clock/blank', 'count/star', 'page/body/1/0/1', 'page/answer_key/1/0/2', 'draft/1/1'):
            sz = QSize()
            img = provider.requestImage(req, sz, QSize(600, 800))
            self.assertFalse(img.isNull(), f'Null image for {req}')
            self.assertGreater(img.width(), 10, f'Tiny image for {req}')

        # Math preview helper
        self.assertIn('√', b.mathPreviewText(r'\sqrt{x}'))
        self.assertTrue(b.mathPreviewDataUri(r'\frac{a}{b}').startswith('data:image/png;base64,'))

    def test_async_pdf_export_writes_valid_pdf(self):
        b = self.backend
        b.setPaperField('test', 'Async Export Test')
        sec = b.addSection({'name': 'A', 'marks_per_q': 2})
        b.newQuestion(sec)
        b.setDraftField('text', 'What is 2 + 2?')
        self.assertTrue(b.saveDraftQuestion())

        loop = QEventLoop()
        results = {}

        def on_state():
            if not b.exporting and b.lastExportPath:
                results['path'] = b.lastExportPath
                loop.quit()

        b.exportStateChanged.connect(on_state)
        QTimer.singleShot(15000, loop.quit)
        b.exportPdf('async-check.pdf', True, False)
        loop.exec()

        self.assertIn('path', results)
        pdf = Path(results['path'])
        self.assertTrue(pdf.is_file())
        self.assertTrue(pdf.read_bytes().startswith(b'%PDF'))

    def test_main_qml_loads_zero_warnings_and_switches_all_types(self):
        msgs = []
        old_handler = qInstallMessageHandler(lambda _mode, _ctx, msg: msgs.append(msg) if 'propagateSizeHints' not in msg else None)
        try:
            QQuickStyle.setStyle('Material')
            sec = self.backend.addSection({'name': 'S1', 'marks_per_q': 1})
            engine = QQmlApplicationEngine()
            engine.addImageProvider('paperify', PaperifyImageProvider(self.backend))
            engine.rootContext().setContextProperty('backend', self.backend)
            qml_dir = Path(__file__).resolve().parents[1] / 'paperify' / 'qml'
            engine.addImportPath(str(qml_dir))
            engine.load(QUrl.fromLocalFile(str(qml_dir / 'Main.qml')))
            self.assertEqual(len(engine.rootObjects()), 1, f'QML load failed: {msgs}')
            win = engine.rootObjects()[0]
            for tab in range(4):
                win.setProperty('currentTab', tab)
                for _ in range(4):
                    app.processEvents()
            win.setProperty('currentTab', 2)
            self.backend.newQuestion(sec)
            for kind in TYPES:
                self.backend.setDraftField('type', kind)
                for _ in range(3):
                    app.processEvents()
            self.assertEqual(msgs, [], f'Unexpected QML warnings: {msgs}')
            win.close()
            del engine
        finally:
            qInstallMessageHandler(old_handler)


if __name__ == '__main__':
    unittest.main()
