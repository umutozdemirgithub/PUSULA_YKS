"""Pusula YKS core feature modules. All authorization checks happen server-side."""
import io
import json
import re
import secrets
import sqlite3
from datetime import date, date as dt_date, datetime, timedelta, timezone
from pathlib import Path
from html import escape as html_escape
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, ConfigDict, field_validator
from .task_validation import validate_task_text

from .db import connect, now, audit
from .receipts import replay, receipt
from .insights import analyze_student,local_today,total_net
from .decision import plan_for, today_workspace
from .app import current_user, coach, hasher, uid, issue_invite, http_error, SUBJECTS

router=APIRouter(prefix='/api/v1',tags=['pusula'])

class Strict(BaseModel): model_config=ConfigDict(extra='forbid')
class ProfilePatch(Strict):
    name:str|None=Field(default=None,min_length=2,max_length=100)
    grade:str|None=Field(default=None,max_length=30)
    track:Literal['Sayısal','Eşit Ağırlık','Sözel','Dil']|None=None
    target:str|None=Field(default=None,max_length=160)
    weeklyGoal:int|None=Field(default=None,ge=0,le=10080)
    targetUniversity:str|None=Field(default=None,max_length=160)
    rankMin:int|None=Field(default=None,ge=1,le=5000000)
    rankMax:int|None=Field(default=None,ge=1,le=5000000)
    estimatedRank:int|None=Field(default=None,ge=1,le=5000000)
    targetTytNet:float|None=Field(default=None,ge=0,le=120)
    targetAytNet:float|None=Field(default=None,ge=0,le=80)
    targetYdtNet:float|None=Field(default=None,ge=0,le=80)
    strongSubjects:str|None=Field(default=None,max_length=400)
    weakSubjects:str|None=Field(default=None,max_length=400)
    notes:str|None=Field(default=None,max_length=4000)
    motivationNotes:str|None=Field(default=None,max_length=2000)
    guardianName:str|None=Field(default=None,max_length=120)
    guardianContact:str|None=Field(default=None,max_length=200)
    photoBase64:str|None=Field(default=None,max_length=1400000)
    profileTheme:Literal['mint','rose','sky','violet','lime','amber','orange','red','burgundy','lilac','cyan','electric']|None=None

FIELD_MAP={'weeklyGoal':'weekly_goal','targetUniversity':'target_university','rankMin':'rank_min','rankMax':'rank_max',
 'estimatedRank':'estimated_rank','targetTytNet':'target_tyt_net','targetAytNet':'target_ayt_net','targetYdtNet':'target_ydt_net',
 'strongSubjects':'strong_subjects','weakSubjects':'weak_subjects','motivationNotes':'motivation_notes','guardianName':'guardian_name',
 'guardianContact':'guardian_contact','profileTheme':'profile_theme_v10'}
PRIVATE_PROFILE={'notes','motivationNotes','guardianName','guardianContact','estimatedRank','profileTheme','photoBase64'}

class TopicIn(Strict):
    examType:Literal['TYT','AYT','YDT']
    subject:str=Field(min_length=2,max_length=60)
    unit:str=Field(min_length=2,max_length=90)
    title:str=Field(min_length=2,max_length=150)

class TopicStatusIn(Strict):
    status:Literal['missing','learning','review','mastered']
    priority:Literal['low','medium','high']='medium'
    nextReview:date|None=None
    notes:str=Field(default='',max_length=1000)

class ErrorItem(Strict):
    topicId:str
    wrongCount:int=Field(ge=0,le=80)
    blankCount:int=Field(default=0,ge=0,le=80)
    note:str=Field(default='',max_length=300)
class ErrorIn(Strict):
    errors:list[ErrorItem]=Field(max_length=40)

class TaskInV1(Strict):
    _valid_labels = field_validator('subject', 'title')(validate_task_text)
    startMinute:int|None=Field(default=None,ge=0,le=1439)
    workflowType:Literal['missing','repeat','test','study','exam','errors','reading','video','other']|None=None
    autoRepeat:bool=False
    clientRequestId:str|None=Field(default=None,min_length=16,max_length=100,pattern=r"^[A-Za-z0-9_-]+$")
    studentId:str
    date:date
    subject:str=Field(min_length=2,max_length=80)
    title:str=Field(min_length=2,max_length=200)
    minutes:int=Field(ge=5,le=900)
    topicId:str|None=None
    kind:Literal['practice','review','exam','reading']='practice'
    priority:Literal['low','medium','high']='medium'
    difficulty:Literal['easy','medium','hard']='medium'
    questionGoal:int=Field(default=0,ge=0,le=3000)
    approvalMode:Literal['manual','direct','conditional']='manual'
    minAccuracy:int=Field(default=50,ge=0,le=100)
    minCompletion:int=Field(default=80,ge=0,le=100)
    resourceName:str=Field(default='',max_length=200)
    pageOrTestRange:str=Field(default='',max_length=120)
class TaskEditV1(Strict):
    _valid_labels = field_validator('subject', 'title')(validate_task_text)
    date:date
    subject:str=Field(min_length=2,max_length=80)
    title:str=Field(min_length=2,max_length=200)
    minutes:int=Field(ge=5,le=900)
    topicId:str|None=None
    kind:Literal['practice','review','exam','reading']='practice'
    priority:Literal['low','medium','high']='medium'
    difficulty:Literal['easy','medium','hard']='medium'
    questionGoal:int=Field(default=0,ge=0,le=3000)

    approvalMode:Literal['manual','direct','conditional']='manual'
    minAccuracy:int=Field(default=50,ge=0,le=100)
    minCompletion:int=Field(default=80,ge=0,le=100)
    resourceName:str=Field(default='',max_length=200)
    pageOrTestRange:str=Field(default='',max_length=120)

class StudyIn(Strict):
    clientRequestId:str|None=Field(default=None,min_length=16,max_length=100,pattern=r"^[A-Za-z0-9_-]+$")
    studentId:str
    date:date
    subject:str=Field(min_length=2,max_length=80)
    minutes:int=Field(ge=1,le=900)
    note:str=Field(default='',max_length=400)
    topicId:str|None=None
class GoalIn(Strict):
    studentId:str
    periodType:Literal['week','month']
    periodStart:date
    minutesGoal:int=Field(ge=0,le=50000)
    questionsGoal:int=Field(default=0,ge=0,le=50000)
    examsGoal:int=Field(default=0,ge=0,le=100)
class MeetingInV1(Strict):
    clientRequestId:str|None=Field(default=None,min_length=16,max_length=100,pattern=r"^[A-Za-z0-9_-]+$")
    studentId:str
    date:date
    time:str=Field(pattern=r'^([01]\d|2[0-3]):[0-5]\d$')
    topic:str=Field(min_length=2,max_length=160)
    agenda:str=Field(default='',max_length=2000)
    decisions:str=Field(default='',max_length=2000)
    nextSteps:str=Field(default='',max_length=2000)
    privateNotes:str=Field(default='',max_length=2000)
    sharedSummary:str=Field(default='',max_length=2000)
class MotivationIn(Strict):
    clientRequestId:str|None=Field(default=None,min_length=16,max_length=100,pattern=r"^[A-Za-z0-9_-]+$")
    studentId:str
    message:str=Field(min_length=2,max_length=700)
class TeamIn(Strict):
    name:str=Field(min_length=2,max_length=100)
    email:str=Field(min_length=5,max_length=255)
    role:Literal['assistant','parent']
    studentIds:list[str]=Field(min_length=1,max_length=500)
    canEdit:bool=False
class TeamAssignment(Strict):
    studentIds:list[str]=Field(max_length=500)
    canEdit:bool=False
class MarkRead(Strict): ids:list[str]=Field(max_length=100)
class ChangePassword(Strict):
    oldPassword:str=Field(min_length=1,max_length=128)
    newPassword:str=Field(min_length=12,max_length=128)
class ConsentIn(Strict):
    status:Literal['not_recorded','consent_recorded','withdrawn']
    source:str=Field(default='',max_length=300)


def get_student(db,sid):
    row=db.execute('SELECT * FROM students WHERE id=? AND archived=0',(sid,)).fetchone()
    if row is None: http_error(404,'Öğrenci bulunamadı.')
    return row

def grant(db,u,sid,write=False, owner_only=False):
    """Returns student row or 404. Parents cannot mutate; assistants require assignment."""
    s=get_student(db,sid)
    if u['role']=='coach' and s['coach_id']==u['id']: return s
    if owner_only: http_error(404,'Kayıt bulunamadı.')
    if u['role']=='assistant':
        link=db.execute('''SELECT can_edit FROM assistant_assignments WHERE assistant_id=? AND student_id=? AND coach_id=?''',
                        (u['id'],sid,s['coach_id'])).fetchone()
        if link and (not write or link['can_edit']): return s
    if u['role']=='student' and s['user_id']==u['id'] and not write:return s
    if u['role']=='parent' and not write and db.execute('SELECT 1 FROM parent_links WHERE parent_id=? AND student_id=?',(u['id'],sid)).fetchone(): return s
    http_error(404,'Kayıt bulunamadı veya erişim yetkisi yok.')

def coach_or_assistant(u):
    if u['role'] not in ('coach','assistant'):http_error(403,'Koç yetkisi gerekiyor.')

