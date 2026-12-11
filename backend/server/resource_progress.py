"""Conservative resource coverage: only explicitly labelled, unambiguous numeric ranges.
No claim of book completion without a known denominator or evidence of solved pages.
"""
import re
from collections import defaultdict

_PATTERN=re.compile(r'\s*(sayfa|test)\s*(\d{1,4})(?:\s*[-–]\s*(\d{1,4}))?\s*',re.I)

def parse_range(text):
    match=_PATTERN.fullmatch(text or '')
    if not match:return None
    unit,first,last=match.groups();first=int(first);last=int(last or first)
    if not 1<=first<=last<=9999:return None
    return unit.lower(),set(range(first,last+1))

def coverage(tasks, resources):
    results=[]
    for r in resources:
        matches=[t for t in tasks if t.get('resourceName')==r['name'] and t.get('subject')==r['subject']]
        if not matches:continue
        counts=defaultdict(set); planned=defaultdict(set); overlaps=[]; unknown=0
        for t in sorted(matches,key=lambda x:(x['date'],x['id'])):
            parsed=parse_range(t.get('pageOrTestRange'))
            if not parsed:unknown+=1;continue
            unit,items=parsed
            if items & planned[unit]:overlaps.append({'taskId':t['id'],'title':t['title'],'range':t['pageOrTestRange']})
            planned[unit].update(items)
            if t['reviewStatus']=='approved':counts[unit].update(items)
        results.append({'id':r['id'],'name':r['name'],'subject':r['subject'],'edition':r['edition'],'plannedPages':len(planned['sayfa']),'approvedTaskPages':len(counts['sayfa']),'plannedTests':len(planned['test']),'approvedTaskTests':len(counts['test']),'unknownRanges':unknown,'overlaps':overlaps,'basis':'Onaylı görev aralığı; sayfaların gerçekten eksiksiz çözüldüğü veya kitabın tamamlanma oranı değildir.'})
    return results
