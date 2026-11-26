import tempfile
import unittest
from pathlib import Path
from paperify.storage import Library, import_csv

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

if __name__ == '__main__': unittest.main()