def eligible_ids(db,u):
    if u['role']=='coach':
        rows=db.execute('SELECT id FROM students WHERE coach_id=? AND archived=0 ORDER BY name',(u['id'],))
    elif u['role']=='assistant':
        rows=db.execute('''SELECT s.id FROM students s JOIN assistant_assignments a ON s.id=a.student_id
          WHERE a.assistant_id=? AND s.archived=0 ORDER BY s.name''',(u['id'],))
    elif u['role']=='student':rows=db.execute('SELECT id FROM students WHERE user_id=? AND archived=0',(u['id'],))
    else:rows=db.execute('''SELECT s.id FROM students s JOIN parent_links p ON s.id=p.student_id
           WHERE p.parent_id=? AND s.archived=0''',(u['id'],))
    return [r['id'] for r in rows]

def sql_rows(db,query,ids):
    if not ids:return []
    return [dict(r) for r in db.execute(query.replace(':ids',','.join('?'*len(ids))),ids)]

def topic_access(db,topic_id,student):
    topic=db.execute('SELECT * FROM topics WHERE id=?',(topic_id,)).fetchone()
    if not topic or topic['owner_id'] not in (None,student['coach_id']): http_error(422,'Konu katalogda bulunamadı.')
    return topic

def require_assigned_topic(db,student,topic_id):
    """A student's evidence must refer to a staff-defined topic or assigned task."""
    topic=topic_access(db,topic_id,student)
    sid=student['id']
    assigned=db.execute('SELECT 1 FROM student_topics WHERE student_id=? AND topic_id=? UNION ALL SELECT 1 FROM tasks WHERE student_id=? AND topic_id=? LIMIT 1',(sid,topic_id,sid,topic_id)).fetchone()
    if not assigned:http_error(403,'Bu konu henüz çalışma planınıza tanımlanmadı.')
    return topic

def public_student(s,u):
    result={'id':s['id'],'name':s['name'],'grade':s['grade'],'track':s['track'],'target':s['target'],
        'targetUniversity':s['target_university'],'rankMin':s['rank_min'],'rankMax':s['rank_max'],
        'targetTytNet':s['target_tyt_net'],'targetAytNet':s['target_ayt_net'],'targetYdtNet':s['target_ydt_net'],
        'weeklyGoal':s['weekly_goal'],'profileTheme':s['profile_theme_v10'] or s['profile_theme'],'hasPhoto':s['profile_photo'] is not None,'createdAt':s['created_at']}
    if u['role'] in ('coach','assistant'):
        result.update({'strongSubjects':s['strong_subjects'],'weakSubjects':s['weak_subjects']})
    if u['role']=='coach' and u['id']==s['coach_id']:
        result.update({'notes':s['notes'],'motivationNotes':s['motivation_notes'],
            'guardianName':s['guardian_name'],'guardianContact':s['guardian_contact'],'estimatedRank':s['estimated_rank']})
    return result

def compute_snapshot(db,u,student_id=None):
    # The report/export callers authorize the selected student before reading it.
    ids=[student_id] if student_id is not None else eligible_ids(db,u)
    student_rows=[get_student(db,sid) for sid in ids]
    students=[public_student(student,u) for student in student_rows]
    base={'students':students,'tasks':[],'exams':[],'meetings':[],'topics':[],'studentTopics':[],
          'examErrors':[],'studySessions':[],'periodGoals':[],'motivation':[],'insights':[],
          'examSubmissions':[],'notifications':[],'staff':[],'consents':[],'serverTime':now()}
    if not ids: return base
    tasks=sql_rows(db,'''SELECT id,student_id AS studentId,date,subject,title,minutes,done,completed_at AS completedAt,version,
                   topic_id AS topicId,kind,priority,difficulty,question_goal AS questionGoal,review_status AS reviewStatus, approval_mode AS approvalMode,min_accuracy AS minAccuracy,min_completion AS minCompletion,resource_name AS resourceName,page_range AS pageOrTestRange,approval_source AS approvalSource FROM tasks WHERE student_id IN (:ids)
                   ORDER BY date DESC,id''',ids)
    from .unified import metadata
    for t in tasks:
        t['done']=bool(t['done']);t.update(metadata(db,t['id']))
    base['tasks']=tasks
    for t in tasks:t['reviewFeedback']='' if u['role']=='parent' else (db.execute("SELECT feedback FROM task_review_events WHERE task_id=? AND decision IN ('approved','returned') ORDER BY id DESC LIMIT 1",(t['id'],)).fetchone() or [''])[0]
    if u['role'] in ('coach','assistant','student'):
        exams=sql_rows(db,'''SELECT id,ROW_NUMBER() OVER (ORDER BY created_at,rowid) AS recordOrder,student_id AS studentId,date,type,sections_json,exam_name AS examName,
                         rank,participant_count AS participantCount FROM exams WHERE student_id IN (:ids)
                         ORDER BY date DESC,created_at DESC,rowid DESC''',ids)
        for exam in exams:exam['subjects']=json.loads(exam.pop('sections_json'))
        base['exams']=exams
    else:
        # Parents may view subject/net totals, but not per-topic error observations.
        exams=sql_rows(db,'''SELECT id,ROW_NUMBER() OVER (ORDER BY created_at,rowid) AS recordOrder,student_id AS studentId,date,type,sections_json,exam_name AS examName
                         FROM exams WHERE student_id IN (:ids) ORDER BY date DESC,created_at DESC,rowid DESC''',ids)
        for ex in exams:ex['subjects']=[{k:v for k,v in x.items() if k in ('name','correct','wrong')} for x in json.loads(ex.pop('sections_json'))]
        base['exams']=exams
    if u['role']!='parent':
        base['examSubmissions']=sql_rows(db,"SELECT id,student_id AS studentId,payload_json,status,feedback,created_at AS createdAt,reviewed_at AS reviewedAt,exam_id AS examId,previous_id AS previousId FROM exam_submissions WHERE student_id IN (:ids) ORDER BY created_at DESC",ids)
        for sub in base['examSubmissions']:
            sub['payload']=json.loads(sub.pop('payload_json'))
            link=db.execute('SELECT task_id FROM task_exam_links WHERE submission_id=?',(sub['id'],)).fetchone()
            if link:sub['linkedTaskId']=link[0]
    if u['role']=='coach':
        base['meetings']=sql_rows(db,'''SELECT id,student_id AS studentId,date,time,topic,agenda,decisions,
                       next_steps AS nextSteps,notes AS privateNotes,shared_summary AS sharedSummary
                       FROM meetings WHERE student_id IN (:ids) ORDER BY date DESC''',ids)
    elif u['role']=='assistant':
        base['meetings']=sql_rows(db,'''SELECT id,student_id AS studentId,date,time,topic,agenda,decisions,
                       next_steps AS nextSteps,shared_summary AS sharedSummary
                       FROM meetings WHERE student_id IN (:ids) ORDER BY date DESC''',ids)
    elif u['role']=='student':
        base['meetings']=sql_rows(db,'''SELECT id,student_id AS studentId,date,time,topic,shared_summary AS sharedSummary
                       FROM meetings WHERE student_id IN (:ids) ORDER BY date DESC''',ids)
    base['studentTopics']=sql_rows(db,'''SELECT student_id AS studentId,topic_id AS topicId,status,priority,next_review AS nextReview,
                 notes FROM student_topics WHERE student_id IN (:ids)''',ids)
    if u['role'] in ('parent','student'):
        for st in base['studentTopics']:st.pop('notes',None)
    topics_owner_ids={student['coach_id'] for student in student_rows}
    topic_owner_ids=list(topics_owner_ids)
    placeholders=','.join('?'*len(topic_owner_ids))
    base['topics']=[dict(row) for row in db.execute(
        f'''SELECT id,exam_type AS examType,subject,unit,title FROM topics WHERE owner_id IS NULL
         OR owner_id IN ({placeholders}) ORDER BY exam_type,subject,unit,title''',topic_owner_ids)]
    if u['role']=='student':
        visible={x['topicId'] for x in base['studentTopics']} | {t['topicId'] for t in tasks if t['topicId']}
        base['topics']=[t for t in base['topics'] if t['id'] in visible]
    if u['role'] in ('coach','assistant','student'):
        base['examErrors']=sql_rows(db,'''SELECT x.exam_id AS examId,x.topic_id AS topicId,x.wrong_count AS wrongCount,
                x.blank_count AS blankCount,x.note FROM exam_errors x JOIN exams e ON e.id=x.exam_id
                WHERE e.student_id IN (:ids)''',ids)
        if u['role']!='coach':
            for er in base['examErrors']:er.pop('note',None)
    base['studySessions']=sql_rows(db,'''SELECT id,student_id AS studentId,date,subject,minutes,topic_id AS topicId,note,(SELECT task_id FROM task_work_sessions WHERE session_id=study_sessions.id) AS taskId
            FROM study_sessions WHERE student_id IN (:ids) ORDER BY date DESC,id''',ids)
    if u['role']=='parent':
        for se in base['studySessions']:se.pop('note',None)
    base['periodGoals']=sql_rows(db,'''SELECT student_id AS studentId,period_type AS periodType,period_start AS periodStart,
           minutes_goal AS minutesGoal,questions_goal AS questionsGoal,exams_goal AS examsGoal FROM period_goals WHERE student_id IN (:ids)''',ids)
    base['motivation']=sql_rows(db,'''SELECT id,student_id AS studentId,message,created_at AS createdAt
           FROM motivation_messages WHERE student_id IN (:ids) ORDER BY created_at DESC LIMIT 300''',ids)
    if u['role']=='coach':
        base['consents']=sql_rows(db,'''SELECT student_id AS studentId,consent_status AS status,source,recorded_at AS recordedAt FROM student_consents WHERE student_id IN (:ids)''',ids)
    if u['role']=='coach' and student_id is None:
        base['staff']=[dict(x) for x in db.execute('''SELECT u.id,u.name,u.email,u.role,u.active,
                  (SELECT count(*) FROM assistant_assignments a WHERE a.assistant_id=u.id AND a.coach_id=?) AS assignedCount
                  FROM users u JOIN team_owners o ON o.user_id=u.id
                  WHERE o.coach_id=? ORDER BY u.role,u.name''',(u['id'],u['id']))]
        for st in base['staff']:
            if st['role']=='parent':st['assignedCount']=db.execute('''SELECT count(*) FROM parent_links p JOIN students s ON s.id=p.student_id
                WHERE p.parent_id=? AND s.coach_id=?''',(st['id'],u['id'])).fetchone()[0]
        base['staffAssignments']=[dict(x) for x in db.execute('''SELECT a.assistant_id AS assistantId,
                 a.student_id AS studentId,a.can_edit AS canEdit FROM assistant_assignments a WHERE a.coach_id=?''',(u['id'],))]
        base['parentLinks']=[dict(x) for x in db.execute('''SELECT p.parent_id AS parentId,p.student_id AS studentId
                 FROM parent_links p JOIN students s ON p.student_id=s.id WHERE s.coach_id=?''',(u['id'],))]
    for s in students:
        base['insights'].append(analyze_student(s,tasks,base['exams'],base['studentTopics'],
                               base['studySessions'],base['periodGoals'],base['meetings']))
    return base


