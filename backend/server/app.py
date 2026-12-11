"""Pusula YKS API — rol sınırları sunucuda uygulanan REST API ve PWA."""
import hashlib
import asyncio
import json
import os
import re
import secrets
import sqlite3
import time
import logging
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, time as clocktime, timedelta, timezone
from pathlib import Path
from threading import BoundedSemaphore
from typing import Literal

from argon2 import PasswordHasher, exceptions as argon_errors
from fastapi import FastAPI, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator
from .task_validation import validate_task_text as _validate_task_text
from .db import connect, init_db, now, audit, SCHEMA_VERSION
from .receipts import replay, receipt
from .profile_media import photo_bytes, legacy_theme

ROOT=Path(__file__).resolve().parents[1]
@asynccontextmanager
async def lifespan(application):
    if PRODUCTION and not COOKIE_SECURE:
        raise RuntimeError("Üretim modunda Secure cookie zorunludur.")
    init_db()
    # Keep SQLite's WAL files available to the read-only backup service.
    with connect() as wal_connection:
        wal_connection.execute('PRAGMA user_version').fetchone()
        async def weekly_loop():
            from .coaching import generate_weekly_summaries
            while True:
                try:await asyncio.to_thread(generate_weekly_summaries)
                except Exception:logger.exception('Haftalık özet oluşturulamadı.')
                await asyncio.sleep(900)
        async def push_loop():
            from .push import dispatch_one
            while True:
                try:
                    for _ in range(10):
                        if not await asyncio.to_thread(dispatch_one):break
                except Exception:logger.exception('Push queue worker error')
                await asyncio.sleep(15)
        job=asyncio.create_task(weekly_loop())
        push_job=asyncio.create_task(push_loop())
        try:yield
        finally:
            push_job.cancel()
            try:await push_job
            except asyncio.CancelledError:pass
            job.cancel()
            try:await job
            except asyncio.CancelledError:pass

app=FastAPI(title='Pusula YKS API', version='10.0.1', docs_url=None, redoc_url=None, lifespan=lifespan)
app.mount('/assets', StaticFiles(directory=ROOT/'static'), name='assets')
hasher=PasswordHasher(time_cost=2,memory_cost=19456,parallelism=2)
login_hash_slots=BoundedSemaphore(4)
COOKIE='pusula_session'
SESSION_DAYS=7
PRODUCTION=os.getenv('PUSULA_ENV','development')=='production'
COOKIE_SECURE=os.getenv('PUSULA_COOKIE_SECURE', '1' if PRODUCTION else '0')=='1'
LOGIN_WINDOW_SEC=900
ATTEMPTS_MAX=8
ALLOWED_HOSTS={x.strip().lower() for x in os.getenv("PUSULA_ALLOWED_HOSTS", "").split(",") if x.strip()}
MAX_REQUEST_BYTES=2*1024*1024
logger=logging.getLogger("pusula.readiness")

@app.middleware('http')
async def protect_mutations(request:Request, call_next):
    if PRODUCTION and ALLOWED_HOSTS and (request.url.hostname or '').lower() not in ALLOWED_HOSTS:
        return Response('Geçersiz sunucu adı.',status_code=400,headers={'Cache-Control':'no-store'})
    length=request.headers.get('content-length')
    if length is not None:
        try: size=int(length)
        except ValueError: return Response('Geçersiz istek boyutu.',status_code=400)
        if size<0 or size>MAX_REQUEST_BYTES: return Response('İstek çok büyük.',status_code=413,headers={'Cache-Control':'no-store'})
    if PRODUCTION and request.url.scheme!='https':
        return Response('HTTPS zorunludur.',status_code=400,headers={'Cache-Control':'no-store'})
    if request.url.path.startswith('/api/') and request.method not in ('GET','HEAD','OPTIONS'):
        if request.headers.get('X-Pusula-Request')!='1':
            return Response('İstek başlığı eksik', status_code=403,headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})
        origin=request.headers.get('origin')
        if origin:
            host=request.headers.get('host','')
            if origin!=f'{request.url.scheme}://{host}':
                return Response('Origin doğrulanamadı',status_code=403,headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})
    resp=await call_next(request)
    if request.url.path.startswith('/api/'):
        resp.headers['Cache-Control']='no-store'
    elif request.url.path.startswith('/assets/'):
        resp.headers['Cache-Control']='no-cache'
    resp.headers['X-Content-Type-Options']='nosniff'
    resp.headers['X-Frame-Options']='DENY'
    resp.headers['Referrer-Policy']='no-referrer'
    resp.headers['Permissions-Policy']='camera=(), microphone=(), geolocation=()'
    resp.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; connect-src 'self'"
    if COOKIE_SECURE and request.url.scheme=='https': resp.headers['Strict-Transport-Security']='max-age=31536000'
    return resp

