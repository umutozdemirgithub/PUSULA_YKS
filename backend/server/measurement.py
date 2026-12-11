# Evidence-based task and topic measurements; never infer mastery from task completion alone.
from datetime import date, timedelta, datetime, timezone
from typing import Literal
import hashlib
import json

from fastapi import APIRouter, Depends
from pydantic import Field, model_validator

from .app import current_user, http_error, uid
from .db import connect, now, audit
from .receipts import replay, receipt
from .features import Strict, grant, topic_access, sql_rows, require_assigned_topic, ExamInV1, insert_exam
from .insights import local_today

def event_now():return datetime.now(timezone.utc).isoformat(timespec='microseconds')

router=APIRouter(prefix='/api/v1',tags=['achievement'])

class ResultIn(Strict):
    clientRequestId:str|None=Field(default=None,min_length=16,max_length=100,pattern=r"^[A-Za-z0-9_-]+$")
    expectedTaskVersion:int|None=Field(default=None,ge=0)
    expectedRecordedAt:str|None=Field(default=None,max_length=64)
    correct:int=Field(ge=0,le=3000)
    wrong:int=Field(ge=0,le=3000)
    blank:int=Field(ge=0,le=3000)
    actualMinutes:int=Field(ge=0,le=900)
    note:str=Field(default='',max_length=500)
    @model_validator(mode='after')
    def check(self):
        if self.correct+self.wrong+self.blank > 3000:
            raise ValueError('Soru toplamı sınırı aşıyor.')
        return self

class AssessmentIn(Strict):
    clientRequestId:str|None=Field(default=None,min_length=16,max_length=100,pattern=r"^[A-Za-z0-9_-]+$")
    studentId:str
    topicId:str
    date:date
    stage:Literal['initial','retention']
    actualMinutes:int|None=Field(default=None,ge=1,le=900)
    correct:int=Field(ge=0,le=300)
    wrong:int=Field(ge=0,le=300)
    blank:int=Field(ge=0,le=300)
    note:str=Field(default='',max_length=500)
    @model_validator(mode='after')
    def check(self):
        total=self.correct+self.wrong+self.blank
        if not 1<=total<=300:raise ValueError('Konu testi en az bir soru içermelidir; en fazla 300 soru olabilir.')
        return self

class VerificationIn(Strict):
    firstAssessmentId:str|None=Field(default=None,min_length=1,max_length=64)
    secondAssessmentId:str|None=Field(default=None,min_length=1,max_length=64)

    @model_validator(mode='after')
    def check_pair(self):
        if (self.firstAssessmentId is None)!=(self.secondAssessmentId is None):
            raise ValueError('İlk ve tekrar ölçüm kimlikleri birlikte gönderilmeli.')
        return self

def valid_day(day):
    if day>local_today() or day<local_today()-timedelta(days=730):
        http_error(422,'Ölçüm tarihi gelecekten veya izin verilen aralık dışından olamaz.')

def allowed_to_report(db,u,sid):
    if u['role']=='parent':http_error(403,'Veliler ölçüm sonucu kaydedemez.')
    student=grant(db,u,sid,write=u['role']!='student')
    if u['role']!='student':http_error(403,'Öğrenci çalışma ve ölçüm sonuçlarını yalnızca öğrenci kaydedebilir.')
    return student

@router.put('/tasks/{task_id}/result')
def record_result(task_id:str,p:ResultIn,u=Depends(current_user)):
    with connect(write=True) as db:
        task=db.execute('SELECT * FROM tasks WHERE id=?',(task_id,)).fetchone()
        if not task:http_error(404,'Görev bulunamadı.')
        allowed_to_report(db,u,task['student_id'])
        http_error(409,'Sonuçları çalışma ayrıntısı üzerinden gönderin; onaylı kayıt değiştirilemez.')

