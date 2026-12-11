/// Small deterministic helpers shared by exam widgets and tests.
double netOf(Map<String, dynamic> subject) {
  final correct = (subject['correct'] as num?)?.toDouble() ?? 0;
  final wrong = (subject['wrong'] as num?)?.toDouble() ?? 0;
  return ((correct - wrong / 4) * 100).roundToDouble() / 100;
}

double totalNet(Map<String, dynamic> exam) {
  final sections = (exam['subjects'] as List?) ?? const [];
  return sections.fold<double>(0, (sum, s) => sum + netOf(Map<String, dynamic>.from(s as Map)));
}

List<Map<String, dynamic>> records(dynamic value) {
  if (value is! List) return [];
  return value.whereType<Map>().map((row) => Map<String, dynamic>.from(row)).toList();
}

List<Map<String, dynamic>> latestExams(List<Map<String, dynamic>> all, String kind, {int count = 5}) {
  final matching = all.where((x) => x['type'] == kind).toList()
    ..sort((a, b) {final d='${a['date']}'.compareTo('${b['date']}');return d!=0?d:((a['recordOrder'] as num?)??0).compareTo((b['recordOrder'] as num?)??0);});
  return matching.length <= count ? matching : matching.sublist(matching.length - count);
}

/// Milestones are computed only between two confirmed snapshots.
List<String> confirmedMilestones(Map<String,dynamic>? before, Map<String,dynamic> after, {DateTime? clock}) {
  if(before==null)return [];
  final now=clock??DateTime.now();
  final monday=DateTime(now.year,now.month,now.day-now.weekday+1);
  String stamp(DateTime d)=>d.toIso8601String().substring(0,10);
  final start=stamp(monday),end=stamp(DateTime(monday.year,monday.month,monday.day+6));
  final result=<String>[];
  for(final s in records(after['students'])) {
    final id=s['id'];
    if(!records(before['students']).any((x)=>x['id']==id))continue;
    List<Map<String,dynamic>> tasks(Map<String,dynamic> d)=>records(d['tasks']).where((t)=>t['studentId']==id && '${t['date']}'.compareTo(start)>=0 && '${t['date']}'.compareTo(end)<=0).toList();
    final a=tasks(before),b=tasks(after),ad=a.where((t)=>t['done']==true).length,bd=b.where((t)=>t['done']==true).length;
    if(ad<3&&bd>=3)result.add('${s['name']} · Bu hafta 3 görev tamamlandı');
    if(b.isNotEmpty&&bd==b.length&&ad<bd)result.add('${s['name']} · Haftalık plan tamamlandı');
    Map week(Map<String,dynamic> d) {final i=records(d['insights']).firstWhere((x)=>x['studentId']==id,orElse:()=>{});return (i['periods'] as Map?)?['week'] as Map? ?? {};}
    final old=week(before),next=week(after),goal=next['goalMinutes'] as num? ?? 0;
    if(goal>0&&(old['recordedMinutes'] as num? ?? 0)<goal&&(next['recordedMinutes'] as num? ?? 0)>=goal)result.add('${s['name']} · Haftalık çalışma hedefine ulaştı');
    for(final type in ['TYT','AYT','YDT']) {
      List<Map<String,dynamic>> exams(Map<String,dynamic> d)=>records(d['exams']).where((e)=>e['studentId']==id&&e['type']==type).toList();
      final previous=exams(before),latest=exams(after),ids=previous.map((e)=>e['id']).toSet();
      if(previous.isNotEmpty&&latest.any((e)=>!ids.contains(e['id'])&&previous.every((p)=>totalNet(e)>totalNet(p))))result.add('${s['name']} · $type kişisel net rekoru');
    }
  }
  return result;
}
