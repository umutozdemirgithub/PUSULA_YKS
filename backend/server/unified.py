"""Task-bound evidence. A single approved task yields at most one linked measurement."""
from datetime import date,timedelta
from .db import audit,now
from .app import uid,http_error
from .insights import local_today

KINDS={'missing':'practice','repeat':'review','test':'practice','study':'practice','exam':'exam','errors':'practice','reading':'reading','video':'practice','other':'practice'}

def attach(db, task_id, category, auto_repeat=False):
    if category is None:return
    task=db.execute('SELECT * FROM tasks WHERE id=?',(task_id,)).fetchone()
    if category not in KINDS or task['kind']!=KINDS[category]:http_error(422,'Görev türü uyuşmuyor.')
    stage={'missing':'initial','repeat':'retention'}.get(category)
    if stage and (not task['topic_id'] or not 1<=task['question_goal']<=300):http_error(422,'Eksik konu / tekrar için konu ve 1–300 soru hedefi seçin.')
    if auto_repeat and stage!='initial':http_error(422,'Otomatik tekrar yalnız eksik konu çalışmasında kullanılabilir.')
    if stage:
        sid,tid=task['student_id'],task['topic_id']
        st=db.execute('SELECT status FROM student_topics WHERE student_id=? AND topic_id=?',(sid,tid)).fetchone()
        if stage=='initial' and st and st['status']=='mastered':http_error(409,'Pekiştirilmiş konuyu önce koç konu planında yeniden açmalıdır.')
        db.execute("INSERT INTO student_topics(student_id,topic_id,status,priority,next_review,updated_at) VALUES(?,?,?,?,?,?) ON CONFLICT(student_id,topic_id) DO NOTHING",(sid,tid,'missing' if stage=='initial' else 'review',task['priority'],task['date'],now()))
    db.execute('INSERT INTO task_workflows(task_id,category,stage,auto_repeat) VALUES(?,?,?,?)',(task_id,category,stage,int(auto_repeat)))

def validate_work(db,task,p):
    w=db.execute('SELECT * FROM task_workflows WHERE task_id=?',(task['id'],)).fetchone()
    if not w or not w['stage']:return
    if not 1<=p.correct+p.wrong+p.blank<=300:http_error(422,'Bu görev 1–300 soru sonucu gerektirir.')
    if w['stage']=='retention':
        from .measurement import evidence_rows,effective_policy
        policy=effective_policy(db,task['student_id'],task['topic_id'])
        # An ordinary coach-assigned repetition may be planned early, but cannot be
        # reported as retention before the required separation from the latest initial.
        initials=[r for r in evidence_rows(db,task['student_id'],task['topic_id']) if r['stage']=='initial']
        if initials:
            first=max(initials,key=lambda r:(r['assessment_date'],r['recorded_at']))
            if p.date<date.fromisoformat(first['assessment_date'])+timedelta(days=policy['delay_days']):http_error(422,'Tekrar ölçümü için gerekli gün aralığı henüz dolmadı.')
        if p.date<date.fromisoformat(task['date']):http_error(422,'Tekrar görevi planlanan tarihten önce bildirilemez.')

def approved_evidence(db,task_id,actor):
    """Called in the existing task approval transaction (manual or automatic)."""
    from .measurement import event_now,effective_policy,passed
    w=db.execute('SELECT * FROM task_workflows WHERE task_id=?',(task_id,)).fetchone()
    if not w or not w['stage'] or w['assessment_id']:return
    task=db.execute('SELECT * FROM tasks WHERE id=?',(task_id,)).fetchone()
    r=db.execute('SELECT r.*,s.date FROM task_results r JOIN task_work_sessions l ON l.task_id=r.task_id JOIN study_sessions s ON s.id=l.session_id WHERE r.task_id=?',(task_id,)).fetchone()
    if not r or not 1<=r['correct']+r['wrong']+r['blank']<=300:return
    sid,tid=task['student_id'],task['topic_id'];stamp=event_now();ident=uid();stage=w['stage']
    db.execute('INSERT INTO topic_assessments(id,student_id,topic_id,assessment_date,stage,correct,wrong,blank,note,recorded_by,recorded_at,actual_minutes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(ident,sid,tid,r['date'],stage,r['correct'],r['wrong'],r['blank'],r['note'],r['recorded_by'],stamp,r['actual_minutes']))
    db.execute('UPDATE task_workflows SET assessment_id=? WHERE task_id=?',(ident,task_id))
    db.execute('DELETE FROM topic_verifications WHERE student_id=? AND topic_id=?',(sid,tid))
    policy=effective_policy(db,sid,tid)
    ok=passed({**dict(r),'stage':stage},policy)
    due=max(local_today(),date.fromisoformat(r['date'])+timedelta(days=policy['delay_days']))
    db.execute('UPDATE student_topics SET status=?,next_review=?,updated_at=? WHERE student_id=? AND topic_id=?',('review' if ok else 'learning',str(due) if ok and stage=='initial' else None,now(),sid,tid))
    audit(db,actor,'task_measurement','topic',tid)
    if stage!='initial' or not ok or not w['auto_repeat']:return
    # Preserve a coach-planned open repeat, never duplicate it.
    if db.execute("SELECT 1 FROM tasks t JOIN task_workflows w ON w.task_id=t.id WHERE t.student_id=? AND t.topic_id=? AND w.stage='retention' AND t.done=0",(sid,tid)).fetchone():return
    new_id=uid();title=db.execute('SELECT title FROM topics WHERE id=?',(tid,)).fetchone()[0]+' — Konu tekrarı'
    db.execute('INSERT INTO tasks(id,student_id,created_by,date,subject,title,minutes,topic_id,kind,priority,difficulty,question_goal,created_at,approval_mode,min_accuracy,min_completion,resource_name,page_range) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(new_id,sid,task['created_by'],str(due),task['subject'],title,task['minutes'],tid,'review',task['priority'],task['difficulty'],task['question_goal'],now(),'manual',task['min_accuracy'],task['min_completion'],'',''))
    attach(db,new_id,'repeat');db.execute('UPDATE task_workflows SET source_task_id=? WHERE task_id=?',(task_id,new_id))
    audit(db,actor,'schedule_repeat','task',new_id)

def metadata(db,task_id):
    w=db.execute('SELECT category,auto_repeat FROM task_workflows WHERE task_id=?',(task_id,)).fetchone()
    return {'workflowType':w['category'],'autoRepeat':bool(w['auto_repeat'])} if w else {}
