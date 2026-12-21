"""Local exam library. Each save is an atomic SQLite transaction."""
import csv
import json
import os
import sqlite3
import sys
from pathlib import Path
from datetime import datetime, timezone


def _default_db_path():
    if sys.platform == 'android' or 'ANDROID_PRIVATE' in os.environ or 'ANDROID_ARGUMENT' in os.environ:
        base = os.environ.get('ANDROID_PRIVATE')
        if base:
            return Path(base) / 'paperify.sqlite3'
        try:
            from PySide6.QtCore import QStandardPaths
            app_dir = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
            if app_dir:
                return Path(app_dir) / 'paperify.sqlite3'
        except Exception:
            pass
    return Path.home() / '.local' / 'share' / 'Paperify' / 'paperify.sqlite3'


DB_PATH = _default_db_path()

class Library:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else _default_db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        self.db.execute('CREATE TABLE IF NOT EXISTS exams (id INTEGER PRIMARY KEY, title TEXT NOT NULL, data TEXT NOT NULL, updated TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        self.db.commit()

    def get_branding(self):
        row = self.db.execute("SELECT value FROM settings WHERE key='school_branding'").fetchone()
        return json.loads(row[0]) if row else {'school': '', 'school_logo': ''}

    def save_branding(self, branding):
        value = json.dumps(branding, ensure_ascii=False)
        with self.db:
            self.db.execute("INSERT INTO settings(key,value) VALUES('school_branding', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (value,))

    def save(self, exam, exam_id=None):
        data = json.dumps(exam, ensure_ascii=False)
        title = exam.get('test', '').strip() or 'Untitled test'
        now = datetime.now(timezone.utc).isoformat()
        with self.db:
            if exam_id is None:
                exam_id = self.db.execute('INSERT INTO exams(title,data,updated) VALUES(?,?,?)', (title, data, now)).lastrowid
            else:
                result = self.db.execute('UPDATE exams SET title=?, data=?, updated=? WHERE id=?', (title, data, now, exam_id))
                if not result.rowcount:
                    raise ValueError('Paper no longer exists in the library')
            self.db.execute("INSERT INTO settings(key,value) VALUES('last_exam_id', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(exam_id),))
        return exam_id

    def last_exam_id(self):
        row = self.db.execute("SELECT exams.id FROM exams JOIN settings ON settings.key='last_exam_id' AND settings.value=CAST(exams.id AS TEXT)").fetchone()
        if row:
            return row[0]
        row = self.db.execute('SELECT id FROM exams ORDER BY updated DESC, id DESC LIMIT 1').fetchone()
        return row[0] if row else None

    def list(self):
        return self.db.execute('SELECT id,title,updated FROM exams ORDER BY updated DESC, id DESC').fetchall()

    def load(self, exam_id):
        row = self.db.execute('SELECT data FROM exams WHERE id=?', (exam_id,)).fetchone()
        if row is None:
            raise ValueError('Test no longer exists')
        return json.loads(row[0])

    def delete(self, exam_id):
        with self.db:
            self.db.execute('DELETE FROM exams WHERE id=?', (exam_id,))


def import_csv(path):
    import io
    exam = {'school': '', 'test': 'Imported test', 'class': '', 'subject': '', 'time': '', 'marks': '', 'sections': []}
    section = None
    if str(path).startswith('content://'):
        from .document import read_file_bytes
        stream = io.StringIO(read_file_bytes(path).decode('utf-8-sig'))
    else:
        stream = open(path, newline='', encoding='utf-8-sig')
    with stream as f:
        for row in csv.reader(f):
            if not row: continue
            if row[0] == 'META':
                if len(row) < 7: raise ValueError('Incomplete metadata row')
                exam.update(dict(zip(('school','test','class','subject','time','marks'), row[1:7])))
            elif row[0] == 'SEC':
                if len(row) < 5: raise ValueError('Incomplete section row')
                section = {'name': row[1], 'desc': row[2], 'marks_per_q': int(row[3]), 'attempt_count': int(row[4]), 'questions': []}
                exam['sections'].append(section)
            elif row[0] == 'Q':
                if section is None or len(row) < 3: raise ValueError('Question without a section or text')
                q = {'type': row[1], 'text': row[2]}
                if q['type'] == 'MCQ': q['options'] = row[3:]
                if q['type'] == 'Match Columns':
                    q['col_a'] = row[3].split('|') if len(row) > 3 else []
                    q['col_b'] = row[4].split('|') if len(row) > 4 else []
                section['questions'].append(q)
    return exam