class TaskWorkIn(ResultIn):
    exam:ExamInV1|None=None
    expectedTaskVersion:int=Field(ge=0)
    date:date
    actualMinutes:int=Field(ge=1,le=900)
    resourceStart:int|None=Field(default=None,ge=1,le=10000)
    resourceEnd:int|None=Field(default=None,ge=1,le=10000)
    @model_validator(mode='after')
    def evidence(self):
        if (self.resourceStart is None)!=(self.resourceEnd is None) or self.resourceStart is not None and self.resourceStart>self.resourceEnd:
            raise ValueError('Gerçekleşen kaynak aralığı geçersiz.')
        if self.correct+self.wrong+self.blank==0 and not self.note.strip():
            raise ValueError('Soru çözülmediyse yapılan çalışmayı açıklayın.')
        return self

@router.put('/tasks/{task_id}/work')
def record_task_work(task_id:str,p:TaskWorkIn,u=Depends(current_user)):
    """Commit completion, question evidence and one actual study session together."""
    valid_day(p.date)
    with connect(write=True) as db:
        task=db.execute('SELECT * FROM tasks WHERE id=?',(task_id,)).fetchone()
        if not task:http_error(404,'Görev bulunamadı.')
        allowed_to_report(db,u,task['student_id'])
        old=replay(db,u,p,'task-work:'+task_id)
        if old is not None:return old
        current=db.execute('SELECT recorded_at FROM task_results WHERE task_id=?',(task_id,)).fetchone()
        if task['version']!=p.expectedTaskVersion or (current['recorded_at'] if current else None)!=p.expectedRecordedAt:
            http_error(409,'Görev veya sonucu değişti. Yenileyip tekrar deneyin.')
        if task['review_status'] not in ('assigned','returned'):
            http_error(409,'Gönderilmiş veya onaylanmış çalışma yalnızca koç iadesiyle düzenlenebilir.')
        from .unified import validate_work,approved_evidence
        validate_work(db,task,p)
        linked_exam=db.execute('SELECT submission_id FROM task_exam_links WHERE task_id=?',(task_id,)).fetchone()
        if p.exam is not None:
            if task['kind']!='exam' or p.exam.studentId!=task['student_id'] or p.exam.date!=p.date or p.exam.clientRequestId is not None:
                http_error(422,'Deneme görevi, öğrenci ve tarih eşleşmeli; tek işlem kimliği kullanın.')
            from .features import SUBJECTS
            student=grant(db,u,task['student_id'])
            sections=SUBJECTS.get(p.exam.type if p.exam.type!='AYT' else 'AYT-'+student['track'])
            result=insert_exam(db,p.exam,u,linked_task_id=task_id)
            if not sections or sum(x.get('correct',0) for x in p.exam.subjects if isinstance(x,dict))!=p.correct or sum(x.get('wrong',0) for x in p.exam.subjects if isinstance(x,dict))!=p.wrong or sum(x[1] for x in sections)!=p.correct+p.wrong+p.blank:
                http_error(422,'Görev toplamları ile deneme sonuçları eşleşmiyor.')
            db.execute('INSERT INTO task_exam_links VALUES(?,?) ON CONFLICT(task_id) DO UPDATE SET submission_id=excluded.submission_id',(task_id,result['id']))
        elif linked_exam or (task['kind']=='exam' and db.execute("SELECT 1 FROM task_workflows WHERE task_id=? AND category='exam'",(task_id,)).fetchone()):
            http_error(422,'Deneme görevinde ders bazlı sonuçlar zorunlu.')
        if p.resourceStart is not None:
            linked=db.execute('SELECT * FROM task_resource_links WHERE task_id=?',(task_id,)).fetchone()
            if not linked or not linked['start_unit']<=p.resourceStart<=p.resourceEnd<=linked['end_unit']:http_error(422,'Gerçekleşen aralık atanan kaynağa uymuyor.')
            db.execute('INSERT INTO task_resource_actual VALUES(?,?,?) ON CONFLICT(task_id) DO UPDATE SET start_unit=excluded.start_unit,end_unit=excluded.end_unit',(task_id,p.resourceStart,p.resourceEnd))
        sid=task['student_id']; stamp=event_now()
        if current:
            prior=dict(db.execute('SELECT * FROM task_results WHERE task_id=?',(task_id,)).fetchone())
            old_session=db.execute('SELECT s.* FROM study_sessions s JOIN task_work_sessions w ON w.session_id=s.id WHERE w.task_id=?',(task_id,)).fetchone()
            prior['studySession']=dict(old_session) if old_session else None
            db.execute('INSERT INTO task_result_history(task_id,payload_json,archived_at) VALUES(?,?,?)',(task_id,json.dumps(prior,ensure_ascii=False),stamp))
        db.execute("UPDATE tasks SET done=0,review_status='submitted',completed_at=NULL,version=version+1 WHERE id=?",(task_id,))
        db.execute('INSERT INTO task_review_events(task_id,actor_id,decision,feedback,created_at,version) VALUES(?,?,?,?,?,?)',(task_id,u['id'],'submitted','',stamp,task['version']+1))
        db.execute("""INSERT INTO task_results(task_id,student_id,correct,wrong,blank,actual_minutes,note,recorded_by,recorded_at)
          VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(task_id) DO UPDATE SET correct=excluded.correct,wrong=excluded.wrong,blank=excluded.blank,
          actual_minutes=excluded.actual_minutes,note=excluded.note,recorded_by=excluded.recorded_by,recorded_at=excluded.recorded_at""",
          (task_id,sid,p.correct,p.wrong,p.blank,p.actualMinutes,p.note,u['id'],stamp))
        link=db.execute('SELECT session_id FROM task_work_sessions WHERE task_id=?',(task_id,)).fetchone()
        if link:
            session_id=link['session_id']
            db.execute('UPDATE study_sessions SET date=?,minutes=?,note=? WHERE id=?',(p.date.isoformat(),p.actualMinutes,p.note,session_id))
        else:
            session_id=uid()
            db.execute('INSERT INTO study_sessions(id,student_id,created_by,date,subject,minutes,note,created_at,topic_id) VALUES(?,?,?,?,?,?,?,?,?)',
              (session_id,sid,u['id'],p.date.isoformat(),task['subject'],p.actualMinutes,p.note,now(),task['topic_id']))
            db.execute('INSERT INTO task_work_sessions(task_id,session_id) VALUES(?,?)',(task_id,session_id))
        total=p.correct+p.wrong+p.blank
        auto=task['review_status']=='assigned' and task['priority']!='high' and task['kind']!='exam' and ((task['approval_mode']=='direct' and p.actualMinutes*100>=task['minutes']*50 and
            (not task['question_goal'] or total*100>=task['question_goal']*50) and
            (not total and not task['question_goal'] or total>0 and p.correct*100>=total*50)) or (
            task['approval_mode']=='conditional' and p.actualMinutes*100>=task['minutes']*task['min_completion'] and
            (not task['question_goal'] or total*100>=task['question_goal']*task['min_completion']) and
            (not total and not task['question_goal'] or total>0 and p.correct*100>=total*task['min_accuracy'])))
        if auto:
            db.execute("UPDATE tasks SET done=1,review_status='approved',completed_at=?,approval_source='automatic' WHERE id=?",(stamp,task_id))
            db.execute('INSERT INTO task_review_events(task_id,actor_id,decision,feedback,created_at,version) VALUES(?,?,?,?,?,?)',(task_id,u['id'],'auto_approved','Koçun görev politikası uygulandı.',stamp,task['version']+1))
            audit(db,u['id'],'auto_approved','task',task_id)
            approved_evidence(db,task_id,u['id'])
        audit(db,u['id'],'record_work','task',task_id)
        return receipt(db,u,p,'task-work:'+task_id,{'ok':True,'taskId':task_id,'sessionId':session_id,'version':task['version']+1,'reviewStatus':'approved' if auto else 'submitted'})

