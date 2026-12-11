"""Role-scoped ecosystem extensions. Existing academic evidence remains authoritative."""
from datetime import date, timedelta
from typing import Literal
from fastapi import APIRouter, Depends
from pydantic import Field, model_validator, field_validator
from .task_validation import validate_task_text
from .app import current_user, http_error, uid
from .db import connect, audit, now
from .features import Strict, grant, topic_access
from .insights import local_today
from .receipts import replay, receipt

router=APIRouter(prefix='/api/v1/ecosystem',tags=['ecosystem'])

def require(u,*roles):
    if u['role'] not in roles:http_error(403,'Bu işlem için yetki yok.')

def owned_task(db,u,tid,write=False):
    t=db.execute('SELECT * FROM tasks WHERE id=?',(tid,)).fetchone()
    if not t:http_error(404,'Görev bulunamadı.')
    s=grant(db,u,t['student_id'],write=write)
    return t,s

class Block(Strict):
    startMinute:int=Field(ge=0,le=1439)
    expectedTaskVersion:int=Field(ge=0)

@router.put('/tasks/{tid}/block')
def assign_block(tid:str,p:Block,u=Depends(current_user)):
    require(u,'coach')
    with connect(write=True) as db:
        t,s=owned_task(db,u,tid,True)
        if t['version']!=p.expectedTaskVersion or t['review_status']!='assigned':http_error(409,'Görev değişti veya sonuç bildirildi.')
        if t['date']<str(local_today()):http_error(422,'Geçmiş güne yeni saat bloğu atanamaz.')
        end=p.startMinute+t['minutes']
        if end>1440:http_error(422,'Çalışma aynı gün içinde bitmeli.')
        if db.execute('''SELECT 1 FROM schedule_blocks b JOIN tasks t ON t.id=b.task_id WHERE t.student_id=? AND t.date=? AND t.id<>? AND b.start_minute<? AND b.start_minute+t.minutes>?''',(s['id'],t['date'],tid,end,p.startMinute)).fetchone():http_error(409,'Saat blokları çakışıyor.')
        if db.execute('SELECT 1 FROM availability_blocks WHERE student_id=? AND day=? AND kind IN (\'rest\',\'buffer\') AND start_minute<? AND end_minute>?',(s['id'],t['date'],end,p.startMinute)).fetchone():http_error(409,'Mola veya tampon blokla çakışıyor.')
        db.execute('INSERT INTO schedule_blocks(task_id,start_minute) VALUES(?,?) ON CONFLICT(task_id) DO UPDATE SET start_minute=excluded.start_minute',(tid,p.startMinute))
        db.execute('UPDATE tasks SET version=version+1 WHERE id=?',(tid,));audit(db,u['id'],'schedule_block','task',tid)
    return {'ok':True}

@router.delete('/tasks/{tid}/block')
def remove_block(tid:str,version:int,u=Depends(current_user)):
    require(u,'coach')
    with connect(write=True) as db:
        t,s=owned_task(db,u,tid,True)
        if t['version']!=version or t['review_status']!='assigned':http_error(409,'Görev değişti veya sonuç bildirildi.')
        db.execute('DELETE FROM schedule_blocks WHERE task_id=?',(tid,));db.execute('UPDATE tasks SET version=version+1 WHERE id=?',(tid,));audit(db,u['id'],'unschedule_block','task',tid)
    return {'ok':True}

class Reserve(Strict):
    day:date
    startMinute:int=Field(ge=0,le=1439)
    endMinute:int=Field(ge=1,le=1440)
    kind:Literal['rest','buffer']
    @model_validator(mode='after')
    def interval(self):
        if self.startMinute>=self.endMinute:raise ValueError('Geçersiz zaman aralığı')
        return self

@router.post('/students/{sid}/reserve',status_code=201)
def reserve(sid:str,p:Reserve,u=Depends(current_user)):
    require(u,'coach')
    with connect(write=True) as db:
        grant(db,u,sid,write=True)
        day=str(p.day)
        if db.execute('SELECT 1 FROM availability_blocks WHERE student_id=? AND day=? AND start_minute<? AND end_minute>?',(sid,day,p.endMinute,p.startMinute)).fetchone() or db.execute('SELECT 1 FROM schedule_blocks b JOIN tasks t ON t.id=b.task_id WHERE t.student_id=? AND t.date=? AND b.start_minute<? AND b.start_minute+t.minutes>?',(sid,day,p.endMinute,p.startMinute)).fetchone():http_error(409,'Saat blokları çakışıyor.')
        ident=uid();db.execute('INSERT INTO availability_blocks VALUES(?,?,?,?,?,?)',(ident,sid,day,p.startMinute,p.endMinute,p.kind));audit(db,u['id'],'reserve','student',sid)
    return {'id':ident}

