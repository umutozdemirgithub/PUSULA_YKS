"""Additional academic workflow controls, no external-service success assumed."""
import hashlib,json,secrets,math
from datetime import date,datetime,timedelta,timezone
from typing import Literal
from fastapi import APIRouter,Depends
from pydantic import Field,model_validator
from .app import current_user,http_error,uid,SUBJECTS
from .db import connect,now,audit
from .features import Strict,grant
from .ecosystem import require,owned_task
from .insights import local_today
router=APIRouter(prefix='/api/v1/advanced',tags=['advanced'])

class Move(Strict):
    day:date
    startMinute:int=Field(ge=0,le=1439)
    expectedTaskVersion:int=Field(ge=0)
@router.put('/tasks/{tid}/move')
def move(tid:str,p:Move,u=Depends(current_user)):
    require(u,'coach')
    with connect(write=True) as db:
        t,s=owned_task(db,u,tid,True);day=str(p.day);end=p.startMinute+t['minutes']
        if t['version']!=p.expectedTaskVersion or t['review_status']!='assigned':http_error(409,'Görev değişti veya sonuç bildirildi.')
        if end>1440 or p.day<local_today():http_error(422,'Geçerli gelecek planı ve aynı gün içinde bitiş gerekli.')
        if db.execute('SELECT 1 FROM schedule_blocks b JOIN tasks t ON t.id=b.task_id WHERE t.student_id=? AND t.date=? AND t.id<>? AND b.start_minute<? AND b.start_minute+t.minutes>?',(s['id'],day,tid,end,p.startMinute)).fetchone() or db.execute('SELECT 1 FROM availability_blocks WHERE student_id=? AND day=? AND start_minute<? AND end_minute>?',(s['id'],day,end,p.startMinute)).fetchone():http_error(409,'Saat çakışması.')
        db.execute('UPDATE tasks SET date=?,version=version+1 WHERE id=?',(day,tid));db.execute('INSERT INTO schedule_blocks VALUES(?,?) ON CONFLICT(task_id) DO UPDATE SET start_minute=excluded.start_minute',(tid,p.startMinute));audit(db,u['id'],'move_block','task',tid)
        return {'version':t['version']+1}

class Publish(Strict):
    weekStart:date
    expectedRevision:int=Field(ge=0)
    reason:str=Field(min_length=3,max_length=500)
@router.post('/students/{sid}/plans',status_code=201)
def publish(sid:str,p:Publish,u=Depends(current_user)):
    require(u,'coach')
    if p.weekStart.weekday()!=0 or len(p.reason.strip())<3:http_error(422,'Pazartesi ve gerekçe gerekli.')
    with connect(write=True) as db:
        grant(db,u,sid,write=True);start=str(p.weekStart);end=str(p.weekStart+timedelta(days=6));prev=db.execute('SELECT COALESCE(MAX(revision),0) FROM plan_revisions WHERE student_id=? AND week_start=?',(sid,start)).fetchone()[0]
        if prev!=p.expectedRevision:http_error(409,'Plan sürümü değişti.')
        tasks=[dict(x) for x in db.execute('SELECT t.id,t.date,t.title,t.subject,t.minutes,t.question_goal,t.resource_name,t.page_range,t.version,b.start_minute FROM tasks t LEFT JOIN schedule_blocks b ON b.task_id=t.id WHERE t.student_id=? AND t.date BETWEEN ? AND ? ORDER BY t.date,b.start_minute,t.id',(sid,start,end))]
        reserves=[dict(x) for x in db.execute('SELECT day,start_minute,end_minute,kind FROM availability_blocks WHERE student_id=? AND day BETWEEN ? AND ? ORDER BY day,start_minute',(sid,start,end))]
        payload={'tasks':tasks,'reserves':reserves};db.execute('INSERT INTO plan_revisions VALUES(?,?,?,?,?,?,?)',(sid,start,prev+1,json.dumps(payload,ensure_ascii=False),p.reason.strip(),u['id'],now()));audit(db,u['id'],'publish_plan','student',sid)
        return {'revision':prev+1,**payload}
