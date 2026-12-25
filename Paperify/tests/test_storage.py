import json
import tempfile
import unittest
from pathlib import Path
from paperify.storage import (
    EXAM_FILE_EXT,
    EXAM_FORMAT,
    EXAM_FORMAT_VERSION,
    Library,
    export_exam_json,
    import_csv,
    import_exam_json,
    sanitize_exam_filename,
)

class StorageTests(unittest.TestCase):
    def test_round_trip_and_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = Library(Path(tmp) / 'library.db')
            exam = {'test':'اردو', 'sections':[{'name':'حصہ', 'questions':[{'text':'سوال', 'image':'YWJj'}]}]}
            ident = lib.save(exam)
            self.assertEqual(lib.load(ident), exam)
            exam['test'] = 'Updated'; self.assertEqual(lib.save(exam, ident), ident)
            self.assertEqual(lib.list()[0][1], 'Updated')
            lib.delete(ident); self.assertEqual(lib.list(), [])
            lib.db.close()

    def test_last_paper_and_deleted_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'library.db'
            lib = Library(path)
            self.assertIsNone(lib.last_exam_id())
            first = lib.save({'test': 'First'})
            second = lib.save({'test': 'Second'})
            self.assertEqual(lib.last_exam_id(), second)
            lib.save({'test': 'First revised'}, first); lib.db.close()
            lib = Library(path)
            self.assertEqual(lib.last_exam_id(), first)
            lib.delete(first)
            self.assertEqual(lib.last_exam_id(), second)
            lib.delete(second)
            self.assertIsNone(lib.last_exam_id())
            with self.assertRaises(ValueError): lib.save({'test': 'Gone'}, second)
            lib.db.close()

    def test_school_branding_survives_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'library.db'
            lib = Library(path)
            self.assertEqual(lib.get_branding(), {'school': '', 'school_logo': ''})
            branding = {'school': 'اردو اسکول', 'school_logo': 'YWJj'}
            lib.save_branding(branding); lib.db.close()
            lib = Library(path)
            self.assertEqual(lib.get_branding(), branding)
            lib.save_branding({'school': 'New school', 'school_logo': ''})
            self.assertEqual(lib.get_branding()['school_logo'], '')
            lib.db.close()

    def test_legacy_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'old.csv'
            path.write_text('META,School,Test,2,Urdu,1 hour,10\nSEC,Part A,Answer,2,5\nQ,MCQ,سوال,ایک,دو\n', encoding='utf8')
            exam = import_csv(path)
            self.assertEqual(exam['subject'], 'Urdu')
            self.assertEqual(exam['sections'][0]['questions'][0]['options'], ['ایک','دو'])

    def test_json_export_import_round_trip_and_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'backup.paperify.json'
            exam = {
                'school': 'Dar-e-Arqam',
                'test': 'اردو اور انگریزی ٹیسٹ',
                'instructions': 'Attempt all questions carefully.',
                'marks': '10',
                'sections': [{
                    'name': 'Subject I',
                    'is_subject': True,
                    'questions': [],
                    'sections': [{
                        'name': 'حصہ الف',
                        'continue_numbering': True,
                        'questions': [{
                            'type': 'Fill in the blanks',
                            'text': 'خالی جگہ پر کریں',
                            'word_bank': ['پانی', 'ہوا'],
                            'blank_items': ['زندگی کے لیے ___ ضروری ہے۔'],
                            'marks': 2,
                            'answer_key': 'پانی',
                            'image': 'YWJj',
                        }],
                    }],
                }],
            }
            export_exam_json(exam, path)
            envelope = json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual(envelope['format'], EXAM_FORMAT)
            self.assertEqual(envelope['version'], EXAM_FORMAT_VERSION)
            self.assertTrue(envelope['exported_at'])
            self.assertEqual(envelope['exam'], exam)

            loaded = import_exam_json(path)
            self.assertEqual(loaded, exam)

            # Backwards compatible with legacy raw exam JSON + UTF-8 BOM and missing optional fields
            bom_path = Path(tmp) / 'bom.json'
            bom_path.write_bytes('\ufeff{"subject":"Math"}'.encode('utf-8'))
            minimal = import_exam_json(bom_path)
            self.assertEqual(minimal['test'], 'Imported test')
            self.assertEqual(minimal['sections'], [])

            # Filename sanitization strips unsafe characters and normalizes extension
            self.assertEqual(sanitize_exam_filename('Math: Term 1 / Grade 3?.json'), 'Math- Term 1 - Grade 3.paperify.json')
            self.assertEqual(sanitize_exam_filename('   '), f'paperify-paper{EXAM_FILE_EXT}')

            # Invalid payloads raise ValueError
            non_dict = Path(tmp) / 'list.json'
            non_dict.write_text('["not", "a", "dict"]', encoding='utf-8')
            with self.assertRaises(ValueError):
                import_exam_json(non_dict)

            bad_format = Path(tmp) / 'bad_fmt.json'
            bad_format.write_text('{"format":"other-app","version":1,"exam":{}}', encoding='utf-8')
            with self.assertRaises(ValueError):
                import_exam_json(bad_format)

            bad_version = Path(tmp) / 'bad_ver.json'
            bad_version.write_text(json.dumps({'format': EXAM_FORMAT, 'version': 99, 'exam': {}}), encoding='utf-8')
            with self.assertRaises(ValueError):
                import_exam_json(bad_version)

            bad_exam = Path(tmp) / 'bad_exam.json'
            bad_exam.write_text(json.dumps({'format': EXAM_FORMAT, 'version': EXAM_FORMAT_VERSION, 'exam': []}), encoding='utf-8')
            with self.assertRaises(ValueError):
                import_exam_json(bad_exam)

            bad_sections = Path(tmp) / 'bad_sections.json'
            bad_sections.write_text('{"test":"Bad","sections":"oops"}', encoding='utf-8')
            with self.assertRaises(ValueError):
                import_exam_json(bad_sections)

            bad_section_item = Path(tmp) / 'bad_sec_item.json'
            bad_section_item.write_text('{"test":"Bad","sections":["not-a-dict"]}', encoding='utf-8')
            with self.assertRaises(ValueError):
                import_exam_json(bad_section_item)

            invalid_json = Path(tmp) / 'broken.json'
            invalid_json.write_text('{not valid json', encoding='utf-8')
            with self.assertRaises(ValueError):
                import_exam_json(invalid_json)

if __name__ == '__main__': unittest.main()