@router.delete('/reserve/{ident}')
def remove_reserve(ident:str,u=Depends(current_user)):
    require(u,'coach')
    with connect(write=True) as db:
        r=db.execute('SELECT * FROM availability_blocks WHERE id=?',(ident,)).fetchone()
        if not r:http_error(404,'Blok yok.')
        grant(db,u,r['student_id'],write=True);db.execute('DELETE FROM availability_blocks WHERE id=?',(ident,));audit(db,u['id'],'remove_reserve','student',r['student_id'])
    return {'ok':True}

class CatchUp(Strict):
    reserveId:str
    expectedTaskVersion:int=Field(ge=0)

@router.post('/tasks/{tid}/catch-up')
def catch_up(tid:str,p:CatchUp,u=Depends(current_user)):
    require(u,'coach')
    with connect(write=True) as db:
        t,s=owned_task(db,u,tid,True)
        r=db.execute("SELECT * FROM availability_blocks WHERE id=? AND student_id=? AND kind='buffer'",(p.reserveId,s['id'])).fetchone()
        if not r:http_error(404,'Tampon bulunamadı.')
        if t['review_status']!='assigned' or t['version']!=p.expectedTaskVersion or t['date']>=str(local_today()):http_error(409,'Yalnız gecikmiş, sonuç girilmemiş güncel görev taşınabilir.')
        if r['day']<str(local_today()) or r['end_minute']-r['start_minute']<t['minutes']:http_error(409,'Tampon kapasitesi yetersiz.')
        db.execute('UPDATE tasks SET date=?,version=version+1 WHERE id=?',(r['day'],tid));db.execute('INSERT INTO schedule_blocks VALUES(?,?) ON CONFLICT(task_id) DO UPDATE SET start_minute=excluded.start_minute',(tid,r['start_minute']))
        start=r['start_minute']+t['minutes']
        if start==r['end_minute']:db.execute('DELETE FROM availability_blocks WHERE id=?',(r['id'],))
        else:db.execute('UPDATE availability_blocks SET start_minute=? WHERE id=?',(start,r['id']))
        audit(db,u['id'],'catch_up','task',tid)
    return {'ok':True}

class RepeatPolicy(Strict):
    errorDays:list[int]=Field(default_factory=lambda:[7,21],min_length=1,max_length=6)
    topicDays:list[int]=Field(default_factory=lambda:[7,21,45],min_length=1,max_length=6)
    @model_validator(mode='after')
    def days(self):
        for a in (self.errorDays,self.topicDays):
            if a!=sorted(set(a)) or any(x<1 or x>180 for x in a):raise ValueError('Tekrar günleri artan, benzersiz, 1–180 olmalı.')
        return self

@router.put('/students/{sid}/repeat-policy')
def set_repeat_policy(sid:str,p:RepeatPolicy,u=Depends(current_user)):
    require(u,'coach')
    import json
    with connect(write=True) as db:
        grant(db,u,sid,write=True);db.execute('INSERT INTO ecosystem_repeat_policy VALUES(?,?,?) ON CONFLICT(student_id) DO UPDATE SET error_days=excluded.error_days,topic_days=excluded.topic_days',(sid,json.dumps(p.errorDays),json.dumps(p.topicDays)));audit(db,u['id'],'repeat_policy','student',sid)
    return {'ok':True}

def plan_repeats(db,sid,kind,source,anchor):
    """Atomic, idempotent recommendation generation; not an unapproved task mutation."""
    import json
    p=db.execute('SELECT * FROM ecosystem_repeat_policy WHERE student_id=?',(sid,)).fetchone()
    days=json.loads(p['error_days' if kind=='error' else 'topic_days']) if p else ([7,21] if kind=='error' else [7,21,45])
    for n in days:db.execute('INSERT OR IGNORE INTO ecosystem_repeats(id,student_id,kind,source_id,anchor,offset_days,due) VALUES(?,?,?,?,?,?,?)',(uid(),sid,kind,source,str(anchor),n,str(anchor+timedelta(days=n))))

