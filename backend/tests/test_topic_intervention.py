from test_achievement import env, api
from server.insights import local_today
from server import db

def test_coach_only_topic_assignment_and_student_evidence(env):
    coach,other,parent,pupil,sid,topic,task=env
    topics=coach.get('/api/v1/snapshot').json()['topics']
    unassigned=next(t['id'] for t in topics if t['id']!=topic and t['examType']=='TYT')
    path=f'/api/v1/students/{sid}/topics/{unassigned}'
    body={'status':'missing','priority':'high','notes':'Private plan'}
    evidence={'studentId':sid,'topicId':unassigned,'date':str(local_today()),'stage':'initial','correct':8,'wrong':2,'blank':0}
    assert api(pupil,'PUT',path,body).status_code==403
    assert api(pupil,'POST','/api/v1/topic-assessments',evidence).status_code==403
    assert api(coach,'PUT',path,body).status_code==200
    assert api(coach,'POST',path+'/quick-task',{'minutes':40,'questionGoal':20}).status_code==201
    assert api(pupil,'POST','/api/v1/topic-assessments',evidence).status_code==201
    snap=coach.get('/api/v1/snapshot').json()
    assert any(t['topicId']==unassigned and t['minutes']==40 for t in snap['tasks'])
    assert any(r['topicId']==unassigned and r['correct']==8 for r in snap['topicAssessments'])
    assert api(pupil,'PUT',path,{'status':'learning'}).status_code==403
    assert next(t for t in snap['studentTopics'] if t['topicId']==unassigned)['notes']=='Private plan'

def test_same_day_exams_use_insertion_order_not_uuid(env):
    coach,other,parent,pupil,sid,topic,task=env
    import json
    with db.connect(write=True) as conn:
        for eid,correct in [('zzz-first',10),('aaa-second',20)]:
            conn.execute('INSERT INTO exams(id,student_id,created_by,date,type,sections_json,exam_name,created_at) VALUES(?,?,?,?,?,?,?,?)',(eid,sid,'owner',str(local_today()),'TYT',json.dumps([{'name':'Matematik','correct':correct,'wrong':0}]),eid,db.now()))
    for c in (coach,pupil,parent):
        snap=c.get('/api/v1/snapshot').json()
        assert [x['id'] for x in snap['exams']]==['aaa-second','zzz-first']
        assert snap['insights'][0]['comparison']['TYT']['delta']==10
        assert [x['id'] for x in snap['insights'][0]['series']['TYT']['total']]==['zzz-first','aaa-second']