class BoundedRequestBody:
    """Bound actual ASGI payload, including requests without Content-Length."""
    def __init__(self, app): self.app=app
    async def __call__(self,scope,receive,send):
        if scope['type']!='http' or not scope.get('path','').startswith('/api/') or scope.get('method') in ('GET','HEAD','OPTIONS'):
            return await self.app(scope,receive,send)
        length=next((v for k,v in scope.get('headers',[]) if k==b'content-length'),None)
        if length is not None:
            try: invalid=int(length)<0 or int(length)>MAX_REQUEST_BYTES
            except ValueError: invalid=True
            if invalid:
                return await Response('İstek çok büyük veya geçersiz.',status_code=413,headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})(scope,receive,send)
        chunks=bytearray();total=0
        while True:
            message=await receive()
            if message['type']=='http.disconnect': return
            if message['type']!='http.request': continue
            body=message.get('body',b'');total+=len(body)
            if total>MAX_REQUEST_BYTES:
                return await Response('İstek çok büyük.',status_code=413,headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})(scope,receive,send)
            chunks.extend(body)
            if not message.get('more_body',False):break
        pending=bytes(chunks);chunks.clear()
        delivered=False
        async def bounded_receive():
            nonlocal delivered,pending
            if not delivered:
                delivered=True;body=pending;pending=b''
                return {'type':'http.request','body':body,'more_body':False}
            return await receive()
        return await self.app(scope,bounded_receive,send)

app.add_middleware(BoundedRequestBody)

def uid(): return uuid.uuid4().hex

def token_hash(t): return hashlib.sha256(t.encode()).hexdigest()

def http_error(code=400, detail='Geçersiz istek'):
    raise HTTPException(status_code=code, detail=detail)

def password_ok(p):
    if len(p)<12 or len(p)>128: http_error(422,'Şifre 12–128 karakter olmalıdır.')

def current_user(request:Request):
    token=request.cookies.get(COOKIE)
    if not token: http_error(401,'Oturum açılması gerekiyor.')
    with connect() as db:
        row=db.execute('''SELECT u.id,u.role,u.email,u.name,u.active,s.expires_at
          FROM sessions s JOIN users u ON s.user_id=u.id WHERE s.token_hash=?''', (token_hash(token),)).fetchone()
        if not row or not row['active'] or row['expires_at']<=now():
            http_error(401,'Oturum geçersiz veya süresi dolmuş.')
        expected=request.headers.get('X-Pusula-Replay-Actor')
        if expected is not None and (expected!=row['id'] or row['role']!='student'):
            http_error(409,'Çevrimdışı işlem hesabı veya rolü değişmiş.')
        draft_actor=request.headers.get('X-Pusula-Draft-Actor')
        if draft_actor is not None and (draft_actor!=row['id'] or row['role'] not in ('coach','assistant') or request.method!='POST' or request.url.path!='/api/v1/tasks'):
            http_error(409,'Plan taslağının hesabı, rolü veya işlem yolu uyuşmuyor.')
        return dict(row)

def coach(u=Depends(current_user)):
    if u['role']!='coach': http_error(403,'Bu işlem yalnızca koç içindir.')
    return u

def accessible(db,u,student_id):
    row=db.execute('SELECT * FROM students WHERE id=? AND archived=0',(student_id,)).fetchone()
    if u['role'] not in ('coach','student'): http_error(404,'Kayıt bulunamadı.')
    if not row or (u['role']=='coach' and row['coach_id']!=u['id']) or (u['role']=='student' and row['user_id']!=u['id']):
        http_error(404,'Kayıt bulunamadı.')
    return row

