"""Pusula YKS: clean install and compatible current-schema upgrades.

No older release database or migration scripts are bundled.
The optional starter topic list is editable; it is not an official curriculum.
"""
from .db import now

TOPICS={
 'TYT':{
  'Türkçe':{'Anlam':['Sözcükte anlam','Cümlede anlam','Paragrafta ana düşünce','Paragrafta yapı'], 'Dil Bilgisi':['Sözcük türleri','Fiilimsiler','Cümlenin ögeleri','Yazım ve noktalama']},
  'Matematik':{'Temel Matematik':['Temel kavramlar','Sayı basamakları','Bölme ve bölünebilme','Denklemler ve eşitsizlikler','Problemler','Kümeler','Fonksiyonlar'], 'Geometri':['Üçgenler','Dörtgenler','Çember ve daire']},
  'Sosyal':{'Tarih':['Tarih ve zaman','İlk Türk devletleri','Milli Mücadele'], 'Coğrafya':['Harita bilgisi','İklim bilgisi','Nüfus'], 'Felsefe':['Bilgi felsefesi','Ahlak felsefesi']},
  'Fen':{'Fizik':['Hareket ve kuvvet','Elektrik','Optik'], 'Kimya':['Atom ve periyodik sistem','Maddenin halleri','Kimyasal tepkimeler'], 'Biyoloji':['Hücre','Canlıların sınıflandırılması','Kalıtım']}
 },
 'AYT':{
  'Matematik':{'Matematik':['Fonksiyonlar','Polinomlar','Trigonometri','Logaritma','Limit','Türev','İntegral'], 'Geometri':['Analitik geometri','Çemberin analitiği']},
  'Fizik':{'Fizik':['Vektörler','Newton yasaları','Elektrik alan','Manyetizma','Dalgalar']},
  'Kimya':{'Kimya':['Modern atom teorisi','Gazlar','Kimyasal denge','Organik kimya']},
  'Biyoloji':{'Biyoloji':['Sinir sistemi','Dolaşım sistemi','Fotosentez','Genetik']},
  'Edebiyat':{'Edebiyat':['Şiir bilgisi','Halk edebiyatı','Tanzimat edebiyatı','Cumhuriyet dönemi']},
  'Tarih-1':{'Tarih':['Osmanlı kültür ve medeniyeti','Milli Mücadele']},
  'Coğrafya-1':{'Coğrafya':['Ekosistem','Türkiye ekonomisi']},
  'Tarih-2':{'Tarih':['Türklerde devlet teşkilatı','Çağdaş Türk ve dünya tarihi']},
  'Coğrafya-2':{'Coğrafya':['Küresel ticaret','Çevre ve toplum']},
  'Felsefe':{'Felsefe':['Psikoloji','Mantık','Sosyoloji']},
  'Din':{'Din Kültürü':['İslam düşüncesinde yorumlar','Din ve hayat']}
 },
 'YDT':{'Yabancı Dil':{'Dil Becerileri':['Kelime bilgisi','Dil bilgisi','Cümle tamamlama','Paragraf tamamlama','Okuduğunu anlama','Çeviri']}}
}

