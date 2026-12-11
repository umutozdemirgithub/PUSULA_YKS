from test_achievement import env, local_today

def test_coach_draft_actor_and_receipt(env):
    coach,other,parent,student,sid,topic,task=env
    actor=coach.get('/api/auth/me').json()['user']['id']
    h={'X-Pusula-Request':'1','X-Pusula-Draft-Actor':actor}
    b={'studentId':sid,'date':str(local_today()),'subject':'Matematik','title':'Yerel program taslağı','minutes':30,'questionGoal':20,'kind':'practice','workflowType':'test','clientRequestId':'draft_id_0000000001'}
    for c in (other,parent,student): assert c.post('/api/v1/tasks',json=b,headers=h).status_code==409
    assert coach.get('/api/v1/snapshot',headers=h).status_code==409
    r=coach.post('/api/v1/tasks',json=b,headers=h);assert r.status_code==201,r.text
    assert coach.post('/api/v1/tasks',json=b,headers=h).json()==r.json()
    assert coach.post('/api/v1/tasks',json={**b,'title':'Değişti'},headers=h).status_code==409
    assert len([x for x in coach.get('/api/v1/snapshot').json()['tasks'] if x['title']==b['title']])==1