class RepeatResult(Strict):
    clientRequestId:str|None=Field(default=None,min_length=16,max_length=100)
    outcome:Literal['understood','retry']
    note:str=Field(default='',max_length=500)

@router.post('/repeats/{ident}/result')
def repeat_result(ident:str,p:RepeatResult,u=Depends(current_user)):
    require(u,'student')
    with connect(write=True) as db:
        r=db.execute('SELECT * FROM ecosystem_repeats WHERE id=?',(ident,)).fetchone()
        if not r:http_error(404,'Tekrar yok.')
        grant(db,u,r['student_id'])
        old=replay(db,u,p,'repeat-result:'+ident)
        if old is not None:return old
        if r['kind']!='error' or r['state']!='pending' or r['due']>str(local_today()):http_error(409,'Tekrar henüz açık değil.')
        db.execute('UPDATE ecosystem_repeats SET state=?,note=?,reported_at=? WHERE id=?',(p.outcome,p.note,now(),ident));audit(db,u['id'],'repeat_result','repeat',ident)
        if p.outcome=='retry':
            day=local_today();db.execute('INSERT OR IGNORE INTO ecosystem_repeats(id,student_id,kind,source_id,anchor,offset_days,due) VALUES(?,?,?,?,?,?,?)',(uid(),r['student_id'],'error',r['source_id'],str(day),2,str(day+timedelta(days=2))))
        return receipt(db,u,p,'repeat-result:'+ident,{'ok':True})

class ResourceMeta(Strict):
    totalUnits:int=Field(ge=1,le=10000)
    unit:Literal['page','test']
    difficulty:Literal['beginner','intermediate','advanced']

@router.put('/resources/{ident}/metadata')
def resource_meta(ident:str,p:ResourceMeta,u=Depends(current_user)):
    require(u,'coach')
    with connect(write=True) as db:
        r=db.execute('SELECT * FROM resource_library WHERE id=? AND coach_id=?',(ident,u['id'])).fetchone()
        if not r:http_error(404,'Kaynak yok.')
        if (db.execute('SELECT 1 FROM task_resource_links WHERE resource_id=?',(ident,)).fetchone() or
            db.execute('SELECT 1 FROM resource_topic_map WHERE resource_id=?',(ident,)).fetchone()):
            prior=db.execute('SELECT * FROM ecosystem_resources WHERE resource_id=?',(ident,)).fetchone()
            if prior and (prior['total_units']!=p.totalUnits or prior['unit']!=p.unit):http_error(409,'Atanmış kaynağın kapsamı değiştirilemez; yeni baskı oluşturun.')
        db.execute('INSERT INTO ecosystem_resources VALUES(?,?,?,?) ON CONFLICT(resource_id) DO UPDATE SET total_units=excluded.total_units,unit=excluded.unit,difficulty=excluded.difficulty',(ident,p.totalUnits,p.unit,p.difficulty));audit(db,u['id'],'resource_metadata','resource',ident)
    return {'ok':True}

class Range(Strict):
    resourceId:str
    start:int=Field(ge=1,le=10000)
    end:int=Field(ge=1,le=10000)
    expectedTaskVersion:int=Field(ge=0)
    intentionalRepeat:bool=False