class Login(BaseModel):
    email:str=Field(min_length=3,max_length=255)
    password:str=Field(min_length=1,max_length=128)

class Activation(BaseModel):
    email:str=Field(min_length=3,max_length=255)
    invitation:str=Field(min_length=20,max_length=200)
    password:str=Field(min_length=12,max_length=128)

class StudentIn(BaseModel):
    model_config=ConfigDict(extra='forbid')
    name:str=Field(min_length=2,max_length=100)
    email:str|None=None
    grade:str=Field(default='12',max_length=30)
    track:Literal['Sayısal','Eşit Ağırlık','Sözel','Dil']='Sayısal'
    target:str=Field(default='',max_length=160)
    weeklyGoal:int=Field(default=900,ge=0,le=10080)
    notes:str=Field(default='',max_length=2000)
    profileTheme:Literal['mint','rose','sky','violet','lime','amber','orange','red','burgundy','lilac','cyan','electric']='mint'
    photoBase64:str|None=Field(default=None,max_length=1400000)

class StudentUpdate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    name:str=Field(min_length=2,max_length=100)
    grade:str=Field(max_length=30)
    track:Literal['Sayısal','Eşit Ağırlık','Sözel','Dil']
    target:str=Field(max_length=160)
    weeklyGoal:int=Field(ge=0,le=10080)
    notes:str=Field(default='',max_length=2000)
    profileTheme:Literal['mint','rose','sky','violet','lime','amber','orange','red','burgundy','lilac','cyan','electric']='mint'
    photoBase64:str|None=Field(default=None,max_length=1400000)

class TaskIn(BaseModel):
    _valid_labels = field_validator('subject', 'title')(_validate_task_text)
    model_config=ConfigDict(extra='forbid')
    studentId:str
    date:date
    subject:str=Field(min_length=2,max_length=80)
    title:str=Field(min_length=2,max_length=200)
    minutes:int=Field(ge=5,le=900)

class TaskPatch(BaseModel):
    clientRequestId:str|None=Field(default=None,min_length=16,max_length=100,pattern=r"^[A-Za-z0-9_-]+$")
    model_config=ConfigDict(extra='forbid')
    done:bool
    version:int=Field(ge=0)

class SectionIn(BaseModel):
    name:str
    correct:int=Field(ge=0)
    wrong:int=Field(ge=0)

class ExamIn(BaseModel):
    model_config=ConfigDict(extra='forbid')
    studentId:str
    date:date
    type:Literal['TYT','AYT','YDT']
    subjects:list[SectionIn]=Field(min_length=1,max_length=15)

class MeetingIn(BaseModel):
    model_config=ConfigDict(extra='forbid')
    studentId:str
    date:date
    time:clocktime
    topic:str=Field(min_length=2,max_length=160)
    notes:str=Field(default='',max_length=2000)

SUBJECTS={
 'TYT':[('Türkçe',40),('Sosyal',20),('Matematik',40),('Fen',20)],
 'AYT-Sayısal':[('Matematik',40),('Fizik',14),('Kimya',13),('Biyoloji',13)],
 'AYT-Eşit Ağırlık':[('Matematik',40),('Edebiyat',24),('Tarih-1',10),('Coğrafya-1',6)],
 'AYT-Sözel':[('Edebiyat',24),('Tarih-1',10),('Coğrafya-1',6),('Tarih-2',11),('Coğrafya-2',11),('Felsefe',12),('Din',6)],
 'YDT':[('Yabancı Dil',80)]
}

def issue_invite(db,user_id):
    invitation=secrets.token_urlsafe(32)
    db.execute('DELETE FROM invitations WHERE user_id=?',(user_id,))
    db.execute('INSERT INTO invitations(token_hash,user_id,expires_at,created_at) VALUES(?,?,?,?)',
          (token_hash(invitation),user_id,(datetime.now(timezone.utc)+timedelta(hours=72)).isoformat(timespec='seconds'),now()))
    return invitation

@app.get('/')
def homepage(): return FileResponse(ROOT/'static'/'index.html',headers={'Cache-Control':'no-store'})

