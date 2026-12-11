"""Read-only, scoped academic presentation metrics. No inferred probability."""
from datetime import timedelta
from .insights import local_today,total_net
from .measurement import evidence_rows,passed,verification_candidates,effective_policy

def enrich(db,u,snap):
    day=local_today(); start=day-timedelta(days=day.weekday()); cutoff=day-timedelta(days=6)
    pairs={(r['studentId'],r['topicId']) for r in snap['topicAssessments']}
    approved={(r['studentId'],r['topicId']) for r in snap['topicVerifications']}
    pipeline=[]
    for sid,tid in sorted(pairs):
        rows=evidence_rows(db,sid,tid)
        ordered=sorted(rows,key=lambda r:(r['assessment_date'],r['recorded_at'],r['id']))
        latest_initial=next((r for r in reversed(ordered) if r['stage']=='initial'),None)
        eligible=verification_candidates(db,sid,tid,rows)
        ready_day=None
        policy=effective_policy(db,sid,tid)
        if latest_initial and passed(latest_initial,policy):
            from datetime import date
            ready_day=date.fromisoformat(latest_initial['assessment_date'])+timedelta(days=policy['delay_days'])
        if (sid,tid) in approved: stage='approved'
        elif eligible: stage='ready'
        elif ready_day and ready_day>day: stage='waiting'
        elif ready_day: stage='retention'
        else: stage='initial'
        state={'studentId':sid,'topicId':tid,'stage':stage,'policy':policy,'readyDate':ready_day.isoformat() if ready_day else None}
        if stage=='ready' and u['role']=='coach':
            state.update(firstAssessmentId=eligible[0]['id'],secondAssessmentId=eligible[1]['id'])
        pipeline.append(state)
    cards=[]
    for student in snap['students']:
        sid=student['id']; tasks=[t for t in snap['tasks'] if t['studentId']==sid]
        week=[t for t in tasks if start.isoformat()<=t['date']<=(start+timedelta(days=6)).isoformat()]
        exams=[e for e in snap['exams'] if e['studentId']==sid]
        trends={}; drops=[]
        for typ in ('TYT','AYT','YDT'):
            # Same subject set only; no mixing historical AYT fields.
            es=sorted((e for e in exams if e['type']==typ),key=lambda e:(e['date'],e.get('recordOrder',0)))
            if not es:continue
            signature=lambda e:tuple(sorted(x['name'] for x in e['subjects']))
            es=[e for e in es if signature(e)==signature(es[-1])]
            recent=[{'date':e['date'],'net':total_net(e)} for e in es if cutoff.isoformat()<=e['date']<=day.isoformat()]
            trends[typ]={'latest':total_net(es[-1]),'recent':recent,'sufficient':len({r['date'] for r in recent})>=2}
            if len(es)>=2 and es[-1]['date']>=start.isoformat() and total_net(es[-1])<total_net(es[-2]):drops.append(typ)
        ins=next((r for r in snap['insights'] if r['studentId']==sid),{})
        alerts=ins.get('alerts',[])
        overdue=sum(not t['done'] and t.get('reviewStatus')!='submitted' and t['date']<day.isoformat() for t in tasks)
        cards.append({'studentId':sid,'weekTasks':len(week),'weekDone':sum(bool(t['done']) for t in week),
                      'overdue':overdue,'verified':sum(a==sid for a,b in approved),
                      'ready':sum(r['studentId']==sid and r['stage']=='ready' for r in pipeline),
                      'priority':'high' if any(x['level']=='high' for x in alerts) else 'medium' if alerts else 'none',
                      'reasons':[x['title'] for x in alerts], 'trends':trends,'drops':drops})
    snap['premium']={'asOf':day.isoformat(),'students':cards,'pipeline':pipeline,
        'summary':{'students':len(cards),'attention':sum(c['priority']!='none' for c in cards),
                   'ready':sum(c['ready'] for c in cards),'overdue':sum(c['overdue'] for c in cards),
                   'declining':sum(bool(c['drops']) for c in cards)},
        'basis':'Kayıtlı akademik göstergeler; başarı olasılığı veya klinik risk tahmini değildir.'}