def refresh_notifications(db,u,insights):
    today=local_today().isoformat()
    for ins in insights:
        for warn in ins['alerts']:
            if u['role'] not in ('coach','assistant'):continue
            dedupe=f"{today}:{ins['studentId']}:{warn['code']}"
            db.execute('''INSERT OR IGNORE INTO notifications(id,recipient_id,dedupe_key,kind,title,body,student_id,created_at)
                   VALUES(?,?,?,?,?,?,?,?)''',(uid(),u['id'],dedupe,warn['code'],warn['title'],warn['detail'],ins['studentId'],now()))

@router.get('/snapshot')
def v1_snapshot(u=Depends(current_user)):
    staff=u['role'] in ('coach','assistant')
    with connect(read=True) as db:
        snap=compute_snapshot(db,u)
        # Permissions are response-specific, not stored in exportable per-student data.
        if u['role']=='coach':
            snap['studentPermissions']={s['id']: True for s in snap['students']}
            snap['coachingResources']=[dict(r) for r in db.execute('SELECT id,name,subject,publisher,edition,resource_type,level,description FROM resource_library WHERE coach_id=? AND archived=0 ORDER BY name',(u['id'],))]
        elif u['role']=='assistant':
            ids={s['id'] for s in snap['students']}
            snap['studentPermissions']={r['student_id']: bool(r['can_edit']) for r in db.execute(
                'SELECT student_id,can_edit FROM assistant_assignments WHERE assistant_id=?',(u['id'],)) if r['student_id'] in ids}
        if u['role'] in ('coach','student'):
            ids=[s['id'] for s in snap['students']]
            snap['resourceLinks']=sql_rows(db,'SELECT l.task_id AS taskId,l.start_unit AS startUnit,l.end_unit AS endUnit,a.start_unit AS actualStart,a.end_unit AS actualEnd FROM task_resource_links l JOIN tasks t ON t.id=l.task_id LEFT JOIN task_resource_actual a ON a.task_id=l.task_id WHERE t.student_id IN (:ids)',ids)
            pref=db.execute('SELECT quiet_start,quiet_end FROM ecosystem_preferences WHERE user_id=?',(u['id'],)).fetchone()
            snap['notificationPreferences']=dict(pref) if pref else {'quiet_start':1260,'quiet_end':540}
        if u['role'] in ('coach','assistant','student'):
            snap['actionPlans']=[plan_for(s,ins,snap,local_today()) for s,ins in zip(snap['students'],snap['insights'])]
        if staff:
            snap['todayWorkspace']=today_workspace(snap)
        else:
            snap['notifications']=scoped_notifications(db,u,[s['id'] for s in snap['students']])
        from .measurement import extend_snapshot
        extend_snapshot(db,u,snap)
        from .premium import enrich
        enrich(db,u,snap)
    if staff:
        with connect(write=True) as db:
            allowed=set(eligible_ids(db,u))
            insights=[ins for ins in snap['insights'] if ins['studentId'] in allowed]
            refresh_notifications(db,u,insights)
            snap['notifications']=scoped_notifications(db,u,[ins['studentId'] for ins in insights])
    return snap


def scoped_notifications(db,u,student_ids):
    marks=','.join('?' for _ in student_ids)
    return [dict(row) for row in db.execute(f'''SELECT id,kind,title,body,student_id AS studentId,
        read_at AS readAt,created_at AS createdAt FROM notifications WHERE recipient_id=?
        AND (student_id IS NULL OR student_id IN ({marks})) ORDER BY created_at DESC LIMIT 80''',
        (u['id'],*student_ids))]

@router.patch('/students/{sid}/profile')
def update_profile(sid:str,p:ProfilePatch,u=Depends(current_user)):
    with connect(write=True) as db:
        s=grant(db,u,sid,write=True)
        changes=p.model_dump(exclude_unset=True)
        if not changes:http_error(422,'Değişiklik bulunamadı.')
        if u['role']!='coach' and PRIVATE_PROFILE.intersection(changes):http_error(403,'Özel alanları yalnızca sorumlu koç değiştirebilir.')
        if u['role']=='assistant' and ('name' in changes or 'track' in changes):http_error(403,'Bu alanı yalnızca sorumlu koç değiştirebilir.')
        photo_changed='photoBase64' in changes
        if photo_changed:
            from .profile_media import photo_bytes
            photo=photo_bytes(changes.pop('photoBase64'))
            db.execute('UPDATE students SET profile_photo=? WHERE id=?',(photo,sid))
        if any(v is None for k,v in changes.items() if k not in {'rankMin','rankMax','estimatedRank','targetTytNet','targetAytNet','targetYdtNet'}):
            http_error(422,'Bu alan boş olamaz.')
        a=changes.get('rankMin',s['rank_min']); b=changes.get('rankMax',s['rank_max'])
        if a and b and a>b:http_error(422,'En küçük sıralama üst sınırdan büyük olamaz.')
        fields=[f'{FIELD_MAP.get(key,key)}=?' for key in changes]
        if fields:db.execute(f"UPDATE students SET {','.join(fields)} WHERE id=?",(*changes.values(),sid))
        if 'profileTheme' in changes:
            from .profile_media import legacy_theme
            db.execute('UPDATE students SET profile_theme=? WHERE id=?',(legacy_theme(changes['profileTheme']),sid))
        audit(db,u['id'],'update_profile','student',sid)
    return {'ok':True}

@router.post('/topics',status_code=201)
def create_topic(p:TopicIn,u=Depends(coach)):
    with connect(write=True) as db:
        existing=db.execute('''SELECT id FROM topics WHERE owner_id=? AND exam_type=? AND subject=? AND unit=? AND title=?''',
                            (u['id'],p.examType,p.subject.strip(),p.unit.strip(),p.title.strip())).fetchone()
        if existing:http_error(409,'Bu konu zaten mevcut.')
        tid=uid()
        db.execute('INSERT INTO topics(id,owner_id,exam_type,subject,unit,title,created_at) VALUES(?,?,?,?,?,?,?)',
                   (tid,u['id'],p.examType,p.subject.strip(),p.unit.strip(),p.title.strip(),now()))
        audit(db,u['id'],'create_topic','topic',tid)
    return {'id':tid}

@router.put('/students/{sid}/topics/{tid}')
def change_topic(sid:str,tid:str,p:TopicStatusIn,u=Depends(current_user)):
    with connect(write=True) as db:
        s=grant(db,u,sid,write=u['role']!='student')
        if u['role'] not in ('coach','assistant'):http_error(403,'Konu planını yalnızca yetkili koç veya asistan düzenler.')
        if p.status=='mastered':http_error(409,'Pekiştirme için iki konu testi ve koç onaylı doğrulama gereklidir.')
        topic_access(db,tid,s)
        note_value=p.notes
        db.execute('''INSERT INTO student_topics(student_id,topic_id,status,priority,next_review,notes,updated_at)
              VALUES(?,?,?,?,?,?,?) ON CONFLICT(student_id,topic_id) DO UPDATE SET status=excluded.status,
              priority=excluded.priority,next_review=excluded.next_review,notes=excluded.notes,updated_at=excluded.updated_at''',
              (sid,tid,p.status,p.priority,p.nextReview.isoformat() if p.nextReview else None,note_value,now()))
        if p.status!='mastered':
            from .measurement import event_now
            db.execute('DELETE FROM topic_verifications WHERE student_id=? AND topic_id=?',(sid,tid))
            db.execute('''INSERT INTO topic_evidence_resets(student_id,topic_id,reset_at) VALUES(?,?,?)
              ON CONFLICT(student_id,topic_id) DO UPDATE SET reset_at=excluded.reset_at''',
              (sid,tid,event_now()))
        audit(db,u['id'],'topic_status','topic',tid)
    return {'ok':True}