@app.get('/sw.js')
def service_worker():
    return FileResponse(ROOT/'static'/'sw.js',media_type='application/javascript',headers={'Service-Worker-Allowed':'/','Cache-Control':'no-cache'})

@app.get('/api/health')
def health(): return {'status':'ok','version':'10.0.1'}

@app.get('/api/ready')
def ready(response:Response):
    try:
        with connect(read=True) as db:
            if db.execute('PRAGMA user_version').fetchone()[0]!=SCHEMA_VERSION: raise RuntimeError('schema')
            db.execute('SELECT id FROM users LIMIT 1').fetchall()
    except (sqlite3.Error, OSError, RuntimeError):
        logger.warning('Database readiness check failed')
        response.status_code=503
        return {'status':'unavailable'}
    return {'status':'ready','version':'10.0.1'}

def enforce_login_limits(db,keys,timestamp):
    for key,limit in keys:
        row=db.execute('SELECT attempts FROM login_limits WHERE key_hash=? AND expires_at>?',(key,timestamp)).fetchone()
        if row and row['attempts']>=limit:
            http_error(429,'Çok sayıda deneme. Daha sonra tekrar deneyin.')


@app.post('/api/auth/login')
def login(p:Login, request:Request, response:Response):
    email=p.email.lower().strip()
    ip=request.client.host if request.client else 'unknown'
    keys=[(token_hash('pair:'+ip+':'+email),ATTEMPTS_MAX),(token_hash('ip:'+ip),80)]
    valid=False
    with login_hash_slots:
        with connect() as db:
            enforce_login_limits(db,keys,time.time())
            user=db.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
        if user and user['active'] and user['password_hash']:
            try: valid=hasher.verify(user['password_hash'],p.password)
            except (argon_errors.VerifyMismatchError,argon_errors.VerificationError): pass

    with connect(write=True) as db:
        t=time.time()
        db.execute('DELETE FROM login_limits WHERE expires_at<=?',(t,))
        enforce_login_limits(db,keys,t)
        if valid:
            current=db.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
            valid=bool(current and current['active'] and current['id']==user['id']
                       and current['password_hash']==user['password_hash'])
            if valid: user=current
        if not valid:
            for key,_ in keys:
                db.execute('INSERT INTO login_limits(key_hash,attempts,expires_at) VALUES(?,1,?) ON CONFLICT(key_hash) DO UPDATE SET attempts=attempts+1',(key,t+LOGIN_WINDOW_SEC))
        else:
            db.execute('DELETE FROM login_limits WHERE key_hash=?',(keys[0][0],))
            db.execute('DELETE FROM sessions WHERE expires_at<=?',(now(),))
            token=secrets.token_urlsafe(40)
            db.execute('INSERT INTO sessions(token_hash,user_id,expires_at,created_at) VALUES(?,?,?,?)',
                (token_hash(token),user['id'],(datetime.now(timezone.utc)+timedelta(days=SESSION_DAYS)).isoformat(timespec='seconds'),now()))
            audit(db,user['id'],'login','session',user['id'])
    if not valid: http_error(401,'E-posta veya şifre hatalı.')
    response.set_cookie(COOKIE,token,httponly=True,secure=COOKIE_SECURE,samesite='lax',max_age=SESSION_DAYS*86400,path='/')
    return {'user':{'id':user['id'],'name':user['name'],'email':user['email'],'role':user['role']}}

@app.get('/api/auth/me')
def me(u=Depends(current_user)):
    return {'user':{k:u[k] for k in ('id','name','email','role')}}

@app.post('/api/auth/logout')
def logout(request:Request,response:Response,u=Depends(current_user)):
    with connect(write=True) as db:
        db.execute('DELETE FROM sessions WHERE token_hash=?',(token_hash(request.cookies.get(COOKIE,'')),))
        audit(db,u['id'],'logout','session',u['id'])
    response.delete_cookie(COOKIE,path='/')
    return {'ok':True}