@router.post('/topic-assessments',status_code=201)
def record_assessment(p:AssessmentIn,u=Depends(current_user)):
    valid_day(p.date)
    with connect(write=True) as db:
        student=allowed_to_report(db,u,p.studentId)
        require_assigned_topic(db,student,p.topicId)
        total=p.correct+p.wrong+p.blank
        digest=hashlib.sha256(p.model_dump_json(exclude={'clientRequestId'} | ({'actualMinutes'} if p.actualMinutes is None else set())).encode()).hexdigest()
        if p.clientRequestId:
            old=db.execute('SELECT payload_hash,assessment_id FROM assessment_requests WHERE actor_id=? AND request_id=?',(u['id'],p.clientRequestId)).fetchone()
            if old:
                if old['payload_hash']!=digest:http_error(409,'Bu gönderim kimliği farklı bir ölçüm için kullanılmış.')
                return {'id':old['assessment_id'],'accuracyPercent':round(100*p.correct/total,1),'eligibleForVerification':total>=effective_policy(db,p.studentId,p.topicId)['min_questions'],'selfReported':True}
        if db.execute('SELECT 1 FROM tasks t JOIN task_workflows w ON w.task_id=t.id WHERE t.student_id=? AND t.topic_id=? AND w.stage IS NOT NULL',(p.studentId,p.topicId)).fetchone():http_error(409,'Bu konuda sonuç ilgili görev üzerinden bildirilmelidir.')
        # Never equate a self-reported score with a verified proctored exam.
        assessment_id=uid()
        db.execute('''INSERT INTO topic_assessments(id,student_id,topic_id,assessment_date,stage,correct,wrong,blank,note,recorded_by,recorded_at,actual_minutes)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',
            (assessment_id,p.studentId,p.topicId,p.date.isoformat(),p.stage,p.correct,p.wrong,p.blank,p.note,u['id'],event_now(),p.actualMinutes))
        # New measurement requires renewed coach review; prior approval remains in audit.
        db.execute('DELETE FROM topic_verifications WHERE student_id=? AND topic_id=?',(p.studentId,p.topicId))
        db.execute("UPDATE student_topics SET status='review',updated_at=? WHERE student_id=? AND topic_id=? AND status='mastered'",(now(),p.studentId,p.topicId))
        if p.clientRequestId:
            db.execute('INSERT INTO assessment_requests(actor_id,request_id,payload_hash,assessment_id) VALUES(?,?,?,?)',(u['id'],p.clientRequestId,digest,assessment_id))
        audit(db,u['id'],'assessment','topic',p.topicId)
        return {'id':assessment_id,'accuracyPercent':round(100*p.correct/total,1),
                'eligibleForVerification':total>=effective_policy(db,p.studentId,p.topicId)['min_questions'],'selfReported':True}

def evidence_rows(db,sid,tid):
    rows=[dict(x) for x in db.execute('SELECT * FROM topic_assessments WHERE student_id=? AND topic_id=?',(sid,tid))]
    reset=db.execute('SELECT reset_at FROM topic_evidence_resets WHERE student_id=? AND topic_id=?',(sid,tid)).fetchone()
    if reset:
        from .insights import LOCAL_TZ
        reset_day=datetime.fromisoformat(reset['reset_at']).astimezone(LOCAL_TZ).date().isoformat()
        # Date-only records cannot prove a same-day test occurred after reset.
        rows=[r for r in rows if r['recorded_at']>reset['reset_at'] and r['assessment_date']>reset_day]
    return rows

def effective_policy(db,sid,tid):
    t=db.execute('SELECT subject,unit FROM topics WHERE id=?',(tid,)).fetchone()
    for scope in ('topic:'+tid,'subject:'+t['unit'] if t and t['subject'] in ('Fen','Sosyal') else '', 'subject:'+t['subject'] if t else '', 'student'):
        row=db.execute('SELECT first_pct,second_pct,delay_days,min_questions FROM mastery_policies WHERE student_id=? AND scope=?',(sid,scope)).fetchone()
        if row:return dict(row)
    return dict(first_pct=80,second_pct=75,delay_days=2,min_questions=10)

def passed(r,policy=None):
    policy=policy or dict(first_pct=80,second_pct=75,min_questions=10)
    total=r['correct']+r['wrong']+r['blank']
    return total>=policy['min_questions'] and r['correct']*100 >= policy['first_pct' if r['stage']=='initial' else 'second_pct']*total

def verification_candidates(db,sid,tid,rows=None):
    rows=evidence_rows(db,sid,tid) if rows is None else rows
    if not rows:return None
    policy=effective_policy(db,sid,tid)
    ordered=sorted(rows,key=lambda r:(r['assessment_date'],r['recorded_at'],r['id']))
    last=ordered[-1]
    if last!=max(rows,key=lambda r:(r['recorded_at'],r['id'])) or last['stage']!='retention' or not passed(last,policy):return None
    initials=[i for i,r in enumerate(ordered[:-1]) if r['stage']=='initial']
    if not initials:return None
    idx=initials[-1];first=ordered[idx]
    if any(not passed(r,policy) for r in ordered[idx:]):return None
    # A late entry of a weak or initial test must not be hidden by its historical date.
    if any(r['recorded_at']>first['recorded_at'] and (not passed(r,policy) or r['stage']=='initial') for r in rows):return None
    if first['recorded_at']>=last['recorded_at']:return None
    if (date.fromisoformat(last['assessment_date'])-date.fromisoformat(first['assessment_date'])).days<policy['delay_days']:return None
    return first,last

@router.post('/students/{sid}/topics/{tid}/verify')
def verify_topic(sid:str,tid:str,p:VerificationIn|None=None,u=Depends(current_user)):
    if u['role'] != 'coach':http_error(403,'Konu pekiştirmesini yalnızca sorumlu koç onaylayabilir.')
    with connect(write=True) as db:
        student=grant(db,u,sid,write=True)
        topic_access(db,tid,student)
        pair=verification_candidates(db,sid,tid)
        if not pair:http_error(409,'Öğrenciye uygulanan pekiştirme eşikleri sağlanmadı.')
        first,second=pair
        if p and p.firstAssessmentId and (p.firstAssessmentId,p.secondAssessmentId)!=(first['id'],second['id']):
            http_error(409,'Ölçümler güncellendi. Yeni test çiftini inceleyip tekrar onaylayın.')
        db.execute('''INSERT INTO student_topics(student_id,topic_id,status,priority,next_review,updated_at)
            VALUES(?,?,'mastered','low',NULL,?) ON CONFLICT(student_id,topic_id) DO UPDATE SET
            status='mastered',priority='low',next_review=NULL,updated_at=excluded.updated_at''',(sid,tid,now()))
        prior_verification=db.execute('SELECT second_assessment_id FROM topic_verifications WHERE student_id=? AND topic_id=?',(sid,tid)).fetchone()
        db.execute('''INSERT INTO topic_verifications(student_id,topic_id,first_assessment_id,second_assessment_id,confirmed_by,confirmed_at)
            VALUES(?,?,?,?,?,?) ON CONFLICT(student_id,topic_id) DO UPDATE SET
            first_assessment_id=excluded.first_assessment_id,second_assessment_id=excluded.second_assessment_id,
            confirmed_by=excluded.confirmed_by,confirmed_at=excluded.confirmed_at''',(sid,tid,first['id'],second['id'],u['id'],now()))
        db.execute('INSERT INTO mastery_policy_history(student_id,topic_id,first_id,second_id,policy_json,coach_id,created_at) VALUES(?,?,?,?,?,?,?)',(sid,tid,first['id'],second['id'],json.dumps(effective_policy(db,sid,tid)),u['id'],now()))
        from .ecosystem import plan_repeats
        if not prior_verification or prior_verification['second_assessment_id']!=second['id']:
            plan_repeats(db,sid,'topic',tid,local_today())
        audit(db,u['id'],'verified_mastery','topic',tid)
        return {'ok':True,'studentId':sid,'topicId':tid,'status':'mastered','basis':'two_assessments_and_coach_approval'}

def extend_snapshot(db,u,snap):
    # Only authorized students; parents receive summary, never free-text notes.
    ids=[s['id'] for s in snap.get('students',[])]
    snap['taskReviewEvents']=[];snap['taskResultHistory']=[];snap['taskResults']=[];snap['topicAssessments']=[];snap['topicVerifications']=[];snap['achievement']=[]
    if not ids:return
    result_rows=sql_rows(db,'''SELECT task_id AS taskId,student_id AS studentId,correct,wrong,blank,
         actual_minutes AS actualMinutes,note,recorded_at AS recordedAt
         FROM task_results WHERE student_id IN (:ids)''',ids)
    assessment_rows=sql_rows(db,'''SELECT id,student_id AS studentId,topic_id AS topicId,
         assessment_date AS date,stage,correct,wrong,blank,note,actual_minutes AS actualMinutes,recorded_at AS recordedAt
         FROM topic_assessments WHERE student_id IN (:ids) ORDER BY assessment_date DESC''',ids)
    if u['role']=='parent':
        for record in result_rows+assessment_rows:record.pop('note',None)
    snap['taskResults']=result_rows
    if u['role']!='parent':
        snap['taskResultHistory']=sql_rows(db,"SELECT h.task_id AS taskId,t.student_id AS studentId,h.payload_json,h.archived_at AS archivedAt FROM task_result_history h JOIN tasks t ON t.id=h.task_id WHERE t.student_id IN (:ids) ORDER BY h.id",ids)
        for h in snap['taskResultHistory']:
            r=json.loads(h.pop('payload_json'))
            h['result']={k:r.get(k) for k in ('actual_minutes','correct','wrong','blank','note','recorded_at')}
    snap['taskReviewEvents']=sql_rows(db,"SELECT e.task_id AS taskId,t.student_id AS studentId,e.decision,e.feedback,e.created_at AS createdAt,e.version FROM task_review_events e JOIN tasks t ON t.id=e.task_id WHERE t.student_id IN (:ids) ORDER BY e.id",ids) if u['role']!='parent' else []
    statuses={t['id']:t['reviewStatus'] for t in snap['tasks']}
    for r in result_rows:r['reviewStatus']=statuses.get(r['taskId'],'assigned')
    for a in assessment_rows:
        link=db.execute('SELECT task_id FROM task_workflows WHERE assessment_id=?',(a['id'],)).fetchone()
        if link:a['taskId']=link['task_id']
    snap['topicAssessments']=assessment_rows
    verified=sql_rows(db,'''SELECT student_id AS studentId,topic_id AS topicId,confirmed_at AS confirmedAt,
        first_assessment_id AS firstAssessmentId,second_assessment_id AS secondAssessmentId
        FROM topic_verifications WHERE student_id IN (:ids)''',ids)
    snap['topicVerifications']=verified
    for sid in ids:
        tasks=[t for t in snap['tasks'] if t['studentId']==sid]
        results=[r for r in result_rows if r['studentId']==sid]
        assessments=[r for r in assessment_rows if r['studentId']==sid]
        questions=sum(r['correct']+r['wrong']+r['blank'] for r in results)
        tested=sum(r['correct']+r['wrong']+r['blank'] for r in assessments)
        snap['achievement'].append({
            'studentId':sid,'assignedTasks':len(tasks),'completedTasks':sum(t['done'] for t in tasks),
            'tasksWithEvidence':len(results),
            'reportedQuestions':questions,'approvedQuestions':sum(r['correct']+r['wrong']+r['blank'] for r in results if r['reviewStatus']=='approved'),'reportedCorrect':sum(r['correct'] for r in results),
            'reportedTaskMinutes':sum(r['actualMinutes'] for r in results),
            'taskAccuracyPercent':round(100*sum(r['correct'] for r in results)/questions,1) if questions else None,
            'assessmentCount':len(assessments), 'assessmentQuestions':tested,
            'assessmentAccuracyPercent':round(100*sum(r['correct'] for r in assessments)/tested,1) if tested else None,
            'verifiedTopics':sum(v['studentId']==sid for v in verified),
            'disclaimer':'Görev sonucu ve konu testi öğrenci/koç beyanıdır; doğrulanmış sınav sonucu değildir.'})

class ReviewIn(Strict):
    decision:Literal['approved','returned']
    feedback:str=Field(default='',max_length=1000)
    expectedTaskVersion:int=Field(ge=0)
    @model_validator(mode='after')
    def reason(self):
        if self.decision=='returned' and not self.feedback.strip():raise ValueError('İade gerekçesi zorunlu.')
        return self

@router.post('/tasks/{task_id}/review')
def review_task(task_id:str,p:ReviewIn,u=Depends(current_user)):
    if u['role']!='coach':http_error(403,'Yalnız sorumlu koç inceleyebilir.')
    with connect(write=True) as db:
        task=db.execute('SELECT * FROM tasks WHERE id=?',(task_id,)).fetchone()
        if not task:http_error(404,'Görev bulunamadı.')
        grant(db,u,task['student_id'],write=True)
        if task['version']!=p.expectedTaskVersion:http_error(409,'Görev değişti; yenileyin.')
        if task['review_status']!='submitted':http_error(409,'Yalnız inceleme bekleyen görev değerlendirilebilir.')
        if not db.execute('SELECT 1 FROM task_results WHERE task_id=?',(task_id,)).fetchone():http_error(409,'Öğrenci sonucu yok.')
        linked=db.execute('SELECT submission_id FROM task_exam_links WHERE task_id=?',(task_id,)).fetchone()
        if linked:review_exam_in_transaction(db,linked['submission_id'],p,u)
        stamp=event_now();approved=p.decision=='approved'
        db.execute("UPDATE tasks SET review_status=?,done=?,completed_at=?,version=version+1,approval_source='manual' WHERE id=?",(p.decision,int(approved),stamp if approved else None,task_id))
        db.execute('INSERT INTO task_review_events(task_id,actor_id,decision,feedback,created_at,version) VALUES(?,?,?,?,?,?)',(task_id,u['id'],p.decision,p.feedback.strip(),stamp,task['version']+1))
        audit(db,u['id'],p.decision,'task',task_id)
        if not approved:db.execute('DELETE FROM task_resource_actual WHERE task_id=?',(task_id,))
        if approved:
            from .unified import approved_evidence
            approved_evidence(db,task_id,u['id'])
        return {'ok':True,'reviewStatus':p.decision,'version':task['version']+1}

class ExamReviewIn(Strict):
    decision:Literal['approved','returned']
    feedback:str=Field(default='',max_length=1000)
    @model_validator(mode='after')
    def reason(self):
        if self.decision=='returned' and not self.feedback.strip():raise ValueError('İade gerekçesi zorunlu.')
        return self

@router.post('/exam-submissions/{ident}/review')
def review_exam(ident:str,p:ExamReviewIn,u=Depends(current_user)):
    if u['role']!='coach':http_error(403,'Yalnız sorumlu koç inceleyebilir.')
    with connect(write=True) as db:
        linked=db.execute('SELECT t.student_id FROM task_exam_links l JOIN tasks t ON t.id=l.task_id WHERE l.submission_id=?',(ident,)).fetchone()
        if linked:
            grant(db,u,linked['student_id'],write=True)
            http_error(409,'Bağlı denemeyi görev inceleme ekranından değerlendirin.')
        return review_exam_in_transaction(db,ident,p,u)

def review_exam_in_transaction(db,ident,p,u):
    row=db.execute('SELECT * FROM exam_submissions WHERE id=?',(ident,)).fetchone()
    if not row:http_error(404,'Deneme bildirimi bulunamadı.')
    grant(db,u,row['student_id'],write=True)
    if row['status']!='submitted':http_error(409,'Bildirim daha önce incelenmiş.')
    eid=None
    if p.decision=='approved':
        x=json.loads(row['payload_json'])
        from .exam_identity import existing_exam
        if existing_exam(db,row['student_id'],x):http_error(409,'Bu deneme zaten onaylı kayıtlarda var.')
        eid=uid()
        db.execute('INSERT INTO exams(id,student_id,created_by,date,type,sections_json,exam_name,rank,participant_count,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)',(eid,row['student_id'],row['actor_id'],x['date'],x['type'],json.dumps(x['subjects'],ensure_ascii=False),x['examName'],x['rank'],x['participantCount'],row['created_at']))
    db.execute('UPDATE exam_submissions SET status=?,feedback=?,reviewed_at=?,reviewer_id=?,exam_id=? WHERE id=?',(p.decision,p.feedback.strip(),event_now(),u['id'],eid,ident))
    audit(db,u['id'],p.decision,'exam_submission',ident)
    return {'ok':True,'examId':eid,'status':p.decision}
