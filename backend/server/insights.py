"""İzlenebilir akademik göstergeler; kesin puan/sıralama tahmini yapılmaz."""
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import logging


def _istanbul_timezone():
    """TZ database is not always bundled with Windows Python distributions.

    Turkey has observed UTC+03:00 year-round since 2016. Use a fixed offset
    only as a startup fallback, while preferring IANA data for future updates.
    """
    try:
        return ZoneInfo('Europe/Istanbul')
    except ZoneInfoNotFoundError:
        logging.getLogger(__name__).warning(
            'IANA tzdata bulunamadı; Türkiye için geçici UTC+03:00 saat dilimi kullanılıyor. '
            'Windows üzerinde: python -m pip install tzdata'
        )
        return timezone(timedelta(hours=3), name='TRT (UTC+03:00)')


LOCAL_TZ = _istanbul_timezone()
EXAM_CAPACITY={
'TYT':{'Türkçe':40,'Sosyal':20,'Matematik':40,'Fen':20},
'AYT':{'Matematik':40,'Fizik':14,'Kimya':13,'Biyoloji':13,'Edebiyat':24,'Tarih-1':10,'Coğrafya-1':6,'Tarih-2':11,'Coğrafya-2':11,'Felsefe':12,'Din':6},
'YDT':{'Yabancı Dil':80}}
def local_today():return datetime.now(LOCAL_TZ).date()
def net(section):return round(section['correct']-section['wrong']/4,2)
def total_net(exam):return round(sum(net(s) for s in exam['subjects']),2)