@router.put('/exams/{eid}/errors')
def update_exam_errors(eid:str,p:ErrorIn,u=Depends(current_user)):
    coach_or_assistant(u)
    with connect(write=True) as db:
        ex=db.execute('SELECT * FROM exams WHERE id=?',(eid,)).fetchone()
        if not ex:http_error(404,'Deneme bulunamadı.')
        student=grant(db,u,ex['student_id'],write=True)
        subjects={x['name']:x for x in json.loads(ex['sections_json'])}
        seen=set();totals={sub:[0,0] for sub in subjects}
        for er in p.errors:
            if er.topicId in seen:http_error(422,'Bir konu birden fazla yazılamaz.')
            seen.add(er.topicId)
            topic=topic_access(db,er.topicId,student)
            if topic['exam_type']!=ex['type'] or topic['subject'] not in subjects:
                http_error(422,'Konu sınav türü ve dersle uyumlu olmalıdır.')
            totals[topic['subject']][0]+=er.wrongCount
            totals[topic['subject']][1]+=er.blankCount
        from .insights import EXAM_CAPACITY
        sizes=EXAM_CAPACITY.get(ex['type'],{})
        if any(subject not in sizes for subject in subjects):http_error(422,'Kayıtlı deneme ders yapısı geçersiz.')
        for subject,(wr,blank) in totals.items():
            sub=subjects[subject]
            if wr>sub['wrong'] or blank>sizes[subject]-sub['wrong']-sub['correct']:
                http_error(422,'Konu bazlı hata sayısı dersin toplamını aşıyor.')
        db.execute('DELETE FROM exam_errors WHERE exam_id=?',(eid,))
        for er in p.errors:
            db.execute('''INSERT INTO exam_errors(exam_id,topic_id,wrong_count,blank_count,note)
                  VALUES(?,?,?,?,?)''',(eid,er.topicId,er.wrongCount,er.blankCount,er.note))
            if er.wrongCount or er.blankCount:
                db.execute('DELETE FROM topic_verifications WHERE student_id=? AND topic_id=?',(student['id'],er.topicId))
                from .measurement import event_now
                db.execute('''INSERT INTO topic_evidence_resets(student_id,topic_id,reset_at) VALUES(?,?,?)
                    ON CONFLICT(student_id,topic_id) DO UPDATE SET reset_at=excluded.reset_at''',
                    (student['id'],er.topicId,event_now()))
                db.execute('''INSERT INTO student_topics(student_id,topic_id,status,priority,updated_at)
                  VALUES(?,?,'missing','high',?) ON CONFLICT(student_id,topic_id) DO UPDATE
                  SET status='missing',priority='high',updated_at=excluded.updated_at''',(student['id'],er.topicId,now()))
        audit(db,u['id'],'exam_errors','exam',eid)
    return {'ok':True,'markedMissing':sum(bool(e.wrongCount or e.blankCount) for e in p.errors)}

@router.post('/tasks',status_code=201)
def new_task(p:TaskInV1,u=Depends(current_user)):
    coach_or_assistant(u)
    with connect(write=True) as db:
        s=grant(db,u,p.studentId,write=True)
        old=replay(db,u,p,'create-task')
        if old is not None:return old
        if p.topicId:
            top=topic_access(db,p.topicId,s)
            if top['subject']!=p.subject:http_error(422,'Görevin dersi ile konunun dersi uyuşmuyor.')
        tid=uid()
        db.execute('''INSERT INTO tasks(id,student_id,created_by,date,subject,title,minutes,topic_id,
             kind,priority,difficulty,question_goal,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
             (tid,p.studentId,u['id'],p.date.isoformat(),p.subject,p.title,p.minutes,p.topicId,p.kind,p.priority,p.difficulty,p.questionGoal,now()))
        db.execute('UPDATE tasks SET approval_mode=?,min_accuracy=?,min_completion=?,resource_name=?,page_range=? WHERE id=?',(p.approvalMode,p.minAccuracy,p.minCompletion,p.resourceName.strip(),p.pageOrTestRange.strip(),tid))
        if p.startMinute is not None:
            end=p.startMinute+p.minutes; day=p.date.isoformat()
            if end>1440 or p.date<local_today():http_error(422,'Geçerli gelecek planı ve aynı gün içinde bitiş gerekli.')
            if db.execute('SELECT 1 FROM schedule_blocks b JOIN tasks t ON t.id=b.task_id WHERE t.student_id=? AND t.date=? AND b.start_minute<? AND b.start_minute+t.minutes>?',(s['id'],day,end,p.startMinute)).fetchone() or db.execute('SELECT 1 FROM availability_blocks WHERE student_id=? AND day=? AND start_minute<? AND end_minute>?',(s['id'],day,end,p.startMinute)).fetchone():http_error(409,'Saat çakışması.')
            db.execute('INSERT INTO schedule_blocks(task_id,start_minute) VALUES(?,?)',(tid,p.startMinute))
        from .unified import attach
        attach(db,tid,p.workflowType,p.autoRepeat)
        audit(db,u['id'],'create','task',tid)
        return receipt(db,u,p,'create-task',{'id':tid})

@router.put('/tasks/{tid}')
def edit_task(tid:str,p:TaskEditV1,u=Depends(current_user)):
    coach_or_assistant(u)
    with connect(write=True) as db:
        task=db.execute('SELECT * FROM tasks WHERE id=?',(tid,)).fetchone()
        if not task:http_error(404,'Görev bulunamadı.')
        s=grant(db,u,task['student_id'],write=True)
        if p.topicId and topic_access(db,p.topicId,s)['subject']!=p.subject:http_error(422,'Konu dersi uyuşmuyor.')
        if task['review_status']!='assigned' or db.execute('SELECT 1 FROM task_results WHERE task_id=?',(tid,)).fetchone():http_error(409,'Sonuç gönderilmiş görevin planı değiştirilemez; yeni görev atayın.')
        from .unified import metadata
        if metadata(db,tid) and (p.topicId!=task['topic_id'] or p.kind!=task['kind']):http_error(409,'Akademik görev türü veya konusu değiştirilemez; yeni görev oluşturun.')
        if metadata(db,tid).get('workflowType') in ('missing','repeat') and not 1<=p.questionGoal<=300:http_error(422,'Ölçüm görevi 1–300 soru hedefi gerektirir.')
        db.execute('''UPDATE tasks SET date=?,subject=?,title=?,minutes=?,topic_id=?,kind=?,priority=?,difficulty=?,question_goal=?,version=version+1
            WHERE id=?''',(p.date.isoformat(),p.subject,p.title,p.minutes,p.topicId,p.kind,p.priority,p.difficulty,p.questionGoal,tid))
        db.execute('UPDATE tasks SET approval_mode=?,min_accuracy=?,min_completion=?,resource_name=?,page_range=? WHERE id=?',(p.approvalMode if 'approvalMode' in p.model_fields_set else task['approval_mode'],p.minAccuracy if 'minAccuracy' in p.model_fields_set else task['min_accuracy'],p.minCompletion if 'minCompletion' in p.model_fields_set else task['min_completion'],p.resourceName.strip() if 'resourceName' in p.model_fields_set else task['resource_name'],p.pageOrTestRange.strip() if 'pageOrTestRange' in p.model_fields_set else task['page_range'],tid))
        audit(db,u['id'],'edit','task',tid)
    return {'ok':True}

@router.post('/study-sessions',status_code=201)
def add_study(p:StudyIn,u=Depends(current_user)):
    if u['role']=='parent':http_error(403,'Veli çalışma kaydı ekleyemez.')
    with connect(write=True) as db:
        if u['role']=='student':
            s=grant(db,u,p.studentId)
        else:
            grant(db,u,p.studentId,write=True)
            http_error(403,'Çalışma kaydını yalnızca öğrenci ekleyebilir.')
        old=replay(db,u,p,'create-study')
        if old is not None:return old
        if p.date>local_today():http_error(422,'Gerçekleşen çalışma tarihi gelecekte olamaz.')
        if p.topicId and require_assigned_topic(db,s,p.topicId)['subject']!=p.subject:
            http_error(422,'Çalışmanın dersi ile konu eşleşmiyor.')
        ident=uid()
        db.execute('''INSERT INTO study_sessions(id,student_id,created_by,date,subject,minutes,note,created_at,topic_id)
            VALUES(?,?,?,?,?,?,?,?,?)''',(ident,p.studentId,u['id'],p.date.isoformat(),p.subject,p.minutes,p.note,now(),p.topicId))
        audit(db,u['id'],'study','session',ident)
        return receipt(db,u,p,'create-study',{'id':ident})

@router.delete('/study-sessions/{ident}')
def delete_study(ident:str,u=Depends(current_user)):
    with connect(write=True) as db:
        row=db.execute('SELECT student_id,created_by FROM study_sessions WHERE id=?',(ident,)).fetchone()
        if not row:http_error(404,'Kayıt bulunamadı.')
        if u['role']=='student':
            grant(db,u,row['student_id'])
            if row['created_by']!=u['id']:http_error(403,'Yalnızca kendi kaydınızı silebilirsiniz.')
        else:
            grant(db,u,row['student_id'],write=True)
            http_error(403,'Öğrencinin çalışma kaydını yalnızca öğrenci silebilir.')
        if db.execute('SELECT 1 FROM task_work_sessions WHERE session_id=?',(ident,)).fetchone():http_error(409,'Göreve bağlı oturumu görev ayrıntısından güncelleyin.')
        db.execute('DELETE FROM study_sessions WHERE id=?',(ident,))
        audit(db,u['id'],'delete','session',ident)
    return {'ok':True}

@router.put('/period-goals')
def upsert_goal(p:GoalIn,u=Depends(current_user)):
    coach_or_assistant(u)
    with connect(write=True) as db:
        grant(db,u,p.studentId,write=True)
        when=p.periodStart
        if (p.periodType=='week' and when.weekday()!=0) or (p.periodType=='month' and when.day!=1):
            http_error(422,'Hafta hedefi pazartesi, ay hedefi ayın ilk günü başlamalı.')
        db.execute('''INSERT INTO period_goals(student_id,period_type,period_start,minutes_goal,questions_goal,exams_goal)
         VALUES(?,?,?,?,?,?) ON CONFLICT(student_id,period_type,period_start) DO UPDATE SET
         minutes_goal=excluded.minutes_goal,questions_goal=excluded.questions_goal,exams_goal=excluded.exams_goal''',
         (p.studentId,p.periodType,when.isoformat(),p.minutesGoal,p.questionsGoal,p.examsGoal))
        audit(db,u['id'],'goal','student',p.studentId)
    return {'ok':True}

@router.post('/meetings',status_code=201)
def create_meeting(p:MeetingInV1,u=Depends(current_user)):
    coach_or_assistant(u)
    with connect(write=True) as db:
        s=grant(db,u,p.studentId,write=True)
        old=replay(db,u,p,'create-meeting')
        if old is not None:return old
        ident=uid()
        db.execute('''INSERT INTO meetings(id,student_id,coach_id,date,time,topic,notes,agenda,decisions,next_steps,shared_summary,created_at)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',(ident,p.studentId,s['coach_id'],p.date.isoformat(),p.time,p.topic,p.privateNotes,
                p.agenda,p.decisions,p.nextSteps,p.sharedSummary,now()))
        audit(db,u['id'],'create','meeting',ident)
        return receipt(db,u,p,'create-meeting',{'id':ident})