@router.put('/tasks/{tid}/resource')
def link_resource(tid:str,p:Range,u=Depends(current_user)):
    require(u,'coach')
    with connect(write=True) as db:
        t,s=owned_task(db,u,tid,True)
        r=db.execute('SELECT r.*,m.total_units,m.unit FROM resource_library r JOIN ecosystem_resources m ON m.resource_id=r.id WHERE r.id=? AND r.coach_id=? AND r.archived=0',(p.resourceId,u['id'])).fetchone()
        if not r:http_error(404,'Etkin yapılandırılmış kaynak yok.')
        if t['review_status']!='assigned' or t['version']!=p.expectedTaskVersion:http_error(409,'Görev değişti.')
        if r['subject']!=t['subject'] or not p.start<=p.end<=r['total_units']:http_error(422,'Ders veya kaynak aralığı uyumsuz.')
        overlap=db.execute('SELECT 1 FROM task_resource_links l JOIN tasks t ON t.id=l.task_id WHERE t.student_id=? AND l.resource_id=? AND t.id<>? AND l.start_unit<=? AND l.end_unit>=?',(s['id'],p.resourceId,tid,p.end,p.start)).fetchone()
        if overlap and not p.intentionalRepeat:http_error(409,'Örtüşen aralık. Bilinçli tekrar seçilmelidir.')
        db.execute('UPDATE tasks SET resource_name=?,page_range=?,version=version+1 WHERE id=?',(r['name'],('Sayfa' if r['unit']=='page' else 'Test')+f' {p.start}–{p.end}',tid))
        db.execute('DELETE FROM task_resource_actual WHERE task_id=?',(tid,))
        db.execute('INSERT INTO task_resource_links VALUES(?,?,?,?,?) ON CONFLICT(task_id) DO UPDATE SET resource_id=excluded.resource_id,start_unit=excluded.start_unit,end_unit=excluded.end_unit,intentional_repeat=excluded.intentional_repeat',(tid,p.resourceId,p.start,p.end,int(p.intentionalRepeat)));audit(db,u['id'],'link_resource','task',tid)
    return {'ok':True}

class ActualRange(Strict):
    start:int=Field(ge=1,le=10000)
    end:int=Field(ge=1,le=10000)
    expectedTaskVersion:int=Field(ge=0)

@router.put('/tasks/{tid}/resource-progress')
def actual_resource(tid:str,p:ActualRange,u=Depends(current_user)):
    require(u,'student')
    with connect(write=True) as db:
        t,s=owned_task(db,u,tid)
        r=db.execute('SELECT * FROM task_resource_links WHERE task_id=?',(tid,)).fetchone()
        if not r:http_error(404,'Kaynak bağlantısı yok.')
        if t['version']!=p.expectedTaskVersion or t['review_status'] not in ('assigned','returned'):http_error(409,'Görev sonuçlandırılmış veya güncellendi.')
        if not r['start_unit']<=p.start<=p.end<=r['end_unit']:http_error(422,'Gerçekleşen aralık atamayı aşamaz.')
        db.execute('INSERT INTO task_resource_actual VALUES(?,?,?) ON CONFLICT(task_id) DO UPDATE SET start_unit=excluded.start_unit,end_unit=excluded.end_unit',(tid,p.start,p.end));audit(db,u['id'],'resource_actual','task',tid)
    return {'ok':True}

class SelfAssessment(Strict):
    level:Literal['not_studied','familiar','needs_practice','confident']

@router.put('/students/{sid}/topics/{tid}/self-assessment')
def self_assessment(sid:str,tid:str,p:SelfAssessment,u=Depends(current_user)):
    require(u,'student')
    with connect(write=True) as db:
        s=grant(db,u,sid);topic_access(db,tid,s)
        db.execute('INSERT INTO topic_self_assessments VALUES(?,?,?,?) ON CONFLICT(student_id,topic_id) DO UPDATE SET level=excluded.level,updated_at=excluded.updated_at',(sid,tid,p.level,now()));audit(db,u['id'],'self_assessment','topic',tid)
    return {'ok':True}

class Message(Strict):
    text:str=Field(min_length=1,max_length=2000)
    clientRequestId:str=Field(min_length=12,max_length=100)
    channel:Literal['student','parent']='student'
    parentId:str|None=None

@router.post('/students/{sid}/messages',status_code=201)
def send_message(sid:str,p:Message,u=Depends(current_user)):
    require(u,'coach','student','parent')
    with connect(write=True) as db:
        s=grant(db,u,sid)
        if not p.text.strip():http_error(422,'Mesaj boş olamaz.')
        if p.channel=='student':
            if u['role']=='parent' or p.parentId is not None:http_error(403,'Kanal yetkisi yok.')
            peer=s['user_id']
        else:
            if u['role']=='student':http_error(403,'Kanal yetkisi yok.')
            peer=u['id'] if u['role']=='parent' else p.parentId
            if not peer or not db.execute('SELECT 1 FROM parent_links WHERE parent_id=? AND student_id=?',(peer,sid)).fetchone():http_error(404,'Veli bağlantısı yok.')
            if u['role']=='parent' and p.parentId not in (None,peer):http_error(403,'Kanal yetkisi yok.')
        if not peer:http_error(409,'Alıcı hesabı henüz açılmadı.')
        old=replay(db,u,p,'message:'+sid)
        if old is not None:return old
        ident=uid();recipient=peer if u['role']=='coach' else s['coach_id']
        db.execute('INSERT INTO ecosystem_messages(id,student_id,sender_id,recipient_id,channel,body,created_at) VALUES(?,?,?,?,?,?,?)',(ident,sid,u['id'],recipient,p.channel,p.text.strip(),now()));audit(db,u['id'],'send','message',ident)
        return receipt(db,u,p,'message:'+sid,{'id':ident})

