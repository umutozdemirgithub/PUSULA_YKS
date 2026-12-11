"""Role-scoped, explainable operational triage. No diagnosis or rank prediction."""
from collections import Counter
import json
from datetime import timedelta
from fastapi import APIRouter, Depends
from .app import current_user, http_error
from .db import connect
from .features import compute_snapshot, eligible_ids, sql_rows, grant
from .insights import local_today, total_net
from .measurement import verification_candidates
from .resource_progress import coverage

router=APIRouter(prefix='/api/v1/command-center',tags=['command-center'])

def build_center(db,u,today):
    snap=compute_snapshot(db,u); ids=[s['id'] for s in snap['students']]
    checkins=sql_rows(db,'SELECT student_id,day,energy,focus,sleep_minutes FROM student_checkins WHERE student_id IN (:ids) ORDER BY day DESC',ids)
    errors=sql_rows(db,'SELECT id,student_id,reason,note,status,feedback,created_at,image IS NOT NULL AS has_image FROM error_notebook WHERE student_id IN (:ids) ORDER BY created_at DESC,id',ids)
    proposals=sql_rows(db,"SELECT id,student_id,topic_id,payload_json FROM topic_proposals WHERE student_id IN (:ids) AND status='submitted'",ids)
    reschedules=sql_rows(db,"SELECT id,student_id,task_id,proposed_date,reason FROM reschedule_requests WHERE student_id IN (:ids) AND status='submitted'",ids)
    assessments=sql_rows(db,'SELECT student_id,topic_id,assessment_date FROM topic_assessments WHERE student_id IN (:ids)',ids)
    topics={t['id']:t for t in snap['topics']}; result=[]
    resources=[dict(r) for r in db.execute("SELECT id,name,subject,edition FROM resource_library WHERE coach_id=?",(u['id'],))]
    day=today.isoformat(); week=today-timedelta(days=today.weekday()); lastweek=week-timedelta(days=7)
    for s in snap['students']:
        sid=s['id']; mine=lambda arr:[r for r in arr if r.get('studentId',r.get('student_id'))==sid]
        tasks=mine(snap['tasks']); sessions=mine(snap['studySessions']); exams=mine(snap['exams']); checks=mine(checkins); notes=mine(errors)
        pending=[t for t in tasks if t['reviewStatus']=='submitted']; overdue=[t for t in tasks if not t['done'] and t['reviewStatus']!='submitted' and t['date']<day]
        inbox=[{'kind':'task','id':t['id'],'title':t['title']} for t in pending]+[{'kind':'exam','id':r['id'],'title':r['payload'].get('examName') or r['payload']['type']} for r in mine(snap['examSubmissions']) if r['status']=='submitted' and not r.get('linkedTaskId')]+[{'kind':'proposal','id':r['id'],'title':topics.get(r['topic_id'],{}).get('title','Konu önerisi'),'detail':json.loads(r['payload_json'])} for r in mine(proposals)]+[{'kind':'reschedule','id':r['id'],'title':'Erteleme: '+next((t['title'] for t in tasks if t['id']==r['task_id']),'Görev'),'detail':{'date':r['proposed_date'],'reason':r['reason']}} for r in mine(reschedules)]
        signals=[]
        def flag(code,points,reason):signals.append({'code':code,'points':points,'reason':reason})
        if inbox:flag('inbox',min(25,5*len(inbox)),f'{len(inbox)} inceleme bekliyor')
        if overdue:flag('overdue',min(25,5*len(overdue)),f'{len(overdue)} geciken görev')
        due=[t for t in tasks if str(lastweek)<=t['date']<str(week)]
        if len(due)>=3 and sum(t['reviewStatus']=='approved' for t in due)/len(due)<.7:
            flag('adherence',10,'Son tamamlanmış haftanın onaylı görev oranı %70 altında; eksik kayıtlar incelenmeli')
        byday={r['day']:r for r in checks}
        for metric,label in [('energy','enerji'),('focus','odak')]:
            if all(byday.get(str(today-timedelta(days=i)),{}).get(metric,5)<=2 for i in range(3)):
                flag('low_'+metric,15,f'Son 3 takvim gününde düşük {label} bildirimi; görüşme önerisi, tanı değildir')
        if any(t['date']<day for t in tasks) and not any(r['date']>=str(today-timedelta(days=1)) for r in sessions):
            flag('inactivity',15,'Bugün ve dün çalışma kaydı yok; kayıt dışı çalışma bilinmiyor')
        series={}; strategies=[]
        for typ in ('TYT','AYT','YDT'):
            history=sorted((e for e in exams if e['type']==typ),key=lambda e:(e['date'],e.get('recordOrder',0)))
            series[typ]=[{'date':e['date'],'net':total_net(e)} for e in history if e['date']>=str(today-timedelta(days=28))]
            if len(history)>=2:
                delta=round(total_net(history[-1])-total_net(history[-2]),2)
                if delta<=-5 and history[-1]['date']>=str(today-timedelta(days=14)):flag('net_'+typ,15,f'Son iki {typ} denemesinde {delta:g} net değişimi; deneme zorluğu bilinmiyor')
            if len(history)>=3 and history[-1]['date']>=str(today-timedelta(days=14)) and total_net(history[-3])>total_net(history[-2])>total_net(history[-1]):
                flag('two_drops_'+typ,10,f'Üç kayıtlı {typ} denemesinde art arda iki net düşüşü; zorluk farkı bilinmiyor')
            if history:
                for sec in history[-1]['subjects']:
                    if sec.get('strategy')=='time_shortage':strategies.append({'examType':typ,'subject':sec['name'],'minutes':sec.get('minutes'),'reason':'Öğrenci süre yetersizliği bildirdi; süre stratejisi görüşülebilir.'})
        ready=[]; refresh=[]
        for t in mine(snap['studentTopics']):
            tid=t['topicId']; title=topics.get(tid,{}).get('title',tid)
            if t['status']!='mastered':
                pair=verification_candidates(db,sid,tid)
                if pair:ready.append({'topicId':tid,'title':title,'firstAssessmentId':pair[0]['id'],'secondAssessmentId':pair[1]['id']})
            else:
                dates=[r['assessment_date'] for r in mine(assessments) if r['topic_id']==tid]
                dates += [r['date'] for r in sessions if r.get('topicId')==tid]
                dates += [e['date'] for e in exams if any(x['examId']==e['id'] and x['topicId']==tid for x in snap['examErrors'])]
                if dates and max(dates)<=str(today-timedelta(days=21)):refresh.append({'topicId':tid,'title':title,'lastEvidence':max(dates)})
        if ready:flag('mastery',min(15,3*len(ready)),f'{len(ready)} konu pekiştirme onayına hazır')
        # Compare complete weeks only. No causal inference; no estimate if missing observations.
        weeks=[]
        for offset in (4,3,2,1):
            start=week-timedelta(days=7*offset);end=start+timedelta(days=7)
            values=[total_net(e) for e in exams if e['type']=='TYT' and str(start)<=e['date']<str(end)]
            weeks.append({'week':str(start),'minutes':sum(r['minutes'] for r in sessions if str(start)<=r['date']<str(end)),'tytMean':round(sum(values)/len(values),2) if values else None,'examCount':len(values)})
        if all(w['examCount'] and w['minutes'] for w in weeks) and weeks[-1]['minutes']>=weeks[0]['minutes']*1.2 and weeks[-1]['tytMean']-weeks[0]['tytMean']<=1:
            flag('effort',10,'Dört tamamlanmış haftada kayıtlı süre arttı, ilk ve son haftanın ortalama TYT neti sınırlı değişti; yöntem görüşülebilir')
        prior=[t for t in tasks if str(lastweek)<=t['date']<str(week)]
        result.append({'studentId':sid,'name':s['name'],'score':min(100,sum(x['points'] for x in signals)),'signals':signals,'inbox':inbox,'ready':ready,'refresh':refresh,'strategies':strategies,'series':series,'weeks':weeks,'resources':coverage(tasks,resources),'errorCounts':dict(Counter(r['reason'] for r in notes)), 'recentErrors':[r for r in notes if r['created_at'][:10]>=str(lastweek) and r['status']!='resolved'][:3], 'checkins':checks[:7], 'priorWeek':{'tasks':len(prior),'approved':sum(t['reviewStatus']=='approved' for t in prior),'minutes':sum(r['minutes'] for r in sessions if str(lastweek)<=r['date']<str(week))},'nextWeek':[{'id':t['id'],'title':t['title'],'date':t['date'],'minutes':t['minutes']} for t in tasks if str(week+timedelta(days=7))<=t['date']<str(week+timedelta(days=14))]})
    return {'date':day,'scoreVersion':'triage-v1','students':sorted(result,key=lambda r:(-r['score'],r['name'].casefold(),r['studentId']))}

@router.get('/workspace')
def command_workspace(u=Depends(current_user)):
    if u['role']!='coach':http_error(403,'Yalnız sorumlu koç erişebilir.')
    with connect(read=True) as db:return build_center(db,u,local_today())
