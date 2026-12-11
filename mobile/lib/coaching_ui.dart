import 'dart:async';
import 'dart:convert';
import 'dart:math';
import 'dart:typed_data';
import 'package:flutter/material.dart';
import 'native_tools.dart';
import 'design_system.dart';
import 'api.dart';

/// Role-scoped coaching workspace; cached data is explicitly marked as offline.
class CoachingWorkspace extends StatefulWidget {
  const CoachingWorkspace({super.key, required this.api, required this.role,
    required this.studentId, required this.snapshot});
  final PusulaApi api;
  final String role, studentId;
  final Map<String,dynamic> snapshot;
  @override State<CoachingWorkspace> createState()=>_CoachingWorkspaceState();
}
class _CoachingWorkspaceState extends State<CoachingWorkspace> {
  Map<String,dynamic> data={};
  Map<String,dynamic> cockpit={};
  Map<String,dynamic> ecosystem={};
  List<Map<String,dynamic>> messages=[];
  List<Map<String,dynamic>> planRevisions=[],resourceMatrix=[];
  Map<String,dynamic> advancedProfile={};
  String? advancedError;
  String? ecosystemError;
  String? cockpitError;
  late Map<String,dynamic> currentSnapshot=widget.snapshot;
  DateTime? selectedWeek;
  bool thumbnails=false;
  final _thumbs=<String,Future<Uint8List>>{};
  bool loading=true, saving=false;
  String? error;
  bool get coach=>widget.role=='coach';
  bool get student=>widget.role=='student';
  String get sid=>widget.studentId;
  String day(DateTime d)=>d.toIso8601String().split('T').first;
  DateTime get week=>DateTime.now().subtract(Duration(days:DateTime.now().weekday-1));
  List<Map<String,dynamic>> rows(dynamic v)=>v is List?v.whereType<Map>().map((x)=>Map<String,dynamic>.from(x)).toList():[];
  List<Map<String,dynamic>> mine(String k)=>rows(data[k]).where((r)=>r['student_id']==sid).toList();
  List<Map<String,dynamic>> records(String k)=>rows(currentSnapshot[k]).where((r)=>r['studentId']==sid).toList();
  Timer? _timer;
  @override void initState(){super.initState();load();_timer=Timer.periodic(const Duration(seconds:30),(_){
    if(!mounted)return;
    if(widget.api.offlineExpired){_thumbs.clear();setState((){data={};error='Çevrimdışı arşiv süresi doldu.';});return;}
    if(student&&!loading&&!saving&&ModalRoute.of(context)?.isCurrent==true)unawaited(load());
  });}
  @override void dispose(){_timer?.cancel();super.dispose();}
  Future<void> load() async {
    if(mounted)setState((){loading=true;error=null;});
    try{try{currentSnapshot=await widget.api.snapshot();} on NetworkUnavailable { /* Keep the previous snapshot when the network is unavailable. */ }
      if(student&&!widget.api.offline){try{await widget.api.autoSyncStudent();currentSnapshot=await widget.api.snapshot();} on PusulaException catch(e){if(e is SessionExpired)rethrow;}}
      final value=await widget.api.coachingGet(widget.role=='parent'?'students/$sid/weekly-summary':'workspace');if(student&&!widget.api.offline){try{await widget.api.coachingGet('students/$sid/catalog');} on PusulaException catch(e){if(e is SessionExpired)rethrow;}}
      if(mounted)setState(()=>data=Map<String,dynamic>.from(value as Map));
      {try{
        final w=coach||student?await widget.api.ecosystemGet('students/$sid/workspace'):null;
        final ms=await widget.api.ecosystemGet('students/$sid/messages');
        if(mounted)setState((){ecosystem=w is Map?Map<String,dynamic>.from(w):{};messages=rows(ms);ecosystemError=null;});
      }catch(e){if(mounted)setState((){ecosystem={};messages=[];ecosystemError='Yeni çalışma alanı alınamadı: $e';});}}

      if(coach||student){
        try {
          final plan=await widget.api.advancedGet('students/$sid/plans?weekStart=${day(selectedWeek??week)}');
          final matrix=await widget.api.advancedGet('students/$sid/resource-matrix');
          final profile=await widget.api.advancedGet('students/$sid/profile');
          if(mounted)setState((){planRevisions=rows(plan);resourceMatrix=rows(matrix);advancedProfile=Map<String,dynamic>.from(profile as Map);advancedError=null;});
        }catch(e){if(mounted)setState((){planRevisions=[];resourceMatrix=[];advancedProfile={};advancedError='İleri çalışma alanı: $e';});}
      }
      if(coach&&!widget.api.offline){try{final result=await widget.api.commandCenter();if(mounted)setState((){cockpit=result;cockpitError=null;});}catch(e){if(mounted)setState((){cockpit={};cockpitError='Kokpit alınamadı: $e';});}}else if(mounted){setState(()=>cockpit={});}}
    catch(e){_thumbs.clear();if(mounted)setState((){error='$e';data={};});}
    finally{if(mounted)setState(()=>loading=false);}
  }
  Future<void> write(String method,String path,Map<String,dynamic> body) async {
    if(saving)return;setState(()=>saving=true);
    try{final result=await widget.api.coachingWrite(method,path,body);if(mounted&&result['results'] is List){final list=rows(result['results']);final ok=list.where((x)=>x['ok']==true).length;await showDialog<void>(context:context,builder:(ctx)=>AlertDialog(title:Text('$ok/${list.length} onaylandı'),content:SingleChildScrollView(child:Column(mainAxisSize:MainAxisSize.min,children:[for(final item in list.where((x)=>x['ok']!=true))Text('${item['id']}: ${item['detail']??item['status']}')])),actions:[TextButton(onPressed:()=>Navigator.pop(ctx),child:const Text('Kapat'))]));}await load();}
    on QueuedLocally catch(e){if(mounted)ScaffoldMessenger.of(context).showSnackBar(SnackBar(content:Text(e.message),action:SnackBarAction(label:'Kuyruk',onPressed:()=>showPendingOperations(context,widget.api,load))));}
    catch(e){if(mounted)ScaffoldMessenger.of(context).showSnackBar(SnackBar(content:Text('$e')));}
    finally{if(mounted)setState(()=>saving=false);}
  }
  Future<Map<String,String>?> form(String title,Map<String,String> defaults,{Map<String,Map<String,String>> choices=const {}}) async {
    final controllers=defaults.map((k,v)=>MapEntry(k,TextEditingController(text:v)));final selected=<String,String>{};
    for(final entry in choices.entries){if(entry.value.isNotEmpty)selected[entry.key]=entry.value.keys.first;}
    try{return await showDialog<Map<String,String>>(context:context,builder:(ctx)=>StatefulBuilder(builder:(ctx,update)=>AlertDialog(title:Text(title),content:SingleChildScrollView(child:Column(mainAxisSize:MainAxisSize.min,children:[
      for(final e in controllers.entries) TextField(controller:e.value,decoration:InputDecoration(labelText:e.key)),
      for(final e in choices.entries) if(e.value.isNotEmpty) DropdownButtonFormField<String>(isExpanded:true,initialValue:selected[e.key],decoration:InputDecoration(labelText:e.key),items:e.value.entries.map((x)=>DropdownMenuItem(value:x.key,child:Text(x.value,overflow:TextOverflow.ellipsis))).toList(),onChanged:(v)=>update(()=>selected[e.key]=v??'')),
    ])),actions:[TextButton(onPressed:()=>Navigator.pop(ctx),child:const Text('Vazgeç')),FilledButton(onPressed:()=>Navigator.pop(ctx,{...controllers.map((k,v)=>MapEntry(k,v.text)),...selected}),child:const Text('Kaydet'))])));}
    finally{for(final c in controllers.values){c.dispose();}}
  }
  Future<Uint8List?> pickPhoto() async {
    Uint8List? photo;
    if(!NativeTools.supported)return null;
    await showDialog<void>(context:context,builder:(ctx)=>StatefulBuilder(builder:(ctx,update)=>AlertDialog(title:const Text('Soru fotoğrafı (isteğe bağlı)'),content:Column(mainAxisSize:MainAxisSize.min,children:[
      if(photo!=null) Image.memory(photo!,height:140,fit:BoxFit.contain),
      for(final camera in [true,false]) TextButton.icon(icon:Icon(camera?Icons.camera_alt:Icons.photo_library),label:Text(camera?'Kamerayla çek':'Galeriden seç'),onPressed:()async{try{final picked=await NativeTools.photo(camera);if(ctx.mounted&&picked!=null)update(()=>photo=picked);}catch(e){if(ctx.mounted)ScaffoldMessenger.of(ctx).showSnackBar(SnackBar(content:Text('$e')));}}),
      if(photo!=null)TextButton(onPressed:()=>update(()=>photo=null),child:const Text('Fotoğrafı kaldır')),
    ]),actions:[TextButton(onPressed:(){photo=null;Navigator.pop(ctx);},child:const Text('Fotoğrafsız devam')),FilledButton(onPressed:()=>Navigator.pop(ctx),child:const Text('Devam'))])));
    return photo;
  }
  Widget photoThumb(Map<String,dynamic> row){
    final ident='${row['id']}';
    if(!thumbnails||widget.api.offline)return IconButton(tooltip:'Fotoğrafı aç',onPressed:()=>viewPhoto(row),icon:const Icon(Icons.image));
    return FutureBuilder<Uint8List>(future:_thumbs.putIfAbsent(ident,()=>widget.api.coachingImage(ident)),builder:(context,snap)=>InkWell(onTap:()=>viewPhoto(row),child:SizedBox(width:50,height:50,child:snap.hasData?Image.memory(snap.data!,fit:BoxFit.cover,cacheWidth:100):const Icon(Icons.image))));
  }
  Future<void> viewPhoto(Map<String,dynamic> row) async {
    try{final bytes=await widget.api.coachingImage('${row['id']}');if(!mounted)return;
      await Navigator.of(context).push(MaterialPageRoute<void>(builder:(_)=>Scaffold(appBar:AppBar(title:const Text('Soru fotoğrafı')),body:Center(child:InteractiveViewer(minScale:0.8,maxScale:5,child:Image.memory(bytes,fit:BoxFit.contain))))));
    }catch(e){if(mounted)ScaffoldMessenger.of(context).showSnackBar(SnackBar(content:Text('$e')));}
  }
  String evidence(Map<String,dynamic> task){
    final result=records('taskResults').where((r)=>r['taskId']==task['id']).firstOrNull;
    if(result==null)return 'Sonuç bulunamadı';
    return 'Plan ${task['minutes']} dk · ${task['questionGoal']} soru\nGerçek ${result['actualMinutes']} dk · D/Y/B ${result['correct']}/${result['wrong']}/${result['blank']}\n${result['note']??''}';
  }
  Future<void> bulk() async {
    final pending=records('tasks').where((t)=>t['reviewStatus']=='submitted').toList();
    final selected=<String>{};
    final confirmed=await showDialog<bool>(context:context,builder:(ctx)=>StatefulBuilder(builder:(ctx,update)=>AlertDialog(title:const Text('İncelenen görevleri seç'),content:SingleChildScrollView(child:Column(mainAxisSize:MainAxisSize.min,children:[for(final t in pending)CheckboxListTile(value:selected.contains(t['id']),title:Text('${t['title']}'),subtitle:Text(evidence(t)),onChanged:(v)=>update((){if(v==true){selected.add('${t['id']}');}else{selected.remove('${t['id']}');}}))])),actions:[TextButton(onPressed:()=>Navigator.pop(ctx,false),child:const Text('Vazgeç')),FilledButton(onPressed:selected.isEmpty?null:()=>Navigator.pop(ctx,true),child:const Text('Seçilenleri onayla'))])));
    if(confirmed==true)await write('POST','bulk-review',{'tasks':[for(final t in pending.where((t)=>selected.contains(t['id']))) {'id':t['id'],'version':t['version']}]});
  }
  Future<void> move(Map<String,dynamic> task,DateTime date) async {
    await write('PATCH','tasks/${task['id']}/date',{'date':day(date),'expectedTaskVersion':task['version']});
  }
  Widget calendar() {
    final start=selectedWeek??week;
    return section('Dokunmatik haftalık plan',[
      Row(mainAxisAlignment:MainAxisAlignment.spaceBetween,children:[IconButton(tooltip:'Önceki hafta',onPressed:() {setState(()=>selectedWeek=start.subtract(const Duration(days:7)));unawaited(load());},icon:const Icon(Icons.chevron_left)),Text(day(start)),IconButton(tooltip:'Sonraki hafta',onPressed:() {setState(()=>selectedWeek=start.add(const Duration(days:7)));unawaited(load());},icon:const Icon(Icons.chevron_right))]),
      for(var i=0;i<7;i++) DragTarget<Map<String,dynamic>>(onWillAcceptWithDetails:(details)=>!widget.api.offline&&!saving&&details.data['reviewStatus']=='assigned',onAcceptWithDetails:(details)=>move(details.data,start.add(Duration(days:i))),builder:(ctx,candidates,rejected)=>Card(color:candidates.isNotEmpty?Theme.of(context).colorScheme.primaryContainer:null,child:Padding(padding:const EdgeInsets.all(8),child:Column(crossAxisAlignment:CrossAxisAlignment.start,children:[Text(day(start.add(Duration(days:i)))),
        for(final t in records('tasks').where((t)=>t['date']==day(start.add(Duration(days:i)))))
          if(t['reviewStatus']=='assigned'&&!widget.api.offline)LongPressDraggable<Map<String,dynamic>>(data:t,feedback:Material(child:Padding(padding:const EdgeInsets.all(12),child:Text('${t['title']}'))),child:ListTile(title:Text('${t['title']}'),subtitle:Text('${t['minutes']} dk'),trailing:IconButton(tooltip:'Tarihi değiştir',icon:const Icon(Icons.edit_calendar),onPressed:()async{final date=await showDatePicker(context:context,initialDate:DateTime.parse('${t['date']}'),firstDate:DateTime(2024),lastDate:DateTime(2036));if(date!=null)await move(t,date);}))) else ListTile(title:Text('${t['title']}'),subtitle:Text('${t['reviewStatus']}')),
      ]))))
    ]);
  }
  Future<void> reminders() async {
    try{final ok=await widget.api.enableReminders(currentSnapshot);if(mounted)ScaffoldMessenger.of(context).showSnackBar(SnackBar(content:Text(ok?'Hatırlatıcılar etkin; güncel eşitlemelerde yenilenir (Türkiye saati).':'Bildirim izni verilmedi.')));}catch(e){if(mounted)ScaffoldMessenger.of(context).showSnackBar(SnackBar(content:Text('$e')));}
  }
  Future<void> action(String kind,[Map<String,dynamic>? row]) async {
    try {
      if(kind=='policy'||kind=='proposal'){
        final catalog=rows(await widget.api.coachingGet('students/$sid/catalog'));
        if(!mounted)return;
        final topics={for(final t in catalog)'${t['id']}':'${t['examType']} · ${t['subject']} · ${t['title']}'};
        if(kind=='policy'){
          final scopes={'student':'Öğrenci geneli',for(final t in catalog)'subject:${['Fen','Sosyal'].contains(t['subject'])?t['unit']:t['subject']}':'${['Fen','Sosyal'].contains(t['subject'])?t['unit']:t['subject']}',for(final t in topics.entries)'topic:${t.key}':t.value};
          final f=await form('Pekiştirme eşiği',{'İlk %':'80','Tekrar %':'75','Gün':'2','Soru':'10'},choices:{'Kapsam':scopes});if(f==null)return;
          await write('PUT','students/$sid/policy',{'scope':f['Kapsam'],'firstPercent':int.parse(f['İlk %']!),'secondPercent':int.parse(f['Tekrar %']!),'delayDays':int.parse(f['Gün']!),'minQuestions':int.parse(f['Soru']!)});
        }else{
          if(topics.isEmpty)return;
          final f=await form('Ekstra çalışma',{'Tarih':day(DateTime.now()),'Dakika':'30','Doğru':'0','Yanlış':'0','Boş':'0','Not':''},choices:{'Konu':topics});if(f==null)return;
          await write('POST','proposals',{'studentId':sid,'topicId':f['Konu'],'date':f['Tarih'],'minutes':int.parse(f['Dakika']!),'correct':int.parse(f['Doğru']!),'wrong':int.parse(f['Yanlış']!),'blank':int.parse(f['Boş']!),'note':f['Not']});
        }
      }else if(kind=='resource'){
        final f=await form('Kaynak ekle',{'Kitap':'','Ders':'','Yayınevi':'','Baskı':''});if(f!=null)await write('POST','resources',{'name':f['Kitap'],'subject':f['Ders'],'publisher':f['Yayınevi'],'edition':f['Baskı']});
      }else if(kind=='resource-edit'){
        final item=row!;final f=await form('Kaynağı düzenle',{'Kitap':'${item['name']}','Ders':'${item['subject']}','Yayınevi':'${item['publisher']}','Baskı':'${item['edition']}'});if(f!=null)await write('PUT','resources/${item['id']}',{'name':f['Kitap'],'subject':f['Ders'],'publisher':f['Yayınevi'],'edition':f['Baskı']});
      }else if(kind=='template-rename'){
        final item=row!;final f=await form('Şablon adını değiştir',{'Ad':'${item['name']}'});if(f!=null)await write('PUT','templates/${item['id']}',{'name':f['Ad']});
      }else if(kind=='resource-archive'||kind=='template-archive'){
        final item=row!;final archived=item['archived']==true||item['archived']==1;final confirmed=await showDialog<bool>(context:context,builder:(ctx)=>AlertDialog(title:Text(archived?'Arşivden çıkar':'Arşivle'),content:const Text('Geçmiş görevler korunur.'),actions:[TextButton(onPressed:()=>Navigator.pop(ctx,false),child:const Text('Vazgeç')),FilledButton(onPressed:()=>Navigator.pop(ctx,true),child:const Text('Onayla'))]));if(confirmed==true&&mounted)await write('PATCH','${kind=='resource-archive'?'resources':'templates'}/${item['id']}/archive',{'archived':!archived});
      }else if(kind=='summary-revise'){
        final f=await form('Yayımlanmış veli karnesini güncelle',{'Pazartesi':day(week.subtract(const Duration(days:7))),'Gerekçe':''});if(f!=null)await write('POST','students/$sid/weekly-summary/revise',{'weekStart':f['Pazartesi'],'reason':f['Gerekçe']});
      }else if(kind=='clone'){
        final f=await form('Haftayı kopyala',{'Kaynak pazartesi':day(week.subtract(const Duration(days:7))),'Hedef pazartesi':day(week)});if(f!=null)await write('POST','clone-week',{'studentId':sid,'sourceWeek':f['Kaynak pazartesi'],'targetWeek':f['Hedef pazartesi']});
      }else if(kind=='target'){
        final f=await form('Sınav hedefi',{'Tarih':day(DateTime.now().add(const Duration(days:30))),'Ad':'YKS'});if(f!=null)await write('PUT','students/$sid/target-date',{'date':f['Tarih'],'label':f['Ad']});
      }else if(kind=='template'){
        final f=await form('Haftayı şablona kaydet',{'Pazartesi':day(week),'Ad':''});if(f!=null)await write('POST','templates',{'studentId':sid,'weekStart':f['Pazartesi'],'name':f['Ad']});
      }else if(kind=='apply'){
        final students=rows(currentSnapshot['students']);final selected=<String>{sid};
        final confirmed=await showDialog<bool>(context:context,builder:(ctx)=>StatefulBuilder(builder:(ctx,update)=>AlertDialog(title:const Text('Öğrenci seç (en fazla 50)'),content:SingleChildScrollView(child:Column(mainAxisSize:MainAxisSize.min,children:[for(final s in students)CheckboxListTile(title:Text('${s['name']}'),value:selected.contains(s['id']),onChanged:(v)=>update((){if(v==true&&selected.length<50){selected.add('${s['id']}');}else if(v==false){selected.remove('${s['id']}');}}))])),actions:[TextButton(onPressed:()=>Navigator.pop(ctx,false),child:const Text('Vazgeç')),FilledButton(onPressed:selected.isEmpty?null:()=>Navigator.pop(ctx,true),child:const Text('Devam'))])));
        if(confirmed!=true||!mounted)return;
        final f=await form('Şablonu ${selected.length} öğrenciye uygula',{'Pazartesi':day(week.add(const Duration(days:7)))});if(f!=null)await write('POST','templates/${row!['id']}/apply',{'studentIds':selected.toList(),'weekStart':f['Pazartesi']});
      }else if(kind=='checkin'){
        final f=await form('Gönüllü check-in · yalnız koç',{'Tarih':day(DateTime.now()),'Enerji (1–5)':'3','Odak (1–5)':'3','Uyku dk (isteğe bağlı)':'','Not':''});if(f!=null)await write('PUT','checkins',{'studentId':sid,'day':f['Tarih'],'energy':int.parse(f['Enerji (1–5)']!),'focus':int.parse(f['Odak (1–5)']!),'sleepMinutes':int.tryParse(f['Uyku dk (isteğe bağlı)']!),'note':f['Not'],'expectedRevision':mine('checkins').where((x)=>x['day']==f['Tarih']).firstOrNull?['revision']??''});
      }else if(kind=='error'){
        final f=await form('Hata defteri',{'Çözüm notu':''},choices:{'Neden':{'knowledge':'Bilgi','calculation':'İşlem','attention':'Dikkat','interpretation':'Yorum','time':'Süre','technique':'Teknik'},'Görev':{'':'Bağımsız',for(final t in records('tasks'))'${t['id']}':'${t['title']}'},'Deneme':{'':'Bağımsız',for(final t in records('exams'))'${t['id']}':'${t['examName']??t['type']}'}});if(f!=null){final photo=await pickPhoto();if(!mounted)return;final crop=photo==null?null:await cropBounds();if(!mounted)return;await write('POST','errors',{'imageBase64':photo==null?null:base64Encode(photo),'crop':crop,'studentId':sid,'reason':f['Neden'],'note':f['Çözüm notu'],'taskId':f['Görev']==''?null:f['Görev'],'examId':f['Deneme']==''?null:f['Deneme']});}
      }else if(kind=='reschedule'){
        final tasks=records('tasks').where((r)=>r['reviewStatus']=='assigned').toList();if(tasks.isEmpty)return;
        final f=await form('Erteleme talebi',{'Tarih':day(DateTime.now().add(const Duration(days:1))),'Gerekçe':''},choices:{'Görev':{for(final t in tasks)'${t['id']}':'${t['title']}'}});if(f!=null){final t=tasks.firstWhere((r)=>r['id']==f['Görev']);await write('POST','tasks/${t['id']}/reschedule',{'date':f['Tarih'],'reason':f['Gerekçe'],'expectedTaskVersion':t['version']});}
      }else if(kind=='error-review'){
        final f=await form('Hata değerlendirme',{'Geri bildirim':''},choices:{'Durum':{'open':'Açık','retry':'Yeniden çöz','resolved':'Çözüldü'}});if(f!=null)await write('PUT','errors/${row!['id']}/review',{'status':f['Durum'],'feedback':f['Geri bildirim']});
      }else if(kind=='proposals'||kind=='reschedule-review'){
        final f=await form('İnceleme',{'Geri bildirim':''},choices:{'Karar':{'approved':'Onayla','returned':'İade et'}});if(f!=null)await write('POST','${kind=='proposals'?'proposals':'reschedule'}/${row!['id']}/review',{'decision':f['Karar'],'feedback':f['Geri bildirim']});
      }
    }catch(e){if(mounted)ScaffoldMessenger.of(context).showSnackBar(SnackBar(content:Text('$e')));}
  }
  Widget button(String label,String kind,[Map<String,dynamic>? r])=>TextButton(onPressed:saving||(coach&&widget.api.offline)?null:()=>action(kind,r),child:Text(label));
  Widget section(String title,List<Widget> children)=>Card(child:Padding(padding:const EdgeInsets.all(12),child:Column(crossAxisAlignment:CrossAxisAlignment.stretch,children:[Text(title,style:Theme.of(context).textTheme.titleLarge),...children])));
  String slot(dynamic x){if(x is! num)return 'Saat atanmamış';final m=x.toInt();return '${(m~/60).toString().padLeft(2,'0')}:${(m%60).toString().padLeft(2,'0')}';}
  Future<void> ecosystemWrite(String method,String suffix,Map<String,dynamic> payload) async {
    if(saving||(widget.api.offline&&!student))return;
    setState(()=>saving=true);
    try{await widget.api.ecosystemWrite(method,suffix,payload);await load();}
    catch(e){if(mounted)ScaffoldMessenger.of(context).showSnackBar(SnackBar(content:Text('$e')));}
    finally{if(mounted)setState(()=>saving=false);}
  }
  Future<void> sendText() async {
    final result=await form('Mesaj yaz',{'Mesaj':''});if(result==null||!mounted)return;
    final text=result['Mesaj']?.trim()??'';if(text.isEmpty)return;
    // Stable request identity per submitted draft in this view; no automatic retry.
    final random=Random.secure();final bytes=Uint8List.fromList(List<int>.generate(16,(_)=>random.nextInt(256))); 
    final key=base64UrlEncode(bytes).replaceAll('=','');
    await ecosystemWrite('POST','students/$sid/messages',{'text':text,'channel':widget.role=='parent'?'parent':'student','clientRequestId':key});
  }
  Future<void> reportRepeat(Map<String,dynamic> r) async {
    final outcome=await showDialog<String>(context:context,builder:(ctx)=>AlertDialog(title:const Text('Tekrar sonucum'),actions:[TextButton(onPressed:()=>Navigator.pop(ctx,'retry'),child:const Text('Tekrar gerekli')),TextButton(onPressed:()=>Navigator.pop(ctx,'understood'),child:const Text('Çözdüm, anladım'))]));
    if(outcome!=null&&mounted)await ecosystemWrite('POST','repeats/${r['id']}/result',{'outcome':outcome});
  }
  Future<void> advancedAction(String method,String path,Map<String,dynamic> payload) async {
    if(saving||widget.api.offline)return;setState(()=>saving=true);
    try{await widget.api.advancedWrite(method,path,payload);await load();}
    catch(e){if(mounted)ScaffoldMessenger.of(context).showSnackBar(SnackBar(content:Text('$e')));}
    finally{if(mounted)setState(()=>saving=false);}
  }
  Future<void> publishPlan() async {
    final f=await form('Haftalık plan revizyonu',{'Gerekçe':''});if(f==null||!mounted)return;
    await advancedAction('POST','students/$sid/plans',{'weekStart':day(selectedWeek??week),'expectedRevision':planRevisions.isEmpty?0:planRevisions.first['revision'],'reason':f['Gerekçe']});
  }
  Future<void> editAdvancedProfile() async {
    final f=await form('Akademik profil',{'OBP':'${advancedProfile['obp']??''}','Hedef sıralama':'${advancedProfile['targetRank']??''}','Müsait başlangıç (dk)':'${advancedProfile['availableFrom']??''}','Müsait bitiş (dk)':'${advancedProfile['availableTo']??''}'},choices:{'Rutin':{'flexible':'Esnek','morning':'Sabah','afternoon':'Öğle','evening':'Akşam'}});
    if(f==null||!mounted)return;
    await advancedAction('PUT','students/$sid/profile',{'expectedRevision':advancedProfile['revision']??0,'obp':double.tryParse(f['OBP']??''),'targetRank':int.tryParse(f['Hedef sıralama']??''),'availableFrom':int.tryParse(f['Müsait başlangıç (dk)']??''),'availableTo':int.tryParse(f['Müsait bitiş (dk)']??''),'preferredRoutine':f['Rutin']});
  }
  Future<void> moveAdvanced(Map<String,dynamic> task) async {
    final d=await showDatePicker(context:context,initialDate:DateTime.now(),firstDate:DateTime.now().subtract(const Duration(days:1)),lastDate:DateTime.now().add(const Duration(days:365)));if(d==null||!mounted)return;
    final t=await showTimePicker(context:context,initialTime:const TimeOfDay(hour:9,minute:0));if(t==null||!mounted)return;
    await advancedAction('PUT','tasks/${task['id']}/move',{'day':day(d),'startMinute':t.hour*60+t.minute,'expectedTaskVersion':task['version']});
  }
  Future<void> mapResource() async {
    final resources=rows(ecosystem['resources']),topics=rows(currentSnapshot['topics']);if(resources.isEmpty||topics.isEmpty)return;
    final f=await form('Kaynak–konu eşleştir',{'Başlangıç':'1','Bitiş':'1'},choices:{'Kaynak':{for(final r in resources)'${r['id']}':'${r['name']}'},'Konu':{for(final t in topics)'${t['id']}':'${t['subject']} · ${t['title']}'}});if(f==null||!mounted)return;
    final a=int.tryParse(f['Başlangıç']??''),b=int.tryParse(f['Bitiş']??'');if(a==null||b==null)return;
    await advancedAction('PUT','resources/${f['Kaynak']}/topics',{'topicId':f['Konu'],'start':a,'end':b});
  }
  Future<List<double>?> cropBounds() async {
    final f=await form('İsteğe bağlı kırpma · yüzde koordinatı',{'Sol %':'0','Üst %':'0','Sağ %':'100','Alt %':'100'});
    if(f==null)return null;
    final v=['Sol %','Üst %','Sağ %','Alt %'].map((k)=>double.parse(f[k]!)/100).toList();
    if(v.any((x)=>!x.isFinite||x<0||x>1)||v[0]>=v[2]||v[1]>=v[3])throw const PusulaException('Geçersiz kırpma alanı.');
    return v;
  }
  Future<void> showDetails(String title,Object? value) async {
    if(!mounted)return;
    await showDialog<void>(context:context,builder:(ctx)=>AlertDialog(title:Text(title),content:SingleChildScrollView(child:SelectableText(const JsonEncoder.withIndent('  ').convert(value))),actions:[TextButton(onPressed:()=>Navigator.pop(ctx),child:const Text('Kapat'))]));
  }
  Future<void> billing() async {
    final old=Map<String,dynamic>.from(await widget.api.advancedGet('students/$sid/billing') as Map);
    if(!mounted)return;
    final f=await form('Manuel abonelik / ödeme kaydı',{'Bitiş tarihi':'${old['end_date']??day(DateTime.now())}','Tutar (TL)':'${(old['amount_minor']??0)/100}'},choices:{'Durum':{'${old['state']??'unpaid'}':'Mevcut durum','unpaid':'Bekliyor','paid':'Ödendi','waived':'Muaf'}});
    if(f!=null&&mounted)await advancedAction('PUT','students/$sid/billing',{'expectedRevision':old['revision']??0,'endDate':f['Bitiş tarihi'],'amountMinor':(double.parse(f['Tutar (TL)']!)*100).round(),'state':f['Durum']});
  }
  Future<void> institution() async {
    final old=await widget.api.advancedGet('institutions/mine');
    if(!mounted)return;
    if(old==null){final f=await form('Kurum oluştur veya davetle katıl',{'Kurum adı veya davet kodu':''},choices:{'İşlem':{'create':'Oluştur','join':'Katıl'}});if(f!=null&&mounted){final v=f['Kurum adı veya davet kodu'];await advancedAction('POST',f['İşlem']=='join'?'institutions/join':'institutions',f['İşlem']=='join'?{'token':v}:{'name':v});}return;}
    final m=Map<String,dynamic>.from(old as Map);
    await showDetails('Kurum üyeliği',m);
    if(!mounted||m['role']!='head')return;
    final f=await form('Koç davet et (isteğe bağlı)',{'E-posta':''});if(f==null||f['E-posta']!.trim().isEmpty||!mounted)return;
    final result=await widget.api.advancedWrite('POST','institutions/invite',{'email':f['E-posta']});await showDetails('Tek kullanımlık davet',result);
  }
  Future<void> reportShare() async {
    if(widget.role=='parent'){final f=await form('Paylaşılan karneyi aç',{'Paylaşım kodu':''});if(f!=null&&mounted)await showDetails('Veli karnesi',await widget.api.advancedWrite('POST','report-share/read',{'token':f['Paylaşım kodu']}));return;}
    final parents=rows(currentSnapshot['parentLinks']).where((r)=>r['studentId']==sid).toList();
    if(parents.isEmpty)throw const PusulaException('Bağlı veli bulunamadı.');
    final f=await form('Güvenli karne paylaşımı',{'Hafta (Pazartesi)':day(week.subtract(const Duration(days:7))),'Geçerlilik (saat)':'24'},choices:{'Veli':{for(final r in parents)'${r['parentId']}':'${rows(currentSnapshot['staff']).where((x)=>x['id']==r['parentId']).firstOrNull?['name']??r['parentId']}'}});
    if(f!=null&&mounted)await showDetails('Yalnızca bağlı veliye iletin',await widget.api.advancedWrite('POST','students/$sid/report-share',{'parentId':f['Veli'],'weekStart':f['Hafta (Pazartesi)'],'hours':int.parse(f['Geçerlilik (saat)']!)}));
  }
  Future<void> rankScenario() async {
    final refs=rows(await widget.api.advancedGet('students/$sid/rank-references'));if(!mounted)return;
    if(refs.isEmpty)throw const PusulaException('Koçun yüklediği tarihsel referans yok.');
    final f=await form('Tarihsel karşılaştırma (tahmin değildir)',{'TYT net':'90','AYT/YDT net':'60','OBP':'450','AYT değişimi':'5'},choices:{'Referans':{for(final r in refs)'${r['id']}':'${r['year']} · ${r['source']}'}});
    if(f!=null&&mounted)await showDetails('Gözlenen tarihsel komşular',await widget.api.advancedWrite('POST','students/$sid/rank-scenario',{'referenceId':f['Referans'],'tyt':double.parse(f['TYT net']!),'ayt':double.parse(f['AYT/YDT net']!),'obp':double.parse(f['OBP']!),'deltaAyt':double.parse(f['AYT değişimi']!)}));
  }
  Future<void> addPhotoAttachment(Map<String,dynamic> m) async {
    final photo=await pickPhoto();if(photo==null||!mounted)return;
    final png=photo.length>=8&&photo[0]==137&&photo[1]==80&&photo[2]==78&&photo[3]==71;
    final jpg=photo.length>=3&&photo[0]==255&&photo[1]==216&&photo[2]==255;
    if(!png&&!jpg)throw const PusulaException('JPEG veya PNG görsel seçin.');
    await advancedAction('PUT','messages/${m['id']}/attachment',{'filename':png?'soru.png':'soru.jpg','mime':png?'image/png':'image/jpeg','dataBase64':base64Encode(photo)});
  }
  Future<void> openAttachment(Map<String,dynamic> m) async {
    final name='${m['attachment_name']}';
    if(!RegExp(r'\.(png|jpe?g)$',caseSensitive:false).hasMatch(name))throw const PusulaException('Bu dosya türünü web panelinden indirin.');
    final bytes=await widget.api.messageAttachment('${m['id']}');if(!mounted)return;
    await Navigator.of(context).push(MaterialPageRoute<void>(builder:(_)=>Scaffold(appBar:AppBar(title:Text(name)),body:Center(child:InteractiveViewer(child:Image.memory(bytes))))));
  }
  Widget safeAction(String label,Future<void> Function() callback,{bool allowOffline=false})=>TextButton(onPressed:saving||(!allowOffline&&widget.api.offline)?null:() async {try{await callback();}catch(e){if(mounted)ScaffoldMessenger.of(context).showSnackBar(SnackBar(content:Text('$e')));}},child:Text(label));
  List<Widget> advancedSections()=>[
    if(coach)section('Kurum ve abonelik',[safeAction('Kurum üyeliği / davet',institution),safeAction('Manuel ödeme kaydı',billing)]),
    if(coach||widget.role=='parent')section('Güvenli veli karnesi',[safeAction('Karne paylaşımı',reportShare)]),
    if(coach||student)section('Tarihsel sınav referansı',[safeAction('Normalleştirilmiş sonuçlar',()async=>showDetails('Referans sonuçları',await widget.api.advancedGet('students/$sid/normalization'))),safeAction('Tarihsel sıralama senaryosu',rankScenario)]),
    if(advancedError!=null)Text(advancedError!),
    if(coach||student)...[
      section('Akademik profil',[Text('OBP: ${advancedProfile['obp']??'—'} · Hedef sıra: ${advancedProfile['targetRank']??'—'}'),Text('Müsait saat: ${slot(advancedProfile['availableFrom'])}–${slot(advancedProfile['availableTo'])}'),if(coach)TextButton(onPressed:saving||widget.api.offline?null:editAdvancedProfile,child:const Text('Profili düzenle'))]),
      section('Yayımlanmış plan revizyonları',[Text(day(selectedWeek??week)),if(coach)TextButton(onPressed:saving||widget.api.offline||advancedError!=null?null:publishPlan,child:const Text('Planı yayımla / revize et')),for(final r in planRevisions)ExpansionTile(title:Text('Revizyon ${r['revision']}'),subtitle:Text('${r['createdAt']}'),children:[if(r['reason']!=null)Text('${r['reason']}'),for(final t in rows(r['tasks']))ListTile(title:Text('${t['title']}'),subtitle:Text('${t['date']} · ${slot(t['start_minute'])}'))])]),
      section('Kitap–konu matrisi',[if(coach)TextButton(onPressed:saving||widget.api.offline?null:mapResource,child:const Text('Aralık eşleştir')),for(final r in resourceMatrix)ListTile(title:Text('${r['name']} · ${r['title']}'),subtitle:Text('${r['completed']}/${r['total']}'))]),
    ],
  ];
  List<Widget> ecosystemSections()=>[
    if(ecosystemError!=null)Text(ecosystemError!),
    if(coach||student)...[
      section('Program stüdyosu · saat blokları',[for(final t in rows(ecosystem['blocks']).take(40))ListTile(title:Text('${t['title']}'),subtitle:Text('${t['date']} · ${slot(t['start_minute'])} · ${t['minutes']} dk'),trailing:coach&&t['review_status']=='assigned'?TextButton(onPressed:saving||widget.api.offline?null:()=>moveAdvanced(t),child:const Text('Gün / saat seç')):null),for(final r in rows(ecosystem['reserves']).take(30))ListTile(title:Text(r['kind']=='buffer'?'Tampon':'Mola'),subtitle:Text('${r['day']} · ${slot(r['start_minute'])}–${slot(r['end_minute'])}'))]),
      section('Kaynak ilerleme',[for(final r in rows(ecosystem['resources']))ListTile(title:Text('${r['name']}'),subtitle:Text('${r['completedUnits']}/${r['total_units']} · %${r['percent']}'))]),
      section('Aralıklı tekrar',[for(final r in rows(ecosystem['repeats']).take(50))ListTile(title:Text(r['kind']=='error'?'Hata sorusu':'Konu tazeleme'),subtitle:Text('${r['due']} · ${r['state']}'),trailing:student&&r['kind']=='error'&&r['state']=='pending'&&'${r['due']}'.compareTo(day(DateTime.now()))<=0?TextButton(onPressed:saving?null:()=>reportRepeat(r),child:const Text('Sonucum')):null)]),
    ],
    section('Mesajlar',[TextButton(onPressed:saving||(widget.api.offline&&!student)?null:sendText,child:const Text('Mesaj yaz')),for(final m in messages.take(60))Column(children:[ListTile(title:Text('${m['body']}'),subtitle:Text('${m['channel']=='parent'?'Veli':'Öğrenci'} · ${m['created_at']}'),trailing:m['incoming']==true&&m['read_at']==null?TextButton(onPressed:saving||widget.api.offline?null:()=>ecosystemWrite('POST','messages/${m['id']}/read',{}),child:const Text('Okundu')):null),if(m['attachment_name']!=null)safeAction('Görsel eki aç',()=>openAttachment(m),allowOffline:true) else if(m['incoming']!=true)safeAction('Fotoğraf eki ekle',()=>addPhotoAttachment(m))])]),
  ];
  @override Widget build(BuildContext context)=>Scaffold(appBar:AppBar(title:Text(coach?'Koçluk araçları':student?'Ek çalışmalarım':'Haftalık karne'),actions:[if(student)IconButton(tooltip:'Bekleyen işlemler',onPressed:()=>showPendingOperations(context,widget.api,load),icon:const Icon(Icons.cloud_upload_outlined)),IconButton(onPressed:loading?null:load,icon:const Icon(Icons.refresh))]),body:loading?const Center(child:CircularProgressIndicator()):error!=null?Center(child:Text(error!)):ListView(padding:const EdgeInsets.all(16),children:[
    ...ecosystemSections(),
    ...advancedSections(),
    Text(widget.api.offline?'Çevrimdışı arşiv · Bekleyen işlemler sunucuda doğrulanmadı.':'Koçluk araçları. Check-in bilgileri veliyle paylaşılmaz.'),
    if(student&&NativeTools.android)section('Cihaz hatırlatıcıları',[TextButton(onPressed:widget.api.offline?null:reminders,child:const Text('Görev, tekrar ve görüşme bildirimlerini planla / yenile')),TextButton(onPressed:()async{await widget.api.disableReminders();if(context.mounted)ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content:Text('Hatırlatıcılar iptal edildi.')));},child:const Text('Hatırlatıcıları kapat'))]),
    if(widget.role=='parent')section('${data['weekStart']} – ${data['weekEnd']}',[Text('Onaylı görev: ${data['approvedTasks']}/${data['tasks']}'),Text('Çalışma: ${data['minutes']} dakika'),Text('TYT net değişimi: ${data['tytDelta']??'—'}'),Text('Revizyon: ${data['revision']??0}')]),
    if(coach)...[
      section('Sabah kokpiti · Destek önceliği',[
        if(cockpitError!=null)Text(cockpitError!),
        if(cockpit.isEmpty)const Text('Güncel kokpit için çevrimiçi yenileyin.'),
        for(final r in rows(cockpit['students'])) ExpansionTile(title:Text('${r['name']} · ${r['score']}/100'),subtitle:Text('${rows(r['inbox']).length} inceleme bekliyor'),children:[for(final x in rows(r['signals']))ListTile(title:Text('${x['reason']}'),trailing:Text('+${x['points']}')),for(final x in rows(r['refresh']))ListTile(title:Text('${x['title']}'),subtitle:Text('Tazeleme önerisi · ${x['lastEvidence']}')),for(final x in rows(r['strategies']))ListTile(title:Text('${x['subject']}'),subtitle:Text('${x['reason']}'))]),
        const Text('Gözlenen kayıtlar; başarı tahmini veya tanı değildir.')]),
      section('İş yükü ve inceleme',[Text('${records('tasks').where((t)=>t['reviewStatus']=='submitted').length} onay bekliyor'),TextButton(onPressed:saving||widget.api.offline?null:bulk,child:const Text('Toplu görev inceleme')),button('Sınav hedefi belirle','target')]),
      calendar(),
      section('Pekiştirme politikası',[button('Eşik tanımla','policy'),for(final r in mine('policies'))Text('${r['scope']} · %${r['first_pct']} / %${r['second_pct']} · ${r['delay_days']} gün')]),
      section('Program şablonları',[button('Haftayı kopyala','clone'),button('Haftayı şablona kaydet','template'),for(final r in rows(data['templates']))ListTile(title:Text('${r['name']}'),subtitle:Text('${r['count']} görev'),trailing:PopupMenuButton<String>(enabled:!saving&&!widget.api.offline,onSelected:(kind)=>action(kind,r),itemBuilder:(_)=>[if(r['archived']!=true)const PopupMenuItem(value:'apply',child:Text('Uygula')),const PopupMenuItem(value:'template-rename',child:Text('Adını değiştir')),PopupMenuItem(value:'template-archive',child:Text(r['archived']==true?'Arşivden çıkar':'Arşivle'))]))]),
      section('Kaynaklar',[button('Kaynak ekle','resource'),for(final r in rows(data['resources']))ListTile(title:Text('${r['name']}'),subtitle:Text('${r['subject']} · ${r['publisher']}${r['archived']==1?' · Arşivde':''}'),trailing:PopupMenuButton<String>(enabled:!saving&&!widget.api.offline,onSelected:(kind)=>action(kind,r),itemBuilder:(_)=>[const PopupMenuItem(value:'resource-edit',child:Text('Düzenle')),PopupMenuItem(value:'resource-archive',child:Text(r['archived']==1?'Arşivden çıkar':'Arşivle'))]))]),
      section('Veli karnesi',[button('Yayımlanmış karneyi güncelle','summary-revise')]),
    ],
    if(student||coach)...[
      section('Konu önerileri',[if(student)button('Ekstra çalışma bildir','proposal'),for(final r in mine('proposals'))ListTile(title:Text('${r['title']}'),subtitle:Text('${r['status']} · ${r['feedback']}'),trailing:coach&&r['status']=='submitted'?button('İncele','proposals',r):null)]),
      section('Hata defteri',[if(student)button('Hata notu ekle','error'),if(!widget.api.offline)SwitchListTile(title:const Text('Küçük fotoğrafları göster'),subtitle:const Text('İlk 12 hata kaydı'),value:thumbnails,onChanged:(v)=>setState(()=>thumbnails=v)),for(final r in mine('errors'))ListTile(title:Text('${r['note']}'),subtitle:Text('${r['status']} · ${r['feedback']}'),leading:(r['has_image']==true||r['has_image']==1)?(mine('errors').take(12).any((x)=>x['id']==r['id'])?photoThumb(r):IconButton(tooltip:'Fotoğrafı aç',onPressed:()=>viewPhoto(r),icon:const Icon(Icons.image))):null,trailing:coach?button('İncele','error-review',r):null)]),
      section('Check-in',[if(student)button('Durum bildir','checkin'),if(coach&&(data['lowEnergyStudents'] as List?)?.contains(sid)==true)const Text('Üç gün düşük enerji bildirildi; görüşme önerilir.'),for(final r in mine('checkins').take(14))ListTile(title:Text('${r['day']} · Enerji ${r['energy']}/5'),subtitle:Text('Odak ${r['focus']}/5 · ${r['note']}'))]),
      section('Erteleme talepleri',[if(student)button('Erteleme iste','reschedule'),for(final r in mine('reschedules'))ListTile(title:Text('${r['proposed_date']}'),subtitle:Text('${r['reason']} · ${r['status']} · ${r['feedback']}'),trailing:coach&&r['status']=='submitted'?button('İncele','reschedule-review',r):null)]),
    ]
  ]));
}