@router.get('/students/{sid}/messages')
def messages(sid:str,u=Depends(current_user)):
    require(u,'coach','student','parent')
    with connect(read=True) as db:
        grant(db,u,sid)
        return [{**dict(r),'incoming':r['recipient_id']==u['id']} for r in db.execute('SELECT id,sender_id,recipient_id,channel,body,created_at,read_at,(SELECT filename FROM message_attachments WHERE message_id=ecosystem_messages.id) AS attachment_name FROM ecosystem_messages WHERE student_id=? AND (sender_id=? OR recipient_id=?) ORDER BY created_at DESC,id DESC LIMIT 200',(sid,u['id'],u['id']))]

@router.post('/messages/{ident}/read')
def read_message(ident:str,u=Depends(current_user)):
    require(u,'coach','student','parent')
    with connect(write=True) as db:
        r=db.execute('SELECT * FROM ecosystem_messages WHERE id=? AND recipient_id=?',(ident,u['id'])).fetchone()
        if not r:http_error(404,'Mesaj yok.')
        grant(db,u,r['student_id']);db.execute('UPDATE ecosystem_messages SET read_at=COALESCE(read_at,?) WHERE id=?',(now(),ident))
    return {'ok':True}

class Announcement(Strict):
    studentIds:list[str]=Field(min_length=1,max_length=100)
    text:str=Field(min_length=1,max_length=2000)
    clientRequestId:str=Field(min_length=12,max_length=100)

@router.post('/announcements',status_code=201)
def announce(p:Announcement,u=Depends(current_user)):
    require(u,'coach')
    with connect(write=True) as db:
        students=[grant(db,u,sid,write=True) for sid in sorted(set(p.studentIds))]
        if not p.text.strip() or any(not s['user_id'] for s in students):http_error(422,'Duyuru metni veya alıcı hesabı eksik.')
        old=replay(db,u,p,'announcement')
        if old is not None:return old
        for s in students:db.execute('INSERT INTO ecosystem_messages(id,student_id,sender_id,recipient_id,channel,body,created_at) VALUES(?,?,?,?,?,?,?)',(uid(),s['id'],u['id'],s['user_id'],'student',p.text.strip(),now()))
        audit(db,u['id'],'announce','user',u['id']);return receipt(db,u,p,'announcement',{'sent':len(students)})

class Preferences(Strict):
    quietStart:int=Field(ge=0,le=1439)
    quietEnd:int=Field(ge=0,le=1439)

@router.put('/preferences')
def preferences(p:Preferences,u=Depends(current_user)):
    with connect(write=True) as db:db.execute('INSERT INTO ecosystem_preferences VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET quiet_start=excluded.quiet_start,quiet_end=excluded.quiet_end',(u['id'],p.quietStart,p.quietEnd))
    return {'ok':True}

