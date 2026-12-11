import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'api.dart';
import 'form_routes.dart';
import 'premium_ui.dart';

/// A shared, role-aware measurement view for coach, assistant and student.
/// The API enforces access control; the UI only prevents accidental edits.
class MeasurementPanel extends StatelessWidget {
  const MeasurementPanel({super.key, required this.api, required this.snapshot,
    required this.studentId, required this.canInput, required this.canVerify,
    required this.onChanged, this.mode = 'all', this.topicIds});

  final PusulaApi api;
  final Map<String, dynamic> snapshot;
  final String studentId;
  final bool canInput;
  final bool canVerify;
  final Future<void> Function() onChanged;
  final String mode;
  final Set<String>? topicIds;

  List<Map<String, dynamic>> list(String key) => ((snapshot[key] as List?) ?? [])
      .whereType<Map>().map((x) => Map<String, dynamic>.from(x))
      .where((x) => x['studentId'] == studentId).toList();
  List<Map<String, dynamic>> get topics => ((snapshot['topics'] as List?) ?? [])
      .whereType<Map>().map((x) => Map<String, dynamic>.from(x)).where((x)=>topicIds==null||topicIds!.contains('${x['id']}')).toList();
  Map<String, dynamic> get achievement => list('achievement').isEmpty
      ? <String, dynamic>{} : list('achievement').first;

