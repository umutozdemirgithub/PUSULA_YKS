"""Additional role-scoped coaching workflows."""
import base64,binascii,json,hashlib
from datetime import date,timedelta,datetime
from typing import Literal
from fastapi import APIRouter,Depends,Response,HTTPException
from pydantic import Field,model_validator,ValidationError
from .app import current_user,http_error,uid
from .db import connect,audit,now
from .features import Strict,grant,topic_access,eligible_ids,sql_rows,TaskInV1
from .measurement import valid_day,review_task,ReviewIn
from .insights import local_today,net,LOCAL_TZ
from .receipts import replay,receipt
router=APIRouter(prefix='/api/v1/coaching',tags=['coaching'])
def role(u,r):
    if u['role']!=r:http_error(403,'Bu işlem için rolünüz yetkili değil.')
def monday(d):
    if d.weekday()!=0:http_error(422,'Hafta başlangıcı pazartesi olmalı.')
    return d
class Policy(Strict):
    scope:str=Field(default='student',max_length=100)
    firstPercent:int=Field(default=80,ge=40,le=100)
    secondPercent:int=Field(default=75,ge=40,le=100)
    delayDays:int=Field(default=2,ge=1,le=30)
    minQuestions:int=Field(default=10,ge=5,le=300)
@router.put('/students/{sid}/policy')
def set_policy(sid:str,p:Policy,u=Depends(current_user)):
    role(u,'coach')
    with connect(write=True) as db:
        s=grant(db,u,sid,write=True)
        if p.scope.startswith('topic:'):topic_access(db,p.scope[6:],s)
        elif p.scope.startswith('subject:'):
            if not db.execute('SELECT 1 FROM topics WHERE (subject=? OR (subject IN (\'Fen\',\'Sosyal\') AND unit=?)) AND (owner_id IS NULL OR owner_id=?)',(p.scope[8:],p.scope[8:],u['id'])).fetchone():http_error(422,'Ders bulunamadı.')
        elif p.scope!='student':http_error(422,'Geçersiz kapsam.')
        db.execute('INSERT INTO mastery_policies VALUES(?,?,?,?,?,?) ON CONFLICT(student_id,scope) DO UPDATE SET first_pct=excluded.first_pct,second_pct=excluded.second_pct,delay_days=excluded.delay_days,min_questions=excluded.min_questions',(sid,p.scope,p.firstPercent,p.secondPercent,p.delayDays,p.minQuestions));audit(db,u['id'],'set_policy','student',sid)
    return {'ok':True}
@router.get('/students/{sid}/catalog')
def catalog(sid:str,u=Depends(current_user)):
    if u['role'] not in ('coach','student'):http_error(403,'Katalog erişimi yok.')
    with connect(read=True) as db:
        s=grant(db,u,sid)
        return [dict(r) for r in db.execute('SELECT id,subject,unit,title,exam_type AS examType FROM topics WHERE owner_id IS NULL OR owner_id=? ORDER BY exam_type,subject,title',(s['coach_id'],))]
class Proposal(Strict):
    clientRequestId:str|None=Field(default=None,min_length=16,max_length=100,pattern=r'^[A-Za-z0-9_-]+$')
    studentId:str
    topicId:str
    date:date
    minutes:int=Field(ge=1,le=900)
    correct:int=Field(default=0,ge=0,le=300)
    wrong:int=Field(default=0,ge=0,le=300)
    blank:int=Field(default=0,ge=0,le=300)
    note:str=Field(min_length=1,max_length=400)
    @model_validator(mode='after')
    def validate_total(self):
        if self.correct+self.wrong+self.blank>300 or not self.note.strip():raise ValueError('Geçersiz çalışma.')
        return self
@router.post('/proposals',status_code=201)
def propose(p:Proposal,u=Depends(current_user)):
    role(u,'student');valid_day(p.date)
    with connect(write=True) as db:
        s=grant(db,u,p.studentId);t=topic_access(db,p.topicId,s)
        old=replay(db,u,p,'topic-proposal')
        if old is not None:return old
        if db.execute("SELECT 1 FROM topic_proposals WHERE student_id=? AND topic_id=? AND status='submitted'",(p.studentId,p.topicId)).fetchone():http_error(409,'Bu konu için bekleyen öneri var.')
        ident=uid();session=uid()
        db.execute('INSERT INTO study_sessions(id,student_id,created_by,date,subject,minutes,note,created_at,topic_id) VALUES(?,?,?,?,?,?,?,?,NULL)',(session,p.studentId,u['id'],p.date.isoformat(),t['subject'],p.minutes,p.note,now()))
        payload=p.model_dump(mode='json',exclude={'clientRequestId'});payload['sessionId']=session
        db.execute('INSERT INTO topic_proposals(id,student_id,topic_id,payload_json,created_at) VALUES(?,?,?,?,?)',(ident,p.studentId,p.topicId,json.dumps(payload,ensure_ascii=False),now()));audit(db,u['id'],'propose','topic',p.topicId)
        return receipt(db,u,p,'topic-proposal',{'id':ident,'status':'submitted'})