SCHEMA_SQL = '''

CREATE TABLE IF NOT EXISTS users (
 id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, password_hash TEXT,
 role TEXT NOT NULL CHECK(role IN ('coach','student','assistant','parent')),
 name TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS students (
 id TEXT PRIMARY KEY, coach_id TEXT NOT NULL REFERENCES users(id),
 user_id TEXT UNIQUE REFERENCES users(id), name TEXT NOT NULL,
 grade TEXT NOT NULL DEFAULT '12', track TEXT NOT NULL DEFAULT 'Sayısal',
 target TEXT NOT NULL DEFAULT '', weekly_goal INTEGER NOT NULL DEFAULT 900,
 notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
 target_university TEXT NOT NULL DEFAULT '', rank_min INTEGER, rank_max INTEGER,
 estimated_rank INTEGER, target_tyt_net REAL, target_ayt_net REAL,
 target_ydt_net REAL, strong_subjects TEXT NOT NULL DEFAULT '',
 weak_subjects TEXT NOT NULL DEFAULT '', motivation_notes TEXT NOT NULL DEFAULT '',
 guardian_name TEXT NOT NULL DEFAULT '', guardian_contact TEXT NOT NULL DEFAULT '',
 archived INTEGER NOT NULL DEFAULT 0,
 profile_theme TEXT NOT NULL DEFAULT 'mint' CHECK(profile_theme IN ('mint','rose','sky'))
);
CREATE INDEX IF NOT EXISTS students_coach ON students(coach_id);
CREATE TABLE IF NOT EXISTS tasks (
 id TEXT PRIMARY KEY, student_id TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,
 created_by TEXT NOT NULL REFERENCES users(id), date TEXT NOT NULL,
 subject TEXT NOT NULL, title TEXT NOT NULL, minutes INTEGER NOT NULL,
 done INTEGER NOT NULL DEFAULT 0, completed_at TEXT, version INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL, topic_id TEXT REFERENCES topics(id),
 kind TEXT NOT NULL DEFAULT 'practice', priority TEXT NOT NULL DEFAULT 'medium',
 difficulty TEXT NOT NULL DEFAULT 'medium', question_goal INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS tasks_student_date ON tasks(student_id,date);
CREATE TABLE IF NOT EXISTS exams (
 id TEXT PRIMARY KEY, student_id TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,
 created_by TEXT NOT NULL REFERENCES users(id), date TEXT NOT NULL,
 type TEXT NOT NULL CHECK(type IN ('TYT','AYT','YDT')), sections_json TEXT NOT NULL,
 created_at TEXT NOT NULL, exam_name TEXT NOT NULL DEFAULT '',
 rank INTEGER, participant_count INTEGER
);
CREATE INDEX IF NOT EXISTS exams_student ON exams(student_id,date);
CREATE TABLE IF NOT EXISTS meetings (
 id TEXT PRIMARY KEY, student_id TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,
 coach_id TEXT NOT NULL REFERENCES users(id), date TEXT NOT NULL,
 time TEXT NOT NULL, topic TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
 agenda TEXT NOT NULL DEFAULT '', decisions TEXT NOT NULL DEFAULT '',
 next_steps TEXT NOT NULL DEFAULT '', shared_summary TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS sessions (
 token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 expires_at TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);
CREATE TABLE IF NOT EXISTS invitations (
 token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 expires_at TEXT NOT NULL, used_at TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
 id INTEGER PRIMARY KEY AUTOINCREMENT, actor_id TEXT NOT NULL REFERENCES users(id),
 action TEXT NOT NULL, resource_type TEXT NOT NULL,
 resource_id TEXT NOT NULL, created_at TEXT NOT NULL
);


CREATE TABLE IF NOT EXISTS assistant_assignments (
 assistant_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 coach_id TEXT NOT NULL REFERENCES users(id), student_id TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,
 can_edit INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(assistant_id,student_id)
);
CREATE TABLE IF NOT EXISTS team_owners (
 coach_id TEXT NOT NULL REFERENCES users(id), user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 PRIMARY KEY(coach_id,user_id)
);
CREATE TABLE IF NOT EXISTS parent_links (
 parent_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 student_id TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,
 PRIMARY KEY(parent_id,student_id)
);
CREATE TABLE IF NOT EXISTS topics (
 id TEXT PRIMARY KEY, owner_id TEXT REFERENCES users(id), exam_type TEXT NOT NULL,
 subject TEXT NOT NULL, unit TEXT NOT NULL, title TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_topic_subject ON topics(exam_type,subject);
CREATE TABLE IF NOT EXISTS student_topics (
 student_id TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,
 topic_id TEXT NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
 status TEXT NOT NULL DEFAULT 'missing' CHECK(status IN ('missing','learning','review','mastered')),
 priority TEXT NOT NULL DEFAULT 'medium' CHECK(priority IN ('low','medium','high')),
 next_review TEXT, notes TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL,
 PRIMARY KEY(student_id,topic_id)
);
CREATE TABLE IF NOT EXISTS exam_errors (
 exam_id TEXT NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
 topic_id TEXT NOT NULL REFERENCES topics(id), wrong_count INTEGER NOT NULL DEFAULT 0,
 blank_count INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '',
 PRIMARY KEY(exam_id,topic_id)
);
CREATE TABLE IF NOT EXISTS study_sessions (
 id TEXT PRIMARY KEY, student_id TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,
 created_by TEXT NOT NULL REFERENCES users(id), date TEXT NOT NULL, subject TEXT NOT NULL,
 minutes INTEGER NOT NULL CHECK(minutes BETWEEN 1 AND 900), note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
 topic_id TEXT REFERENCES topics(id)
);
CREATE TABLE IF NOT EXISTS task_work_sessions (
 task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
 session_id TEXT NOT NULL UNIQUE REFERENCES study_sessions(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS task_review_events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL REFERENCES tasks(id), actor_id TEXT NOT NULL REFERENCES users(id), decision TEXT NOT NULL, feedback TEXT NOT NULL, created_at TEXT NOT NULL, version INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS exam_submissions (
 id TEXT PRIMARY KEY, student_id TEXT NOT NULL REFERENCES students(id), actor_id TEXT NOT NULL REFERENCES users(id), payload_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'submitted', feedback TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, reviewed_at TEXT, reviewer_id TEXT REFERENCES users(id), exam_id TEXT REFERENCES exams(id), previous_id TEXT REFERENCES exam_submissions(id)
);
CREATE INDEX IF NOT EXISTS idx_study_student_date ON study_sessions(student_id,date);
CREATE TABLE IF NOT EXISTS period_goals (
 student_id TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,
 period_type TEXT NOT NULL CHECK(period_type IN ('week','month')),
 period_start TEXT NOT NULL, minutes_goal INTEGER NOT NULL DEFAULT 0,
 questions_goal INTEGER NOT NULL DEFAULT 0, exams_goal INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(student_id,period_type,period_start)
);
CREATE TABLE IF NOT EXISTS motivation_messages (
 id TEXT PRIMARY KEY, student_id TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,
 author_id TEXT NOT NULL REFERENCES users(id), message TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications (
 id TEXT PRIMARY KEY, recipient_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 dedupe_key TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
 body TEXT NOT NULL, student_id TEXT REFERENCES students(id) ON DELETE CASCADE,
 read_at TEXT, created_at TEXT NOT NULL, UNIQUE(recipient_id,dedupe_key)
);
CREATE INDEX IF NOT EXISTS idx_notifications_recipient ON notifications(recipient_id,created_at);
CREATE TABLE IF NOT EXISTS login_limits (
 key_hash TEXT PRIMARY KEY, attempts INTEGER NOT NULL, expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS task_result_history (
 id INTEGER PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
 payload_json TEXT NOT NULL, archived_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS task_results (
 task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
 student_id TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,
 correct INTEGER NOT NULL CHECK(correct BETWEEN 0 AND 3000),
 wrong INTEGER NOT NULL CHECK(wrong BETWEEN 0 AND 3000),
 blank INTEGER NOT NULL CHECK(blank BETWEEN 0 AND 3000),
 actual_minutes INTEGER NOT NULL CHECK(actual_minutes BETWEEN 0 AND 900),
 note TEXT NOT NULL DEFAULT '', recorded_by TEXT NOT NULL REFERENCES users(id),
 recorded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS task_results_student ON task_results(student_id);
CREATE TABLE IF NOT EXISTS topic_assessments (
 id TEXT PRIMARY KEY, student_id TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,
 topic_id TEXT NOT NULL REFERENCES topics(id), assessment_date TEXT NOT NULL,
 stage TEXT NOT NULL CHECK(stage IN ('initial','retention')),
 correct INTEGER NOT NULL CHECK(correct BETWEEN 0 AND 300),
 wrong INTEGER NOT NULL CHECK(wrong BETWEEN 0 AND 300),
 blank INTEGER NOT NULL CHECK(blank BETWEEN 0 AND 300),
 note TEXT NOT NULL DEFAULT '', recorded_by TEXT NOT NULL REFERENCES users(id),
 recorded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS operation_receipts (
 actor_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 request_id TEXT NOT NULL, operation TEXT NOT NULL, payload_hash TEXT NOT NULL,
 response_json TEXT NOT NULL, created_at TEXT NOT NULL,
 PRIMARY KEY(actor_id,request_id)
);
CREATE TABLE IF NOT EXISTS assessment_requests (
 actor_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 request_id TEXT NOT NULL, payload_hash TEXT NOT NULL,
 assessment_id TEXT NOT NULL REFERENCES topic_assessments(id) ON DELETE CASCADE,
 PRIMARY KEY(actor_id,request_id)
);
CREATE TABLE IF NOT EXISTS task_workflows (
 task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
 category TEXT NOT NULL, stage TEXT CHECK(stage IN ('initial','retention')),
 auto_repeat INTEGER NOT NULL DEFAULT 0 CHECK(auto_repeat IN (0,1)),
 assessment_id TEXT UNIQUE REFERENCES topic_assessments(id),
 source_task_id TEXT UNIQUE REFERENCES tasks(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS assessment_student_topic ON topic_assessments(student_id,topic_id,assessment_date);
CREATE TABLE IF NOT EXISTS topic_evidence_resets (
 student_id TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,
 topic_id TEXT NOT NULL REFERENCES topics(id),
 reset_at TEXT NOT NULL,
 PRIMARY KEY(student_id,topic_id)
);
CREATE TABLE IF NOT EXISTS topic_verifications (
 student_id TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,
 topic_id TEXT NOT NULL REFERENCES topics(id), first_assessment_id TEXT NOT NULL REFERENCES topic_assessments(id),
 second_assessment_id TEXT NOT NULL REFERENCES topic_assessments(id),
 confirmed_by TEXT NOT NULL REFERENCES users(id), confirmed_at TEXT NOT NULL,
 PRIMARY KEY (student_id, topic_id)
);

CREATE TABLE IF NOT EXISTS student_consents (
 student_id TEXT PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
 consent_status TEXT NOT NULL DEFAULT 'not_recorded',
 source TEXT NOT NULL DEFAULT '', recorded_at TEXT, recorded_by TEXT REFERENCES users(id)
);


CREATE TABLE IF NOT EXISTS mastery_policies (
 student_id TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE, scope TEXT NOT NULL,
 first_pct INTEGER NOT NULL, second_pct INTEGER NOT NULL, delay_days INTEGER NOT NULL, min_questions INTEGER NOT NULL,
 PRIMARY KEY(student_id,scope)
);
CREATE TABLE IF NOT EXISTS mastery_policy_history (
 id INTEGER PRIMARY KEY, student_id TEXT NOT NULL REFERENCES students(id), topic_id TEXT NOT NULL REFERENCES topics(id),
 first_id TEXT NOT NULL, second_id TEXT NOT NULL, policy_json TEXT NOT NULL, coach_id TEXT NOT NULL REFERENCES users(id), created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS topic_proposals (
 id TEXT PRIMARY KEY, student_id TEXT NOT NULL REFERENCES students(id), topic_id TEXT NOT NULL REFERENCES topics(id),
 payload_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'submitted', feedback TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, reviewed_at TEXT
);
CREATE TABLE IF NOT EXISTS program_templates (
 id TEXT PRIMARY KEY, coach_id TEXT NOT NULL REFERENCES users(id), name TEXT NOT NULL, items_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS program_applications (
 template_id TEXT NOT NULL REFERENCES program_templates(id), student_id TEXT NOT NULL REFERENCES students(id), week_start TEXT NOT NULL,
 PRIMARY KEY(template_id,student_id,week_start)
);
CREATE TABLE IF NOT EXISTS resource_library (
 id TEXT PRIMARY KEY, coach_id TEXT NOT NULL REFERENCES users(id), name TEXT NOT NULL, subject TEXT NOT NULL, publisher TEXT NOT NULL DEFAULT '', edition TEXT NOT NULL DEFAULT '', UNIQUE(coach_id,name,subject)
);
CREATE TABLE IF NOT EXISTS error_notebook (
 id TEXT PRIMARY KEY, student_id TEXT NOT NULL REFERENCES students(id), topic_id TEXT REFERENCES topics(id),
 task_id TEXT REFERENCES tasks(id), exam_id TEXT REFERENCES exams(id), reason TEXT NOT NULL, note TEXT NOT NULL,
 image BLOB, status TEXT NOT NULL DEFAULT 'open', feedback TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS student_checkins (
 student_id TEXT NOT NULL REFERENCES students(id), day TEXT NOT NULL, energy INTEGER NOT NULL, focus INTEGER NOT NULL,
 sleep_minutes INTEGER, note TEXT NOT NULL DEFAULT '', PRIMARY KEY(student_id,day)
);
CREATE TABLE IF NOT EXISTS reschedule_requests (
 id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id), student_id TEXT NOT NULL REFERENCES students(id), proposed_date TEXT NOT NULL,
 reason TEXT NOT NULL, expected_version INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'submitted', feedback TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS weekly_summaries (
 student_id TEXT NOT NULL REFERENCES students(id), week_start TEXT NOT NULL,
 payload_json TEXT NOT NULL, generated_at TEXT NOT NULL, PRIMARY KEY(student_id,week_start)
);
CREATE TABLE IF NOT EXISTS weekly_summary_history (
 student_id TEXT NOT NULL REFERENCES students(id), week_start TEXT NOT NULL,
 payload_json TEXT NOT NULL, generated_at TEXT NOT NULL, archived_at TEXT NOT NULL, actor_id TEXT NOT NULL REFERENCES users(id),
 reason TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS student_exam_targets (
 student_id TEXT PRIMARY KEY REFERENCES students(id), exam_date TEXT NOT NULL, label TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS schedule_blocks(task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,start_minute INTEGER NOT NULL CHECK(start_minute BETWEEN 0 AND 1439));
CREATE TABLE IF NOT EXISTS availability_blocks(id TEXT PRIMARY KEY,student_id TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,day TEXT NOT NULL,start_minute INTEGER NOT NULL,end_minute INTEGER NOT NULL,kind TEXT NOT NULL CHECK(kind IN ('rest','buffer')),CHECK(start_minute>=0 AND end_minute<=1440 AND start_minute<end_minute));
CREATE TABLE IF NOT EXISTS ecosystem_repeat_policy(student_id TEXT PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,error_days TEXT NOT NULL,topic_days TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ecosystem_repeats(id TEXT PRIMARY KEY,student_id TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,kind TEXT NOT NULL CHECK(kind IN ('error','topic')),source_id TEXT NOT NULL,anchor TEXT NOT NULL,offset_days INTEGER NOT NULL,due TEXT NOT NULL,state TEXT NOT NULL DEFAULT 'pending',note TEXT NOT NULL DEFAULT '',reported_at TEXT,task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,UNIQUE(student_id,kind,source_id,anchor,offset_days));
CREATE TABLE IF NOT EXISTS ecosystem_resources(resource_id TEXT PRIMARY KEY REFERENCES resource_library(id) ON DELETE CASCADE,total_units INTEGER NOT NULL CHECK(total_units BETWEEN 1 AND 10000),unit TEXT NOT NULL CHECK(unit IN ('page','test')),difficulty TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS task_resource_links(task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,resource_id TEXT NOT NULL REFERENCES ecosystem_resources(resource_id),start_unit INTEGER NOT NULL,end_unit INTEGER NOT NULL,intentional_repeat INTEGER NOT NULL DEFAULT 0,CHECK(start_unit>=1 AND end_unit>=start_unit));
CREATE TABLE IF NOT EXISTS task_resource_actual(task_id TEXT PRIMARY KEY REFERENCES task_resource_links(task_id) ON DELETE CASCADE,start_unit INTEGER NOT NULL,end_unit INTEGER NOT NULL,CHECK(start_unit>=1 AND end_unit>=start_unit));
CREATE TABLE IF NOT EXISTS topic_self_assessments(student_id TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,topic_id TEXT NOT NULL REFERENCES topics(id) ON DELETE CASCADE,level TEXT NOT NULL,updated_at TEXT NOT NULL,PRIMARY KEY(student_id,topic_id));
CREATE TABLE IF NOT EXISTS ecosystem_messages(id TEXT PRIMARY KEY,student_id TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,sender_id TEXT NOT NULL REFERENCES users(id),recipient_id TEXT NOT NULL REFERENCES users(id),channel TEXT NOT NULL CHECK(channel IN ('student','parent')),body TEXT NOT NULL,created_at TEXT NOT NULL,read_at TEXT);
CREATE INDEX IF NOT EXISTS ecosystem_messages_scope ON ecosystem_messages(student_id,recipient_id,created_at);
CREATE TABLE IF NOT EXISTS ecosystem_preferences(user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,quiet_start INTEGER NOT NULL,quiet_end INTEGER NOT NULL);


CREATE TABLE IF NOT EXISTS ecosystem_meeting_links(meeting_id TEXT PRIMARY KEY REFERENCES meetings(id) ON DELETE CASCADE,url TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ecosystem_meeting_actions(meeting_id TEXT NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,action_key TEXT NOT NULL,task_id TEXT NOT NULL UNIQUE REFERENCES tasks(id) ON DELETE CASCADE,PRIMARY KEY(meeting_id,action_key));
CREATE TABLE IF NOT EXISTS ecosystem_groups(id TEXT PRIMARY KEY,coach_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,name TEXT NOT NULL,UNIQUE(coach_id,name));
CREATE TABLE IF NOT EXISTS ecosystem_group_members(group_id TEXT NOT NULL REFERENCES ecosystem_groups(id) ON DELETE CASCADE,student_id TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,PRIMARY KEY(group_id,student_id));

CREATE TABLE IF NOT EXISTS task_exam_links(task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE RESTRICT,submission_id TEXT NOT NULL UNIQUE REFERENCES exam_submissions(id) ON DELETE RESTRICT);
CREATE TABLE IF NOT EXISTS plan_revisions(student_id TEXT NOT NULL REFERENCES students(id),week_start TEXT NOT NULL,revision INTEGER NOT NULL,payload_json TEXT NOT NULL,reason TEXT NOT NULL,actor_id TEXT NOT NULL REFERENCES users(id),created_at TEXT NOT NULL,PRIMARY KEY(student_id,week_start,revision));
CREATE TABLE IF NOT EXISTS crm_profiles(student_id TEXT PRIMARY KEY REFERENCES students(id),payload_json TEXT NOT NULL,revision INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS resource_topic_map(resource_id TEXT NOT NULL REFERENCES ecosystem_resources(resource_id),topic_id TEXT NOT NULL REFERENCES topics(id),start_unit INTEGER NOT NULL,end_unit INTEGER NOT NULL,PRIMARY KEY(resource_id,topic_id,start_unit,end_unit));
CREATE TABLE IF NOT EXISTS report_shares(token_hash TEXT PRIMARY KEY,student_id TEXT NOT NULL REFERENCES students(id),parent_id TEXT NOT NULL REFERENCES users(id),week_start TEXT NOT NULL,payload_json TEXT NOT NULL,expires_at TEXT NOT NULL,revoked INTEGER NOT NULL DEFAULT 0,created_by TEXT NOT NULL REFERENCES users(id));
CREATE TABLE IF NOT EXISTS curriculum_imports(id TEXT PRIMARY KEY,coach_id TEXT NOT NULL REFERENCES users(id),year INTEGER NOT NULL,source_url TEXT NOT NULL,digest TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(coach_id,digest));
CREATE TABLE IF NOT EXISTS curriculum_import_topics(import_id TEXT NOT NULL REFERENCES curriculum_imports(id),topic_id TEXT NOT NULL REFERENCES topics(id),PRIMARY KEY(import_id,topic_id));
CREATE TABLE IF NOT EXISTS billing_records(student_id TEXT PRIMARY KEY REFERENCES students(id),end_date TEXT NOT NULL,amount_minor INTEGER NOT NULL,currency TEXT NOT NULL,state TEXT NOT NULL,revision INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS norm_references(id TEXT PRIMARY KEY,coach_id TEXT NOT NULL REFERENCES users(id),exam_type TEXT NOT NULL,exam_name TEXT NOT NULL,exam_date TEXT NOT NULL,source TEXT NOT NULL,mean REAL NOT NULL,sd REAL NOT NULL,n INTEGER NOT NULL,UNIQUE(coach_id,exam_type,exam_name,exam_date));
CREATE TABLE IF NOT EXISTS message_attachments(message_id TEXT PRIMARY KEY REFERENCES ecosystem_messages(id) ON DELETE CASCADE,filename TEXT NOT NULL,mime TEXT NOT NULL,data BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS institutions(id TEXT PRIMARY KEY,name TEXT NOT NULL,owner_id TEXT NOT NULL REFERENCES users(id),created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS institution_members(institution_id TEXT NOT NULL REFERENCES institutions(id),coach_id TEXT NOT NULL UNIQUE REFERENCES users(id),role TEXT NOT NULL CHECK(role IN ('head','coach')),PRIMARY KEY(institution_id,coach_id));
CREATE TABLE IF NOT EXISTS institution_invites(token_hash TEXT PRIMARY KEY,institution_id TEXT NOT NULL REFERENCES institutions(id),coach_id TEXT NOT NULL REFERENCES users(id),expires_at TEXT NOT NULL,used INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS rank_references(id TEXT PRIMARY KEY,coach_id TEXT NOT NULL REFERENCES users(id),year INTEGER NOT NULL,track TEXT NOT NULL,source TEXT NOT NULL,points_json TEXT NOT NULL,created_at TEXT NOT NULL);
'''

def seed_topics(db):
    for exam_type,subjects in TOPICS.items():
        for subject,units in subjects.items():
            for unit,titles in units.items():
                for i,title in enumerate(titles):
                    ident=f'base:{exam_type}:{subject}:{unit}:{i}'
                    db.execute('''INSERT OR IGNORE INTO topics(id,owner_id,exam_type,subject,unit,title,created_at)
                    VALUES(?,NULL,?,?,?,?,?)''',(ident,exam_type,subject,unit,title,now()))