  Widget card(Widget child) => Builder(builder:(context)=>Container(
    margin: const EdgeInsets.only(bottom: 12), padding: const EdgeInsets.all(16),
    decoration: BoxDecoration(
      color: Theme.of(context).colorScheme.surface, borderRadius: BorderRadius.circular(18),
      border: Border.all(color: const Color(0xFF6FCEF0)),
      boxShadow: const [BoxShadow(color: Color(0x118D72F8), blurRadius: 18)]),
    child: child,
  ));
  void message(BuildContext context, String text) {
    if (!context.mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));
  }
  int number(Map<String, dynamic> m, String key) => (m[key] as num?)?.toInt() ?? 0;
  String get today {
    final d = DateTime.now();
    return '${d.year.toString().padLeft(4, '0')}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';
  }

  @override
  Widget build(BuildContext context) {
    final a = achievement;
    final results = list('taskResults');
    final assessments = list('topicAssessments').where((x)=>topicIds==null||topicIds!.contains('${x['topicId']}')).toList();
    final premium = snapshot['premium'] is Map ? snapshot['premium'] as Map : const {};
    final pipeline = ((premium['pipeline'] as List?) ?? []).whereType<Map>().where((x)=>x['studentId']==studentId&&(topicIds==null||topicIds!.contains('${x['topicId']}'))).toList();
    final approvedEvidence = list('topicVerifications')
      .expand((row) => [row['firstAssessmentId'], row['secondAssessmentId']])
      .whereType<String>().toSet();
    final doneTasks = list('tasks').where((x) => x['done'] == true).toList();
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (mode != 'topics') card(Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const Text('Görev ve soru başarısı', style: TextStyle(fontSize: 19, fontWeight: FontWeight.w800)),
        const SizedBox(height: 6),
        Text('Tamamlanan: ${a['completedTasks'] ?? 0}/${a['assignedTasks'] ?? 0} · '
            'Gerçek soru beyanı: ${a['reportedQuestions'] ?? 0} · '
            'Doğruluk: ${a['taskAccuracyPercent'] == null ? 'Veri yok' : '${a['taskAccuracyPercent']}%'}'),
        const SizedBox(height: 8),
        if (doneTasks.isEmpty) const Text('Henüz tamamlanmış görev yok.'),
        for (final t in doneTasks.take(12)) ...[
          const Divider(),
          Text('${t['title']}', style: const TextStyle(fontWeight: FontWeight.w700)),
          Builder(builder: (_) {
            final rs = results.where((x) => x['taskId'] == t['id']);
            final r = rs.isEmpty ? <String, dynamic>{} : rs.first;
            return r.isEmpty ? const Text('Çözüm sonucu girilmedi') : QuestionResultBar(correct:number(r,'correct'),wrong:number(r,'wrong'),blank:number(r,'blank'));
          }),
          if (canInput) Align(alignment: Alignment.centerRight,
            child: TextButton.icon(onPressed: () => taskDialog(context, t),
              icon: const Icon(Icons.edit_note), label: const Text('Görev ayrıntıları'))),
        ],
      ])),
      if (mode != 'tasks') card(Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const Text('Konu öğrenme ve tekrar', style: TextStyle(fontSize: 19, fontWeight: FontWeight.w800)),
        const SizedBox(height: 6),
        Text('${a['assessmentCount'] ?? 0} test · ${a['verifiedTopics'] ?? 0} koç onaylı pekişmiş konu'),
        const SizedBox(height: 8),
        const Text('Varsayılan %80 / %75, 2 gün ve 10 soru; koçun kişiselleştirilmiş eşikleri uygulanır.',
          style: TextStyle(fontSize: 12, )),
        if (canInput) const Text('Konu sonuçlarını ilgili görevden bildir. Ölçüm aşamasını sistem belirler.'),
        if (canInput) TextButton.icon(onPressed:()=>pendingDialog(context),icon:const Icon(Icons.cloud_upload_outlined),label:const Text('Bekleyen ölçümü kontrol et')),
        if (assessments.isEmpty) const Padding(padding: EdgeInsets.all(8), child: Text('Henüz konu ölçümü yok.')),
        for(final p in pipeline) ...[
          const Divider(),
          Text(topics.where((x)=>x['id']==p['topicId']).map((x)=>'${x['title']}').firstOrNull ?? 'Konu'),
          EvidenceSteps(stage:'${p['stage']}',readyDate:p['readyDate'] as String?),
          if(canVerify && p['stage']=='ready' && p['firstAssessmentId'] is String && p['secondAssessmentId'] is String) ...[
            for (final id in [p['firstAssessmentId'], p['secondAssessmentId']])
              for (final test in assessments.where((test) => test['id']==id))
                Text("${test['stage']=='initial'?'İlk test':'Tekrar'} · ${test['date']} · "
                  "${number(test,'correct')}/${number(test,'correct')+number(test,'wrong')+number(test,'blank')} doğru"),
            FilledButton(onPressed:()=>verify(context,p),child:const Text('Koç onayı ver')),
          ],
        ],
        for (final t in assessments.take(15)) ...[
          const Divider(),
          Text(topics.where((x) => x['id'] == t['topicId']).map((x) => '${x['title']}').firstOrNull ?? 'Konu',
            style: const TextStyle(fontWeight: FontWeight.w700)),
          Text('${t['date']} · ${t['stage'] == 'initial' ? 'İlk test' : 'Tekrar'} · ${t['actualMinutes'] == null ? '' : '${t['actualMinutes']} dk · '}'
            '${number(t, 'correct')}/${number(t, 'correct') + number(t, 'wrong') + number(t, 'blank')} doğru'),
          QuestionResultBar(correct:number(t,'correct'),wrong:number(t,'wrong'),blank:number(t,'blank')),
          if((t['note']??'').toString().isNotEmpty)Text('Öğrenci notu: ${t['note']}'),
          if (approvedEvidence.contains(t['id'])) const Text('Onaya esas test',
            style: TextStyle(color: Color(0xFF078875))),
        ],
      ])),
      const Padding(padding: EdgeInsets.only(bottom: 10), child: Text(
        'Bu sonuçlar kullanıcı beyanıdır; görev tamamlanması tek başına öğrenme kanıtı değildir.',
        style: TextStyle(fontSize: 11, ))),
    ]);
  }

  Future<void> taskWorkDialog(BuildContext context, Map<String, dynamic> task) async {
    if(!canInput)return;
    if(!['assigned','returned'].contains(task['reviewStatus'])){
      final r=list('taskResults').where((x)=>x['taskId']==task['id']).firstOrNull ?? <String,dynamic>{};
      await showDialog<void>(context:context,builder:(ctx)=>AlertDialog(title:Text('${task['title']}'),content:Text("${task['reviewStatus']=='approved'?(task['approvalSource']=='automatic'?'Otomatik işlendi':'Koç onayladı'):task['reviewStatus']=='submitted'?'Koç onayı bekliyor':'Geçmiş kayıt'}\n${r['actualMinutes']??0} dk · ${r['correct']??0} D / ${r['wrong']??0} Y / ${r['blank']??0} B\n${task['reviewFeedback']??''}\n${r['note']??''}"),actions:[TextButton(onPressed:()=>Navigator.pop(ctx),child:const Text('Kapat'))]));return;
    }
    if(task['kind']=='exam'){await linkedExamDialog(context,task);return;}
    final prev = list('taskResults').where((x)=>x['taskId']==task['id']).firstOrNull ?? <String,dynamic>{};
    final session = list('studySessions').where((x)=>x['taskId']==task['id']).firstOrNull ?? <String,dynamic>{};
    final timeOnly=(task['questionGoal']??0)==0&&['study','video','reading','other'].contains(task['workflowType']);
    final controls = <String,TextEditingController>{
      for(final k in ['actualMinutes','correct','wrong','blank']) k:TextEditingController(text:prev[k]?.toString()??(k=='actualMinutes'?'':'0')),
      'date':TextEditingController(text:session['date']?.toString()??today),
      'note':TextEditingController(text:session['note']?.toString()??prev['note']?.toString()??''),
    };
    final formKey=GlobalKey<FormState>();
    try {
      final ok=await showFormDialog<bool>(context:context,builder:(ctx)=>AlertDialog(
        title:Text('Çalışma ayrıntısı · ${task['title']}'),
        content:SingleChildScrollView(child:Form(key:formKey,child:Column(mainAxisSize:MainAxisSize.min,children:[
          Text('${task['subject']} · Plan: ${task['minutes']} dk / ${task['questionGoal']??0} soru'),
          const Text('Gerçek sonuç ve çalışma günlüğü birlikte kaydedilir.'),
          TextFormField(controller:controls['date'],decoration:const InputDecoration(labelText:'Çalışma tarihi (YYYY-MM-DD)'),validator:(v)=>DateTime.tryParse(v??'')==null?'Geçerli tarih girin.':null),
          for(final k in ['actualMinutes',if(!timeOnly)...['correct','wrong','blank']]) TextFormField(controller:controls[k],keyboardType:TextInputType.number,
            inputFormatters:[FilteringTextInputFormatter.digitsOnly],decoration:InputDecoration(labelText:const {'actualMinutes':'Gerçek süre (dk)','correct':'Doğru','wrong':'Yanlış','blank':'Boş'}[k]),
            validator:(v){final n=int.tryParse(v??'');return n==null||n<(k=='actualMinutes'?1:0)||n>(k=='actualMinutes'?900:3000)?'Geçerli değer girin.':null;}),
          TextFormField(controller:controls['note'],maxLength:400,maxLines:3,decoration:const InputDecoration(labelText:'Çalışma açıklaması / zorlanılan noktalar'),validator:(v){final total=['correct','wrong','blank'].fold<int>(0,(a,k)=>a+(int.tryParse(controls[k]!.text)??0));return total==0&&(v??'').trim().isEmpty?'Soru çözülmediyse açıklama yazın.':null;}),
        ]))),actions:[TextButton(onPressed:()=>Navigator.pop(ctx,false),child:const Text('Vazgeç')),FilledButton(onPressed:(){if(formKey.currentState!.validate())Navigator.pop(ctx,true);},child:const Text('Koça gönder'))]));
      if(ok!=true||!context.mounted)return;
      await api.saveTaskWork('${task['id']}',{
        for(final k in ['actualMinutes','correct','wrong','blank']) k:int.parse(controls[k]!.text),
        'date':controls['date']!.text,'note':controls['note']!.text,'expectedTaskVersion':task['version'],'expectedRecordedAt':prev['recordedAt'],
      });
      await onChanged();if(context.mounted)message(context,'Sonuç koç incelemesine gönderildi.');
    }catch(e){if(context.mounted)message(context,'$e');}
    finally{for(final c in controls.values){c.dispose();}}
  }

  Future<void> linkedExamDialog(BuildContext context,Map<String,dynamic> task) async {
    final student=list('students').where((x)=>x['id']==studentId).firstOrNull ?? ((snapshot['students'] as List?)?.whereType<Map>().where((x)=>x['id']==studentId).firstOrNull ?? {});
    final prior=list('taskResults').where((x)=>x['taskId']==task['id']).firstOrNull ?? <String,dynamic>{};
    String type='TYT';
    final name=TextEditingController(text:'${task['title']}'),minutes=TextEditingController(text:'${task['minutes']}'),note=TextEditingController();
    final rights=List.generate(8,(_)=>TextEditingController(text:'0')),wrongs=List.generate(8,(_)=>TextEditingController(text:'0'));
    List<(String,int)> sections()=>type=='TYT'?[('Türkçe',40),('Sosyal',20),('Matematik',40),('Fen',20)]:type=='YDT'?[('Yabancı Dil',80)]:switch(student['track']){'Sayısal'=>[('Matematik',40),('Fizik',14),('Kimya',13),('Biyoloji',13)],'Eşit Ağırlık'=>[('Matematik',40),('Edebiyat',24),('Tarih-1',10),('Coğrafya-1',6)],'Sözel'=>[('Edebiyat',24),('Tarih-1',10),('Coğrafya-1',6),('Tarih-2',11),('Coğrafya-2',11),('Felsefe',12),('Din',6)],_=>[]};
    try{
      final date=await showDatePicker(context:context,initialDate:DateTime.now(),firstDate:DateTime.now().subtract(const Duration(days:730)),lastDate:DateTime.now());if(date==null||!context.mounted)return;
      final ok=await showFormDialog<bool>(context:context,builder:(ctx)=>StatefulBuilder(builder:(ctx,setForm)=>AlertDialog(title:const Text('Deneme görevi sonucu'),content:SingleChildScrollView(child:Column(mainAxisSize:MainAxisSize.min,children:[DropdownButtonFormField<String>(initialValue:type,items:['TYT','AYT','YDT'].map((v)=>DropdownMenuItem(value:v,child:Text(v))).toList(),onChanged:(v)=>setForm(()=>type=v??'TYT')),TextField(controller:name,decoration:const InputDecoration(labelText:'Deneme adı')),TextField(controller:minutes,keyboardType:TextInputType.number,decoration:const InputDecoration(labelText:'Gerçek süre dk')),for(var i=0;i<sections().length;i++)... [Text('${sections()[i].$1} / ${sections()[i].$2}'),Row(children:[Expanded(child:TextField(controller:rights[i],keyboardType:TextInputType.number,decoration:const InputDecoration(labelText:'Doğru'))),Expanded(child:TextField(controller:wrongs[i],keyboardType:TextInputType.number,decoration:const InputDecoration(labelText:'Yanlış')))])],TextField(controller:note,decoration:const InputDecoration(labelText:'Not'))])),actions:[TextButton(onPressed:()=>Navigator.pop(ctx,false),child:const Text('Vazgeç')),FilledButton(onPressed:()=>Navigator.pop(ctx,true),child:const Text('Koça gönder'))])));
      if(ok!=true||!context.mounted)return;final set=sections();if(set.isEmpty)throw const PusulaException('Sınav türü uygun değil.');final subjects=<Map<String,dynamic>>[];var c=0,w=0,total=0;
      for(var i=0;i<set.length;i++){final a=int.tryParse(rights[i].text),b=int.tryParse(wrongs[i].text);if(a==null||b==null||a<0||b<0||a+b>set[i].$2)throw const PusulaException('Geçersiz soru sayısı.');c+=a;w+=b;total+=set[i].$2;subjects.add({'name':set[i].$1,'correct':a,'wrong':b});}
      final actual=int.tryParse(minutes.text);if(actual==null||actual<1||actual>900)throw const PusulaException('Geçersiz süre.');final day=date.toIso8601String().split('T').first;
      await api.saveTaskWork('${task['id']}',{'date':day,'actualMinutes':actual,'correct':c,'wrong':w,'blank':total-c-w,'note':note.text,'expectedTaskVersion':task['version'],'expectedRecordedAt':prior['recordedAt'],'exam':{'studentId':studentId,'date':day,'type':type,'examName':name.text,'subjects':subjects}});await onChanged();if(context.mounted)message(context,'Deneme ve görev birlikte gönderildi.');
    }catch(e){if(context.mounted)message(context,'$e');}finally{for(final x in [name,minutes,note,...rights,...wrongs]){x.dispose();}}
  }

  Future<void> taskDialog(BuildContext context, Map<String, dynamic> task) async {
    await taskWorkDialog(context,task);
  }

  Future<void> pendingDialog(BuildContext context) async {
    try {
      final draft = await api.pendingAssessment(studentId);
      if (!context.mounted) return;
      if (draft == null) {message(context,'Bekleyen ölçüm yok.');return;}
      final title=topics.where((x)=>x['id']==draft['topicId']).map((x)=>'${x['title']}').firstOrNull ?? 'Konu';
      final action = await showDialog<String>(context:context,builder:(ctx)=>AlertDialog(
        title:const Text('Cihazdaki bekleyen ölçüm'),
        content:Text('$title · ${draft['date']} · ${draft['correct']} doğru / ${draft['wrong']} yanlış / ${draft['blank']} boş. Sunucu onayı henüz kesinleşmedi.'),
        actions:[TextButton(onPressed:()=>Navigator.pop(ctx),child:const Text('Kapat')),
          TextButton(onPressed:()=>Navigator.pop(ctx,'discard'),child:const Text('Yerel taslağı sil')),
          FilledButton(onPressed:()=>Navigator.pop(ctx,'send'),child:const Text('Tekrar gönder'))],
      ));
      if(!context.mounted)return;
      if(action=='send'){await api.retryAssessment(studentId);await onChanged();if(context.mounted)message(context,'Ölçüm sunucuda doğrulandı.');}
      else if(action=='discard'){
        final ok=await showFormDialog<bool>(context:context,builder:(ctx)=>AlertDialog(title:const Text('Yerel taslak silinsin mi?'),content:const Text('Sunucuya daha önce ulaşmış bir kayıt silinmez. Önce kayıtları yenileyerek kontrol edin.'),actions:[TextButton(onPressed:()=>Navigator.pop(ctx,false),child:const Text('Vazgeç')),FilledButton(onPressed:()=>Navigator.pop(ctx,true),child:const Text('Taslağı sil'))]));
        if(ok==true){await api.discardAssessment(studentId);if(context.mounted)message(context,'Yerel taslak silindi.');}
      }
    } catch(e){if(context.mounted)message(context,'$e');}
  }

  Future<void> assessmentDialog(BuildContext context,{String? topicId,String initialStage='initial'}) async {
    final tasks=list('tasks').where((t)=>(topicId==null||t['topicId']==topicId)&&['assigned','returned'].contains(t['reviewStatus'])).toList();
    if(tasks.length==1){await taskWorkDialog(context,tasks.first);return;}
    message(context,tasks.isEmpty?'Koçunun ilgili görevi atamasını bekle.':'Görevlerim ekranından ilgili çalışmayı seç.');
  }

  Future<void> verify(BuildContext context, Map candidate) async {
    try {await api.verifyTopic(studentId, candidate['topicId'] as String,
      firstAssessmentId:candidate['firstAssessmentId'] as String,
      secondAssessmentId:candidate['secondAssessmentId'] as String); await HapticFeedback.mediumImpact(); await onChanged();
      if (context.mounted) message(context, 'Koç onaylı pekiştirme kaydedildi.');}
    catch(e){if (context.mounted) message(context, '$e');}
  }
}