class Decision(Strict):
    decision:Literal['approved','returned']
    feedback:str=Field(default='',max_length=500)
    @model_validator(mode='after')
    def feedback_required(self):
        if self.decision=='returned' and not self.feedback.strip():raise ValueError('Gerekçe gerekli.')
        return self
@router.post('/proposals/{ident}/review')
def review_proposal(ident:str,p:Decision,u=Depends(current_user)):
    role(u,'coach')
    with connect(write=True) as db:
        r=db.execute('SELECT * FROM topic_proposals WHERE id=?',(ident,)).fetchone()
        if not r:http_error(404,'Öneri yok.')
        grant(db,u,r['student_id'],write=True)
        if r['status']!='submitted':http_error(409,'Öneri daha önce incelendi.')
        if p.decision=='approved':db.execute("INSERT OR IGNORE INTO student_topics(student_id,topic_id,status,priority,updated_at) VALUES(?,?,'review','medium',?)",(r['student_id'],r['topic_id'],now()))
        db.execute('UPDATE topic_proposals SET status=?,feedback=?,reviewed_at=? WHERE id=?',(p.decision,p.feedback,now(),ident));audit(db,u['id'],p.decision,'topic_proposal',ident)
    return {'ok':True}
class Resource(Strict):
    name:str=Field(min_length=2,max_length=200)
    subject:str=Field(min_length=2,max_length=80)
    publisher:str=Field(default='',max_length=120)
    edition:str=Field(default='',max_length=80)
    resourceType:Literal['question_bank','lecture','mock_exam','video','other']='question_bank'
    level:Literal['beginner','intermediate','advanced']='intermediate'
    description:str=Field(default='',max_length=1000)
    @model_validator(mode='after')
    def trim(self):
        self.name=self.name.strip();self.subject=self.subject.strip();self.publisher=self.publisher.strip();self.edition=self.edition.strip()
        if min(len(self.name),len(self.subject))<2:raise ValueError('Kitap ve ders adı gerekli.')
        return self
@router.post('/resources',status_code=201)
def add_resource(p:Resource,u=Depends(current_user)):
    role(u,'coach')
    with connect(write=True) as db:
        if db.execute('SELECT 1 FROM resource_library WHERE coach_id=? AND name=? AND subject=?',(u['id'],p.name.strip(),p.subject.strip())).fetchone():http_error(409,'Kaynak zaten mevcut.')
        ident=uid();db.execute('INSERT INTO resource_library(id,coach_id,name,subject,publisher,edition,resource_type,level,description) VALUES(?,?,?,?,?,?,?,?,?)',(ident,u['id'],p.name.strip(),p.subject.strip(),p.publisher.strip(),p.edition.strip(),p.resourceType,p.level,p.description.strip()));audit(db,u['id'],'create','resource',ident)
    return {'id':ident}
class ArchiveState(Strict):
    archived:bool

@router.put('/resources/{ident}')
def update_resource(ident:str,p:Resource,u=Depends(current_user)):
    role(u,'coach')
    with connect(write=True) as db:
        existing=db.execute('SELECT * FROM resource_library WHERE id=? AND coach_id=?',(ident,u['id'])).fetchone()
        if not existing:http_error(404,'Kaynak bulunamadı.')
        identity={'name':p.name,'subject':p.subject,'publisher':p.publisher,'edition':p.edition,'resource_type':p.resourceType}
        if any(existing[key]!=value for key,value in identity.items()) and (
            db.execute('SELECT 1 FROM task_resource_links WHERE resource_id=?',(ident,)).fetchone() or
            db.execute('SELECT 1 FROM resource_topic_map WHERE resource_id=?',(ident,)).fetchone()):
            http_error(409,'Atanmış veya konuyla eşleştirilmiş kaynağın kimliği değiştirilemez; farklı adla yeni kaynak oluşturun.')
        if db.execute('SELECT 1 FROM resource_library WHERE coach_id=? AND name=? AND subject=? AND id<>?',(u['id'],p.name,p.subject,ident)).fetchone():http_error(409,'Kaynak zaten mevcut.')
        db.execute('UPDATE resource_library SET name=?,subject=?,publisher=?,edition=?,resource_type=?,level=?,description=? WHERE id=?',(p.name,p.subject,p.publisher,p.edition,p.resourceType,p.level,p.description.strip(),ident));audit(db,u['id'],'update','resource',ident)
    return {'ok':True}