@router.get('/students/{sid}/plans')
def plans(sid:str,weekStart:date,u=Depends(current_user)):
    require(u,'coach','student')
    with connect(read=True) as db:
        grant(db,u,sid);return [dict(revision=x['revision'],createdAt=x['created_at'],reason=x['reason'] if u['role']=='coach' else None,**json.loads(x['payload_json'])) for x in db.execute('SELECT * FROM plan_revisions WHERE student_id=? AND week_start=? ORDER BY revision DESC',(sid,str(weekStart)))]

class Profile(Strict):
    expectedRevision:int=Field(ge=0)
    obp:float|None=Field(default=None,ge=250,le=500)
    targetRank:int|None=Field(default=None,ge=1,le=6000000)
    availableFrom:int|None=Field(default=None,ge=0,le=1439)
    availableTo:int|None=Field(default=None,ge=1,le=1440)
    preferredRoutine:Literal['morning','afternoon','evening','flexible']='flexible'
    @model_validator(mode='after')
    def interval(self):
        if (self.availableFrom is None)!=(self.availableTo is None) or self.availableFrom is not None and self.availableFrom>=self.availableTo:raise ValueError('Müsait saat aralığı geçersiz.')
        return self
@router.get('/students/{sid}/profile')
def profile(sid:str,u=Depends(current_user)):
    require(u,'coach','student')
    with connect(read=True) as db:
        grant(db,u,sid);row=db.execute('SELECT * FROM crm_profiles WHERE student_id=?',(sid,)).fetchone();return {'revision':row['revision'],**json.loads(row['payload_json'])} if row else {'revision':0}
@router.put('/students/{sid}/profile')
def update_profile(sid:str,p:Profile,u=Depends(current_user)):
    require(u,'coach')
    with connect(write=True) as db:
        grant(db,u,sid,write=True);row=db.execute('SELECT revision FROM crm_profiles WHERE student_id=?',(sid,)).fetchone();v=row[0] if row else 0
        if v!=p.expectedRevision:http_error(409,'Profil değişti.')
        db.execute('INSERT INTO crm_profiles VALUES(?,?,?) ON CONFLICT(student_id) DO UPDATE SET payload_json=excluded.payload_json,revision=excluded.revision',(sid,json.dumps(p.model_dump(exclude={'expectedRevision'})),v+1));audit(db,u['id'],'crm_profile','student',sid);return {'revision':v+1}

class TopicRange(Strict):
    topicId:str
    start:int=Field(ge=1,le=10000)
    end:int=Field(ge=1,le=10000)
@router.put('/resources/{rid}/topics')
def map_topic(rid:str,p:TopicRange,u=Depends(current_user)):
    require(u,'coach')
    with connect(write=True) as db:
        r=db.execute('SELECT r.*,m.total_units FROM resource_library r JOIN ecosystem_resources m ON m.resource_id=r.id WHERE r.id=? AND r.coach_id=? AND r.archived=0',(rid,u['id'])).fetchone();t=db.execute('SELECT * FROM topics WHERE id=? AND (owner_id IS NULL OR owner_id=?)',(p.topicId,u['id'])).fetchone()
        if not r or not t:http_error(404,'Kaynak veya konu yok.')
        if t['subject']!=r['subject'] or not p.start<=p.end<=r['total_units']:http_error(422,'Ders veya aralık uyuşmuyor.')
        db.execute('INSERT OR IGNORE INTO resource_topic_map VALUES(?,?,?,?)',(rid,p.topicId,p.start,p.end));audit(db,u['id'],'map_topic','resource',rid);return {'ok':True}
@router.get('/students/{sid}/resource-matrix')
def matrix(sid:str,u=Depends(current_user)):
    require(u,'coach','student')
    with connect(read=True) as db:
        s=grant(db,u,sid);rows=[]
        for m in db.execute('SELECT m.*,t.title,r.name FROM resource_topic_map m JOIN topics t ON t.id=m.topic_id JOIN resource_library r ON r.id=m.resource_id WHERE r.coach_id=? AND EXISTS(SELECT 1 FROM task_resource_links l JOIN tasks x ON x.id=l.task_id WHERE l.resource_id=m.resource_id AND x.student_id=?)',(s['coach_id'],sid)):
            units=set()
            for a in db.execute("SELECT a.start_unit,a.end_unit FROM task_resource_actual a JOIN task_resource_links l ON l.task_id=a.task_id JOIN tasks t ON t.id=a.task_id WHERE l.resource_id=? AND t.student_id=? AND t.review_status='approved'",(m['resource_id'],sid)):
                units.update(range(max(a['start_unit'],m['start_unit']),min(a['end_unit'],m['end_unit'])+1))
            rows.append({**dict(m),'completed':len(units),'total':m['end_unit']-m['start_unit']+1})
        return rows