@router.post('/motivation',status_code=201)
def add_motivation(p:MotivationIn,u=Depends(current_user)):
    coach_or_assistant(u)
    with connect(write=True) as db:
        grant(db,u,p.studentId,write=True)
        old=replay(db,u,p,'create-motivation')
        if old is not None:return old
        ident=uid()
        db.execute('''INSERT INTO motivation_messages(id,student_id,author_id,message,created_at)
         VALUES(?,?,?,?,?)''',(ident,p.studentId,u['id'],p.message,now()))
        audit(db,u['id'],'motivation','student',p.studentId)
        return receipt(db,u,p,'create-motivation',{'id':ident})

@router.post('/coach/team',status_code=201)
def add_team_member(p:TeamIn,u=Depends(coach)):
    email=p.email.lower().strip()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email):http_error(422,'Geçerli e-posta girin.')
    if len(set(p.studentIds))!=len(p.studentIds):http_error(422,'Öğrenci tekrarı var.')
    with connect(write=True) as db:
        for sid in p.studentIds:grant(db,u,sid,owner_only=True)
        ident=uid()
        try:
            db.execute('INSERT INTO users(id,email,role,name,active,created_at) VALUES(?,?,?,?,0,?)',
                (ident,email,p.role,p.name,now()))
            db.execute('INSERT INTO team_owners(coach_id,user_id) VALUES(?,?)',(u['id'],ident))
            for sid in p.studentIds:
                if p.role=='parent':
                    db.execute('INSERT INTO parent_links(parent_id,student_id) VALUES(?,?)',(ident,sid))
                else:
                    db.execute('INSERT INTO assistant_assignments(assistant_id,coach_id,student_id,can_edit) VALUES(?,?,?,?)',
                               (ident,u['id'],sid,int(p.canEdit)))
            invite=issue_invite(db,ident)
            audit(db,u['id'],'invite_'+p.role,'user',ident)
        except sqlite3.IntegrityError:http_error(409,'E-posta zaten kullanılıyor.')
    return {'id':ident,'email':email,'invitation':invite,'expiresHours':72}

@router.put('/coach/team/{user_id}/assignments')
def team_assignments(user_id:str,p:TeamAssignment,u=Depends(coach)):
    with connect(write=True) as db:
        member=db.execute('SELECT id,role FROM users WHERE id=?',(user_id,)).fetchone()
        if not member or member['role'] not in ('assistant','parent'):http_error(404,'Üye bulunamadı.')
        if len(set(p.studentIds))!=len(p.studentIds):http_error(422,'Öğrenci tekrarı var.')
        for sid in p.studentIds: grant(db,u,sid,owner_only=True)
        linked=db.execute('SELECT 1 FROM team_owners WHERE coach_id=? AND user_id=?',(u['id'],user_id)).fetchone()
        if not linked:http_error(404,'Üye bu koça bağlı değil.')
        if member['role']=='assistant':
            db.execute('DELETE FROM assistant_assignments WHERE assistant_id=? AND coach_id=?',(user_id,u['id']))
            for sid in p.studentIds:
                db.execute('INSERT INTO assistant_assignments(assistant_id,coach_id,student_id,can_edit) VALUES(?,?,?,?)',
                           (user_id,u['id'],sid,int(p.canEdit)))
        else:
            db.execute('''DELETE FROM parent_links WHERE parent_id=? AND student_id IN
               (SELECT id FROM students WHERE coach_id=?)''',(user_id,u['id']))
            for sid in p.studentIds:db.execute('INSERT INTO parent_links(parent_id,student_id) VALUES(?,?)',(user_id,sid))
        audit(db,u['id'],'assign','user',user_id)
    return {'ok':True}

@router.post('/coach/team/{user_id}/invite')
def reissue_team_invite(user_id:str,u=Depends(coach)):
    with connect(write=True) as db:
        member=db.execute('SELECT id,role,email,active FROM users WHERE id=?',(user_id,)).fetchone()
        if not member or member['role'] not in ('assistant','parent'):http_error(404,'Üye bulunamadı.')
        linked=db.execute('SELECT 1 FROM team_owners WHERE coach_id=? AND user_id=?',(u['id'],user_id)).fetchone()
        if not linked:http_error(404,'Üye bulunamadı.')
        if member['active']:http_error(409,'Hesap zaten etkin.')
        code=issue_invite(db,user_id)
        audit(db,u['id'],'reinvite','user',user_id)
    return {'email':member['email'],'invitation':code,'expiresHours':72}

@router.post('/coach/team/{user_id}/deactivate')
def team_deactivate(user_id:str,u=Depends(coach)):
    with connect(write=True) as db:
        link=db.execute('SELECT 1 FROM team_owners WHERE coach_id=? AND user_id=?',(u['id'],user_id)).fetchone()
        if not link:http_error(404,'Üye bulunamadı.')
        db.execute('UPDATE users SET active=0 WHERE id=?',(user_id,))
        db.execute('DELETE FROM sessions WHERE user_id=?',(user_id,))
        db.execute('DELETE FROM invitations WHERE user_id=?',(user_id,))
        audit(db,u['id'],'deactivate','user',user_id)
    return {'ok':True}

@router.post('/coach/students/{sid}/archive')
def archive_student(sid:str,u=Depends(coach)):
    with connect(write=True) as db:
        s=grant(db,u,sid,owner_only=True)
        db.execute('UPDATE students SET archived=1 WHERE id=?',(sid,))
        if s['user_id']:
            db.execute('UPDATE users SET active=0 WHERE id=?',(s['user_id'],))
            db.execute('DELETE FROM sessions WHERE user_id=?',(s['user_id'],))
            db.execute('DELETE FROM invitations WHERE user_id=?',(s['user_id'],))
        audit(db,u['id'],'archive','student',sid)
    return {'ok':True,'note':'Arşivleme kalıcı silme değildir.'}

@router.post('/coach/students/{sid}/consent')
def record_consent(sid:str,p:ConsentIn,u=Depends(coach)):
    with connect(write=True) as db:
        grant(db,u,sid,owner_only=True)
        db.execute('''INSERT INTO student_consents(student_id,consent_status,source,recorded_at,recorded_by)
          VALUES(?,?,?,?,?) ON CONFLICT(student_id) DO UPDATE SET consent_status=excluded.consent_status,
          source=excluded.source,recorded_at=excluded.recorded_at,recorded_by=excluded.recorded_by''',
          (sid,p.status,p.source,now(),u['id']))
        audit(db,u['id'],'consent_record','student',sid)
    return {'ok':True,'notice':'Bu yalnızca beyan kaydıdır; hukuki geçerliliği kendiliğinden sağlamaz.'}

@router.patch('/notifications/read')
def mark_read(p:MarkRead,u=Depends(current_user)):
    with connect(write=True) as db:
        for ident in p.ids:
            db.execute('UPDATE notifications SET read_at=? WHERE id=? AND recipient_id=?',(now(),ident,u['id']))
    return {'ok':True}