@app.post('/api/auth/activate')
def activate(p:Activation):
    password_ok(p.password)
    params=(p.email.lower().strip(),token_hash(p.invitation.strip()))
    query="""SELECT u.id,u.active,i.expires_at,i.used_at
        FROM users u JOIN invitations i ON i.user_id=u.id
        WHERE u.email=? AND i.token_hash=? AND NOT EXISTS (
            SELECT 1 FROM students s WHERE s.user_id=u.id AND s.archived=1)"""
    def validate(db):
        row=db.execute(query,params).fetchone()
        if not row or row['used_at'] or row['expires_at']<=now() or row['active']:
            http_error(400,'Davet geçersiz, süresi dolmuş veya kullanılmış.')
        return row
    with connect() as db:
        validate(db)
    password_hash=hasher.hash(p.password)
    with connect(write=True) as db:
        row=validate(db)
        changed=db.execute('UPDATE invitations SET used_at=? WHERE token_hash=? AND used_at IS NULL',(now(),params[1]))
        if changed.rowcount!=1: http_error(400,'Davet kullanılmış.')
        db.execute('UPDATE users SET password_hash=?,active=1 WHERE id=?',(password_hash,row['id']))
        audit(db,row['id'],'activate','user',row['id'])
    return {'ok':True}

@app.get('/api/snapshot')
def snapshot(u=Depends(current_user)):
    with connect(read=True) as db:
        if u['role']=='coach':
            rows=db.execute('''SELECT s.*,u.email AS email,u.active AS account_active
                FROM students s LEFT JOIN users u ON u.id=s.user_id
                WHERE s.coach_id=? AND s.archived=0 ORDER BY s.name''',(u['id'],)).fetchall()
        else:
            rows=db.execute('''SELECT s.*,u.email AS email,u.active AS account_active
                FROM students s JOIN users u ON u.id=s.user_id
                WHERE s.user_id=? AND s.archived=0''',(u['id'],)).fetchall()
        students=[];ids=[]
        for row in rows:
            sid=row['id']; ids.append(sid)
            obj={'id':sid,'name':row['name'],'grade':row['grade'],'track':row['track'], 'target':row['target'], 'weeklyGoal':row['weekly_goal'],'profileTheme':row['profile_theme_v10'] or row['profile_theme'],'hasPhoto':row['profile_photo'] is not None}
            if u['role']=='coach': obj.update({'notes':row['notes'],'email':row['email'],'accountActive':bool(row['account_active']) if row['email'] else False})
            students.append(obj)
        if not ids: return {'students':[], 'tasks':[],'exams':[],'meetings':[],'serverTime':now()}
        marks=','.join('?'*len(ids))
        tasks=[dict(r) for r in db.execute(f'SELECT id,student_id AS studentId,date,subject,title,minutes,done,version FROM tasks WHERE student_id IN ({marks}) ORDER BY date DESC',ids)]
        for t in tasks: t['done']=bool(t['done'])
        exams=[]
        for r in db.execute(f'SELECT id,student_id AS studentId,date,type,sections_json FROM exams WHERE student_id IN ({marks}) ORDER BY date DESC',ids):
            exam=dict(r); exam['subjects']=json.loads(exam.pop('sections_json'));exams.append(exam)
        if u['role']=='coach':
            meetings=[dict(r) for r in db.execute(f'SELECT id,student_id AS studentId,date,time,topic,notes FROM meetings WHERE student_id IN ({marks}) ORDER BY date,time',ids)]
        else:
            meetings=[dict(r) for r in db.execute(f'SELECT id,student_id AS studentId,date,time,topic FROM meetings WHERE student_id IN ({marks}) ORDER BY date,time',ids)]
        return {'students':students,'tasks':tasks,'exams':exams,'meetings':meetings,'serverTime':now()}

