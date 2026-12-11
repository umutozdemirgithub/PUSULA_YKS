from datetime import timedelta
import json
from test_achievement import env,api,local_today
from server import db
from server.coaching import latest_report_week
C='/api/v1/coaching'

def test_revision_required_and_aba(env):
    c,o,par,p,sid,topic,task=env
    b={'studentId':sid,'day':str(local_today()),'energy':2,'focus':3}
    assert api(p,'PUT',C+'/checkins',b).status_code==200
    def revision():return p.get(C+'/workspace').json()['checkins'][0]['revision']
    first=revision()
    assert api(p,'PUT',C+'/checkins',{**b,'energy':4}).status_code==409
    assert api(p,'PUT',C+'/checkins',{**b,'energy':4,'expectedRevision':first}).status_code==200
    assert api(p,'PUT',C+'/checkins',{**b,'expectedRevision':revision()}).status_code==200
    assert revision()!=first
    assert api(p,'PUT',C+'/checkins',{**b,'energy':5,'expectedRevision':first}).status_code==409
    assert 'revision_token' not in p.get(C+'/workspace').json()['checkins'][0]

def test_resource_lifecycle_and_isolation(env):
    c,o,par,p,sid,topic,task=env
    b={'name':'Kaynak 1','subject':'Matematik'}
    assert api(c,'POST',C+'/resources',{**b,'name':'  '}).status_code==422
    r=api(c,'POST',C+'/resources',b);assert r.status_code==201,r.text
    rid=r.json()['id'];path=C+'/resources/'+rid
    assert api(o,'PUT',path,b).status_code==404
    assert api(p,'PATCH',path+'/archive',{'archived':True}).status_code==403
    assert api(c,'PUT',path,{**b,'name':'Kaynak 2'}).status_code==200
    assert api(c,'PATCH',path+'/archive',{'archived':True}).status_code==200
    assert not c.get('/api/v1/snapshot').json()['coachingResources']
    assert c.get(C+'/workspace').json()['resources'][0]['archived']==1
    assert api(c,'PATCH',path+'/archive',{'archived':False}).status_code==200
    assert c.get('/api/v1/snapshot').json()['coachingResources'][0]['name']=='Kaynak 2'

def test_template_lifecycle_keeps_assignments(env):
    c,o,par,p,sid,topic,task=env
    start=local_today()-timedelta(days=local_today().weekday());target=start+timedelta(days=7)
    r=api(c,'POST',C+'/templates',{'studentId':sid,'weekStart':str(start),'name':'Kamp'});assert r.status_code==201,r.text
    path=C+'/templates/'+r.json()['id'];body={'studentIds':[sid],'weekStart':str(target)}
    assert api(c,'POST',path+'/apply',body).json()['created']==1
    assert api(c,'PUT',path,{'name':'Yeni kamp'}).status_code==200
    assert api(o,'PATCH',path+'/archive',{'archived':True}).status_code==404
    assert api(c,'PATCH',path+'/archive',{'archived':True}).status_code==200
    assert api(c,'POST',path+'/apply',{**body,'weekStart':str(target+timedelta(days=7))}).status_code==409
    assert len(p.get('/api/v1/snapshot').json()['tasks'])==2
    assert api(c,'PATCH',path+'/archive',{'archived':False}).status_code==200
    assert api(c,'POST',path+'/apply',body).json()['created']==0

def test_summary_revision_and_private_history(env):
    c,o,par,p,sid,topic,task=env
    start=latest_report_week();path=C+f'/students/{sid}/weekly-summary';body={'weekStart':str(start),'reason':'Geç gelen çalışma kaydı'}
    first=par.get(path+'?weekStart='+str(start)).json()
    assert api(par,'POST',path+'/revise',body).status_code==403
    assert api(o,'POST',path+'/revise',body).status_code==404
    r=api(p,'POST','/api/v1/study-sessions',{'studentId':sid,'date':str(start),'subject':'Matematik','minutes':35});assert r.status_code==201,r.text
    r=api(c,'POST',path+'/revise',body);assert r.status_code==200,r.text
    assert r.json()['revision']==1 and r.json()['minutes']==first['minutes']+35
    assert par.get(path+'?weekStart='+str(start)).json()==r.json()
    assert body['reason'] not in par.get(path).text
    with db.connect() as cx:
        old=cx.execute('SELECT * FROM weekly_summary_history WHERE student_id=?',(sid,)).fetchone()
        assert json.loads(old['payload_json'])==first and old['reason']==body['reason']

def test_schema_upgrade_preserves_existing_rows(env):
    c,o,par,p,sid,topic,task=env
    with db.connect(write=True) as cx:
        cx.execute("INSERT INTO resource_library(id,coach_id,name,subject) SELECT 'legacy-resource',coach_id,'Eski kaynak','Matematik' FROM students WHERE id=?",(sid,))
        cx.execute("INSERT INTO student_checkins(student_id,day,energy,focus,note) VALUES(?,?,2,3,'Eski kayıt')",(sid,str(local_today())))
        # Restore the exact old column layout and schema marker.
        cx.execute('ALTER TABLE resource_library DROP COLUMN archived')
        cx.execute('ALTER TABLE program_templates DROP COLUMN archived')
        cx.execute('ALTER TABLE student_checkins DROP COLUMN revision_token')
        cx.execute('DROP TABLE weekly_summary_history')
        cx.execute('PRAGMA user_version=10009')
    db.init_db();db.init_db()
    with db.connect() as cx:
        assert cx.execute('PRAGMA user_version').fetchone()[0]==10015
        assert cx.execute("SELECT name,archived FROM resource_library WHERE id='legacy-resource'").fetchone()[:]==('Eski kaynak',0)
        assert cx.execute('SELECT note,revision_token FROM student_checkins WHERE student_id=?',(sid,)).fetchone()[:]==('Eski kayıt','')
        assert cx.execute('PRAGMA foreign_key_check').fetchall()==[]