@router.post('/auth/change-password')
def change_password(p:ChangePassword,response:Response,u=Depends(current_user)):
    if p.oldPassword==p.newPassword:http_error(422,'Yeni şifre eskisinden farklı olmalıdır.')
    from argon2 import exceptions as argon_errors
    with connect(write=True) as db:
        user=db.execute('SELECT password_hash FROM users WHERE id=?',(u['id'],)).fetchone()
        try: valid=bool(user and user['password_hash'] and hasher.verify(user['password_hash'],p.oldPassword))
        except (argon_errors.VerifyMismatchError,argon_errors.VerificationError):valid=False
        if not valid:http_error(403,'Mevcut şifre yanlış.')
        db.execute('UPDATE users SET password_hash=? WHERE id=?',(hasher.hash(p.newPassword),u['id']))
        db.execute('DELETE FROM sessions WHERE user_id=?',(u['id'],))
        audit(db,u['id'],'change_password','user',u['id'])
    response.delete_cookie('pusula_session',path='/')
    return {'ok':True,'note':'Tüm cihazlarda yeniden giriş yapmanız gerekir.'}

@router.get('/students/{sid}/export.json')
def student_export(sid:str,u=Depends(current_user)):
    with connect(write=True) as db:
        grant(db,u,sid)
        snap=compute_snapshot(db,u,sid)
        from .measurement import extend_snapshot
        extend_snapshot(db,u,snap)
        # Every exported collection is scoped to the selected student, never the entire coach portfolio.
        exported={'students','tasks','exams','meetings','studentTopics','studySessions',
                  'periodGoals','motivation','insights','consents','examSubmissions','taskReviewEvents','taskResultHistory','taskResults','topicAssessments','topicVerifications','achievement'}
        content={}
        for key,value in snap.items():
            if key in ('notifications','staff','staffAssignments','parentLinks','examErrors','topics'):
                continue
            if key in exported:
                content[key]=[row for row in value if row.get('studentId',row.get('id'))==sid]
            else:
                content[key]=value
        content['examErrors']=[r for r in snap['examErrors'] if r['examId'] in {ex['id'] for ex in content['exams']}]
        used_topics={r['topicId'] for r in content['studentTopics']} | {r['topicId'] for r in content['examErrors']} | {r['topicId'] for r in content['topicAssessments']}
        content['topics']=[t for t in snap['topics'] if t['id'] in used_topics]
        audit(db,u['id'],'export','student',sid)
    return Response(json.dumps(content,ensure_ascii=False,indent=2),media_type='application/json',
        headers={'Content-Disposition':f'attachment; filename="pusula_ogrenci_{sid[:8]}.json"','Cache-Control':'no-store'})