class Share(Strict):
    parentId:str
    weekStart:date
    hours:int=Field(default=24,ge=1,le=168)
@router.post('/students/{sid}/report-share',status_code=201)
def share(sid:str,p:Share,u=Depends(current_user)):
    require(u,'coach')
    with connect(write=True) as db:
        grant(db,u,sid,write=True)
        if not db.execute('SELECT 1 FROM parent_links WHERE parent_id=? AND student_id=?',(p.parentId,sid)).fetchone():http_error(404,'Bağlı veli yok.')
        row=db.execute('SELECT payload_json FROM weekly_summaries WHERE student_id=? AND week_start=?',(sid,str(p.weekStart))).fetchone()
        if not row:http_error(404,'Önce karneyi yayımlayın.')
        token=secrets.token_urlsafe(32);digest=hashlib.sha256(token.encode()).hexdigest();expires=(datetime.now(timezone.utc)+timedelta(hours=p.hours)).isoformat()
        db.execute('INSERT INTO report_shares VALUES(?,?,?,?,?,?,0,?)',(digest,sid,p.parentId,str(p.weekStart),row[0],expires,u['id']));audit(db,u['id'],'share_report','student',sid);return {'token':token,'expiresAt':expires,'shareId':digest}
@router.post('/report-share/read')
def read_share(p:dict,u=Depends(current_user)):
    require(u,'parent');token=p.get('token');
    if not isinstance(token,str) or not 20<=len(token)<=100:http_error(404,'Paylaşım yok.')
    with connect(read=True) as db:
        row=db.execute('SELECT * FROM report_shares WHERE token_hash=? AND parent_id=? AND revoked=0',(hashlib.sha256(token.encode()).hexdigest(),u['id'])).fetchone()
        if not row or datetime.fromisoformat(row['expires_at'])<=datetime.now(timezone.utc):http_error(404,'Paylaşım geçersiz veya süresi dolmuş.')
        grant(db,u,row['student_id']);return json.loads(row['payload_json'])
@router.delete('/report-share/{ident}')
def revoke(ident:str,u=Depends(current_user)):
    require(u,'coach')
    with connect(write=True) as db:
        row=db.execute('SELECT * FROM report_shares WHERE token_hash=? AND created_by=?',(ident,u['id'])).fetchone()
        if not row:http_error(404,'Paylaşım yok.')
        grant(db,u,row['student_id'],write=True);db.execute('UPDATE report_shares SET revoked=1 WHERE token_hash=?',(ident,));return {'ok':True}

class Billing(Strict):
    endDate:date
    amountMinor:int=Field(ge=0,le=100000000)
    state:Literal['unpaid','paid','waived']
    expectedRevision:int=Field(ge=0)
@router.put('/students/{sid}/billing')
def billing(sid:str,p:Billing,u=Depends(current_user)):
    require(u,'coach')
    with connect(write=True) as db:
        grant(db,u,sid,write=True);r=db.execute('SELECT revision FROM billing_records WHERE student_id=?',(sid,)).fetchone();v=r[0] if r else 0
        if p.expectedRevision!=v:http_error(409,'Ödeme kaydı değişti.')
        db.execute('INSERT INTO billing_records VALUES(?,?,?,?,?,?) ON CONFLICT(student_id) DO UPDATE SET end_date=excluded.end_date,amount_minor=excluded.amount_minor,state=excluded.state,revision=excluded.revision',(sid,str(p.endDate),p.amountMinor,'TRY',p.state,v+1));audit(db,u['id'],'billing_record','student',sid);return {'revision':v+1}