@router.patch('/resources/{ident}/archive')
def archive_resource(ident:str,p:ArchiveState,u=Depends(current_user)):
    role(u,'coach')
    with connect(write=True) as db:
        if db.execute('UPDATE resource_library SET archived=? WHERE id=? AND coach_id=?',(int(p.archived),ident,u['id'])).rowcount!=1:http_error(404,'Kaynak bulunamadı.')
        audit(db,u['id'],'archive' if p.archived else 'restore','resource',ident)
    return {'ok':True}

class Template(Strict):
    studentId:str
    weekStart:date
    name:str=Field(min_length=2,max_length=120)
@router.post('/templates',status_code=201)
def save_template(p:Template,u=Depends(current_user)):
    role(u,'coach');start=monday(p.weekStart)
    with connect(write=True) as db:
        grant(db,u,p.studentId,write=True)
        tasks=db.execute('SELECT * FROM tasks WHERE student_id=? AND date BETWEEN ? AND ? ORDER BY date,id',(p.studentId,str(start),str(start+timedelta(days=6)))).fetchall()
        if not 1<=len(tasks)<=100:http_error(422,'Şablon 1–100 görev içermeli.')
        from .unified import metadata
        items=[dict(**metadata(db,t['id']),offset=(date.fromisoformat(t['date'])-start).days,subject=t['subject'],title=t['title'],minutes=t['minutes'],topicId=t['topic_id'],kind=t['kind'],priority=t['priority'],difficulty=t['difficulty'],questionGoal=t['question_goal'],approvalMode=t['approval_mode'],minAccuracy=t['min_accuracy'],minCompletion=t['min_completion'],resourceName=t['resource_name'],pageOrTestRange=t['page_range']) for t in tasks]
        ident=uid();db.execute('INSERT INTO program_templates(id,coach_id,name,items_json,created_at) VALUES(?,?,?,?,?)',(ident,u['id'],p.name.strip(),json.dumps(items,ensure_ascii=False),now()));audit(db,u['id'],'create','template',ident)
    return {'id':ident,'count':len(items)}
class TemplateName(Strict):
    name:str=Field(min_length=2,max_length=120)
    @model_validator(mode='after')
    def trim(self):
        self.name=self.name.strip()
        if len(self.name)<2:raise ValueError('Şablon adı gerekli.')
        return self

@router.put('/templates/{ident}')
def rename_template(ident:str,p:TemplateName,u=Depends(current_user)):
    role(u,'coach')
    with connect(write=True) as db:
        if ident.startswith('clone-') or db.execute('UPDATE program_templates SET name=? WHERE id=? AND coach_id=?',(p.name,ident,u['id'])).rowcount!=1:http_error(404,'Şablon bulunamadı.')
        audit(db,u['id'],'rename','template',ident)
    return {'ok':True}

@router.patch('/templates/{ident}/archive')
def archive_template(ident:str,p:ArchiveState,u=Depends(current_user)):
    role(u,'coach')
    with connect(write=True) as db:
        if ident.startswith('clone-') or db.execute('UPDATE program_templates SET archived=? WHERE id=? AND coach_id=?',(int(p.archived),ident,u['id'])).rowcount!=1:http_error(404,'Şablon bulunamadı.')
        audit(db,u['id'],'archive' if p.archived else 'restore','template',ident)
    return {'ok':True}

class ApplyTemplate(Strict):
    studentIds:list[str]=Field(min_length=1,max_length=50)
    weekStart:date