@router.get('/students/{sid}/report.pdf')
def student_report(sid:str,period:Literal['week','month','all']='month',preview:bool=False,u=Depends(current_user)):
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Table,TableStyle,Spacer,KeepTogether,PageBreak
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet,ParagraphStyle
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.units import mm
    with connect(write=True) as db:
        grant(db,u,sid)
        snap=compute_snapshot(db,u,sid)
        from .measurement import extend_snapshot
        extend_snapshot(db,u,snap)
        student=next(s for s in snap['students'] if s['id']==sid)
        ins=next(x for x in snap['insights'] if x['studentId']==sid)
        audit(db,u['id'],'report','student',sid)
    local=local_today();begin=(local-timedelta(days=local.weekday())) if period=='week' else (local.replace(day=1) if period=='month' else date(2000,1,1))
    period_name={'week':'Haftalık','month':'Aylık','all':'Tüm dönem'}[period]
    start,end=begin.isoformat(),local.isoformat()
    exams=[e for e in snap['exams'] if start<=e['date']<=end]
    tasks=[t for t in snap['tasks'] if start<=t['date']<=end]
    sessions=[x for x in snap['studySessions'] if start<=x['date']<=end]
    font_path=Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')
    bold_path=Path('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf')
    if not font_path.exists():font_path=Path('C:/Windows/Fonts/arial.ttf')
    if not font_path.exists():http_error(500,'PDF için Unicode font bulunamadı.')
    if 'PusulaSans' not in pdfmetrics.getRegisteredFontNames():pdfmetrics.registerFont(TTFont('PusulaSans',str(font_path)))
    if bold_path.exists() and 'PusulaBold' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('PusulaBold',str(bold_path)))
    bold_font='PusulaBold' if 'PusulaBold' in pdfmetrics.getRegisteredFontNames() else 'PusulaSans'
    styles=getSampleStyleSheet(); styles.add(ParagraphStyle(name='TitleP',fontName=bold_font,fontSize=19,leading=26,textColor=colors.HexColor('#14314a'),spaceAfter=10))
    styles.add(ParagraphStyle(name='NormalP',fontName='PusulaSans',fontSize=10,leading=15,spaceAfter=7))
    styles.add(ParagraphStyle(name='H2P',fontName=bold_font,fontSize=12,leading=17,textColor=colors.HexColor('#0b827e'),spaceBefore=15,spaceAfter=8,keepWithNext=True))
    buf=io.BytesIO();doc=SimpleDocTemplate(buf,pagesize=(210*mm,297*mm),leftMargin=18*mm,rightMargin=18*mm,topMargin=20*mm,bottomMargin=17*mm)
    story=[]
    def para(txt,style='NormalP'):return Paragraph(html_escape(str(txt)),styles[style])
    def p(txt,style='NormalP'):story.append(para(txt,style))
    def section(title):p(title,'H2P')
    def t(rows,widths):
        obj=Table([[para(cell) for cell in row] for row in rows],colWidths=widths,repeatRows=1,hAlign='LEFT')
        obj.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#e8f4f1')),('VALIGN',(0,0),(-1,-1),'TOP'),
           ('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f4f7fa')]),('LINEBELOW',(0,0),(-1,0),.8,colors.HexColor('#16826f')),('LINEBELOW',(0,1),(-1,-1),.3,colors.HexColor('#e1e8ec')),('BOTTOMPADDING',(0,0),(-1,-1),7),('TOPPADDING',(0,0),(-1,-1),7)]))
        story.append(obj)
    from reportlab.graphics.shapes import Drawing,Rect,String,Line,PolyLine,Circle
    cover=Drawing(174*mm,105*mm)
    cover.add(Rect(0,0,174*mm,105*mm,fillColor=colors.HexColor('#17264c'),strokeColor=None))
    cover.add(Rect(0,0,174*mm,5*mm,fillColor=colors.HexColor('#0b827e'),strokeColor=None))
    cover.add(String(12*mm,88*mm,'PUSULA  /  YKS',fontName=bold_font,fontSize=16,fillColor=colors.white))
    cover.add(String(12*mm,50*mm,'Akademik gelişim',fontName=bold_font,fontSize=25,fillColor=colors.white))
    cover.add(String(12*mm,35*mm,'ve öğrenme kanıtları',fontName=bold_font,fontSize=21,fillColor=colors.HexColor('#85e3d3')))
    story.append(cover);story.append(Spacer(1,12*mm))
    p(student['name'],'TitleP')
    p(f"{period_name} rapor | {begin.strftime('%d.%m.%Y')} – {local.strftime('%d.%m.%Y')}")
    p(f"Sınıf: {student['grade']} | Alan: {student['track']}")
    p('Kayıtlı veriler ve koç onayları; bağımsız sınav doğrulaması veya başarı tahmini değildir.')
    story.append(PageBreak())
    p('PUSULA  •  AKADEMİK ÖZET','TitleP')
    p(f"{period_name} gelişim raporu | {student['name']} | {local.strftime('%d.%m.%Y')}")
    p(f"Sınıf: {student['grade']} | Alan: {student['track']} | Hedef: {student['targetUniversity']} – {student['target']}")
    section('Çalışma gerçekleşmeleri')
    t([['Görev tamamlanma','Planlı görev süresi','Gerçek kayıtlı çalışma'],
       [f"{sum(x['done'] for x in tasks)} / {len(tasks)}",f"{sum(x['minutes'] for x in tasks)} dk",f"{sum(x['minutes'] for x in sessions)} dk"]],
      [57*mm,57*mm,60*mm])
    section('Görev ve konu öğrenme ölçümleri')
    selected_task_ids={task['id'] for task in tasks}
    task_results=[r for r in snap['taskResults'] if r['taskId'] in selected_task_ids]
    result_questions=sum(r['correct']+r['wrong']+r['blank'] for r in task_results)
    result_correct=sum(r['correct'] for r in task_results)
    p(f"Çözüm sonucu girilen görev: {len(task_results)}. Koç onaylı: {sum(t['reviewStatus']=='approved' for t in tasks)}; inceleme bekleyen: {sum(t['reviewStatus']=='submitted' for t in tasks)}; geçmiş tamamlanma: {sum(t['reviewStatus']=='legacy' for t in tasks)}. "
      f"Beyan edilen soru: {result_questions}; doğru: {result_correct}; "
      f"soru doğruluğu: {round(100*result_correct/result_questions,1) if result_questions else 'veri yok' }.")
    topic_tests=[r for r in snap['topicAssessments'] if start<=r['date']<=end]
    if topic_tests:
        t([['Tarih','Konu','Test ve sonuç']]+[
            [r['date'],next((k['title'] for k in snap['topics'] if k['id']==r['topicId']),'Konu'),
             f"{'İlk' if r['stage']=='initial' else 'Tekrar'} · {r['correct']}/{r['correct']+r['wrong']+r['blank']} doğru"]
            for r in topic_tests[:18]],[40*mm,73*mm,61*mm])
    else:p('Bu dönemde kayıtlı konu testi yok.')
    verified=sum(x['studentId']==sid for x in snap['topicVerifications'])
    p(f'Koç onaylı pekiştirilmiş konu sayısı: {verified}. Öğrencinin görev işaretlemesi tek başına öğrenme kanıtı değildir.')
    p('Ölçümler kullanıcı beyanıdır; soru sonucunun bağımsız doğrulaması yapılmadı.')
    section('Deneme sonuçları')
    if exams:
        t([['Tarih','Sınav','Toplam net']]+[[e['date'],e['type'],str(total_net(e))] for e in sorted(exams,key=lambda x:(x['date'],x.get('recordOrder',0)),reverse=True)[:25]],
          [57*mm,57*mm,60*mm])
    else:p('Seçilen dönemde deneme bulunamadı.')
    section('Gelişim / durum')
    for typ in ('TYT','AYT','YDT'):
        series=sorted((e for e in exams if e['type']==typ),key=lambda e:(e['date'],e.get('recordOrder',0)))
        if len(series)<2:continue
        signature=lambda e:tuple(sorted(x['name'] for x in e['subjects']))
        series=[e for e in series if signature(e)==signature(series[-1])][-8:]
        if len(series)<2:continue
        vals=[total_net(e) for e in series]; lo=min(0,min(vals)); hi=max(1,max(vals))
        chart=Drawing(174*mm,42*mm)
        chart.add(String(0,39*mm,typ+' • karşılaştırılabilir netler',fontName=bold_font,fontSize=10,fillColor=colors.HexColor('#17264c')))
        for fraction in (0,.5,1):
            y=10*mm+fraction*23*mm
            chart.add(Line(15*mm,y,166*mm,y,strokeColor=colors.HexColor('#dce5ed'),strokeWidth=.5))
            chart.add(String(0,y-2,f'{lo+(hi-lo)*fraction:.1f}',fontName='PusulaSans',fontSize=7,fillColor=colors.HexColor('#526477')))
        pts=[(16*mm+i*146*mm/(len(vals)-1),10*mm+(v-lo)*23*mm/max(1,hi-lo)) for i,v in enumerate(vals)]
        chart.add(PolyLine([v for xy in pts for v in xy],strokeColor=colors.HexColor('#0b827e'),strokeWidth=2))
        for (x,y),v in zip(pts,vals):chart.add(Circle(x,y,2,fillColor=colors.HexColor('#0b827e'),strokeColor=None))
        chart.add(String(12*mm,2*mm,series[0]['date'],fontName='PusulaSans',fontSize=8))
        chart.add(String(162*mm,2*mm,series[-1]['date'],fontName='PusulaSans',fontSize=8,textAnchor='end'))
        chart.add(String(162*mm,35*mm,f'Son: {vals[-1]:g}',fontName='PusulaSans',fontSize=9,textAnchor='end'))
        story.append(chart)

    for typ,c in ins['comparison'].items():p(f"{typ}: Son deneme {c['current']} net; önceki denemeye göre değişim {c['delta']:+g} net.")
    for typ,series in ins['series'].items():
        subjects=series.get('subjects',{})
        if subjects:
            section(f'{typ} ders karşılaştırması (son iki deneme)')
            rows=[['Ders','Son net','Önceki net','Fark']]
            for subject,history in subjects.items():
                latest=history[-1]['net'];previous=history[-2]['net'] if len(history)>1 else None
                rows.append([subject,str(latest),'—' if previous is None else str(previous),
                             '—' if previous is None else f'{latest-previous:+.2f}'])
            t(rows,[54*mm,40*mm,40*mm,40*mm])
    p(f"Çalışma serisi: {ins['streak']} gün | Eksik konu: {ins['topics']['missing']} | Tekrarı gelen konu: {ins['topics']['reviewDue']}")
    plan=plan_for(student,ins,snap,local)
    section('Konu bazlı akademik öncelikler (son 5 denemeye göre)')
    if not plan['hasTopicEvidence']:
        p('Son denemelerde konu etiketiyle işaretli yanlış bulunmuyor; ders netinden konu eksikliği tahmin edilmedi.')
    if plan['topicRecommendations']:
        rows=[['Konu','Gerekçe','Durum']]
        for rec in plan['topicRecommendations'][:6]:
            rows.append([f"{rec['examType']} {rec['subject']} / {rec['title']}",
                '; '.join(rec['reasons']) or 'Koç değerlendirmesi',
                {'missing':'Eksik','learning':'Çalışılıyor','review':'Tekrar/ölçme','mastered':'Pekiştirildi'}.get(rec['status'],rec['status'])])
        t(rows,[59*mm,81*mm,34*mm])
    else:p('İşaretlenmiş eksik konu veya tekrarı gelmiş konu bulunmuyor.')
    section('Koç eylem özeti')
    p(f"Bu dönem: {sum(bool(x['done']) for x in tasks)} / {len(tasks)} görev tamamlandı; "
      f"{sum(x['minutes'] for x in sessions)} dakika çalışma kaydı; {plan['overdueTasks']} geciken görev.")
    for gap in plan['goalGaps']:
        if gap['target'] is not None:
            p(f"{gap['examType']}: net hedefi {gap['target']}; " +
              (f"güncel {gap['current']}, hedefe kalan {gap['remaining']} net."
               if gap['current'] is not None else 'henüz deneme sonucu yok.'))
    p('Bu öneriler kayıtlı akademik verilere dayanır; görev bitirmek konunun öğrenildiğini ispatlamaz, ölçme gerekir.')

    section('Koçluk odak noktaları')
    for warn in ins['alerts'][:8]:p('• '+warn['title']+' — '+warn['detail'])
    if not ins['alerts']:p('Otomatik uyarı bulunmuyor. Bu, öğrenci hakkında klinik veya pedagojik kesin değerlendirme değildir.')
    section('Paylaşılan koç değerlendirmesi')
    shared=[m for m in snap['meetings'] if start<=m['date']<=end and m.get('sharedSummary')]
    for m in shared[:5]:p(m['date']+' — '+m['sharedSummary'])
    if not shared:p('Bu dönemde paylaşılan görüşme özeti bulunmuyor.')
    def footer(canvas, document):
        canvas.saveState()
        canvas.setFont('PusulaSans',7.4)
        canvas.setFillColor(colors.HexColor('#657789'))
        canvas.drawString(18*mm,13*mm,'Pusula YKS • Kayıtlı verilere dayalı akademik izleme raporu; puan/sıralama tahmini değildir.')
        canvas.drawRightString(192*mm,13*mm,str(document.page))
        canvas.restoreState()
    doc.build(story,onFirstPage=footer,onLaterPages=footer)
    buf.seek(0)
    return StreamingResponse(buf,media_type='application/pdf',headers={'Content-Disposition':f'{"inline" if preview else "attachment"}; filename="pusula_rapor_{sid[:8]}_{period}.pdf"',
             'Cache-Control':'no-store'})

class ExamInV1(Strict):
    clientRequestId:str|None=Field(default=None,min_length=16,max_length=100,pattern=r"^[A-Za-z0-9_-]+$")
    studentId:str
    date:date
    type:Literal['TYT','AYT','YDT']
    examName:str=Field(default='',max_length=160)
    rank:int|None=Field(default=None,ge=1,le=5000000)
    participantCount:int|None=Field(default=None,ge=1,le=5000000)
    subjects:list=Field(min_length=1,max_length=15)

@router.post('/exams',status_code=201)
def add_exam_v1(p:ExamInV1,u=Depends(current_user)):
    with connect(write=True) as db:
        return insert_exam(db,p,u)

