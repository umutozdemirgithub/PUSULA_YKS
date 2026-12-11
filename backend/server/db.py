"""SQLite bağlantısı ve sürümlenmiş ilk şema."""
import os
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.getenv('PUSULA_DB_PATH', str(BASE / 'data' / 'pusula.sqlite3')))
SCHEMA_VERSION = 10015

def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')

@contextmanager
def connect(*, write=False, read=False):
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    options = {'timeout': 15, 'isolation_level': None}
    if hasattr(sqlite3, 'LEGACY_TRANSACTION_CONTROL'):
        options['autocommit'] = sqlite3.LEGACY_TRANSACTION_CONTROL
    conn = sqlite3.connect(DB_PATH, **options)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    conn.execute('PRAGMA busy_timeout=15000')
    try:
        if write or read:
            conn.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield conn
        if conn.in_transaction: conn.commit()
    except BaseException:
        if conn.in_transaction: conn.rollback()
        raise
    finally:
        conn.close()

def schema_state(db):
    existing=db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchone()
    version=db.execute('PRAGMA user_version').fetchone()[0]
    if (existing or version) and not 10000 <= version <= SCHEMA_VERSION:
        raise RuntimeError('Eski ya da bilinmeyen veritabani bulundu. Yedekleyin ve yeni kurulum icin temiz data klasoru kullanin.')
    return existing,version