@router.get('/students/{sid}/billing')
def get_billing(sid:str,u=Depends(current_user)):
    require(u,'coach')
    with connect(read=True) as db:
        grant(db,u,sid,write=True);r=db.execute('SELECT * FROM billing_records WHERE student_id=?',(sid,)).fetchone();return dict(r) if r else {'revision':0}

# Provenance-preserving, coach-local curriculum import. No remote URL fetching.
from .features import TopicIn
from urllib.parse import urlsplit
class Curriculum(Strict):
    year:int=Field(ge=2020,le=2100)
    sourceUrl:str=Field(max_length=500)
    topics:list[TopicIn]=Field(min_length=1,max_length=1000)
@router.post('/curriculum/import',status_code=201)
def import_curriculum(p:Curriculum,u=Depends(current_user)):
    require(u,'coach')
    try:
        url=urlsplit(p.sourceUrl);host=url.hostname or '';ok=url.scheme=='https' and not url.username and not url.password and url.port in (None,443) and any(host==d or host.endswith('.'+d) for d in ('meb.gov.tr','osym.gov.tr'))
    except ValueError:ok=False
    if not ok:http_error(422,'HTTPS MEB/ÖSYM kaynak adresi gerekli.')
    digest=hashlib.sha256(json.dumps(p.model_dump(mode='json'),sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    with connect(write=True) as db:
        prior=db.execute('SELECT id FROM curriculum_imports WHERE coach_id=? AND digest=?',(u['id'],digest)).fetchone()
        if prior:return {'id':prior[0],'alreadyImported':True}
        ident=uid();db.execute('INSERT INTO curriculum_imports VALUES(?,?,?,?,?,?)',(ident,u['id'],p.year,p.sourceUrl,digest,now()))
        count=0
        for t in p.topics:
            vals=[t.examType,t.subject.strip(),t.unit.strip(),t.title.strip()]
            if any(not x for x in vals):http_error(422,'Konu alanları boş olamaz.')
            existing=db.execute('SELECT id FROM topics WHERE (owner_id=? OR owner_id IS NULL) AND exam_type=? AND subject=? AND unit=? AND title=? ORDER BY owner_id IS NOT NULL DESC',(u['id'],*vals)).fetchone()
            tid=existing[0] if existing else uid()
            if not existing:db.execute('INSERT INTO topics VALUES(?,?,?,?,?,?,?)',(tid,u['id'],*vals,now()))
            count+=db.execute('INSERT OR IGNORE INTO curriculum_import_topics VALUES(?,?)',(ident,tid)).rowcount
        audit(db,u['id'],'import_curriculum','curriculum',ident);return {'id':ident,'topicCount':count,'verification':'coach_supplied_not_independently_verified'}
@router.get('/curriculum/imports')
def curriculum_imports(u=Depends(current_user)):
    require(u,'coach')
    with connect(read=True) as db:return [dict(x) for x in db.execute('SELECT i.*, (SELECT count(*) FROM curriculum_import_topics t WHERE t.import_id=i.id) AS topic_count FROM curriculum_imports i WHERE coach_id=? ORDER BY year DESC,created_at DESC',(u['id'],))]

class NormReference(Strict):
    examType:Literal['TYT','AYT','YDT']
    examName:str=Field(min_length=1,max_length=160)
    examDate:date
    source:str=Field(min_length=8,max_length=500)
    mean:float=Field(ge=-30,le=120)
    sd:float=Field(gt=0,le=150)
    n:int=Field(ge=30,le=5000000)
@router.post('/normalization/reference',status_code=201)
def normalization_ref(p:NormReference,u=Depends(current_user)):
    require(u,'coach')
    from .exam_identity import normalized_name
    if p.examDate>local_today() or not p.examName.strip() or not math.isfinite(p.sd) or not math.isfinite(p.mean):http_error(422,'Geçersiz referans.')
    with connect(write=True) as db:
        key=(u['id'],p.examType,normalized_name(p.examName),str(p.examDate));existing=db.execute('SELECT id FROM norm_references WHERE coach_id=? AND exam_type=? AND exam_name=? AND exam_date=?',key).fetchone()
        if existing:http_error(409,'Referans zaten mevcut; kaynak verisini değiştirmeden yeni sınav kullanın.')
        ident=uid();db.execute('INSERT INTO norm_references VALUES(?,?,?,?,?,?,?,?,?)',(ident,*key,p.source,p.mean,p.sd,p.n));audit(db,u['id'],'norm_ref','exam_reference',ident);return {'id':ident}
@router.get('/students/{sid}/normalization')
def normalization(sid:str,u=Depends(current_user)):
    require(u,'coach','student')
    from .exam_identity import normalized_name
    with connect(read=True) as db:
        s=grant(db,u,sid);out=[]
        for e in db.execute('SELECT * FROM exams WHERE student_id=? ORDER BY date,created_at',(sid,)):
            n=db.execute('SELECT * FROM norm_references WHERE coach_id=? AND exam_type=? AND exam_name=? AND exam_date=?',(s['coach_id'],e['type'],normalized_name(e['exam_name']),e['date'])).fetchone()
            if not n:continue
            score=sum(x['correct']-x['wrong']/4 for x in json.loads(e['sections_json']));out.append({'examId':e['id'],'net':score,'z':round((score-n['mean'])/n['sd'],3),'source':n['source'],'sampleSize':n['n'],'verifiedNational':False})
        return out

class Attachment(Strict):
    filename:str=Field(min_length=1,max_length=100)
    dataBase64:str=Field(min_length=4,max_length=1400000)
    mime:Literal['audio/wav','audio/webm','application/pdf','image/jpeg','image/png','text/plain']
@router.put('/messages/{mid}/attachment')
def attachment(mid:str,p:Attachment,u=Depends(current_user)):
    import base64,binascii,re
    require(u,'coach','student','parent')
    if not re.fullmatch(r'[^/\\\x00-\x1f\x7f]+',p.filename):http_error(422,'Dosya adı geçersiz.')
    try:data=base64.b64decode(p.dataBase64,validate=True)
    except (ValueError,binascii.Error):http_error(422,'Dosya geçersiz.')
    if not 0<len(data)<=1048576:http_error(422,'Dosya en fazla 1 MB.')
    valid={'audio/wav':data[:4]==b'RIFF' and data[8:12]==b'WAVE','audio/webm':data.startswith(b'\x1a\x45\xdf\xa3'),'application/pdf':data.startswith(b'%PDF-'),'image/jpeg':data.startswith(b'\xff\xd8\xff'),'image/png':data.startswith(b'\x89PNG\r\n\x1a\n'),'text/plain':b'\x00' not in data}.get(p.mime,False)
    if not valid:http_error(422,'Dosya biçimi uyuşmuyor.')
    with connect(write=True) as db:
        m=db.execute('SELECT * FROM ecosystem_messages WHERE id=? AND sender_id=?',(mid,u['id'])).fetchone()
        if not m:http_error(404,'Mesaj yok.')
        grant(db,u,m['student_id'])
        old=db.execute('SELECT * FROM message_attachments WHERE message_id=?',(mid,)).fetchone()
        if old:
            if old['data']==data and old['filename']==p.filename and old['mime']==p.mime:return {'ok':True}
            http_error(409,'Gönderilen ek değiştirilemez.')
        db.execute('INSERT INTO message_attachments VALUES(?,?,?,?)',(mid,p.filename,p.mime,data));audit(db,u['id'],'message_attachment','message',mid);return {'ok':True}
@router.get('/messages/{mid}/attachment')
def get_attachment(mid:str,u=Depends(current_user)):
    from fastapi.responses import Response
    from urllib.parse import quote
    require(u,'coach','student','parent')
    with connect(read=True) as db:
        m=db.execute('SELECT m.student_id,a.filename,a.mime,a.data FROM message_attachments a JOIN ecosystem_messages m ON m.id=a.message_id WHERE m.id=? AND (m.sender_id=? OR m.recipient_id=?)',(mid,u['id'],u['id'])).fetchone()
        if not m:http_error(404,'Dosya yok.')
        grant(db,u,m['student_id']);return Response(m['data'],media_type='application/octet-stream',headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(m['filename'],safe=''),'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})

class Institution(Strict):
    name:str=Field(min_length=2,max_length=100)
@router.post('/institutions',status_code=201)
def institution_create(p:Institution,u=Depends(current_user)):
    require(u,'coach')
    if len(p.name.strip())<2:http_error(422,'Kurum adı gerekli.')
    with connect(write=True) as db:
        if db.execute('SELECT 1 FROM institution_members WHERE coach_id=?',(u['id'],)).fetchone():http_error(409,'Zaten bir kurum üyesisiniz.')
        ident=uid();db.execute('INSERT INTO institutions VALUES(?,?,?,?)',(ident,p.name.strip(),u['id'],now()));db.execute("INSERT INTO institution_members VALUES(?,?,'head')",(ident,u['id']));audit(db,u['id'],'institution_create','institution',ident);return {'id':ident}
class InviteCoach(Strict):
    email:str=Field(min_length=3,max_length=200)
@router.post('/institutions/invite',status_code=201)
def institution_invite(p:InviteCoach,u=Depends(current_user)):
    require(u,'coach')
    with connect(write=True) as db:
        m=db.execute("SELECT * FROM institution_members WHERE coach_id=? AND role='head'",(u['id'],)).fetchone()
        if not m:http_error(403,'Başkoç yetkisi gerekli.')
        target=db.execute("SELECT id FROM users WHERE lower(email)=lower(?) AND role='coach' AND active=1",(p.email.strip(),)).fetchone()
        if not target:http_error(404,'Aktif koç hesabı yok.')
        if db.execute('SELECT 1 FROM institution_members WHERE coach_id=?',(target[0],)).fetchone():http_error(409,'Koç zaten bir kuruma bağlı.')
        token=secrets.token_urlsafe(32);expires=(datetime.now(timezone.utc)+timedelta(hours=24)).isoformat();db.execute('INSERT INTO institution_invites VALUES(?,?,?,?,0)',(hashlib.sha256(token.encode()).hexdigest(),m['institution_id'],target[0],expires));audit(db,u['id'],'institution_invite','institution',m['institution_id']);return {'token':token,'expiresAt':expires}
class Join(Strict):
    token:str=Field(min_length=20,max_length=100)
@router.post('/institutions/join')
def institution_join(p:Join,u=Depends(current_user)):
    require(u,'coach')
    with connect(write=True) as db:
        r=db.execute('SELECT * FROM institution_invites WHERE token_hash=? AND coach_id=? AND used=0',(hashlib.sha256(p.token.encode()).hexdigest(),u['id'])).fetchone()
        if not r or datetime.fromisoformat(r['expires_at'])<=datetime.now(timezone.utc):http_error(404,'Geçerli davet yok.')
        if db.execute('SELECT 1 FROM institution_members WHERE coach_id=?',(u['id'],)).fetchone():http_error(409,'Zaten bir kurum üyesisiniz.')
        db.execute("INSERT INTO institution_members VALUES(?,?,'coach')",(r['institution_id'],u['id']));db.execute('UPDATE institution_invites SET used=1 WHERE token_hash=?',(r['token_hash'],));audit(db,u['id'],'institution_join','institution',r['institution_id']);return {'id':r['institution_id']}
@router.get('/institutions/mine')
def institution_mine(u=Depends(current_user)):
    require(u,'coach')
    with connect(read=True) as db:
        r=db.execute('SELECT i.id,i.name,m.role FROM institutions i JOIN institution_members m ON m.institution_id=i.id WHERE m.coach_id=?',(u['id'],)).fetchone()
        if not r:return None
        result=dict(r);result['members']=[]
        if r['role']=='head':
            # Aggregate counts only; no student names, messages or check-ins cross coach boundaries.
            for m in db.execute('SELECT m.coach_id,m.role,u.name FROM institution_members m JOIN users u ON u.id=m.coach_id WHERE m.institution_id=?',(r['id'],)):
                n=db.execute('SELECT count(*) FROM students WHERE coach_id=? AND archived=0',(m['coach_id'],)).fetchone()[0]
                result['members'].append({'coachId':m['coach_id'],'role':m['role'],'name':m['name'],'activeStudents':n})
        return result
@router.delete('/institutions/members/{cid}')
def institution_leave(cid:str,u=Depends(current_user)):
    require(u,'coach')
    with connect(write=True) as db:
        own=db.execute('SELECT * FROM institution_members WHERE coach_id=?',(u['id'],)).fetchone();target=db.execute('SELECT * FROM institution_members WHERE coach_id=?',(cid,)).fetchone()
        if not own or not target or own['institution_id']!=target['institution_id'] or target['role']=='head' or (cid!=u['id'] and own['role']!='head'):http_error(403,'Üyelik işlemi yetkisiz.')
        db.execute('DELETE FROM institution_members WHERE coach_id=?',(cid,));db.execute('DELETE FROM institution_invites WHERE institution_id=? AND coach_id=?',(own['institution_id'],cid));audit(db,u['id'],'institution_leave','institution',own['institution_id']);return {'ok':True}

class RankPoint(Strict):
    tyt:float=Field(ge=-30,le=120)
    ayt:float=Field(ge=-20,le=80)
    obp:float=Field(ge=250,le=500)
    rank:int=Field(ge=1,le=5000000)
class RankReference(Strict):
    year:int=Field(ge=2020,le=2100)
    track:Literal['Sayısal','Eşit Ağırlık','Sözel','Dil']
    source:str=Field(min_length=8,max_length=500)
    points:list[RankPoint]=Field(min_length=20,max_length=10000)
@router.post('/rank-references',status_code=201)
def rank_reference(p:RankReference,u=Depends(current_user)):
    require(u,'coach')
    points=[x.model_dump() for x in p.points]
    if not all(math.isfinite(x[k]) for x in points for k in ('tyt','ayt','obp')):http_error(422,'Geçersiz sayılar.')
    if len({(x['tyt'],x['ayt'],x['obp'],x['rank']) for x in points})!=len(points):http_error(422,'Mükerrer referans satırı.')
    with connect(write=True) as db:
        ident=uid();db.execute('INSERT INTO rank_references VALUES(?,?,?,?,?,?,?)',(ident,u['id'],p.year,p.track,p.source,json.dumps(points),now()));audit(db,u['id'],'rank_reference','reference',ident);return {'id':ident}
class Scenario(Strict):
    referenceId:str
    tyt:float=Field(ge=-30,le=120)
    ayt:float=Field(ge=-20,le=80)
    obp:float=Field(ge=250,le=500)
    deltaAyt:float=Field(default=0,ge=-80,le=80)
@router.post('/students/{sid}/rank-scenario')
def rank_scenario(sid:str,p:Scenario,u=Depends(current_user)):
    require(u,'coach','student')
    with connect(read=True) as db:
        s=grant(db,u,sid);r=db.execute('SELECT * FROM rank_references WHERE id=? AND coach_id=? AND track=?',(p.referenceId,s['coach_id'],s['track'])).fetchone()
        if not r:http_error(404,'Uygun referans yok.')
        points=json.loads(r['points_json'])
        def neighbors(ayt):
            if not -20<=ayt<=80:http_error(422,'Senaryo sınav sınırını aşıyor.')
            # Descriptive matched historical records only; no extrapolation or rank prediction.
            matches=[x['rank'] for x in points if abs(x['tyt']-p.tyt)<=3 and abs(x['ayt']-ayt)<=3 and abs(x['obp']-p.obp)<=10]
            return {'count':len(matches),'observedMin':min(matches) if len(matches)>=5 else None,'observedMax':max(matches) if len(matches)>=5 else None}
        return {'year':r['year'],'source':r['source'],'baseline':neighbors(p.ayt),'scenario':neighbors(p.ayt+p.deltaAyt),'method':'coach_supplied_historical_neighbors_not_prediction'}
@router.get('/students/{sid}/rank-references')
def rank_references(sid:str,u=Depends(current_user)):
    require(u,'coach','student')
    with connect(read=True) as db:
        s=grant(db,u,sid);return [dict(x) for x in db.execute('SELECT id,year,track,source FROM rank_references WHERE coach_id=? AND track=? ORDER BY year DESC',(s['coach_id'],s['track']))]