def insert_exam(db,p,u,linked_task_id=None):
    from .exam_identity import existing_exam, matching_submissions
    if u['role']!='student':coach_or_assistant(u)
    if p.date>local_today():http_error(422,'Deneme tarihi gelecekte olamaz.')
    s=grant(db,u,p.studentId,write=u['role']!='student')
    old=replay(db,u,p,'create-exam')
    if old is not None:return old
    key=p.type if p.type!='AYT' else 'AYT-'+s['track']
    expected=SUBJECTS.get(key)
    if expected is None:http_error(422,'Bu öğrenci için sınav türü uygun değil.')
    if len(p.subjects)!=len(expected):http_error(422,'Ders sayısı uyuşmuyor.')
    clean=[]
    for item,(name,maximum) in zip(p.subjects,expected):
        if not isinstance(item,dict) or not {'name','correct','wrong'}<=set(item) or set(item)-{'name','correct','wrong','minutes','strategy'} or item['name']!=name:
            http_error(422,'Ders adları veya sırası geçersiz.')
        c=item['correct'];w=item['wrong']
        if type(c) is not int or type(w) is not int or c<0 or w<0 or c+w>maximum:
            http_error(422,'Doğru/yanlış sayısı geçersiz.')
        section={'name':name,'correct':c,'wrong':w}
        if 'minutes' in item:
            m=item['minutes']
            if type(m) is not int or not 0<=m<=180:http_error(422,'Ders süresi geçersiz.')
            section['minutes']=m
        if 'strategy' in item:
            if item['strategy'] not in ('normal','second_pass','time_shortage'):http_error(422,'Deneme stratejisi geçersiz.')
            section['strategy']=item['strategy']
        clean.append(section)
    if sum(x.get('minutes',0) for x in clean)> {'TYT':165,'AYT':180,'YDT':120}[p.type]:http_error(422,'Ders süreleri sınav süresini aşıyor.')
    if p.rank and p.participantCount and p.rank>p.participantCount:http_error(422,'Sıralama katılımcı sayısını aşamaz.')
    payload={'date':p.date.isoformat(),'type':p.type,'subjects':clean,'examName':p.examName.strip(),'rank':p.rank,'participantCount':p.participantCount}
    if existing_exam(db,p.studentId,payload):http_error(409,'Bu deneme zaten kayıtlı.')
    matches=matching_submissions(db,p.studentId,payload)
    for m in matches:
        link=db.execute('SELECT task_id FROM task_exam_links WHERE submission_id=?',(m['id'],)).fetchone()
        if link and link['task_id']!=linked_task_id:http_error(409,'Bu deneme bağlı görev üzerinden bildirilmelidir.')
    if any(r['status'] in ('submitted','approved') for r in matches):http_error(409,'Bu deneme için mevcut bildirim var; inceleme merkezini kullanın.')
    eid=uid()
    if u['role']=='student':
        previous=next((r['id'] for r in matches if r['status']=='returned'),None)
        db.execute('INSERT INTO exam_submissions(id,student_id,actor_id,payload_json,created_at,previous_id) VALUES(?,?,?,?,?,?)',(eid,p.studentId,u['id'],json.dumps(payload,ensure_ascii=False),now(),previous))
        audit(db,u['id'],'submit','exam_submission',eid)
        return receipt(db,u,p,'create-exam',{'id':eid,'status':'submitted'})
    db.execute('''INSERT INTO exams(id,student_id,created_by,date,type,sections_json,exam_name,rank,participant_count,created_at)
      VALUES(?,?,?,?,?,?,?,?,?,?)''',(eid,p.studentId,u['id'],p.date.isoformat(),p.type,
      json.dumps(clean,ensure_ascii=False),p.examName.strip(),p.rank,p.participantCount,now()))
    audit(db,u['id'],'create','exam',eid)
    return receipt(db,u,p,'create-exam',{'id':eid})

@router.get('/students/{sid}/plan-suggestions')
def plan_suggestions(sid:str,u=Depends(current_user)):
    coach_or_assistant(u)
    with connect(read=True) as db:
        grant(db,u,sid,write=True)
        rows=db.execute('''SELECT t.id AS topicId,t.exam_type AS examType,t.subject,t.title,
        st.status,st.priority,st.next_review AS nextReview,
        COALESCE((SELECT SUM(e.wrong_count*2+e.blank_count) FROM exam_errors e
         JOIN exams x ON x.id=e.exam_id WHERE x.student_id=? AND e.topic_id=t.id),0) AS errorWeight
        FROM student_topics st JOIN topics t ON t.id=st.topic_id
        WHERE st.student_id=? AND st.status!='mastered' ''',(sid,sid)).fetchall()
        items=[]
        for row in rows:
            r=dict(row);r['reviewDue']=bool(r['nextReview'] and r['nextReview']<=local_today().isoformat())
            r['score']=(5 if r['priority']=='high' else 2 if r['priority']=='medium' else 0)+min(15,r['errorWeight'])+(4 if r['reviewDue'] else 0)
            r['suggestion']=('Tekrar' if r['reviewDue'] or r['status']=='review' else 'Konu çalışması')
            items.append(r)
    items.sort(key=lambda x:(-x['score'],x['subject'],x['title']))
    return {'studentId':sid,'suggestions':items[:15],
       'method':'Öncelik, işaretlenmiş deneme hataları ve tekrar tarihine dayalı açıklanabilir kural; otomatik görev oluşturulmaz.'}

# ---------------------------------------------------------------------------
# Academic action centre: coach-authorized recommendations and batch operations.
# These endpoints never infer topic errors from a subject's total net.
# ---------------------------------------------------------------------------
class QuickTopicTask(Strict):
    date:dt_date|None=None
    minutes:int=Field(default=45,ge=5,le=900)
    questionGoal:int=Field(default=25,ge=0,le=3000)

class BulkTaskIn(Strict):
    _valid_labels = field_validator('subject', 'title')(validate_task_text)
    studentIds:list[str]=Field(min_length=1,max_length=100)
    date:date
    subject:str=Field(min_length=2,max_length=80)
    title:str=Field(min_length=2,max_length=200)
    minutes:int=Field(ge=5,le=900)
    topicId:str|None=None
    questionGoal:int=Field(default=0,ge=0,le=3000)
    kind:Literal['practice','review','exam','reading']='practice'
    priority:Literal['low','medium','high']='medium'

@router.get('/students/{sid}/decision-support')
def student_decisions(sid:str,u=Depends(current_user)):
    if u['role']=='parent':http_error(403,'Koç veya öğrenci erişimi gerekiyor.')
    with connect(read=True) as db:
        grant(db,u,sid)
        snap=compute_snapshot(db,u)
        pos=next((n for n,s in enumerate(snap['students']) if s['id']==sid),None)
        if pos is None:http_error(404,'Öğrenci bulunamadı.')
        return plan_for(snap['students'][pos],snap['insights'][pos],snap,local_today())

@router.get('/coach/today')
def today_decisions(u=Depends(current_user)):
    coach_or_assistant(u)
    with connect(read=True) as db:
        snap=compute_snapshot(db,u)
        snap['studentPermissions']={}
        if u['role']=='coach':
            snap['studentPermissions']={s['id']:True for s in snap['students']}
        else:
            snap['studentPermissions']={r['student_id']:bool(r['can_edit']) for r in db.execute(
                'SELECT student_id,can_edit FROM assistant_assignments WHERE assistant_id=?',(u['id'],))}
        snap['actionPlans']=[plan_for(s,i,snap,local_today()) for s,i in zip(snap['students'],snap['insights'])]
        return today_workspace(snap)

@router.post('/students/{sid}/topics/{tid}/quick-task',status_code=201)
def quick_topic_task(sid:str,tid:str,p:QuickTopicTask,u=Depends(current_user)):
    coach_or_assistant(u)
    with connect(write=True) as db:
        s=grant(db,u,sid,write=True)
        topic=topic_access(db,tid,s)
        existing_state=db.execute('SELECT status,priority FROM student_topics WHERE student_id=? AND topic_id=?',
                                  (sid,tid)).fetchone()
        if not existing_state:http_error(422,'Bu konu öğrenci için henüz işaretlenmedi.')
        if existing_state['status']=='mastered':http_error(422,'Pekiştirilen konu için önce durumu değerlendirin.')
        due=p.date or local_today()
        exists=db.execute('''SELECT id FROM tasks WHERE student_id=? AND topic_id=? AND date=?
                             AND done=0 LIMIT 1''',(sid,tid,due.isoformat())).fetchone()
        if exists:http_error(409,'Bu tarihte aynı konu için açık bir görev zaten var.')
        kind='review' if existing_state['status']=='review' else 'practice'
        title=f"{topic['title']} — {'tekrar ve mini ölçme' if kind=='review' else 'konu çalışması'}"
        task_id=uid()
        db.execute('''INSERT INTO tasks(id,student_id,created_by,date,subject,title,minutes,topic_id,
                 kind,priority,difficulty,question_goal,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                 (task_id,sid,u['id'],due.isoformat(),topic['subject'],title,p.minutes,tid,kind,
                  'high' if existing_state['priority']=='high' else 'medium','medium',p.questionGoal,now()))
        audit(db,u['id'],'quick_topic_task','task',task_id)
        return {'id':task_id,'studentId':sid,'topicId':tid,'date':due.isoformat(),
                'notice':'Konu öğrenildi sayılmaz; sonraki denemede tekrar ölçülmelidir.'}

@router.post('/coach/tasks/bulk',status_code=201)
def create_bulk_tasks(p:BulkTaskIn,u=Depends(current_user)):
    coach_or_assistant(u)
    if len(set(p.studentIds))!=len(p.studentIds):http_error(422,'Aynı öğrenci birden fazla seçilemez.')
    with connect(write=True) as db:
        for sid in p.studentIds:
            s=grant(db,u,sid,write=True)
            if p.topicId and topic_access(db,p.topicId,s)['subject']!=p.subject:
                http_error(422,'Toplu görev konusu ile ders uyuşmuyor.')
        # Validate authorization for ALL students before checking duplicates:
        # an unrelated student's existence is never revealed by an early 409.
        for sid in p.studentIds:
            if db.execute('''SELECT 1 FROM tasks WHERE student_id=? AND date=? AND subject=?
                            AND title=? AND done=0''',(sid,p.date.isoformat(),p.subject,p.title)).fetchone():
                http_error(409,'Seçilen öğrencilerden biri için bu görev zaten açık.')
        created=[]
        for sid in p.studentIds:
            task_id=uid()
            db.execute('''INSERT INTO tasks(id,student_id,created_by,date,subject,title,minutes,topic_id,
                kind,priority,difficulty,question_goal,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                (task_id,sid,u['id'],p.date.isoformat(),p.subject,p.title,p.minutes,p.topicId,p.kind,
                 p.priority,'medium',p.questionGoal,now()))
            audit(db,u['id'],'bulk_create','task',task_id)
            created.append({'id':task_id,'studentId':sid})
        return {'count':len(created),'tasks':created}
