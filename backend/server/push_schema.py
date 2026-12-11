SCHEMA='''
CREATE TABLE IF NOT EXISTS push_devices(id TEXT PRIMARY KEY,session_hash TEXT NOT NULL REFERENCES sessions(token_hash) ON DELETE CASCADE,provider TEXT NOT NULL,endpoint TEXT NOT NULL UNIQUE,keys_json TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS push_events(id INTEGER PRIMARY KEY AUTOINCREMENT,recipient TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,kind TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS push_delivery(event_id INTEGER NOT NULL REFERENCES push_events(id) ON DELETE CASCADE,device_id TEXT NOT NULL REFERENCES push_devices(id) ON DELETE CASCADE,state TEXT NOT NULL DEFAULT 'pending',attempts INTEGER NOT NULL DEFAULT 0,due REAL NOT NULL DEFAULT 0,lease TEXT,PRIMARY KEY(event_id,device_id));
CREATE INDEX IF NOT EXISTS push_due ON push_delivery(state,due);
CREATE TRIGGER IF NOT EXISTS push_fanout AFTER INSERT ON push_events BEGIN
 INSERT OR IGNORE INTO push_delivery(event_id,device_id) SELECT NEW.id,d.id FROM push_devices d JOIN sessions s ON s.token_hash=d.session_hash WHERE s.user_id=NEW.recipient AND s.expires_at>NEW.created_at;
END;
CREATE TRIGGER IF NOT EXISTS push_task_insert AFTER INSERT ON tasks BEGIN
 INSERT INTO push_events(recipient,kind,created_at) SELECT user_id,'task',NEW.created_at FROM students WHERE id=NEW.student_id AND user_id IS NOT NULL AND archived=0;
END;
CREATE TRIGGER IF NOT EXISTS push_message_insert AFTER INSERT ON ecosystem_messages BEGIN
 INSERT INTO push_events(recipient,kind,created_at) VALUES(NEW.recipient_id,'message',NEW.created_at);
END;
CREATE TRIGGER IF NOT EXISTS push_exam_insert AFTER INSERT ON exam_submissions WHEN NEW.status='submitted' BEGIN
 INSERT INTO push_events(recipient,kind,created_at) SELECT coach_id,'review',NEW.created_at FROM students WHERE id=NEW.student_id AND archived=0;
END;
CREATE TRIGGER IF NOT EXISTS push_review_insert AFTER INSERT ON task_review_events BEGIN
 INSERT INTO push_events(recipient,kind,created_at) SELECT CASE WHEN NEW.decision='submitted' THEN s.coach_id ELSE s.user_id END,'review',NEW.created_at FROM tasks t JOIN students s ON s.id=t.student_id WHERE t.id=NEW.task_id AND s.user_id IS NOT NULL AND s.archived=0;
END;
CREATE TRIGGER IF NOT EXISTS push_exam_review AFTER UPDATE OF status ON exam_submissions WHEN OLD.status<>NEW.status AND NEW.status IN ('approved','returned') BEGIN
 INSERT INTO push_events(recipient,kind,created_at) SELECT user_id,'review',COALESCE(NEW.reviewed_at,NEW.created_at) FROM students WHERE id=NEW.student_id AND user_id IS NOT NULL AND archived=0;
END;
CREATE TRIGGER IF NOT EXISTS push_meeting_insert AFTER INSERT ON meetings BEGIN
 INSERT INTO push_events(recipient,kind,created_at) SELECT user_id,'meeting',NEW.created_at FROM students WHERE id=NEW.student_id AND user_id IS NOT NULL AND archived=0;
END;
CREATE TRIGGER IF NOT EXISTS push_notification_insert AFTER INSERT ON notifications BEGIN
 INSERT INTO push_events(recipient,kind,created_at) VALUES(NEW.recipient_id,'notice',NEW.created_at);
END;
'''
def init_schema(db):
    import sqlite3
    pending=''
    for line in SCHEMA.splitlines(keepends=True):
        pending+=line
        if sqlite3.complete_statement(pending):db.execute(pending);pending=''
    if pending.strip():raise RuntimeError('Push schema incomplete')