def analyze_student(s,tasks,exams,topic_states,sessions,goals,meetings):
    sid=s['id'];ts=[t for t in tasks if t['studentId']==sid]
    es=sorted((e for e in exams if e['studentId']==sid),key=lambda e:(e['date'],e.get('recordOrder',0)))
    ses=[v for v in sessions if v['studentId']==sid];sts=[v for v in topic_states if v['studentId']==sid]
    today=local_today();series={};comparisons={};strengths=[];weaknesses=[];subject_drops=[]
    for typ in ('TYT','AYT','YDT'):
        items=[e for e in es if e['type']==typ]
        if not items:continue
        totals=[];hist=defaultdict(list)
        for e in items:
            totals.append({'id':e['id'],'date':e['date'],'examName':e.get('examName') or typ,'recordOrder':e.get('recordOrder',0),'net':total_net(e),'rank':e.get('rank')})
            for sub in e['subjects']:
                maximum=EXAM_CAPACITY.get(typ,{}).get(sub['name'])
                n=net(sub)
                hist[sub['name']].append({'examId':e['id'],'date':e['date'],'examName':e.get('examName') or typ,'recordOrder':e.get('recordOrder',0),'net':n,'correct':sub['correct'],
                    'wrong':sub['wrong'],'capacity':maximum,'percent':round(100*n/maximum,1) if maximum else None})
        series[typ]={'total':totals[-50:],'subjects':{k:v[-50:] for k,v in hist.items()}}
        if len(totals)>=2:
            comparisons[typ]={'previous':totals[-2]['net'],'current':totals[-1]['net'],
               'delta':round(totals[-1]['net']-totals[-2]['net'],2),'date':totals[-1]['date'],
               'lastFive':totals[-5:]}
        for subject,values in hist.items():
            last=values[-min(3,len(values)):]
            if len(last)>=2:
                avg=round(sum(x['percent'] for x in last if x['percent'] is not None)/len(last),1)
                record={'examType':typ,'subject':subject,'averagePercent':avg,
                    'averageNet':round(sum(x['net'] for x in last)/len(last),2),
                    'n':len(last),'latestNet':last[-1]['net'],'delta':round(last[-1]['net']-last[-2]['net'],2)}
                strengths.append(record)
                if len(last)>=3 and last[-1]['net']<last[-2]['net']<last[-3]['net']:
                    subject_drops.append({'examType':typ,'subject':subject,'lastThree':[x['net'] for x in last[-3:]],
                        'delta':round(last[-1]['net']-last[-2]['net'],2)})
    strengths=sorted(strengths,key=lambda x:x['averagePercent'],reverse=True)
    weaknesses=sorted(strengths,key=lambda x:x['averagePercent'])[:4]
    strengths=strengths[:4]
    active_dates={t['completedAt'][:10] for t in ts if t['done'] and t.get('completedAt')}
    active_dates.update(x['date'] for x in ses)
    cursor=today
    if cursor.isoformat() not in active_dates:cursor-=timedelta(days=1)
    streak=0
    while cursor.isoformat() in active_dates:
        streak+=1;cursor-=timedelta(days=1)
    week=today-timedelta(days=today.weekday());month=today.replace(day=1);summaries={}
    for typ,start in (('week',week),('month',month)):
        start_str=start.isoformat()
        end=(start+timedelta(days=7)) if typ=='week' else date(start.year+(start.month==12),1 if start.month==12 else start.month+1,1)
        filt_tasks=[t for t in ts if start_str<=t['date']<end.isoformat()]
        filt_sess=[x for x in ses if start_str<=x['date']<end.isoformat()]
        goal=next((g for g in goals if g['studentId']==sid and g['periodType']==typ and g['periodStart']==start_str),None)
        summaries[typ]={'from':start_str,'toExclusive':end.isoformat(),'tasks':len(filt_tasks),'done':sum(t['done'] for t in filt_tasks),
         'plannedMinutes':sum(t['minutes'] for t in filt_tasks),'recordedMinutes':sum(x['minutes'] for x in filt_sess),
         'completedTaskMinutes':sum(t['minutes'] for t in filt_tasks if t['done']),
         'plannedQuestions':sum(t.get('questionGoal',0) for t in filt_tasks),
         'completedQuestionsGoal':sum(t.get('questionGoal',0) for t in filt_tasks if t['done']),
         'goalMinutes':goal['minutesGoal'] if goal else (s.get('weeklyGoal',0) if typ=='week' else 0),
         'goalQuestions':goal['questionsGoal'] if goal else 0,'goalExams':goal['examsGoal'] if goal else 0,
         'exams':sum(start_str<=e['date']<end.isoformat() for e in es)}
    alerts=[]
    recent=[x['date'] for x in ses]+[t['completedAt'][:10] for t in ts if t['done'] and t.get('completedAt')]
    try:start=date.fromisoformat((s.get('createdAt') or today.isoformat())[:10])
    except ValueError:start=today
    last=max([date.fromisoformat(x) for x in recent],default=start)
    inactivity=max(0,(today-last).days)
    if inactivity>=3:alerts.append({'code':'inactive','level':'high' if inactivity>=7 else 'medium',
        'title':f'{inactivity} gündür etkinlik yok','detail':'Tamamlanan görev veya kaydedilen çalışma oturumu bulunmuyor.'})
    for typ in ('TYT','AYT','YDT'):
        arr=series.get(typ,{}).get('total',[])
        if len(arr)>=3 and arr[-1]['net']<arr[-2]['net']<arr[-3]['net']:
            alerts.append({'code':'net_drop_'+typ,'level':'high','title':f'{typ}: ardışık iki denemede düşüş',
                'detail':f"{arr[-3]['net']} → {arr[-2]['net']} → {arr[-1]['net']} net"})
    for drop in subject_drops:
        alerts.append({'code':f"subject_drop_{drop['examType']}_{drop['subject']}",'level':'medium',
            'title':f"{drop['examType']} {drop['subject']}: düşüş eğilimi",
            'detail':' → '.join(str(v) for v in drop['lastThree'])+' net'})
    due=sum(bool(v.get('nextReview') and v['nextReview']<=today.isoformat() and v['status']!='mastered') for v in sts)
    if due:alerts.append({'code':'reviews_due','level':'medium',
        'title':f'{due} konu tekrarı zamanı geldi','detail':'Tekrar takvimindeki konuları kontrol edin.'})
    missing=sum(x['status']=='missing' for x in sts)
    return {'studentId':sid,'series':series,'comparison':comparisons,'strongSubjects':strengths,'weakSubjects':weaknesses,
       'subjectDrops':subject_drops,'streak':streak,'periods':summaries,'alerts':alerts,'topics':{'missing':missing,'reviewDue':due,
       'learning':sum(x['status']=='learning' for x in sts),'review':sum(x['status']=='review' for x in sts),
       'mastered':sum(x['status']=='mastered' for x in sts)}}