@app.post('/api/coach/students',status_code=201)
def create_student(p:StudentIn,u=Depends(coach)):
    email=p.email.lower().strip() if p.email else None
    if email and (not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email) or len(email)>255): http_error(422,'Geçerli e-posta girin.')
    sid=uid(); student_uid=uid() if email else None; invite=None
    with connect(write=True) as db:
        try:
            if email:
                db.execute('INSERT INTO users(id,email,role,name,active,created_at) VALUES(?,?,?,?,0,?)',(student_uid,email,'student',p.name,now()))
                invite=issue_invite(db,student_uid)
            db.execute('''INSERT INTO students(id,coach_id,user_id,name,grade,track,target,weekly_goal,notes,created_at,profile_theme,profile_theme_v10,profile_photo)
                 VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',(sid,u['id'],student_uid,p.name,p.grade,p.track,p.target,p.weeklyGoal,p.notes,now(),legacy_theme(p.profileTheme),p.profileTheme,photo_bytes(p.photoBase64)))
            audit(db,u['id'],'create','student',sid)
        except sqlite3.IntegrityError:
            http_error(409,'Bu e-posta başka bir hesapta kayıtlı.')
    return {'id':sid,'invitation':invite,'email':email,'expiresHours':72 if invite else None}

@app.put('/api/coach/students/{sid}')
def update_student(sid:str,p:StudentUpdate,u=Depends(coach)):
    with connect(write=True) as db:
        accessible(db,u,sid)
        db.execute('UPDATE students SET name=?,grade=?,track=?,target=?,weekly_goal=?,notes=?,profile_theme=?,profile_theme_v10=? WHERE id=?',
              (p.name,p.grade,p.track,p.target,p.weeklyGoal,p.notes,legacy_theme(p.profileTheme),p.profileTheme,sid))
        if 'photoBase64' in p.model_fields_set: db.execute('UPDATE students SET profile_photo=? WHERE id=?',(photo_bytes(p.photoBase64),sid))
        audit(db,u['id'],'update','student',sid)
    return {'ok':True}

@app.get('/api/v1/students/{sid}/photo')
def student_photo(sid:str,u=Depends(current_user)):
    from .features import grant
    with connect(read=True) as db:
        row=grant(db,u,sid)
        if row['profile_photo'] is None: http_error(404,'Fotoğraf yok.')
        return Response(row['profile_photo'],media_type='image/jpeg',headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})

@app.post('/api/coach/students/{sid}/invite')
def reissue_invite(sid:str,u=Depends(coach)):
    with connect(write=True) as db:
        student=accessible(db,u,sid)
        if not student['user_id']: http_error(400,'Öğrenci için e-posta hesabı tanımlanmamış.')
        user=db.execute('SELECT email,active FROM users WHERE id=?',(student['user_id'],)).fetchone()
        if user['active']: http_error(409,'Hesap zaten etkin.')
        code=issue_invite(db,student['user_id'])
        audit(db,u['id'],'reissue_invite','student',sid)
        return {'invitation':code,'email':user['email'],'expiresHours':72}

@app.post('/api/coach/tasks',status_code=201)
def add_task(p:TaskIn,u=Depends(coach)):
    task_id=uid()
    with connect(write=True) as db:
        accessible(db,u,p.studentId)
        db.execute('INSERT INTO tasks(id,student_id,created_by,date,subject,title,minutes,created_at) VALUES(?,?,?,?,?,?,?,?)',
               (task_id,p.studentId,u['id'],p.date.isoformat(),p.subject.strip(),p.title.strip(),p.minutes,now()))
        audit(db,u['id'],'create','task',task_id)
    return {'id':task_id}

@app.patch('/api/tasks/{task_id}')
def toggle_task(task_id:str,p:TaskPatch,u=Depends(current_user)):
    with connect(write=True) as db:
        task=db.execute('SELECT * FROM tasks WHERE id=?',(task_id,)).fetchone()
        if not task: http_error(404,'Görev bulunamadı.')
        if u['role']=='assistant':
            from .features import grant
            grant(db,u,task['student_id'],write=True)
        else:
            accessible(db,u,task['student_id'])
        if u['role']!='student':http_error(403,'Görev durumunu inceleme işlemiyle değiştirin.')
        http_error(409,'Görev sonucu yalnızca çalışma ayrıntısı formuyla gönderilir.')

@app.delete('/api/coach/tasks/{task_id}')
def delete_task(task_id:str,u=Depends(coach)):
    with connect(write=True) as db:
        task=db.execute('SELECT * FROM tasks WHERE id=?',(task_id,)).fetchone()
        if not task: http_error(404,'Görev bulunamadı.')
        accessible(db,u,task['student_id'])
        if task['done'] or db.execute('SELECT 1 FROM task_results WHERE task_id=? UNION ALL SELECT 1 FROM task_work_sessions WHERE task_id=? UNION ALL SELECT 1 FROM task_review_events WHERE task_id=? UNION ALL SELECT 1 FROM task_result_history WHERE task_id=?',(task_id,task_id,task_id,task_id)).fetchone():
            http_error(409,'Öğrenci sonucu bulunan görev silinemez.')
        if db.execute('SELECT 1 FROM error_notebook WHERE task_id=? UNION ALL SELECT 1 FROM reschedule_requests WHERE task_id=?',(task_id,task_id)).fetchone():http_error(409,'Bağlantılı hata notu veya erteleme geçmişi bulunan görev silinemez.')
        db.execute('DELETE FROM tasks WHERE id=?',(task_id,))
        audit(db,u['id'],'delete','task',task_id)
    return {'ok':True}

@app.post('/api/coach/exams',status_code=201)
def add_exam(p:ExamIn,u=Depends(coach)):
    from .insights import local_today
    if p.date>local_today(): http_error(422,'Deneme tarihi gelecekte olamaz.')
    eid=uid()
    with connect(write=True) as db:
        student=accessible(db,u,p.studentId)
        key=p.type if p.type!='AYT' else 'AYT-'+student['track']
        expected=SUBJECTS.get(key)
        if not expected: http_error(422,'Bu alan için AYT uygun değil; YDT kullanın.')
        actual=[(s.name,s.correct,s.wrong) for s in p.subjects]
        if len(actual)!=len(expected) or any(name!=expect or c+w>limit for (name,c,w),(expect,limit) in zip(actual,expected)):
            http_error(422,'Ders adları, sıra veya soru sayıları geçersiz.')
        from .exam_identity import existing_exam, matching_submissions
        payload={'date':p.date.isoformat(),'type':p.type,'examName':'','subjects':[s.model_dump() for s in p.subjects]}
        if existing_exam(db,p.studentId,payload) or any(r['status'] in ('submitted','approved') for r in matching_submissions(db,p.studentId,payload)):
            http_error(409,'Bu deneme zaten kayıtlı veya inceleme bekliyor.')
        db.execute('INSERT INTO exams(id,student_id,created_by,date,type,sections_json,created_at) VALUES(?,?,?,?,?,?,?)',
              (eid,p.studentId,u['id'],p.date.isoformat(),p.type,json.dumps([s.model_dump() for s in p.subjects],ensure_ascii=False),now()))
        audit(db,u['id'],'create','exam',eid)
    return {'id':eid}

@app.post('/api/coach/meetings',status_code=201)
def add_meeting(p:MeetingIn,u=Depends(coach)):
    mid=uid()
    with connect(write=True) as db:
        accessible(db,u,p.studentId)
        db.execute('INSERT INTO meetings(id,student_id,coach_id,date,time,topic,notes,created_at) VALUES(?,?,?,?,?,?,?,?)',
              (mid,p.studentId,u['id'],p.date.isoformat(),p.time.strftime('%H:%M'),p.topic.strip(),p.notes,now()))
        audit(db,u['id'],'create','meeting',mid)
    return {'id':mid}

# API modulleri ortak oturum ve rol kontrollerini kullanir.
from .features import router as features_router
app.include_router(features_router)

# Başarı ölçümü: görev sonuçları, konu testleri ve koç onaylı doğrulama.
from .measurement import router as measurement_router
app.include_router(measurement_router)

from .coaching import router as coaching_router
app.include_router(coaching_router)

from .command_center import router as command_center_router
app.include_router(command_center_router)

from .telemetry import router as telemetry_router, observe
app.include_router(telemetry_router)
from .ecosystem import router as ecosystem_router
app.include_router(ecosystem_router)
from .advanced import router as advanced_router
app.include_router(advanced_router)
@app.middleware('http')
async def record_api_telemetry(request:Request,call_next):
    started=time.perf_counter(); status=500
    try:
        response=await call_next(request);status=response.status_code;return response
    finally:
        observe(getattr(request.scope.get('route'),'path',None),request.method,status,(time.perf_counter()-started)*1000)

from .push import router as push_router
app.include_router(push_router)