@router.get('/students/{sid}/workspace')
def workspace(sid:str,u=Depends(current_user)):
    require(u,'coach','student')
    with connect(read=True) as db:
        s=grant(db,u,sid)
        blocks=[dict(r) for r in db.execute('SELECT t.id,t.date,t.title,t.minutes,t.version,t.review_status,b.start_minute FROM tasks t LEFT JOIN schedule_blocks b ON b.task_id=t.id WHERE t.student_id=? ORDER BY t.date,b.start_minute',(sid,))]
        reserves=[dict(r) for r in db.execute('SELECT * FROM availability_blocks WHERE student_id=? ORDER BY day,start_minute',(sid,))]
        repeats=[dict(r) for r in db.execute('SELECT * FROM ecosystem_repeats WHERE student_id=? ORDER BY due',(sid,))]
        resources=[dict(r) for r in db.execute('SELECT r.id,r.name,r.subject,r.edition,r.archived,m.total_units,m.unit,m.difficulty FROM resource_library r JOIN ecosystem_resources m ON m.resource_id=r.id WHERE r.coach_id=?',(s['coach_id'],))]
        links=[dict(r) for r in db.execute('SELECT l.*,a.start_unit AS actual_start,a.end_unit AS actual_end,t.review_status FROM task_resource_links l JOIN tasks t ON t.id=l.task_id LEFT JOIN task_resource_actual a ON a.task_id=t.id WHERE t.student_id=?',(sid,))]
        for r in resources:
            units=set()
            for l in links:
                if l['resource_id']==r['id'] and l['review_status']=='approved' and l['actual_start'] is not None:units.update(range(l['actual_start'],l['actual_end']+1))
            r['completedUnits']=len(units);r['percent']=round(100*len(units)/r['total_units'],1)
        if u['role']=='student':resources=[r for r in resources if any(l['resource_id']==r['id'] for l in links)]
        self_values=[dict(r) for r in db.execute('SELECT * FROM topic_self_assessments WHERE student_id=?',(sid,))]
        pref=db.execute('SELECT quiet_start,quiet_end FROM ecosystem_preferences WHERE user_id=?',(u['id'],)).fetchone()
        meeting_links=[dict(r) for r in db.execute('SELECT l.meeting_id,l.url FROM ecosystem_meeting_links l JOIN meetings m ON m.id=l.meeting_id WHERE m.student_id=?',(sid,))]
        actions=[dict(r) for r in db.execute('SELECT a.meeting_id,a.action_key,a.task_id FROM ecosystem_meeting_actions a JOIN meetings m ON m.id=a.meeting_id WHERE m.student_id=?',(sid,))]
        return {'meetingLinks':meeting_links,'meetingActions':actions,'blocks':blocks,'reserves':reserves,'repeats':repeats,'resources':resources,'links':links,'selfAssessments':self_values,'preferences':dict(pref) if pref else {'quiet_start':1260,'quiet_end':540}}

class TopicRepeatTask(Strict):
    date:date
    minutes:int=Field(default=15,ge=1,le=180)
    questionGoal:int=Field(default=10,ge=1,le=300)

