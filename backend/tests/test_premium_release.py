from test_achievement import env, api, local_today, timedelta
from test_qa_academic import assess,verify

def premium(c):return c.get('/api/v1/snapshot').json()['premium']
def test_pipeline_authoritative_and_isolated(env):
    coach,other,parent,pupil,sid,tid,_=env
    assert premium(other)['students']==[]
    assert assess(pupil,sid,tid,'initial',0,9).status_code==201
    assert premium(coach)['pipeline'][0]['stage']=='waiting'
    assert premium(parent)['pipeline'][0]['stage']=='waiting'
    assert verify(coach,sid,tid).status_code==409

def test_ready_approval_invalidation(env):
    coach,other,parent,pupil,sid,tid,_=env
    assert assess(pupil,sid,tid,'initial',5,9).status_code==201
    assert premium(coach)['pipeline'][0]['stage']=='retention'
    assert assess(pupil,sid,tid,'retention',2,8).status_code==201
    assert premium(coach)['summary']['ready']==1
    assert verify(coach,sid,tid).status_code==200
    assert premium(coach)['pipeline'][0]['stage']=='approved'
    assert assess(pupil,sid,tid,'retention',0,4).status_code==201
    assert premium(coach)['summary']['ready']==0
    assert premium(coach)['pipeline'][0]['stage']!='approved'

def test_missing_data_and_exam_trends(env):
    coach,other,parent,pupil,sid,tid,_=env
    assert premium(coach)['students'][0]['trends']=={}
    for days,c in [(2,20),(0,10)]:
        body={'studentId':sid,'date':(local_today()-timedelta(days=days)).isoformat(),'type':'TYT','subjects':[{'name':n,'correct':c,'wrong':0} for n in ['Türkçe','Sosyal','Matematik','Fen']]}
        assert api(coach,'POST','/api/v1/exams',body).status_code==201
    card=premium(coach)['students'][0]
    assert card['trends']['TYT']['sufficient'] is True
    assert card['trends']['TYT']['latest']==40
    assert card['weekTasks']==1 and card['weekDone']==0
    assert premium(other)['summary']['declining']==0

def test_pdf_cover_and_no_external_data(env):
    from io import BytesIO
    from pypdf import PdfReader
    coach,other,parent,pupil,sid,tid,_=env
    res=parent.get(f'/api/v1/students/{sid}/report.pdf?period=all')
    assert res.status_code==200
    pages=PdfReader(BytesIO(res.content)).pages
    assert len(pages)>=2 and 'Akademik gelişim' in pages[0].extract_text()
    assert other.get(f'/api/v1/students/{sid}/report.pdf').status_code==404

def test_assessment_retry_idempotent(env):
    coach,other,parent,pupil,sid,tid,_=env
    p={'studentId':sid,'topicId':tid,'date':local_today().isoformat(),'stage':'initial','correct':9,'wrong':1,'blank':0,'clientRequestId':'client_request_0123456789'}
    a=api(pupil,'POST','/api/v1/topic-assessments',p)
    b=api(pupil,'POST','/api/v1/topic-assessments',p)
    assert a.status_code==b.status_code==201 and a.json()['id']==b.json()['id']
    assert api(pupil,'POST','/api/v1/topic-assessments',{**p,'correct':8}).status_code==409
    assert len(coach.get('/api/v1/snapshot').json()['topicAssessments'])==1
    assert api(other,'POST','/api/v1/topic-assessments',p).status_code==404