def init_db():
    """Build or upgrade the schema atomically, and reject unknown files."""
    from .schema import SCHEMA_SQL, seed_topics
    with connect() as db:
        schema_state(db)
        db.execute('PRAGMA journal_mode=WAL')
    with connect(write=True) as db:
        existing,version=schema_state(db)
        statement=''
        for line in SCHEMA_SQL.splitlines(keepends=True):
            statement+=line
            if sqlite3.complete_statement(statement):
                db.execute(statement)
                statement=''
        if statement.strip():
            raise RuntimeError('Eksik SQLite şema ifadesi.')
        # Preserve profile theme for earlier compatible database schemas.
        fields={row['name'] for row in db.execute('PRAGMA table_info(students)')}
        if 'profile_theme' not in fields:
            db.execute("ALTER TABLE students ADD COLUMN profile_theme TEXT NOT NULL DEFAULT 'mint' CHECK(profile_theme IN ('mint','rose','sky'))")
        if 'profile_theme_v10' not in fields:
            db.execute("ALTER TABLE students ADD COLUMN profile_theme_v10 TEXT CHECK(profile_theme_v10 IN ('mint','rose','sky','violet','lime','amber','orange','red','burgundy','lilac','cyan','electric'))")
        if 'profile_photo' not in fields:
            db.execute('ALTER TABLE students ADD COLUMN profile_photo BLOB')
        study_fields={row['name'] for row in db.execute('PRAGMA table_info(study_sessions)')}
        if 'topic_id' not in study_fields:
            db.execute('ALTER TABLE study_sessions ADD COLUMN topic_id TEXT REFERENCES topics(id)')
        assessment_fields={row['name'] for row in db.execute('PRAGMA table_info(topic_assessments)')}
        if 'actual_minutes' not in assessment_fields:
            db.execute('ALTER TABLE topic_assessments ADD COLUMN actual_minutes INTEGER CHECK(actual_minutes BETWEEN 1 AND 900)')
        seed_topics(db)
        if existing and version<10004:
            # Preserve old evidence, but remove invalid current achievements.
            for result in db.execute('SELECT r.* FROM task_results r JOIN tasks t ON t.id=r.task_id WHERE t.done=0').fetchall():
                db.execute('INSERT INTO task_result_history(task_id,payload_json,archived_at) VALUES(?,?,?)',(result['task_id'],json.dumps(dict(result),ensure_ascii=False),now()))
                db.execute('DELETE FROM task_results WHERE task_id=?',(result['task_id'],))
            from .measurement import verification_candidates
            for v in db.execute('SELECT * FROM topic_verifications').fetchall():
                pair=verification_candidates(db,v['student_id'],v['topic_id'])
                if not pair or pair[0]['id']!=v['first_assessment_id'] or pair[1]['id']!=v['second_assessment_id']:
                    db.execute('DELETE FROM topic_verifications WHERE student_id=? AND topic_id=?',(v['student_id'],v['topic_id']))
                    db.execute("UPDATE student_topics SET status='review',priority='medium',updated_at=? WHERE student_id=? AND topic_id=? AND status='mastered'",(now(),v['student_id'],v['topic_id']))
            db.execute("UPDATE student_topics SET status='review',priority='medium',updated_at=? WHERE status='mastered' AND NOT EXISTS (SELECT 1 FROM topic_verifications v WHERE v.student_id=student_topics.student_id AND v.topic_id=student_topics.topic_id)",(now(),))
        db.execute('DROP TRIGGER IF EXISTS task_work_cleanup')
        db.execute('DROP TRIGGER IF EXISTS task_work_reopen')
        task_fields={row['name'] for row in db.execute('PRAGMA table_info(tasks)')}
        for name,definition in {
            'approval_mode':"TEXT NOT NULL DEFAULT 'manual'",'min_accuracy':'INTEGER NOT NULL DEFAULT 50',
            'min_completion':'INTEGER NOT NULL DEFAULT 80','resource_name':"TEXT NOT NULL DEFAULT ''",'page_range':"TEXT NOT NULL DEFAULT ''",
            'approval_source':"TEXT NOT NULL DEFAULT ''"}.items():
            if name not in task_fields: db.execute(f'ALTER TABLE tasks ADD COLUMN {name} {definition}')
        if 'review_status' not in task_fields:
            db.execute("ALTER TABLE tasks ADD COLUMN review_status TEXT NOT NULL DEFAULT 'assigned'")
            db.execute("UPDATE tasks SET review_status='legacy' WHERE done=1")
        if 'previous_id' not in {r['name'] for r in db.execute('PRAGMA table_info(exam_submissions)')}:
            db.execute('ALTER TABLE exam_submissions ADD COLUMN previous_id TEXT REFERENCES exam_submissions(id)')
        if existing and version<10008:
            archived="SELECT user_id FROM students WHERE archived=1 AND user_id IS NOT NULL"
            db.execute(f'DELETE FROM invitations WHERE user_id IN ({archived})')
            db.execute(f'DELETE FROM sessions WHERE user_id IN ({archived})')
            db.execute(f'UPDATE users SET active=0 WHERE id IN ({archived})')
        for table in ('resource_library','program_templates'):
            if 'archived' not in {r['name'] for r in db.execute(f'PRAGMA table_info({table})')}:
                db.execute(f'ALTER TABLE {table} ADD COLUMN archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0,1))')
        resource_fields={row['name'] for row in db.execute('PRAGMA table_info(resource_library)')}
        for name,definition in {'resource_type':"TEXT NOT NULL DEFAULT 'question_bank'",'level':"TEXT NOT NULL DEFAULT 'intermediate'",'description':"TEXT NOT NULL DEFAULT ''"}.items():
            if name not in resource_fields: db.execute(f'ALTER TABLE resource_library ADD COLUMN {name} {definition}')
        if 'revision_token' not in {r['name'] for r in db.execute('PRAGMA table_info(student_checkins)')}:
            db.execute("ALTER TABLE student_checkins ADD COLUMN revision_token TEXT NOT NULL DEFAULT ''")
        db.execute('-- Legacy edit / move endpoints must not leave incompatible schedule or resource evidence.\nCREATE TRIGGER IF NOT EXISTS ecosystem_task_time_changed AFTER UPDATE OF date,minutes ON tasks\nWHEN OLD.date<>NEW.date OR OLD.minutes<>NEW.minutes\nBEGIN\n DELETE FROM schedule_blocks WHERE task_id=NEW.id;\nEND;')
        db.execute('\nCREATE TRIGGER IF NOT EXISTS ecosystem_task_resource_changed AFTER UPDATE OF resource_name,page_range,subject ON tasks\nWHEN OLD.resource_name<>NEW.resource_name OR OLD.page_range<>NEW.page_range OR OLD.subject<>NEW.subject\nBEGIN\n DELETE FROM task_resource_links WHERE task_id=NEW.id;\nEND;')
        if db.execute('PRAGMA foreign_key_check').fetchone():
            raise RuntimeError('Veritabani iliski butunlugu kontrolu basarisiz.')
        from .push_schema import init_schema
        init_schema(db)
        db.execute(f'PRAGMA user_version={SCHEMA_VERSION}')

def audit(db, actor, action, kind, ident):
    db.execute('INSERT INTO audit(actor_id,action,resource_type,resource_id,created_at) VALUES(?,?,?,?,?)', (actor,action,kind,ident,now()))