@router.post('/repeats/{ident}/assign',status_code=201)
def assign_repeat(ident:str,p:TopicRepeatTask,u=Depends(current_user)):
    require(u,'coach')
    with connect(write=True) as db:
        r=db.execute('SELECT * FROM ecosystem_repeats WHERE id=?',(ident,)).fetchone()
        if not r:http_error(404,'Tekrar yok.')
        s=grant(db,u,r['student_id'],write=True)
        if r['kind']!='topic' or r['state']!='pending':http_error(409,'Atanabilir konu önerisi yok.')
        if p.date<max(local_today(),date.fromisoformat(r['due'])):http_error(422,'Tekrar önerilen tarihten önce atanamaz.')
        topic=topic_access(db,r['source_id'],s)
        tid=uid()
        # Maintenance practice, not a new initial/retention pair. No automatic loss of mastery.
        db.execute('INSERT INTO tasks(id,student_id,created_by,date,subject,title,minutes,topic_id,kind,priority,difficulty,question_goal,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(tid,s['id'],u['id'],str(p.date),topic['subject'],topic['title']+' — Tazeleme',p.minutes,topic['id'],'review','medium','medium',p.questionGoal,now()))
        db.execute("UPDATE ecosystem_repeats SET state='assigned',task_id=? WHERE id=?",(tid,ident));audit(db,u['id'],'assign_refresh','task',tid)
    return {'id':tid}

class MeetingLink(Strict):
    url:str=Field(max_length=500)

@router.put('/meetings/{ident}/link')
def meeting_link(ident:str,p:MeetingLink,u=Depends(current_user)):
    from urllib.parse import urlsplit
    require(u,'coach')
    if p.url:
        try:
            url=urlsplit(p.url); host=url.hostname or ''
            valid=url.scheme=='https' and not url.username and not url.password and url.port in (None,443) and (host=='meet.google.com' or host=='zoom.us' or host.endswith('.zoom.us'))
        except ValueError:valid=False
        if not valid or any(c.isspace() for c in p.url):http_error(422,'Geçerli HTTPS Meet / Zoom bağlantısı girin.')
    with connect(write=True) as db:
        m=db.execute('SELECT * FROM meetings WHERE id=?',(ident,)).fetchone()
        if not m:http_error(404,'Görüşme yok.')
        grant(db,u,m['student_id'],write=True);db.execute('INSERT INTO ecosystem_meeting_links VALUES(?,?) ON CONFLICT(meeting_id) DO UPDATE SET url=excluded.url',(ident,p.url));audit(db,u['id'],'meeting_link','meeting',ident)
    return {'ok':True}

class MeetingAction(Strict):
    _valid_labels = field_validator('subject', 'title')(validate_task_text)
    actionKey:str=Field(min_length=1,max_length=100)
    title:str=Field(min_length=2,max_length=160)
    subject:str=Field(min_length=1,max_length=80)
    date:date
    minutes:int=Field(ge=1,le=900)
    questionGoal:int=Field(default=0,ge=0,le=300)

@router.post('/meetings/{ident}/actions',status_code=201)
def meeting_action(ident:str,p:MeetingAction,u=Depends(current_user)):
    require(u,'coach')
    with connect(write=True) as db:
        m=db.execute('SELECT * FROM meetings WHERE id=?',(ident,)).fetchone()
        if not m:http_error(404,'Görüşme yok.')
        grant(db,u,m['student_id'],write=True)
        if not p.title.strip() or p.date<local_today():http_error(422,'Başlık ve gelecek plan tarihi gerekli.')
        old=db.execute('SELECT task_id FROM ecosystem_meeting_actions WHERE meeting_id=? AND action_key=?',(ident,p.actionKey)).fetchone()
        if old:http_error(409,'Bu karar zaten göreve dönüştürüldü.')
        tid=uid();db.execute('INSERT INTO tasks(id,student_id,created_by,date,subject,title,minutes,question_goal,created_at) VALUES(?,?,?,?,?,?,?,?,?)',(tid,m['student_id'],u['id'],str(p.date),p.subject,p.title,p.minutes,p.questionGoal,now()))
        db.execute('INSERT INTO ecosystem_meeting_actions VALUES(?,?,?)',(ident,p.actionKey,tid));audit(db,u['id'],'meeting_action','task',tid)
    return {'id':tid}

class StudentGroup(Strict):
    name:str=Field(min_length=1,max_length=80)
    studentIds:list[str]=Field(max_length=100)

@router.post('/groups',status_code=201)
def create_group(p:StudentGroup,u=Depends(current_user)):
    require(u,'coach')
    with connect(write=True) as db:
        for sid in set(p.studentIds):grant(db,u,sid,write=True)
        if not p.name.strip():http_error(422,'Grup adı boş olamaz.')
        if db.execute('SELECT 1 FROM ecosystem_groups WHERE coach_id=? AND name=?',(u['id'],p.name.strip())).fetchone():http_error(409,'Grup zaten var.')
        ident=uid();db.execute('INSERT INTO ecosystem_groups VALUES(?,?,?)',(ident,u['id'],p.name.strip()));db.executemany('INSERT INTO ecosystem_group_members VALUES(?,?)',[(ident,sid) for sid in set(p.studentIds)]);audit(db,u['id'],'create_group','group',ident)
    return {'id':ident}

@router.get('/groups')
def groups(u=Depends(current_user)):
    require(u,'coach')
    with connect(read=True) as db:
        rows=[dict(r) for r in db.execute('SELECT * FROM ecosystem_groups WHERE coach_id=? ORDER BY name',(u['id'],))]
        for r in rows:r['studentIds']=[s['student_id'] for s in db.execute('SELECT g.student_id FROM ecosystem_group_members g JOIN students s ON s.id=g.student_id WHERE g.group_id=? AND s.coach_id=? AND s.archived=0',(r['id'],u['id']))]
    return rows

@router.delete('/groups/{ident}')
def remove_group(ident:str,u=Depends(current_user)):
    require(u,'coach')
    with connect(write=True) as db:
        if not db.execute('DELETE FROM ecosystem_groups WHERE id=? AND coach_id=?',(ident,u['id'])).rowcount:http_error(404,'Grup yok.')
        audit(db,u['id'],'remove_group','group',ident)
    return {'ok':True}