@router.post('/templates/{ident}/apply')
def apply_template(ident:str,p:ApplyTemplate,u=Depends(current_user)):
    role(u,'coach');start=monday(p.weekStart)
    if len(set(p.studentIds))!=len(p.studentIds):http_error(422,'Tekrarlanan öğrenci.')
    with connect(write=True) as db:
        t=db.execute('SELECT * FROM program_templates WHERE id=? AND coach_id=?',(ident,u['id'])).fetchone()
        if not t or ident.startswith('clone-'):http_error(404,'Şablon bulunamadı.')
        if t['archived']:http_error(409,'Arşivlenen şablon uygulanamaz.')
        items=json.loads(t['items_json']);count=0
        for sid in p.studentIds:
            s=grant(db,u,sid,write=True)
            if db.execute('SELECT 1 FROM program_applications WHERE template_id=? AND student_id=? AND week_start=?',(ident,sid,str(start))).fetchone():continue
            for item in items:
                a=dict(item);d=start+timedelta(days=a.pop('offset'));task=TaskInV1(studentId=sid,date=d,**a)
                if task.topicId and topic_access(db,task.topicId,s)['subject']!=task.subject:http_error(422,'Konu dersi uyuşmuyor.')
                tid=uid();db.execute('INSERT INTO tasks(id,student_id,created_by,date,subject,title,minutes,topic_id,kind,priority,difficulty,question_goal,created_at,approval_mode,min_accuracy,min_completion,resource_name,page_range) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(tid,sid,u['id'],str(d),task.subject,task.title,task.minutes,task.topicId,task.kind,task.priority,task.difficulty,task.questionGoal,now(),task.approvalMode,task.minAccuracy,task.minCompletion,task.resourceName,task.pageOrTestRange))
                from .unified import attach
                attach(db,tid,task.workflowType,task.autoRepeat)
                audit(db,u['id'],'create','task',tid);count+=1
            db.execute('INSERT INTO program_applications VALUES(?,?,?)',(ident,sid,str(start)))
    return {'created':count}
class CloneWeek(Strict):
    studentId:str
    sourceWeek:date
    targetWeek:date
@router.post('/clone-week')
def clone_week(p:CloneWeek,u=Depends(current_user)):
    role(u,'coach');source=monday(p.sourceWeek);target=monday(p.targetWeek)
    if source==target:http_error(422,'Farklı hedef hafta seçin.')
    import hashlib
    ident='clone-'+hashlib.sha256(f'{u["id"]}:{p.studentId}:{source}:{target}'.encode()).hexdigest()
    with connect(write=True) as db:
        grant(db,u,p.studentId,write=True)
        if db.execute('SELECT 1 FROM program_applications WHERE template_id=? AND student_id=? AND week_start=?',(ident,p.studentId,str(target))).fetchone():return {'created':0}
        tasks=db.execute('SELECT * FROM tasks WHERE student_id=? AND date BETWEEN ? AND ? ORDER BY date,id',(p.studentId,str(source),str(source+timedelta(days=6)))).fetchall()
        if not 1<=len(tasks)<=100:http_error(422,'Kaynak hafta 1–100 görev içermeli.')
        # Internal empty template anchors the unique clone receipt; not a reusable library item.
        db.execute('INSERT INTO program_templates(id,coach_id,name,items_json,created_at) VALUES(?,?,?,?,?)',(ident,u['id'],'Hafta kopyalama', '[]',now()))
        for t in tasks:
            tid=uid();d=target+(date.fromisoformat(t['date'])-source)
            db.execute('INSERT INTO tasks(id,student_id,created_by,date,subject,title,minutes,topic_id,kind,priority,difficulty,question_goal,created_at,approval_mode,min_accuracy,min_completion,resource_name,page_range) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(tid,p.studentId,u['id'],str(d),t['subject'],t['title'],t['minutes'],t['topic_id'],t['kind'],t['priority'],t['difficulty'],t['question_goal'],now(),t['approval_mode'],t['min_accuracy'],t['min_completion'],t['resource_name'],t['page_range']))
            from .unified import metadata,attach
            m=metadata(db,t['id']);attach(db,tid,m.get('workflowType'),m.get('autoRepeat',False))
            audit(db,u['id'],'clone','task',tid)
        db.execute('INSERT INTO program_applications VALUES(?,?,?)',(ident,p.studentId,str(target)))
        return {'created':len(tasks)}

class ErrorNote(Strict):
    clientRequestId:str|None=Field(default=None,min_length=16,max_length=100,pattern=r'^[A-Za-z0-9_-]+$')
    studentId:str
    topicId:str|None=None
    taskId:str|None=None
    examId:str|None=None
    reason:Literal['knowledge','calculation','attention','interpretation','time','technique']
    note:str=Field(min_length=1,max_length=1500)
    imageBase64:str|None=Field(default=None,max_length=1400000)
    crop:list[float]|None=Field(default=None,min_length=4,max_length=4)
@router.post('/errors',status_code=201)
def error_note(p:ErrorNote,u=Depends(current_user)):
    role(u,'student');image=None
    if p.crop is not None and (not p.imageBase64 or not (0<=p.crop[0]<p.crop[2]<=1 and 0<=p.crop[1]<p.crop[3]<=1)):http_error(422,'Geçersiz kırpma alanı.')
    if not p.note.strip():http_error(422,'Çözüm notu boş olamaz.')
    if p.imageBase64:
        try:image=base64.b64decode(p.imageBase64,validate=True)
        except (ValueError,binascii.Error):http_error(422,'Geçersiz görsel.')
        if len(image)>1024*1024:http_error(422,'Yalnız 1 MB JPEG/PNG.')
        # Decode and re-encode; strip EXIF and unrelated metadata, cap decoded size.
        from PIL import Image,ImageOps
        from io import BytesIO
        try:
            with Image.open(BytesIO(image)) as im:
                if im.format not in ('JPEG','PNG') or im.width*im.height>12000000 or getattr(im,'n_frames',1)!=1:raise ValueError('Geçersiz görsel')
                im.load();im=ImageOps.exif_transpose(im).convert('RGB')
                if p.crop is not None:
                    l,t,r,b=p.crop;box=(round(l*im.width),round(t*im.height),round(r*im.width),round(b*im.height))
                    if box[2]<=box[0] or box[3]<=box[1]:raise ValueError('Kırpma çok küçük')
                    im=im.crop(box)
                im.thumbnail((1600,1600));out=BytesIO();im.save(out,format='JPEG',quality=80);image=out.getvalue()
                if len(image)>1024*1024:raise ValueError('Görsel çok büyük')
        except Exception:http_error(422,'Geçerli tek kare JPEG/PNG seçin.')
    with connect(write=True) as db:
        s=grant(db,u,p.studentId)
        old=replay(db,u,p,'error-note')
        if old is not None:return old
        if p.topicId:topic_access(db,p.topicId,s)
        for table,key in [('tasks',p.taskId),('exams',p.examId)]:
            if key and not db.execute(f'SELECT 1 FROM {table} WHERE id=? AND student_id=?',(key,p.studentId)).fetchone():http_error(404,'Bağlantılı kayıt yok.')
        for column,key in [('task_id',p.taskId),('exam_id',p.examId)]:
            if key and db.execute(f'SELECT count(*) FROM error_notebook WHERE {column}=?',(key,)).fetchone()[0]>=3:http_error(409,'Kayıt başına en fazla üç hata notu.')
        ident=uid();db.execute('INSERT INTO error_notebook(id,student_id,topic_id,task_id,exam_id,reason,note,image,created_at) VALUES(?,?,?,?,?,?,?,?,?)',(ident,p.studentId,p.topicId,p.taskId,p.examId,p.reason,p.note,image,now()));audit(db,u['id'],'create','error_note',ident)
        from .ecosystem import plan_repeats
        plan_repeats(db,p.studentId,'error',ident,local_today())
        return receipt(db,u,p,'error-note',{'id':ident})
@router.get('/errors/{ident}/image')
def error_image(ident:str,u=Depends(current_user)):
    if u['role'] not in ('coach','student'):http_error(403,'Görsel özel.')
    with connect(read=True) as db:
        r=db.execute('SELECT student_id,image FROM error_notebook WHERE id=?',(ident,)).fetchone()
        if not r or r['image'] is None:http_error(404,'Görsel yok.')
        grant(db,u,r['student_id']);data=r['image'];ext='png' if data.startswith(b'\x89PNG') else 'jpg'
        return Response(data,media_type='application/octet-stream',headers={'Content-Disposition':f'attachment; filename="soru.{ext}"','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})
class ErrorReview(Strict):
    status:Literal['open','retry','resolved']
    feedback:str=Field(default='',max_length=500)
@router.put('/errors/{ident}/review')
def error_review(ident:str,p:ErrorReview,u=Depends(current_user)):
    role(u,'coach')
    with connect(write=True) as db:
        r=db.execute('SELECT student_id FROM error_notebook WHERE id=?',(ident,)).fetchone()
        if not r:http_error(404,'Kayıt yok.')
        grant(db,u,r['student_id'],write=True);db.execute('UPDATE error_notebook SET status=?,feedback=? WHERE id=?',(p.status,p.feedback,ident));audit(db,u['id'],'review','error_note',ident)
    return {'ok':True}
def checkin_revision(row):
    if row is None:return ''
    values=[row[k] for k in ('student_id','day','energy','focus','sleep_minutes','note')]
    if row['revision_token']:values.append(row['revision_token'])
    return hashlib.sha256(json.dumps(values,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

class Checkin(Strict):
    clientRequestId:str|None=Field(default=None,min_length=16,max_length=100,pattern=r'^[A-Za-z0-9_-]+$')
    studentId:str
    day:date
    energy:int=Field(ge=1,le=5)
    focus:int=Field(ge=1,le=5)
    sleepMinutes:int|None=Field(default=None,ge=0,le=1440)
    expectedRevision:str|None=Field(default=None,pattern=r'^(?:[0-9a-f]{64})?$')
    note:str=Field(default='',max_length=300)
@router.put('/checkins')
def checkin(p:Checkin,u=Depends(current_user)):
    role(u,'student');valid_day(p.day)
    with connect(write=True) as db:
        student=grant(db,u,p.studentId)
        old=replay(db,u,p,'checkin')
        if old is not None:return old
        existing=db.execute('SELECT * FROM student_checkins WHERE student_id=? AND day=?',(p.studentId,str(p.day))).fetchone()
        if (existing is not None and p.expectedRevision is None) or (p.expectedRevision is not None and checkin_revision(existing)!=p.expectedRevision):
            http_error(409,'Check-in başka bir cihazda değişti veya sürüm bilgisi yok. Güncel kaydı inceleyip yeniden bildirin.')
        db.execute('INSERT INTO student_checkins(student_id,day,energy,focus,sleep_minutes,note,revision_token) VALUES(?,?,?,?,?,?,?) ON CONFLICT(student_id,day) DO UPDATE SET energy=excluded.energy,focus=excluded.focus,sleep_minutes=excluded.sleep_minutes,note=excluded.note,revision_token=excluded.revision_token',(p.studentId,str(p.day),p.energy,p.focus,p.sleepMinutes,p.note,uid()));audit(db,u['id'],'checkin','student',p.studentId)
        today=local_today();days=[str(today-timedelta(days=i)) for i in range(3)]
        if db.execute('SELECT count(*) FROM student_checkins WHERE student_id=? AND day IN (?,?,?) AND energy<=2',(p.studentId,*days)).fetchone()[0]==3:
            db.execute('INSERT OR IGNORE INTO notifications(id,recipient_id,dedupe_key,kind,title,body,student_id,created_at) VALUES(?,?,?,?,?,?,?,?)',(uid(),student['coach_id'],f'checkin:{p.studentId}:{today}','checkin','Gönüllü görüşme önerisi','Son üç günlük öğrenci bildiriminde düşük enerji. Tanı veya akademik ceza değildir.',p.studentId,now()))
        return receipt(db,u,p,'checkin',{'ok':True})
class BulkReview(Strict):
    tasks:list[dict]=Field(min_length=1,max_length=100)
@router.post('/bulk-review')
def bulk_review(p:BulkReview,u=Depends(current_user)):
    role(u,'coach');out=[]
    for item in p.tasks:
        try:
            if set(item)!={'id','version'} or not isinstance(item['id'],str):raise ValueError()
            result=review_task(item['id'],ReviewIn(decision='approved',expectedTaskVersion=item['version']),u);out.append({'id':item['id'],'ok':True,**result})
        except HTTPException as e:out.append({'id':item.get('id'),'ok':False,'status':e.status_code,'detail':e.detail})
        except (ValidationError,ValueError):out.append({'id':item.get('id'),'ok':False,'status':422})
    return {'results':out}
class Reschedule(Strict):
    clientRequestId:str|None=Field(default=None,min_length=16,max_length=100,pattern=r'^[A-Za-z0-9_-]+$')
    date:date
    reason:str=Field(min_length=2,max_length=300)
    expectedTaskVersion:int=Field(ge=0)
@router.post('/tasks/{tid}/reschedule',status_code=201)
def reschedule(tid:str,p:Reschedule,u=Depends(current_user)):
    role(u,'student')
    with connect(write=True) as db:
        t=db.execute('SELECT * FROM tasks WHERE id=?',(tid,)).fetchone()
        if not t:http_error(404,'Görev yok.')
        grant(db,u,t['student_id'])
        operation=f'reschedule:{tid}'
        old=replay(db,u,p,operation)
        if old is not None:return old
        if p.date<local_today():http_error(422,'Tarih geçmişte olamaz.')
        if t['review_status']!='assigned' or t['version']!=p.expectedTaskVersion or db.execute("SELECT 1 FROM reschedule_requests WHERE task_id=? AND status='submitted'",(tid,)).fetchone():http_error(409,'Görev değişti veya istek mevcut.')
        ident=uid();db.execute('INSERT INTO reschedule_requests(id,task_id,student_id,proposed_date,reason,expected_version,created_at) VALUES(?,?,?,?,?,?,?)',(ident,tid,t['student_id'],str(p.date),p.reason,t['version'],now()));audit(db,u['id'],'request_reschedule','task',tid)
        return receipt(db,u,p,operation,{'id':ident})
@router.post('/reschedule/{ident}/review')
def review_reschedule(ident:str,p:Decision,u=Depends(current_user)):
    role(u,'coach')
    with connect(write=True) as db:
        r=db.execute('SELECT * FROM reschedule_requests WHERE id=?',(ident,)).fetchone()
        if not r:http_error(404,'İstek yok.')
        grant(db,u,r['student_id'],write=True)
        if r['status']!='submitted':http_error(409,'İstek sonuçlandı.')
        if p.decision=='approved':
            if r['proposed_date']<str(local_today()) or db.execute("UPDATE tasks SET date=?,version=version+1 WHERE id=? AND version=? AND review_status='assigned'",(r['proposed_date'],r['task_id'],r['expected_version'])).rowcount!=1:http_error(409,'Görev değişti veya tarih geçti.')
        db.execute('UPDATE reschedule_requests SET status=?,feedback=? WHERE id=?',(p.decision,p.feedback,ident));audit(db,u['id'],p.decision,'reschedule',ident)
    return {'ok':True}
def latest_report_week(at=None):
    at=at or datetime.now(LOCAL_TZ)
    today=at.date();start=today-timedelta(days=today.weekday())
    return start if today.weekday()==6 and at.hour>=20 else start-timedelta(days=7)

def materialize_week(db,sid,start):
    old=db.execute('SELECT payload_json FROM weekly_summaries WHERE student_id=? AND week_start=?',(sid,str(start))).fetchone()
    if old:return json.loads(old['payload_json'])
    end=start+timedelta(days=6);args=(sid,str(start),str(end))
    t=db.execute('SELECT count(*),coalesce(sum(done),0) FROM tasks WHERE student_id=? AND date BETWEEN ? AND ?',args).fetchone()
    minutes=db.execute('SELECT coalesce(sum(minutes),0) FROM study_sessions WHERE student_id=? AND date BETWEEN ? AND ?',args).fetchone()[0]
    rows=db.execute("SELECT sections_json,date FROM exams WHERE student_id=? AND type='TYT' AND date<=? ORDER BY date,created_at,rowid",(sid,str(end))).fetchall()
    prev=[sum(net(x) for x in json.loads(r['sections_json'])) for r in rows if r['date']<str(start)];current=[sum(net(x) for x in json.loads(r['sections_json'])) for r in rows if r['date']>=str(start)]
    stamp=now();payload={'weekStart':str(start),'weekEnd':str(end),'tasks':t[0],'approvedTasks':t[1],'minutes':minutes,'tytDelta':round(current[-1]-prev[-1],2) if prev and current else None,'generatedAt':stamp}
    db.execute('INSERT INTO weekly_summaries VALUES(?,?,?,?)',(sid,str(start),json.dumps(payload),stamp));return payload

def generate_weekly_summaries():
    start=latest_report_week();count=0
    with connect(write=True) as db:
        # Do not invent historical reports for students created after the week.
        ids=[r['id'] for r in db.execute('SELECT id FROM students WHERE archived=0 AND substr(created_at,1,10)<=? AND NOT EXISTS(SELECT 1 FROM weekly_summaries w WHERE w.student_id=students.id AND w.week_start=?)',(str(start+timedelta(days=6)),str(start)))]
        for sid in ids:materialize_week(db,sid,start);count+=1
    return count

@router.get('/students/{sid}/weekly-summary')
def weekly_summary(sid:str,weekStart:date|None=None,u=Depends(current_user)):
    if u['role'] not in ('coach','student','parent'):http_error(403,'Rapor erişimi yok.')
    latest=latest_report_week();start=monday(weekStart or latest)
    if start>latest or start<latest-timedelta(weeks=104):http_error(422,'Yayımlanabilir hafta seçin.')
    with connect(write=True) as db:
        grant(db,u,sid);return materialize_week(db,sid,start)

class SummaryRevision(Strict):
    weekStart:date
    reason:str=Field(min_length=3,max_length=500)
    @model_validator(mode='after')
    def trim(self):
        self.reason=self.reason.strip()
        if len(self.reason)<3:raise ValueError('Revizyon gerekçesi gerekli.')
        return self

@router.post('/students/{sid}/weekly-summary/revise')
def revise_summary(sid:str,p:SummaryRevision,u=Depends(current_user)):
    role(u,'coach');start=monday(p.weekStart);latest=latest_report_week()
    if start>latest or start<latest-timedelta(weeks=104):http_error(422,'Yayımlanabilir hafta seçin.')
    with connect(write=True) as db:
        grant(db,u,sid,write=True)
        old=db.execute('SELECT * FROM weekly_summaries WHERE student_id=? AND week_start=?',(sid,str(start))).fetchone()
        if not old:http_error(404,'Önce haftalık karne oluşturulmalı.')
        db.execute('INSERT INTO weekly_summary_history(student_id,week_start,payload_json,generated_at,archived_at,actor_id,reason) VALUES(?,?,?,?,?,?,?)',(sid,str(start),old['payload_json'],old['generated_at'],now(),u['id'],p.reason))
        db.execute('DELETE FROM weekly_summaries WHERE student_id=? AND week_start=?',(sid,str(start)))
        result=materialize_week(db,sid,start)
        result['revision']=int(json.loads(old['payload_json']).get('revision',0))+1
        db.execute('UPDATE weekly_summaries SET payload_json=? WHERE student_id=? AND week_start=?',(json.dumps(result),sid,str(start)))
        audit(db,u['id'],'revise','weekly_summary',sid)
        return result

class TargetDate(Strict):
    date:date
    label:str=Field(default='YKS',min_length=2,max_length=80)
@router.put('/students/{sid}/target-date')
def set_target_date(sid:str,p:TargetDate,u=Depends(current_user)):
    role(u,'coach')
    if p.date<local_today():http_error(422,'Hedef tarih geçmiş olamaz.')
    with connect(write=True) as db:
        grant(db,u,sid,write=True);db.execute('INSERT INTO student_exam_targets VALUES(?,?,?) ON CONFLICT(student_id) DO UPDATE SET exam_date=excluded.exam_date,label=excluded.label',(sid,str(p.date),p.label));audit(db,u['id'],'target_date','student',sid)
    return {'ok':True}

class MoveTask(Strict):
    date:date
    expectedTaskVersion:int=Field(ge=0)
@router.patch('/tasks/{tid}/date')
def move_task(tid:str,p:MoveTask,u=Depends(current_user)):
    role(u,'coach')
    with connect(write=True) as db:
        t=db.execute('SELECT * FROM tasks WHERE id=?',(tid,)).fetchone()
        if not t:http_error(404,'Görev yok.')
        grant(db,u,t['student_id'],write=True)
        if t['review_status']!='assigned' or t['version']!=p.expectedTaskVersion:http_error(409,'Görev değişti veya sonuç gönderildi.')
        db.execute('UPDATE tasks SET date=?,version=version+1 WHERE id=?',(str(p.date),tid));audit(db,u['id'],'move','task',tid)
    return {'ok':True}

@router.get('/workspace')
def workspace(u=Depends(current_user)):
    if u['role'] not in ('coach','student'):http_error(403,'Çalışma merkezi bu role açık değil.')
    with connect(read=True) as db:
        ids=eligible_ids(db,u);rows=lambda q:sql_rows(db,q,ids)
        proposals=rows('SELECT p.*,t.title,t.subject FROM topic_proposals p JOIN topics t ON t.id=p.topic_id WHERE p.student_id IN (:ids) ORDER BY p.created_at DESC')
        for p in proposals:p['payload']=json.loads(p.pop('payload_json'))
        errors=rows('SELECT id,student_id,topic_id,task_id,exam_id,reason,note,status,feedback,created_at,image IS NOT NULL AS has_image FROM error_notebook WHERE student_id IN (:ids) ORDER BY created_at DESC')
        checkins=rows('SELECT * FROM student_checkins WHERE student_id IN (:ids) ORDER BY day DESC');low=[]
        for item in checkins:
            item['revision']=checkin_revision(item);item.pop('revision_token',None)
        for sid in ids:
            days={r['day']:r['energy'] for r in checkins if r['student_id']==sid}
            if all(days.get(str(local_today()-timedelta(days=i)),5)<=2 for i in range(3)):low.append(sid)
        return {'proposals':proposals,'errors':errors,'checkins':checkins,'lowEnergyStudents':low if u['role']=='coach' else [],'policies':rows('SELECT * FROM mastery_policies WHERE student_id IN (:ids)'), 'reschedules':rows('SELECT * FROM reschedule_requests WHERE student_id IN (:ids)'), 'targets':rows('SELECT * FROM student_exam_targets WHERE student_id IN (:ids)'), 'templates':[{'id':r['id'],'name':r['name'],'count':len(json.loads(r['items_json'])),'archived':bool(r['archived'])} for r in db.execute('SELECT * FROM program_templates WHERE coach_id=? AND id NOT LIKE \'clone-%\'',(u['id'],))] if u['role']=='coach' else [],'resources':[dict(r) for r in db.execute('SELECT * FROM resource_library WHERE coach_id=?',(u['id'],))] if u['role']=='coach' else []}
