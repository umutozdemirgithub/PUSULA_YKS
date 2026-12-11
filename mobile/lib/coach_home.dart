import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'api.dart';
import 'native_tools.dart';
import 'push_ui.dart';
import 'coaching_ui.dart';
import 'form_routes.dart';
import 'premium_ui.dart';
import 'design_system.dart';
import 'measurement_ui.dart';
import 'metrics.dart';

part 'coach_chart.dart';

const _navy = Color(0xFF16284D);
const _mint = Color(0xFF00BAAD);
const _blue = Color(0xFF397FF5);
const _rose = Color(0xFFEE58AE);
const _red = Color(0xFFD45F51);

/// Coach / assistant workspace. All data is scoped by /api/v1/snapshot;
/// client UI capabilities are convenience only; server enforces every permission.
class CoachHome extends StatefulWidget {
  const CoachHome({super.key, required this.api, required this.user,
    required this.initialData, required this.onLogout,this.onThemeChanged,this.onServerSettings});
  final PusulaApi api;
  final Map<String, dynamic> user;
  final Map<String, dynamic> initialData;
  final Future<void> Function() onLogout;
  final Future<void> Function(ThemeMode)? onThemeChanged;
  final Future<void> Function()? onServerSettings;

  @override
  State<CoachHome> createState() => _CoachHomeState();
}

class _CoachHomeState extends State<CoachHome> {
  late Map<String, dynamic> data = widget.initialData;
  String? selectedId;
  int page = 0;
  int followPage = 0;
  String examType = 'TYT';
  String followExam='TYT';
  String followLesson='';
  String _lesson(Map<String,dynamic> t)=>['Fen','Sosyal'].contains(t['subject'])?'${t['unit']}':'${t['subject']}';
  List<String> get _followLessons=>rows('topics').where((t)=>t['examType']==followExam).map(_lesson).toSet().toList()..sort();
  String get _selectedLesson=>_followLessons.contains(followLesson)?followLesson:_followLessons.firstOrNull??'';
  Set<String> get _followTopicIds=>rows('topics').where((t)=>t['examType']==followExam&&_lesson(t)==_selectedLesson).map((t)=>'${t['id']}').toSet();
  final Map<String,Future<Uint8List>> _profilePhotos={};
  static const _themeLabels={'mint':'Neon turkuaz','rose':'Neon pembe','sky':'Neon mavi','violet':'Neon mor','lime':'Neon yeşil','amber':'Neon sarı','orange':'Neon turuncu','red':'Neon kırmızı','burgundy':'Neon bordo','lilac':'Neon lila','cyan':'Neon camgöbeği','electric':'Neon elektrik mavi'};
  bool busy = false;
  DateTime? lastSync;
  bool syncFailed = false;
  bool refreshing = false;

  bool get coach => widget.user['role'] == 'coach';
  List<Map<String, dynamic>> rows(String key) => records(data[key]);
  List<Map<String, dynamic>> get students => rows('students');
  String get sid => selectedId ?? '';
  List<Map<String, dynamic>> forStudent(String key) =>
      rows(key).where((r) => r['studentId'] == sid).toList();
  Map<String, dynamic> get student => students.firstWhere(
      (s) => s['id'] == sid, orElse: () => <String, dynamic>{});
  Map<String,dynamic> get decisionPlan => rows('actionPlans').firstWhere(
      (row) => row['studentId'] == sid,
      orElse: () => <String,dynamic>{});
  Map<String,dynamic> get todayWork => data['todayWorkspace'] is Map
      ? Map<String,dynamic>.from(data['todayWorkspace'] as Map)
      : <String,dynamic>{};
  bool get canEdit => coach || (data['studentPermissions'] is Map &&
      (data['studentPermissions'] as Map)[sid] == true);
  Color get accent => switch (student['profileTheme']) {
      'rose' => _rose, 'sky' => _blue, 'violet' => const Color(0xffa96aff), 'lime' => const Color(0xff84ed35), 'amber' => const Color(0xffffda32), 'orange' => const Color(0xffff843d), 'red' => const Color(0xffff435f), 'burgundy' => const Color(0xffd52d72), 'lilac' => const Color(0xffc5a0ff), 'cyan' => const Color(0xff15e5ff), 'electric' => const Color(0xff6275ff), _ => _mint};
  String get today => _date(DateTime.now());
  String _date(DateTime date) => '${date.year.toString().padLeft(4,'0')}-'
      '${date.month.toString().padLeft(2,'0')}-${date.day.toString().padLeft(2,'0')}';

  @override
  void initState() {
    super.initState();
    _choose();
    lastSync = widget.api.lastSnapshotAt;
    syncFailed = widget.api.offline;
  }

  void _choose() {
    if (students.isEmpty) {selectedId = null; return;}
    if (!students.any((s) => s['id'] == selectedId)) selectedId = '${students.first['id']}';
  }

  void _notify(String message) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(message)));
  }

  Future<void> refresh() async {
    if(refreshing)return;
    setState(()=>refreshing=true);
    try {
    await HapticFeedback.selectionClick();
    try {
      final incoming = await widget.api.snapshot();
      if (!mounted) return;
      setState(() {data = incoming; _profilePhotos.clear(); lastSync = DateTime.now(); syncFailed = false; _choose();});
    } on SessionExpired {
      if (!mounted) return;
      await widget.onLogout();
    } catch (error) {
      if (mounted) setState(() => syncFailed = true);
      _notify('$error');
    }
    } finally {if(mounted)setState(()=>refreshing=false);}
  }

  Future<void> execute(Future<void> Function() work, {String message = 'Kaydedildi.'}) async {
    if (busy) return;
    setState(() => busy = true);
    try {
      final before=data;
      await work();
      await refresh();
      final milestones=syncFailed? <String>[] : confirmedMilestones(before,data);
      if(milestones.isNotEmpty) {await HapticFeedback.lightImpact(); _notify(milestones.take(2).join(' • '));}
      else {_notify(message);}
    } catch (error) {
      _notify('$error');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> _showInvitation(String? email, String? code) async {
    if (!mounted || code == null || code.isEmpty) return;
    await showDialog<void>(context: context, builder: (ctx) => AlertDialog(
      title: const Text('Tek kullanımlık davet kodu'),
      content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text(email ?? '', style: const TextStyle(fontWeight: FontWeight.bold)),
        const SizedBox(height: 10), SelectableText(code, style: const TextStyle(fontSize: 15)),
        const SizedBox(height: 12), const Text('72 saat geçerlidir. Kodu yalnızca ilgili öğrenci veya veliye güvenli yoldan iletin.',
          style: TextStyle(fontSize: 12)),
      ]),
      actions: [TextButton(onPressed: () async {
        await Clipboard.setData(ClipboardData(text: code));
        if (ctx.mounted) Navigator.pop(ctx);
        _notify('Davet kodu kopyalandı.');
      }, child: const Text('Kodu kopyala')),
      TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Kapat'))],
    ));
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('Pusula | Koç', maxLines: 1, overflow: TextOverflow.ellipsis,
        style: TextStyle(fontWeight: FontWeight.w900)),
      actions: [
        IconButton(tooltip: 'Yenile', onPressed: refresh, icon: const Icon(Icons.refresh)),
        WorkspaceActionMenu(api: widget.api, refresh: refresh, onLogout: widget.onLogout,
          onThemeChanged: widget.onThemeChanged,onServerSettings:refreshing?null:widget.onServerSettings),
      ],
    ),
    body: RefreshIndicator(onRefresh: refresh, child: ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 110),
      children: [
        SyncStatus(lastSync:lastSync,failed:syncFailed),
        if(refreshing) const PusulaRefreshSkeleton(),
        const SizedBox(height:12),
        _banner(),
        if (students.isNotEmpty && page != 1) ...[const SizedBox(height: 13), _picker()],
        const SizedBox(height: 17),
        if (page == 0) _overview(),
        if (page == 0 && coach && sid.isNotEmpty) OutlinedButton.icon(icon:const Icon(Icons.tune),label:const Text('Koçluk araçları'),onPressed:() async {await Navigator.of(context).push(MaterialPageRoute(builder:(_)=>CoachingWorkspace(api:widget.api,role:'coach',studentId:sid,snapshot:data)));if(mounted)await refresh();}),
        if (page == 1) _studentsPage(),
        if (page == 2) _plansPage(),
        if (page == 2 && sid.isNotEmpty) MeasurementPanel(api:widget.api,snapshot:data,
          studentId:sid,canInput:false,canVerify:coach,onChanged:refresh,mode:'tasks'),
        if (page == 3) _examsPage(),
        if (page == 4) _followPage(),
        if (page == 5 && coach) _reviewInbox(),
      ],
    )),
    bottomNavigationBar: NavigationBar(height: 75, selectedIndex: page,
      onDestinationSelected: (i) { HapticFeedback.selectionClick(); setState(() => page = i); },
      destinations: [
        const NavigationDestination(icon: Icon(Icons.dashboard_outlined), label: 'Özet'),
        NavigationDestination(icon: Icon(Icons.people_outline), label: 'Öğrenciler'),
        NavigationDestination(icon: Icon(Icons.assignment_outlined), label: 'Plan'),
        NavigationDestination(icon: Icon(Icons.insights_outlined), label: 'Deneme'),
        const NavigationDestination(icon: Icon(Icons.more_horiz), label: 'Takip'),
        if(coach) const NavigationDestination(icon:Icon(Icons.fact_check_outlined),label:'İnceleme'),
      ]),
  );

  Widget _banner() => Container(
    padding: const EdgeInsets.all(20),
    decoration: BoxDecoration(borderRadius: BorderRadius.circular(22),
      gradient: const LinearGradient(colors: [_navy, Color(0xFF283F7B)]),
      border: Border.all(color: _mint.withValues(alpha: .7)),
      boxShadow: [BoxShadow(color: _blue.withValues(alpha: .1), blurRadius: 18)]),
    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(children: [const Icon(Icons.auto_awesome, color: _mint), const SizedBox(width: 10),
        Text(coach ? 'KOÇ KONTROL MERKEZİ' : 'ASİSTAN ÇALIŞMA ALANI',
          style: const TextStyle(color: Color(0xFF9DEFE9), fontSize: 11, letterSpacing: 1.1, fontWeight: FontWeight.w800))]),
      const SizedBox(height: 10),
      Text('Merhaba, ${widget.user['name'] ?? ''}', style: const TextStyle(fontSize: 23, fontWeight: FontWeight.w900, color: Colors.white)),
      const SizedBox(height: 5),
      Text(coach ? 'Öğrencileriniz ve günlük koçluk işlemleriniz.' : 'Yalnızca atanmış öğrencilerinizi görüntüleyebilirsiniz.',
        style: const TextStyle(color: Color(0xFFCFDAF2))),
    ]),
  );

  Widget _picker() => DropdownButtonFormField<String>(
    key: ValueKey('student-$sid'), initialValue: sid, isExpanded: true,
    decoration: const InputDecoration(labelText: 'Aktif öğrenci', prefixIcon: Icon(Icons.person_outline)),
    items: students.map((s) => DropdownMenuItem<String>(value: '${s['id']}', child: Text('${s['name']}'))).toList(),
    onChanged: (value) => setState(() => selectedId = value),
  );

  Widget _panel(Widget child, {Color? color}) {
    final glow = color ?? accent;
    return Container(
      padding: const EdgeInsets.all(1.2),
      decoration: BoxDecoration(borderRadius: BorderRadius.circular(20),
        gradient: LinearGradient(colors: [glow, _blue.withValues(alpha: .6), _rose.withValues(alpha: .48)]),
        boxShadow: [BoxShadow(color: glow.withValues(alpha: .09), blurRadius: 18, offset: const Offset(0, 8))]),
      child: Container(padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(color: Theme.of(context).colorScheme.surface, borderRadius: BorderRadius.circular(19)), child: child),
    );
  }

  Widget _h(String text, {String? note}) => Padding(padding: const EdgeInsets.only(bottom: 10),
    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(text, style: const TextStyle(fontSize: 19, fontWeight: FontWeight.w900,  )),
      if (note != null) Text(note, style: const TextStyle(fontSize: 12, )),
    ]));

  Widget _metric(String label, String number, IconData icon, Color tone) => Expanded(child: _panel(
    Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Icon(icon, color: tone), const SizedBox(height: 9),
      Text(number, style: const TextStyle( fontSize: 22, fontWeight: FontWeight.w900)),
      Text(label, style: const TextStyle(fontSize: 11, )),
    ]), color: tone));

  /// Same scoped data as the web decision centre, not a separate mobile heuristic.
  Widget _todayWorkCard() {
    final items = records(todayWork['items']);
    return _panel(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      _h('Bugün bakmam gerekenler', note: 'Geciken görevler, tekrarlar ve yaklaşan görüşmeler'),
      if (items.isEmpty) const Text('Bugün öncelikli takip kaydı yok.',
          style: TextStyle()),
      for (final item in items.take(6)) ListTile(
        contentPadding: EdgeInsets.zero,
        leading: Icon(Icons.insights, color: item['severity']=='high' ? _red : _blue),
        title: Text('${item['studentName']}', style: const TextStyle(fontWeight: FontWeight.w800)),
        subtitle: Text('${item['overdueTasks']} geciken görev · ${item['reviewDue']} tekrar · ${item['meetingCount']} görüşme'),
        trailing: const Icon(Icons.chevron_right),
        onTap: () => setState(() {selectedId = '${item['studentId']}'; page = 4; followPage = 0;}),
      ),
      const SizedBox(height: 7),
      const Text('Uyarılar akademik takip sinyalleridir; başarı veya sağlık değerlendirmesi değildir.',
          style: TextStyle(fontSize: 11, )),
    ]), color: _blue);
  }

  Widget _decisionTopicsCard() {
    final plan = decisionPlan;
    final suggestions = records(plan['weeklyTopics']);
    return _panel(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      _h('Bu haftanın konu öncelikleri',
          note: plan['hasTopicEvidence'] == true
              ? 'Son beş denemedeki işaretli konu hataları ve tekrar takvimi'
              : 'Konu bazlı deneme hatası girilmedi; konu durumu ve tekrar takvimi'),
      if (suggestions.isEmpty) const Text('Henüz öneri yok. Deneme konu hatası veya eksik konu ekleyin.'),
      for (final item in suggestions.take(6)) Padding(
        padding: const EdgeInsets.symmetric(vertical: 7),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('${item['examType']} · ${item['subject']} · ${item['title']}',
              style: const TextStyle(fontWeight: FontWeight.w800)),
          const SizedBox(height: 4),
          Text(recordsString(item['reasons']), style: const TextStyle(fontSize: 12, )),
          if (canEdit && item['hasPendingTask'] != true)
            Align(alignment: Alignment.centerRight,
              child: TextButton.icon(
                onPressed: busy ? null : () => _newTask(presetTopic:rows('topics').where((t)=>t['id']==item['topicId']).firstOrNull,presetKind:forStudent('studentTopics').any((t)=>t['topicId']==item['topicId']&&t['status']=='review')?'repeat':'missing'),
                icon: const Icon(Icons.add_task_outlined),
                label: const Text('Tek dokunuşla görev ata'))),
          const Divider(height: 8),
        ]),
      ),
      const Text('Görev tamamlanınca konu pekiştirilmiş sayılmaz; tekrar ölçme gerekir.',
          style: TextStyle(fontSize: 11, )),
    ]), color: accent);
  }

  String recordsString(dynamic value) {
    if (value is List) return value.map((x) => '$x').join(' • ');
    return '';
  }

  Widget _overview() {
    final premium = data['premium'] is Map ? data['premium'] as Map : const {};
    final summary = premium['summary'] is Map ? premium['summary'] as Map : const {};
    final insights = rows('insights');
    final alerts = <Map<String,dynamic>>[];
    for (final i in insights) {
      final st = students.where((s) => s['id'] == i['studentId']);
      for (final a in records(i['alerts'])) {
        alerts.add({...a, 'studentName': st.isEmpty ? '' : st.first['name']});
      }
    }
    final tasks = rows('tasks');
    final done = tasks.where((t) => t['done'] == true).length;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      _h('Bugünün öncelikleri'),
      Row(children:[_metric('Onaya hazır','${summary['ready'] ?? 0}',Icons.fact_check_outlined,_mint),const SizedBox(width:10),_metric('Geciken','${summary['overdue'] ?? 0}',Icons.schedule,_red)]),
      const SizedBox(height:10),
      Row(children: [
        _metric('Öğrenci', '${students.length}', Icons.people, _blue),
        const SizedBox(width: 10), _metric('Uyarı', '${alerts.length}', Icons.notifications_active_outlined, _red),
      ]),
      const SizedBox(height: 10), Row(children: [
        _metric('Görev', '$done/${tasks.length}', Icons.task_alt, _mint),
        const SizedBox(width: 10), _metric('Deneme', '${rows('exams').length}', Icons.bar_chart, _rose),
      ]),
      const SizedBox(height: 17), if(coach)_reviewInbox(), _todayWorkCard(),
      const SizedBox(height: 17), _h('Öncelikli takip', note: 'Kurala dayalı akademik sinyaller; psikolojik değerlendirme değildir.'),
      _panel(alerts.isEmpty ? const Text('Şu anda dikkat gerektiren otomatik uyarı yok.') : Column(children: [
        for (final a in alerts.take(10)) ListTile(contentPadding: EdgeInsets.zero,
          leading: const Icon(Icons.warning_amber_rounded, color: _red),
          title: Text('${a['studentName']} · ${a['title']}', style: const TextStyle(fontWeight: FontWeight.w700)),
          subtitle: Text('${a['detail'] ?? ''}')),
      ]), color: alerts.isEmpty ? _mint : _red),
      const SizedBox(height: 17), _h('Öğrenci portföyü'),
      for (final s in students) ...[_studentCard(s), const SizedBox(height: 10)],
      if (students.isEmpty) const PusulaEmpty(title:'Öğrenci bulunmuyor',description:'Henüz öğrenci eklenmemiş veya hesabınıza atanmamış.',icon:Icons.people_outline),
    ]);
  }

  Widget _studentAvatar(Map<String,dynamic> s,Color tone) {
    final fallback=CircleAvatar(backgroundColor:tone.withValues(alpha:.13),child:Icon(Icons.person,color:tone));
    if(s['hasPhoto']!=true||widget.api.offline)return fallback;
    return FutureBuilder<Uint8List>(key:ValueKey(s['id']),future:_profilePhotos.putIfAbsent('${s['id']}',()=>widget.api.profilePhoto('${s['id']}')),builder:(context,snapshot)=>snapshot.hasData?CircleAvatar(backgroundImage:MemoryImage(snapshot.data!)):fallback);
  }
  Widget _studentCard(Map<String,dynamic> s) {
    final tone = switch (s['profileTheme']) {'rose' => _rose, 'sky' => _blue, 'violet' => const Color(0xffa96aff), 'lime' => const Color(0xff84ed35), 'amber' => const Color(0xffffda32), 'orange' => const Color(0xffff843d), 'red' => const Color(0xffff435f), 'burgundy' => const Color(0xffd52d72), 'lilac' => const Color(0xffc5a0ff), 'cyan' => const Color(0xff15e5ff), 'electric' => const Color(0xff6275ff), _ => _mint};
    final latest = latestExams(rows('exams').where((e) => e['studentId']==s['id']).toList(), 'TYT', count: 1);
    return _panel(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(children: [_studentAvatar(s,tone),
        const SizedBox(width: 11), Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('${s['name']}', style: const TextStyle(fontWeight: FontWeight.w900, fontSize: 16,  )),
          Text('${s['grade']}. sınıf · ${s['track']}', style: const TextStyle(fontSize: 12, )),
        ])),
        IconButton(tooltip: 'Öğrenciye geç', icon: const Icon(Icons.arrow_forward_ios, size: 18), onPressed: () => setState(() {selectedId = '${s['id']}'; page = 2;}))]),
      const SizedBox(height: 12),
      Wrap(spacing: 9, runSpacing: 6, children: [
        Chip(label: Text(latest.isEmpty ? 'TYT verisi yok' : 'TYT ${totalNet(latest.last).toStringAsFixed(2)} net')),
        if ('${s['targetUniversity'] ?? ''}'.isNotEmpty) Chip(label: Text('${s['targetUniversity']}')),
        if ('${s['target'] ?? ''}'.isNotEmpty) Chip(label: Text('${s['target']}')),
      ]),
    ]), color: tone);
  }

  Widget _studentsPage() => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    _h('Öğrenci yönetimi', note: coach ? 'Profil, davet kodu ve hedefler.' : 'Atanan öğrenciler; değişiklik yetkiniz öğrenci bazlıdır.'),
    if (coach) ...[FilledButton.icon(onPressed: busy ? null : _newStudent,
      icon: const Icon(Icons.person_add), label: const Text('Yeni öğrenci oluştur')), const SizedBox(height: 13)],
    for (final st in students) ...[
      _studentCard(st),
      const SizedBox(height: 6),
      Row(children: [
        Expanded(child: OutlinedButton.icon(onPressed: () => _editProfile(st),
          icon: const Icon(Icons.edit_note), label: Text(coach || (data['studentPermissions'] is Map && (data['studentPermissions'] as Map)[st['id']] == true)
            ? 'Profili düzenle' : 'Profil ayrıntıları'))),
        if (coach) ...[const SizedBox(width: 8), IconButton(tooltip: 'Davet kodunu yenile',
          onPressed: busy ? null : () async {
            try {final res = await widget.api.newInvitation('${st['id']}');
              await _showInvitation('${res['email']}', '${res['invitation']}');}
            catch (e) {_notify('$e');}
          }, icon: const Icon(Icons.vpn_key_outlined))],
      ]), const SizedBox(height: 15),
    ],
  ]);

  Future<void> _newStudent() async {
    final name = TextEditingController();
    final email = TextEditingController();
    final target = TextEditingController();
    final goal = TextEditingController(text: '900');
    var grade = '12'; var track = 'Sayısal'; var theme = 'mint'; Uint8List? photo;
    final key = GlobalKey<FormState>();
    try {
      await showFormSheet<void>(context: context, isScrollControlled: true, showDragHandle: true,
        builder: (outer) => StatefulBuilder(builder: (ctx,setSheet) => _sheet(ctx, 'Yeni öğrenci',
          Form(key: key, child: Column(mainAxisSize: MainAxisSize.min, children: [
            _field(name, 'Ad soyad', required: true),
            _field(email, 'E-posta (davet için)', required: true, email: true),
            _field(target, 'Hedef bölüm'), _field(goal, 'Haftalık hedef (dakika)', numeric: true),
            _dropdown('Sınıf', grade, ['9','10','11','12','Mezun'], (v) => setSheet(() => grade=v)),
            _dropdown('Alan', track, ['Sayısal','Eşit Ağırlık','Sözel','Dil'], (v) => setSheet(() => track=v)),
            _dropdown('Profil rengi', theme, _themeLabels.keys.toList(), (v) => setSheet(() => theme=v),labels:_themeLabels),
            if(photo!=null)CircleAvatar(radius:32,backgroundImage:MemoryImage(photo!)),
            if(NativeTools.supported)OutlinedButton.icon(onPressed:() async {try{final picked=await NativeTools.photo(false);if(ctx.mounted&&picked!=null)setSheet(()=>photo=picked);}catch(e){_notify('$e');}},icon:const Icon(Icons.photo),label:const Text('Öğrenci fotoğrafı seç')),
            if(photo!=null)TextButton(onPressed:()=>setSheet(()=>photo=null),child:const Text('Fotoğrafı kaldır')),
            const SizedBox(height: 8),
            FilledButton(onPressed: busy ? null : () async {
              if (!(key.currentState?.validate() ?? false)) return;
              final minutes = int.tryParse(goal.text.trim());
              if (minutes == null || minutes < 0 || minutes > 10080) {_notify('0–10080 dakika girin.'); return;}
              try {
                final result = await widget.api.createStudent(name: name.text, email: email.text,
                  grade: grade, track: track, target: target.text, theme: theme, weeklyGoal: minutes,photoBase64:photo==null?null:base64Encode(photo!));
                if (ctx.mounted) Navigator.pop(ctx);
                await refresh();
                await _showInvitation('${result['email']}', result['invitation'] as String?);
              } catch (e) {_notify('$e');}
            }, child: const Text('Öğrenci ve davet oluştur')),
          ])),
        )));
    } finally {name.dispose();email.dispose();target.dispose();goal.dispose();}
  }

  Future<void> _editProfile(Map<String,dynamic> st) async {
    final name = TextEditingController(text:'${st['name'] ?? ''}');
    final uni = TextEditingController(text:'${st['targetUniversity'] ?? ''}');
    final target = TextEditingController(text:'${st['target'] ?? ''}');
    final tyt = TextEditingController(text:st['targetTytNet']?.toString() ?? '');
    final ayt = TextEditingController(text:st['targetAytNet']?.toString() ?? '');
    final ydt = TextEditingController(text:st['targetYdtNet']?.toString() ?? '');
    final rankMin = TextEditingController(text:st['rankMin']?.toString() ?? '');
    final rankMax = TextEditingController(text:st['rankMax']?.toString() ?? '');
    final notes = TextEditingController(text:'${st['notes'] ?? ''}');
    Set<String> split(dynamic value)=>'$value'.split(RegExp(r'[,;\n]+')).map((v)=>v.trim()).where((v)=>v.isNotEmpty&&v!='null').toSet();
    final strong=split(st['strongSubjects']),weak=split(st['weakSubjects']);
    final subjects={...rows('topics').map((t)=>'${t['examType']} ${_lesson(t)}'),...strong,...weak}.toList()..sort();
    Uint8List? photo;bool removePhoto=false;
    Widget picks(String label,Set<String> selected,Set<String> other,StateSetter setSheet)=>Column(crossAxisAlignment:CrossAxisAlignment.start,children:[Text(label,style:const TextStyle(fontWeight:FontWeight.bold)),Wrap(spacing:6,runSpacing:4,children:subjects.map((v)=>FilterChip(label:Text(v),selected:selected.contains(v),onSelected:!selected.contains(v)&&other.contains(v)?null:(on)=>setSheet((){if(on){selected.add(v);}else{selected.remove(v);}}))).toList()),const SizedBox(height:10)]);
    final goal = TextEditingController(text:'${st['weeklyGoal'] ?? 900}');
    var theme = '${st['profileTheme'] ?? 'mint'}';
    final allowed = coach || (data['studentPermissions'] is Map && (data['studentPermissions'] as Map)[st['id']] == true);
    final form = GlobalKey<FormState>();
    try {
      await showFormSheet<void>(context: context,isScrollControlled: true,showDragHandle:true,
        builder: (outer) => StatefulBuilder(builder: (ctx,setSheet) => _sheet(ctx,'${st['name']} · profil',
          Form(key:form,child: Column(mainAxisSize:MainAxisSize.min,children: [
            if (coach) _field(name,'Ad soyad',required:true),
            _field(uni,'Hedef üniversite'),_field(target,'Hedef bölüm'),
            _field(rankMin,'Hedef sıralama başlangıcı',numeric:true),
            _field(rankMax,'Hedef sıralama sonu',numeric:true),
            _field(tyt,'TYT net hedefi',numeric:true),_field(ayt,'AYT net hedefi',numeric:true),
            _field(ydt,'YDT net hedefi',numeric:true),
            _field(goal,'Haftalık çalışma hedefi (dakika)',numeric:true),
            picks('Güçlü dersler',strong,weak,setSheet),picks('Gelişim öncelikli dersler',weak,strong,setSheet),
            if (coach) ...[_field(notes,'Koça özel not',maxLines:3),
              _dropdown('Profil rengi',theme,_themeLabels.keys.toList(),(v)=>setSheet(()=>theme=v),labels:_themeLabels),
              if(photo!=null)CircleAvatar(radius:32,backgroundImage:MemoryImage(photo!))else if(st['hasPhoto']==true&&!removePhoto)_studentAvatar(st,accent),
              if(NativeTools.supported)OutlinedButton.icon(onPressed:() async {try{final picked=await NativeTools.photo(false);if(ctx.mounted&&picked!=null)setSheet((){photo=picked;removePhoto=false;});}catch(e){_notify('$e');}},icon:const Icon(Icons.photo),label:const Text('Fotoğraf değiştir')),
              if(photo!=null||(st['hasPhoto']==true&&!removePhoto))TextButton(onPressed:()=>setSheet((){photo=null;removePhoto=true;}),child:const Text('Fotoğrafı kaldır'))],
            if (!allowed) const Padding(padding:EdgeInsets.all(12), child:Text('Bu öğrenci için düzenleme yetkiniz yok.')),
            if (allowed) FilledButton(onPressed: busy ? null : () async {
              if (!(form.currentState?.validate() ?? false)) return;
              double? decimal(TextEditingController c) => c.text.trim().isEmpty ? null : double.tryParse(c.text.trim().replaceAll(',','.'));
              int? integer(TextEditingController c) => c.text.trim().isEmpty ? null : int.tryParse(c.text.trim());
              for (final entry in [(tyt,120.0),(ayt,80.0),(ydt,80.0)]) {
                final n=decimal(entry.$1);
                if (entry.$1.text.trim().isNotEmpty && (n==null || n<0 || n>entry.$2)) {_notify('Net hedefleri için geçerli sayılar girin.');return;}
              }
              if ([rankMin,rankMax].any((c) {final n=integer(c); return c.text.trim().isNotEmpty && (n==null || n<=0);})) {
                _notify('Sıralama alanlarını pozitif tamsayı girin.');return;
              }
              final g=int.tryParse(goal.text.trim());
              if(g==null || g<0 || g>10080) {_notify('Haftalık hedef geçersiz.');return;}
              final changes=<String,dynamic>{
                'targetUniversity':uni.text.trim(),'target':target.text.trim(),
                'rankMin':integer(rankMin),'rankMax':integer(rankMax),
                'targetTytNet':decimal(tyt),'targetAytNet':decimal(ayt),'targetYdtNet':decimal(ydt),
                'weeklyGoal':g,'strongSubjects':strong.join(', '),'weakSubjects':weak.join(', '),
              };
              if (coach) {changes.addAll({'name':name.text.trim(),'notes':notes.text.trim(),'profileTheme':theme});if(photo!=null||removePhoto)changes['photoBase64']=photo==null?null:base64Encode(photo!);}
              try {await widget.api.updateProfile('${st['id']}',changes);
                if(ctx.mounted)Navigator.pop(ctx);await refresh();_notify('Profil güncellendi.');}
              catch(e){_notify('$e');}
            },child:const Text('Profili kaydet')),
          ]))
        )));
    } finally {
      for(final c in [name,uni,target,tyt,ayt,ydt,rankMin,rankMax,notes,goal]) {c.dispose();}
    }
  }

  Widget _plansPage() {
    if (student.isEmpty) return const PusulaEmpty(title:'Öğrenci seçilmedi',description:'Devam etmek için bir öğrenci seçin veya ekleyin.',icon:Icons.person_outline);
    final tasks=forStudent('tasks')..sort((a,b)=>'${b['date']}'.compareTo('${a['date']}'));
    final ins=forStudent('insights');
    final week=ins.isEmpty ? <String,dynamic>{} :
      Map<String,dynamic>.from((ins.first['periods'] as Map?)?['week'] as Map? ?? {});
    return Column(crossAxisAlignment:CrossAxisAlignment.stretch,children:[
      _h('Çalışma planı',note:'Görev, tekrar, süre ve hedef gerçekleşmesi'),
      _panel(Column(crossAxisAlignment:CrossAxisAlignment.start,children:[
        Text('Bu hafta · ${week['done']??0}/${week['tasks']??0} görev',style:const TextStyle(fontWeight:FontWeight.w800)),
        const SizedBox(height:6),Text('Çalışma: ${week['recordedMinutes']??0} / ${week['goalMinutes']??0} dakika'),
        const SizedBox(height:8),LinearProgressIndicator(value: ((week['goalMinutes'] as num?)?.toDouble()??0)==0 ? 0 :
          (((week['recordedMinutes'] as num?)?.toDouble()??0)/((week['goalMinutes'] as num?)!.toDouble())).clamp(0.0,1.0),
          minHeight:8, borderRadius:BorderRadius.circular(8),color:_mint),
      ])),
      const SizedBox(height:12),if(canEdit)Wrap(spacing:8,runSpacing:8,children:[
        FilledButton.icon(onPressed:busy?null:()=>_newTask(),icon:const Icon(Icons.add),label:const Text('Görev ata')),
        if(coach)OutlinedButton.icon(onPressed:busy?null:_bulkTask,icon:const Icon(Icons.group_add_outlined),label:const Text('Toplu görev')),
        OutlinedButton.icon(onPressed:_newGoal,icon:const Icon(Icons.flag_outlined),label:const Text('Haftalık hedef')),
        OutlinedButton.icon(onPressed:_showSuggestions,icon:const Icon(Icons.lightbulb_outline),label:const Text('Plan önerileri')),
      ]),const SizedBox(height:14),
      for(final t in tasks) ...[_panel(Column(crossAxisAlignment:CrossAxisAlignment.start,children:[
        Row(children:[
          Icon(t['done']==true?Icons.check_circle_outline:Icons.hourglass_empty,semanticLabel:t['done']==true?'Tamamlandı':'Öğrenci girişi bekleniyor'),const SizedBox(width:8),
          Expanded(child:Text('${t['title']}',style:TextStyle(fontWeight:FontWeight.w800,decoration:t['done']==true?TextDecoration.lineThrough:null))),
          if(canEdit&&t['reviewStatus']=='assigned')IconButton(icon:const Icon(Icons.edit_outlined),tooltip:'Görevi düzenle',onPressed:()=>_editTask(t)),
        ]),Text(const {'assigned':'Giriş bekliyor','submitted':'Koç onayı bekliyor','returned':'İade edildi','approved':'Onaylandı','legacy':'Geçmiş kayıt'}[t['reviewStatus']]??'Giriş bekliyor'),
        if(coach&&t['reviewStatus']=='submitted')TextButton(onPressed:()=>_review('task',t),child:const Text('İncele')),
        if((t['reviewFeedback']??'').toString().isNotEmpty)Text('Koç: ${t['reviewFeedback']}'),
        Text('${t['date']} · ${t['subject']} · ${t['minutes']} dk · ${t['priority']} / ${t['kind']}',
          style:const TextStyle(fontSize:12,)),
      ])),const SizedBox(height:9)],
      if(tasks.isEmpty)const PusulaEmpty(title:'Görev yok',description:'Bu öğrenciye henüz görev atanmamış.',icon:Icons.assignment_outlined),
    ]);
  }

  Future<void> _bulkTask() async {
    final eligible = students.where((s) => coach ||
        (data['studentPermissions'] is Map &&
        (data['studentPermissions'] as Map)[s['id']] == true)).toList();
    if (eligible.isEmpty) {_notify('Yetkili öğrenci bulunmuyor.'); return;}
    final selected=<String>{sid};
    final title=TextEditingController();
    final minutes=TextEditingController(text:'45');
    final questions=TextEditingController(text:'25');
    var subject='Matematik';var date=DateTime.now();
    final form=GlobalKey<FormState>();
    try {
      await showFormSheet<void>(context:context,isScrollControlled:true,showDragHandle:true,
        builder:(outer)=>StatefulBuilder(builder:(ctx,setSheet)=>_sheet(ctx,
          'Toplu görev ata',Form(key:form,child:Column(mainAxisSize:MainAxisSize.min,children:[
            for(final st in eligible) CheckboxListTile(
              dense:true,contentPadding:EdgeInsets.zero,title:Text('${st['name']}'),
              value:selected.contains('${st['id']}'),
              onChanged:(v)=>setSheet(() {if(v==true) {selected.add('${st['id']}');}
                                          else {selected.remove('${st['id']}');}})),
            _field(title,'Görev başlığı',required:true),
            _dropdown('Ders',subject,_subjectChoices(),(v)=>setSheet(()=>subject=v)),
            _field(minutes,'Süre (dk)',numeric:true),
            _field(questions,'Soru hedefi',numeric:true),
            OutlinedButton.icon(onPressed:()async{
              final picked=await showDatePicker(context:ctx,initialDate:date,
                  firstDate:DateTime(2024),lastDate:DateTime(2036));
              if(picked!=null)setSheet(()=>date=picked);
            },icon:const Icon(Icons.event),label:Text('Tarih: ${_date(date)}')),
            const SizedBox(height:10),
            FilledButton.icon(onPressed:()async{
              if(selected.isEmpty){_notify('Öğrenci seçin.');return;}
              if(!(form.currentState?.validate()??false))return;
              final m=int.tryParse(minutes.text);final q=int.tryParse(questions.text);
              if(m==null||m<5||m>900||q==null||q<0||q>3000){_notify('Süre veya soru sayısı geçersiz.');return;}
              try {final result=await widget.api.bulkTask({'studentIds':selected.toList(),
                'date':_date(date),'subject':subject,'title':title.text.trim(),
                'minutes':m,'questionGoal':q,'kind':'practice','priority':'medium'});
                if(ctx.mounted)Navigator.pop(ctx);
                await refresh();_notify('${result['count']} öğrenciye görev atandı.');
              }catch(e){_notify('$e');}
            },icon:const Icon(Icons.send_outlined),label:const Text('Seçilenlere ata')),
          ])))));
    }finally{title.dispose();minutes.dispose();questions.dispose();}
  }

  Widget _resourcePicker(TextEditingController controller) => DropdownButtonFormField<String>(
    isExpanded:true,initialValue:null,decoration:const InputDecoration(labelText:'Kütüphaneden kaynak seç'),
    items:rows('coachingResources').map((r)=>DropdownMenuItem<String>(value:'${r['id']}',child:Text('${r['name']} · ${r['subject']}',overflow:TextOverflow.ellipsis))).toList(),
    onChanged:coach?(id){final selected=rows('coachingResources').firstWhere((r)=>r['id']==id);controller.text='${selected['name']}';}:null);

  Future<void> _newTask({Map<String,dynamic>? presetTopic,String? presetKind}) async {
    final title=TextEditingController(text:presetTopic==null?'':'${presetTopic['title']} — ${presetKind=='repeat'?'Konu tekrarı':'Eksik konu çalışması'}');final minutes=TextEditingController(text:'60');
    final q=TextEditingController(text:presetTopic==null?'0':'20');var date=DateTime.now();
    final resource=TextEditingController(),range=TextEditingController(),accuracy=TextEditingController(text:'50'),completion=TextEditingController(text:'80');var approval='manual';
    var subject=presetTopic?['subject']?.toString()??'Matematik';var kind=presetKind??'test';String? topicId=presetTopic?['id']?.toString();var autoRepeat=false;var priority='medium';var difficulty='medium';
    final form=GlobalKey<FormState>();
    try {
      await showFormSheet<void>(context:context,isScrollControlled:true,showDragHandle:true,
        builder:(outer)=>StatefulBuilder(builder:(ctx,setSheet)=>_sheet(ctx,'Görev ata',Form(key:form,
          child:Column(mainAxisSize:MainAxisSize.min,children:[
            _field(title,'Görev başlığı',required:true),
            _dropdown('Ders',subject,_subjectChoices(),(v)=>setSheet((){subject=v;topicId=null;})),
            DropdownButtonFormField<String>(key:ValueKey(subject),initialValue:topicId,isExpanded:true,decoration:const InputDecoration(labelText:'Konu'),items:rows('topics').where((t)=>t['subject']==subject).map((t)=>DropdownMenuItem<String>(value:'${t['id']}',child:Text("${t['examType']} · ${t['title']}",overflow:TextOverflow.ellipsis))).toList(),onChanged:(v)=>setSheet(()=>topicId=v)),
            _field(minutes,'Süre (dakika)',numeric:true),_field(q,'Soru hedefi',numeric:true),
            if(coach&&rows('coachingResources').isNotEmpty)_resourcePicker(resource),_field(resource,'Kaynak kitap'),_field(range,'Sayfa / test aralığı'),
            _dropdown('Onay politikası',approval,['manual','direct','conditional'],(v)=>setSheet(()=>approval=v)),
            _field(accuracy,'Minimum doğruluk %',numeric:true),_field(completion,'Minimum gerçekleşme %',numeric:true),
            _dropdown('Görev türü',kind,['missing','repeat','test','study','exam','errors','reading','video','other'],(v)=>setSheet(()=>kind=v),labels:const {'missing':'Eksik konu çalışması','repeat':'Konu tekrarı','test':'Test çözümü','study':'Konu çalışması','exam':'Deneme sınavı','errors':'Yanlış soru çözümü','reading':'Okuma / paragraf','video':'Video ders','other':'Diğer çalışma'}),
            if(kind=='missing')SwitchListTile(title:const Text('Başarılı çalışma sonrası tekrar planla'),value:autoRepeat,onChanged:(v)=>setSheet(()=>autoRepeat=v)),
            _dropdown('Öncelik',priority,['low','medium','high'],(v)=>setSheet(()=>priority=v)),
            _dropdown('Zorluk',difficulty,['easy','medium','hard'],(v)=>setSheet(()=>difficulty=v)),
            OutlinedButton.icon(onPressed:() async {
              final d=await showDatePicker(context:ctx,initialDate:date,firstDate:DateTime(2024),lastDate:DateTime(2036));
              if(d!=null)setSheet(()=>date=d);
            },icon:const Icon(Icons.calendar_month),label:Text('Tarih: ${_date(date)}')),
            const SizedBox(height:7),FilledButton(onPressed:() async {
              if(!(form.currentState?.validate()??false))return;
              final m=int.tryParse(minutes.text);final count=int.tryParse(q.text);
              if(m==null||m<5||m>900||count==null||count<0||count>3000){_notify('Süre 5–900, soru hedefi 0–3000 olmalı.');return;}
              if(['missing','repeat'].contains(kind)&&(topicId==null||count<1||count>300)){_notify('Konu ve 1–300 soru hedefi seçin.');return;}
              try {await widget.api.createTask({'studentId':sid,'date':_date(date),'subject':subject,
                'title':title.text.trim(),'minutes':m,'questionGoal':count,
                'kind':const {'missing':'practice','repeat':'review','test':'practice','study':'practice','exam':'exam','errors':'practice','reading':'reading','video':'practice','other':'practice'}[kind],'workflowType':kind,'autoRepeat':kind=='missing'&&autoRepeat,'priority':priority,'difficulty':difficulty,'topicId':topicId,'approvalMode':approval,'minAccuracy':int.tryParse(accuracy.text)??50,'minCompletion':int.tryParse(completion.text)??80,'resourceName':resource.text,'pageOrTestRange':range.text});
                if(ctx.mounted)Navigator.pop(ctx);await refresh();_notify('Görev oluşturuldu.');}
              on QueuedLocally {if(ctx.mounted)Navigator.pop(ctx);_notify('Şifreli taslak kaydedildi. Bağlantı gelince Bekleyen işlemler bölümünden gönderin.');}
              catch(e){_notify('$e');}
            },child:Text(widget.api.offline?'Yerel taslak kaydet':'Görevi kaydet')),
          ])))));
    }finally{title.dispose();minutes.dispose();q.dispose();resource.dispose();range.dispose();accuracy.dispose();completion.dispose();}
  }

  Future<void> _editTask(Map<String,dynamic> task) async {
    final title=TextEditingController(text:'${task['title']}');
    final minutes=TextEditingController(text:'${task['minutes']}');
    final question=TextEditingController(text:'${task['questionGoal']??0}');
    final resource=TextEditingController(text:'${task['resourceName']??''}'),range=TextEditingController(text:'${task['pageOrTestRange']??''}'),accuracy=TextEditingController(text:'${task['minAccuracy']??50}'),completion=TextEditingController(text:'${task['minCompletion']??80}');var approval='${task['approvalMode']??'manual'}';
    var subject='${task['subject']}';var priority='${task['priority']??'medium'}';
    var kind='${task['kind']??'practice'}';var difficulty='${task['difficulty']??'medium'}';
    var date=DateTime.tryParse('${task['date']}')??DateTime.now();
    try{await showFormSheet<void>(context:context,isScrollControlled:true,showDragHandle:true,
      builder:(outer)=>StatefulBuilder(builder:(ctx,setSheet)=>_sheet(ctx,'Görevi düzenle',Column(mainAxisSize:MainAxisSize.min,children:[
        _field(title,'Başlık',required:true),_field(minutes,'Dakika',numeric:true),
        _field(question,'Soru hedefi',numeric:true),if(coach&&rows('coachingResources').isNotEmpty)_resourcePicker(resource),_field(resource,'Kaynak kitap'),_field(range,'Sayfa / test aralığı'),
        _dropdown('Onay politikası',approval,['manual','direct','conditional'],(v)=>setSheet(()=>approval=v)),_field(accuracy,'Minimum doğruluk %',numeric:true),_field(completion,'Minimum gerçekleşme %',numeric:true),
        _dropdown('Ders',subject,{subject,..._subjectChoices()}.toList(),(v)=>setSheet(()=>subject=v)),
        _dropdown('Tür',kind,['practice','review','exam','reading'],(v)=>setSheet(()=>kind=v)),
        _dropdown('Öncelik',priority,['low','medium','high'],(v)=>setSheet(()=>priority=v)),
        _dropdown('Zorluk',difficulty,['easy','medium','hard'],(v)=>setSheet(()=>difficulty=v)),
        OutlinedButton.icon(onPressed:()async{
          final chosen=await showDatePicker(context:ctx,initialDate:date,firstDate:DateTime(2024),lastDate:DateTime(2036));
          if(chosen!=null)setSheet(()=>date=chosen);
        },icon:const Icon(Icons.calendar_month),label:Text(_date(date))),
        FilledButton(onPressed:()async{
          final m=int.tryParse(minutes.text);final q=int.tryParse(question.text);
          if(title.text.trim().length<2||m==null||m<5||m>900||q==null||q<0||q>3000){
            _notify('Başlığı, süreyi ve soru sayısını kontrol edin.');return;}
          try{await widget.api.editTask('${task['id']}',{'date':_date(date),'subject':subject,
            'title':title.text.trim(),'minutes':m,'questionGoal':q,'topicId':task['topicId'],
            'kind':kind,'priority':priority,'difficulty':difficulty,'approvalMode':approval,'minAccuracy':int.tryParse(accuracy.text)??50,'minCompletion':int.tryParse(completion.text)??80,'resourceName':resource.text,'pageOrTestRange':range.text});
            if(ctx.mounted)Navigator.pop(ctx);await refresh();}
          catch(e){_notify('$e');}
        },child:const Text('Değişiklikleri kaydet')),
      ]))));
    }finally{title.dispose();minutes.dispose();question.dispose();resource.dispose();range.dispose();accuracy.dispose();completion.dispose();}
  }

  Future<void> _newGoal() async {
    final minutes=TextEditingController(text:'900');
    final questions=TextEditingController(text:'0');
    final start=DateTime.now().subtract(Duration(days:DateTime.now().weekday-1));
    try {await showFormSheet<void>(context:context,isScrollControlled:true,showDragHandle:true,
      builder:(outer)=>_sheet(outer,'Haftalık hedef',Column(mainAxisSize:MainAxisSize.min,children:[
        Text('Hafta başlangıcı: ${_date(start)}'),
        _field(minutes,'Hedef dakika',numeric:true),_field(questions,'Hedef soru',numeric:true),
        FilledButton(onPressed:()async{
          final m=int.tryParse(minutes.text);final q=int.tryParse(questions.text);
          if(m==null||q==null||m<0||m>50000||q<0||q>50000){_notify('Geçerli hedefler girin.');return;}
          try{await widget.api.setGoal({'studentId':sid,'periodType':'week','periodStart':_date(start),
            'minutesGoal':m,'questionsGoal':q,'examsGoal':0});
            if(outer.mounted)Navigator.pop(outer);await refresh();}
          catch(e){_notify('$e');}
        },child:const Text('Hedefi kaydet')),
      ])));
    }finally{minutes.dispose();questions.dispose();}
  }

  Future<void> _showSuggestions() async {
    try {
      final result=await widget.api.suggestions(sid);
      if(!mounted)return;
      final suggestions=records(result['suggestions']);
      await showFormSheet<void>(context:context,isScrollControlled:true,showDragHandle:true,
        builder:(ctx)=>_sheet(ctx,'Açıklanabilir plan önerileri',Column(mainAxisSize:MainAxisSize.min,children:[
          if(suggestions.isEmpty)const Text('Henüz öneri için yeterli eksik konu verisi yok.'),
          for(final s in suggestions.take(10))ListTile(title:Text('${s['subject']} · ${s['title']}'),
            subtitle:Text('${s['suggestion']} · Puan ${s['score']}')),
          const Text('Öneriler görev olarak otomatik atanmaz.',style:TextStyle(fontSize:12,)),
        ])));
    }catch(e){_notify('$e');}
  }

  List<String> _subjectChoices() {
    final all=rows('topics').map((t)=>'${t['subject']}').toSet().toList()..sort();
    return {'Matematik',...all,'Türkçe','Fen','Sosyal','Yabancı Dil','Diğer'}.toList();
  }

  List<(String,int)> _examSections(String kind) {
    if(kind=='TYT')return [('Türkçe',40),('Sosyal',20),('Matematik',40),('Fen',20)];
    if(kind=='YDT')return [('Yabancı Dil',80)];
    switch(student['track']) {
      case 'Sayısal':return [('Matematik',40),('Fizik',14),('Kimya',13),('Biyoloji',13)];
      case 'Eşit Ağırlık':return [('Matematik',40),('Edebiyat',24),('Tarih-1',10),('Coğrafya-1',6)];
      case 'Sözel':return [('Edebiyat',24),('Tarih-1',10),('Coğrafya-1',6),('Tarih-2',11),('Coğrafya-2',11),('Felsefe',12),('Din',6)];
      default:return [];
    }
  }

  Future<void> _review(String kind, Map<String,dynamic> record) async {
    if(!coach||syncFailed||busy)return;
    final feedback=TextEditingController();
    final result=kind=='task'?rows('taskResults').where((r)=>r['taskId']==record['id']).firstOrNull:record['payload'];
    try{
      final decision=await showFormDialog<String>(context:context,builder:(ctx)=>AlertDialog(
        title:Text(kind=='task'?'Görev incele':'Deneme incele'),
        content:SingleChildScrollView(child:Column(mainAxisSize:MainAxisSize.min,children:[
          Text(kind=='task'?"${record['title']}\nHedef: ${record['minutes']} dk / ${record['questionGoal']} soru\nGerçek: ${result?['actualMinutes']} dk · ${result?['correct']} D / ${result?['wrong']} Y / ${result?['blank']} B\n${result?['note']??''}":"${result?['examName']} · ${result?['date']}\n${records(result?['subjects']).map((s)=>"${s['name']}: ${s['correct']} D / ${s['wrong']} Y").join('\n')}"),
          TextField(controller:feedback,maxLength:1000,maxLines:3,decoration:const InputDecoration(labelText:'Geri bildirim (iade için zorunlu)')),
        ])),actions:[TextButton(onPressed:()=>Navigator.pop(ctx),child:const Text('Vazgeç')),TextButton(onPressed:(){if(feedback.text.trim().isEmpty){_notify('İade gerekçesi zorunlu.');return;}Navigator.pop(ctx,'returned');},child:const Text('İade et')),FilledButton(onPressed:()=>Navigator.pop(ctx,'approved'),child:const Text('Onayla'))]));
      if(decision==null)return;
      await execute(() async {if(kind=='task'){await widget.api.reviewTask('${record['id']}',decision,feedback.text,record['version'] as int);}else{await widget.api.reviewExam('${record['id']}',decision,feedback.text);}},message:'Koç değerlendirmesi kaydedildi.');
    }finally{feedback.dispose();}
  }

  Widget _reviewInbox(){final tasks=rows('tasks').where((t)=>t['reviewStatus']=='submitted');final exams=rows('examSubmissions').where((e)=>e['status']=='submitted');return _panel(Column(crossAxisAlignment:CrossAxisAlignment.start,children:[
    Text('İnceleme merkezi · ${tasks.length+exams.length} bekliyor',style:const TextStyle(fontWeight:FontWeight.w800)),
    for(final t in tasks)ListTile(title:Text('${t['title']}'),subtitle:Text('Öğrenci: ${students.where((s)=>s['id']==t['studentId']).firstOrNull?['name']??''}'),trailing:TextButton(onPressed:()=>_review('task',t),child:const Text('İncele'))),
    for(final e in exams)ListTile(title:Text('${e['payload']['examName']}'),subtitle:Text('Öğrenci deneme bildirimi'),trailing:TextButton(onPressed:()=>_review('exam',e),child:const Text('İncele'))),
    if(tasks.isEmpty&&exams.isEmpty)const Text('İnceleme bekleyen kayıt yok.'),
  ]));}

  Widget _examsPage() {
    if(student.isEmpty)return const PusulaEmpty(title:'Öğrenci seçilmedi',description:'Devam etmek için bir öğrenci seçin veya ekleyin.',icon:Icons.person_outline);
    final exams=latestExams(forStudent('exams'),examType,count:5);
    final values=exams.map(totalNet).toList();
    final drop=values.length<2?null:values.last-values[values.length-2];
    return Column(crossAxisAlignment:CrossAxisAlignment.stretch,children:[
      _h('Deneme analizi',note:'TYT / AYT / YDT · Onaylı denemeler'),
      for(final e in forStudent('examSubmissions'))ListTile(title:Text('${e['payload']['examName']}'),subtitle:Text('${e['status']} · ${e['feedback']}'),trailing:coach&&e['status']=='submitted'?TextButton(onPressed:()=>_review('exam',e),child:const Text('İncele')):null),
      Wrap(spacing:8,children:[for(final kind in ['TYT','AYT','YDT']) ChoiceChip(
        label:Text(kind),selected:examType==kind,onSelected:(_)=>setState(()=>examType=kind))]),
      const SizedBox(height:12),
      if(canEdit) ...[FilledButton.icon(onPressed:_newExam,icon:const Icon(Icons.add_chart),label:const Text('Deneme kaydet')),
        const SizedBox(height:12)],
      Row(children:[_metric('Son net',values.isEmpty?'—':values.last.toStringAsFixed(2),Icons.bar_chart,_blue),
        const SizedBox(width:10),_metric('Son fark',drop==null?'—':drop.toStringAsFixed(2),Icons.trending_up,drop!=null&&drop<0?_red:_mint)]),
      const SizedBox(height:12),
      _panel(Column(crossAxisAlignment:CrossAxisAlignment.start,children:[
        const Text('Son 5 toplam net',style:TextStyle(fontWeight:FontWeight.w800,)),
        const SizedBox(height:12),
        if(values.isEmpty)const Text('Bu türde henüz deneme yok.'),
        if(values.isNotEmpty)SizedBox(height:180,child:_SparkChart(values:values)),
      ]),color:_blue),
      const SizedBox(height:12),
      for(final exam in exams.reversed) ...[_panel(Column(crossAxisAlignment:CrossAxisAlignment.start,children:[
        Text('${exam['examName']??examType} · ${exam['date']}',style:const TextStyle(fontWeight:FontWeight.w800)),
        const SizedBox(height:4),Text('Toplam ${totalNet(exam).toStringAsFixed(2)} net'),
        ...records(exam['subjects']).map((section)=>Padding(padding:const EdgeInsets.only(top:5),
          child:Text('${section['name']}: ${netOf(section).toStringAsFixed(2)} net',style:const TextStyle()))),
        if(canEdit) Align(alignment:Alignment.centerRight,child:TextButton.icon(onPressed:()=>_examErrors(exam),
          icon:const Icon(Icons.rule),label:const Text('Konu hatalarını işle'))),
      ]),color:_mint),const SizedBox(height:10)],
      const Text('Net = doğru − yanlış/4. Puan ve sıralama tahmini üretilmez.',
        style:TextStyle(fontSize:12)),
    ]);
  }

  Future<void> _newExam() async {
    if(_examSections(examType).isEmpty) {_notify('Bu alanda AYT türü desteklenmiyor.');return;}
    final date=DateTime.now();
    final name=TextEditingController(text:'${_date(date)} $examType');
    final sections=_examSections(examType);
    final rights=List.generate(sections.length,(_)=>TextEditingController(text:'0'));
    final wrongs=List.generate(sections.length,(_)=>TextEditingController(text:'0'));
    final form=GlobalKey<FormState>();
    try{await showFormSheet<void>(context:context,isScrollControlled:true,showDragHandle:true,
      builder:(ctx)=>_sheet(ctx,'$examType denemesi',Form(key:form,child:Column(mainAxisSize:MainAxisSize.min,children:[
        _field(name,'Deneme adı',required:true),
        Text('Tarih: ${_date(date)}'),const SizedBox(height:10),
        for(var i=0;i<sections.length;i++) ...[
          Align(alignment:Alignment.centerLeft,child:Text('${sections[i].$1} (${sections[i].$2} soru)',
            style:const TextStyle(fontWeight:FontWeight.w800,))),
          Row(children:[Expanded(child:_field(rights[i],'Doğru',numeric:true)),const SizedBox(width:10),
            Expanded(child:_field(wrongs[i],'Yanlış',numeric:true))]),
        ],
        FilledButton(onPressed:()async{
          if(!(form.currentState?.validate()??false))return;
          final results=<Map<String,dynamic>>[];
          for(var i=0;i<sections.length;i++){
            final c=int.tryParse(rights[i].text);final w=int.tryParse(wrongs[i].text);
            if(c==null||w==null||c<0||w<0||c+w>sections[i].$2){
              _notify('${sections[i].$1}: doğru + yanlış en fazla ${sections[i].$2} olabilir.');return;}
            results.add({'name':sections[i].$1,'correct':c,'wrong':w});
          }
          try{await widget.api.createExam({'studentId':sid,'date':_date(date),'type':examType,
            'examName':name.text.trim(),'subjects':results});
            if(ctx.mounted)Navigator.pop(ctx);await refresh();_notify('Deneme kaydedildi.');}
          catch(e){_notify('$e');}
        },child:const Text('Denemeyi kaydet')),
      ]))));
    }finally{name.dispose();for(final c in [...rights,...wrongs]){c.dispose();}}
  }

  Future<void> _examErrors(Map<String,dynamic> exam) async {
    final topics=rows('topics').where((t)=>t['examType']==exam['type']).toList();
    if(topics.isEmpty){_notify('Bu sınav türünde konu bulunamadı.');return;}
    var topicId='${topics.first['id']}';
    final wrong=TextEditingController(text:'1');final blank=TextEditingController(text:'0');
    try{await showFormSheet<void>(context:context,isScrollControlled:true,showDragHandle:true,
      builder:(outer)=>StatefulBuilder(builder:(ctx,setSheet)=>_sheet(ctx,'Deneme konu hatası',Column(mainAxisSize:MainAxisSize.min,children:[
        _dropdown('Konu',topicId,topics.map((t)=>'${t['id']}').toList(),(v)=>setSheet(()=>topicId=v),
          labels:{for(final t in topics)'${t['id']}':'${t['subject']} · ${t['title']}'}),
        _field(wrong,'Yanlış sayısı',numeric:true),_field(blank,'Boş sayısı',numeric:true),
        const Text('Bu işlem denemenin daha önce kaydedilen konu hata listesini değiştirir.',style:TextStyle(fontSize:12,)),
        FilledButton(onPressed:() async {
          final w=int.tryParse(wrong.text);final b=int.tryParse(blank.text);
          if(w==null||b==null||w<0||b<0||w>80||b>80){_notify('Geçerli yanlış/boş sayısı girin.');return;}
          final prior=rows('examErrors').where((e)=>e['examId']==exam['id']&&e['topicId']!=topicId)
              .map((e)=><String,dynamic>{'topicId':e['topicId'],'wrongCount':e['wrongCount'],
                'blankCount':e['blankCount'],'note':''}).toList();
          prior.add({'topicId':topicId,'wrongCount':w,'blankCount':b,'note':''});
          if(prior.length>40){_notify('Deneme için en fazla 40 konu hata kaydı olabilir.');return;}
          try{await widget.api.saveExamErrors('${exam['id']}',prior);
            if(ctx.mounted)Navigator.pop(ctx);await refresh();}
          catch(e){_notify('$e');}
        },child:const Text('Konu hatasını kaydet')),
      ]))));
    }finally{wrong.dispose();blank.dispose();}
  }

  Widget _followPage(){
    final tabs=['Konular','Görüşmeler','Mesajlar','Bildirimler',if(coach)'Ekip'];
    return Column(crossAxisAlignment:CrossAxisAlignment.stretch,children:[
      _h('Koçluk takibi'),
      SingleChildScrollView(scrollDirection:Axis.horizontal,child:Row(children:[
        for(var i=0;i<tabs.length;i++)Padding(padding:const EdgeInsets.only(right:7),child:ChoiceChip(
          label:Text(tabs[i]),selected:followPage==i,onSelected:(_)=>setState(()=>followPage=i))),
      ])),const SizedBox(height:13),
      if(followPage==0)_topicsFollow(),
      if(followPage==0 && sid.isNotEmpty) MeasurementPanel(api:widget.api,snapshot:data,
        studentId:sid,canInput:false,canVerify:coach,onChanged:refresh,mode:'topics',topicIds:_followTopicIds),
      if(followPage==1)_meetingsFollow(),
      if(followPage==2)_messagesFollow(),
      if(followPage==3)_notificationsFollow(),
      if(followPage==4&&coach)_teamFollow(),
    ]);
  }

  Widget _topicsFollow(){
    if(student.isEmpty)return const PusulaEmpty(title:'Öğrenci seçilmedi',description:'Devam etmek için bir öğrenci seçin veya ekleyin.',icon:Icons.person_outline);
    final topicStates=forStudent('studentTopics').where((t)=>_followTopicIds.contains('${t['topicId']}')).toList();
    final linked=forStudent('tasks').where((t)=>_followTopicIds.contains('${t['topicId']}')).toList();
    final assigned={...topicStates.map((t)=>t['topicId']),...linked.map((t)=>t['topicId'])};
    final topics=rows('topics').where((t)=>_followTopicIds.contains('${t['id']}')&&assigned.contains(t['id'])).toList();
    return Column(crossAxisAlignment:CrossAxisAlignment.stretch,children:[
      _h('Konu takibi',note:'Derse özel konu durumları'),
      Wrap(spacing:8,children:[for(final e in ['TYT','AYT','YDT'])ChoiceChip(label:Text(e),selected:followExam==e,onSelected:(_)=>setState((){followExam=e;followLesson='';}))]),
      Wrap(spacing:8,children:[for(final l in _followLessons)ChoiceChip(label:Text(l),selected:_selectedLesson==l,onSelected:(_)=>setState(()=>followLesson=l))]),
      if(canEdit) ...[
        FilledButton.icon(onPressed:()=>_newTask(presetKind:'missing'),icon:const Icon(Icons.playlist_add),label:const Text('Eksik konu görevi ata')),
        TextButton(onPressed:_updateTopic,child:const Text('Konu takip durumunu düzenle')),
        if(coach) ...[const SizedBox(height:7),OutlinedButton.icon(onPressed:_createTopic,
          icon:const Icon(Icons.create_new_folder_outlined),label:const Text('Yeni özel konu ekle'))],
        const SizedBox(height:13)],
      _decisionTopicsCard(),
      const SizedBox(height: 10),
      for(final topic in topics)...[_panel(Column(crossAxisAlignment:CrossAxisAlignment.stretch,children:[
        Text('${topic['title']}',style:const TextStyle(fontWeight:FontWeight.w800)),
        Text('${_lesson(topic)} · ${topicStates.where((t)=>t['topicId']==topic['id']).firstOrNull?['status']??'Görev atandı'} · Tekrar: ${topicStates.where((t)=>t['topicId']==topic['id']).firstOrNull?['nextReview']??'—'}'),
        if(canEdit&&topicStates.any((t)=>t['topicId']==topic['id']&&t['status']!='mastered'))OutlinedButton(onPressed:()=>_newTask(presetTopic:topic,presetKind:topicStates.any((t)=>t['topicId']==topic['id']&&t['status']=='review')?'repeat':'missing'),child:const Text('Görev ata')),
        const Text('Tanımlanan görevler',style:TextStyle(fontWeight:FontWeight.bold)),
        for(final task in linked.where((t)=>t['topicId']==topic['id']))...[
          Text('${task['title']} · ${task['date']} · ${task['minutes']} dk / ${task['questionGoal']??0} soru'),
          for(final r in forStudent('taskResults').where((r)=>r['taskId']==task['id']))Text('Sonuç: ${r['actualMinutes']} dk · ${r['correct']} D / ${r['wrong']} Y / ${r['blank']} B'),
          Text(const {'assigned':'Öğrenci girişi bekleniyor','submitted':'Koç onayı bekliyor','returned':'Düzeltme istendi','approved':'Koç onayladı','legacy':'Geçmiş kayıt'}[task['reviewStatus']]??'Durum bilinmiyor'),
          if(coach&&task['reviewStatus']=='submitted')TextButton(onPressed:()=>_review('task',task),child:const Text('İncele')),
        ],
        const Text('Öğrenci ölçümleri',style:TextStyle(fontWeight:FontWeight.bold)),
        for(final r in forStudent('topicAssessments').where((r)=>r['topicId']==topic['id']))Text('${r['date']} · ${r['correct']} D / ${r['wrong']} Y / ${r['blank']} B · ${r['actualMinutes']??0} dk'),
      ])),const SizedBox(height:9)],
      if(topics.isEmpty)const PusulaEmpty(title:'Tanımlanan konu yok',description:'Seçili ders için eksik konu girerek başlayın.',icon:Icons.menu_book_outlined),
    ]);
  }

  Future<void> _createTopic() async {
    final unit=TextEditingController();final title=TextEditingController();
    final subject=TextEditingController(text:'Matematik');
    var type='TYT';
    try{await showFormSheet<void>(context:context,isScrollControlled:true,showDragHandle:true,
      builder:(outer)=>StatefulBuilder(builder:(ctx,setSheet)=>_sheet(ctx,'Özel konu ekle',Column(mainAxisSize:MainAxisSize.min,children:[
        _dropdown('Sınav türü',type,['TYT','AYT','YDT'],(v)=>setSheet(()=>type=v)),
        _field(subject,'Ders',required:true),_field(unit,'Ünite',required:true),_field(title,'Konu adı',required:true),
        FilledButton(onPressed:()async{
          if(subject.text.trim().length<2||unit.text.trim().length<2||title.text.trim().length<2){
            _notify('Ders, ünite ve konu adını girin.');return;}
          try{await widget.api.createTopic({'examType':type,'subject':subject.text.trim(),
            'unit':unit.text.trim(),'title':title.text.trim()});
            if(ctx.mounted)Navigator.pop(ctx);await refresh();}
          catch(e){_notify('$e');}
        },child:const Text('Konuyu kaydet')),
      ]))));
    }finally{subject.dispose();unit.dispose();title.dispose();}
  }

  Future<void> _updateTopic() async {
    final topics=rows('topics').where((t)=>_followTopicIds.contains('${t['id']}')).toList();
    if(topics.isEmpty){_notify('Konu kataloğu boş.');return;}
    var topicId='${topics.first['id']}';var status='missing';var priority='medium';
    try{await showFormSheet<void>(context:context,isScrollControlled:true,showDragHandle:true,
      builder:(outer)=>StatefulBuilder(builder:(ctx,setSheet)=>_sheet(ctx,'Konu durumu',Column(mainAxisSize:MainAxisSize.min,children:[
        _dropdown('Konu',topicId,topics.map((t)=>'${t['id']}').toList(),(v)=>setSheet(()=>topicId=v),
          labels:{for(final t in topics)'${t['id']}':'${t['examType']} · ${t['subject']} · ${t['title']}'}),
        _dropdown('Durum',status,['missing','learning','review'],(v)=>setSheet(()=>status=v)),
        _dropdown('Öncelik',priority,['low','medium','high'],(v)=>setSheet(()=>priority=v)),
        FilledButton(onPressed:() async {
          try{await widget.api.changeTopic(sid,topicId,{'status':status,'priority':priority,'nextReview':null,'notes':''});
            if(ctx.mounted)Navigator.pop(ctx);await refresh();}
          catch(e){_notify('$e');}
        },child:const Text('Konu durumunu kaydet')),
      ]))));
    }catch(e){_notify('$e');}
  }

  Widget _meetingsFollow(){
    final list=forStudent('meetings')..sort((a,b)=>'${b['date']}'.compareTo('${a['date']}'));
    return Column(crossAxisAlignment:CrossAxisAlignment.stretch,children:[
      _h('Koç görüşmeleri'),
      if(canEdit)...[FilledButton.icon(onPressed:_newMeeting,icon:const Icon(Icons.add),label:const Text('Görüşme ekle')),const SizedBox(height:10)],
      for(final m in list)...[_panel(Column(crossAxisAlignment:CrossAxisAlignment.start,children:[
        Text('${m['date']} ${m['time']}',style:const TextStyle(fontWeight:FontWeight.w800,)),
        Text('${m['topic']}'),
        if('${m['decisions']??''}'.isNotEmpty)Text('Kararlar: ${m['decisions']}'),
        if('${m['nextSteps']??''}'.isNotEmpty)Text('Sonraki adım: ${m['nextSteps']}'),
      ])),const SizedBox(height:10)],
      if(list.isEmpty)const PusulaEmpty(title:'Görüşme yok',description:'Henüz görüşme bulunmuyor.',icon:Icons.event_outlined),
    ]);
  }

  Future<void> _newMeeting() async {
    final topic=TextEditingController();final agenda=TextEditingController();
    final decisions=TextEditingController();final next=TextEditingController();
    final private=TextEditingController();final shared=TextEditingController();
    final now=DateTime.now();
    try{await showFormSheet<void>(context:context,isScrollControlled:true,showDragHandle:true,
      builder:(ctx)=>_sheet(ctx,'Yeni koç görüşmesi',Column(mainAxisSize:MainAxisSize.min,children:[
        _field(topic,'Görüşme konusu',required:true),_field(agenda,'Gündem',maxLines:2),
        _field(decisions,'Kararlar',maxLines:2),_field(next,'Sonraki adımlar',maxLines:2),
        if(coach)_field(private,'Koça özel not',maxLines:2),
        _field(shared,'Öğrenciyle paylaşılacak özet',maxLines:2),
        FilledButton(onPressed:()async {
          if(topic.text.trim().length<2){_notify('Konu girin.');return;}
          try{await widget.api.createMeeting({'studentId':sid,'date':_date(now),
            'time':'${now.hour.toString().padLeft(2,'0')}:${now.minute.toString().padLeft(2,'0')}',
            'topic':topic.text.trim(),'agenda':agenda.text.trim(),'decisions':decisions.text.trim(),
            'nextSteps':next.text.trim(),'privateNotes':coach?private.text.trim():'',
            'sharedSummary':shared.text.trim()});
            if(ctx.mounted)Navigator.pop(ctx);await refresh();}
          catch(e){_notify('$e');}
        },child:const Text('Görüşmeyi kaydet')),
      ])));
    }finally{for(final c in [topic,agenda,decisions,next,private,shared]){c.dispose();}}
  }

  Widget _messagesFollow(){
    final list=forStudent('motivation');
    return Column(crossAxisAlignment:CrossAxisAlignment.stretch,children:[
      _h('Motivasyon mesajları'),
      if(canEdit)...[FilledButton.icon(onPressed:_newMotivation,icon:const Icon(Icons.favorite_border),label:const Text('Öğrenciye mesaj gönder')),
        const SizedBox(height:10)],
      for(final m in list)...[_panel(ListTile(title:Text('${m['message']}'),subtitle:Text('${m['createdAt']??''}'))),const SizedBox(height:9)],
      if(list.isEmpty)const PusulaEmpty(title:'Mesaj yok',description:'Henüz mesaj yok.',icon:Icons.chat_bubble_outline),
    ]);
  }

  Future<void> _newMotivation() async {
    final message=TextEditingController();
    try{await showFormSheet<void>(context:context,isScrollControlled:true,showDragHandle:true,
      builder:(ctx)=>_sheet(ctx,'Motivasyon notu',Column(mainAxisSize:MainAxisSize.min,children:[
        _field(message,'Öğrenciye mesaj',maxLines:3,required:true),
        FilledButton(onPressed:()async{
          if(message.text.trim().length<2||message.text.length>700){_notify('2–700 karakterlik mesaj girin.');return;}
          try{await widget.api.createMotivation(sid,message.text.trim());
            if(ctx.mounted)Navigator.pop(ctx);await refresh();}
          catch(e){_notify('$e');}
        },child:const Text('Mesajı gönder')),
      ])));
    }finally{message.dispose();}
  }

  Widget _notificationsFollow(){
    final notes=rows('notifications');
    final unread=notes.where((n)=>n['readAt']==null).toList();
    return Column(crossAxisAlignment:CrossAxisAlignment.stretch,children:[
      _h('Bildirimler',note:'${unread.length} okunmamış'),
      if(unread.isNotEmpty)OutlinedButton.icon(onPressed:()=>execute(
        ()=>widget.api.markNotificationsRead(unread.map((n)=>'${n['id']}').toList()),message:'Bildirimler okundu.'),
        icon:const Icon(Icons.done_all),label:const Text('Tümünü okundu işaretle')),
      const SizedBox(height:11),
      for(final n in notes)...[_panel(ListTile(leading:Icon(n['readAt']==null?Icons.notifications_active:Icons.notifications_none,color:_blue),
        title:Text('${n['title']}'),subtitle:Text('${n['body']}'))),const SizedBox(height:8)],
      if(notes.isEmpty)const PusulaEmpty(title:'Bildirim yok',description:'Henüz bildirim yok.',icon:Icons.notifications_none),
    ]);
  }

  Widget _teamFollow(){
    final staff=rows('staff');
    return Column(crossAxisAlignment:CrossAxisAlignment.stretch,children:[
      _h('Ekip ve veliler',note:'Öğrenci erişimleri sunucu tarafından sınırlandırılır.'),
      FilledButton.icon(onPressed:_newTeam,icon:const Icon(Icons.group_add),label:const Text('Asistan veya veli davet et')),
      const SizedBox(height:12),
      for(final t in staff)...[_panel(ListTile(leading:const Icon(Icons.badge_outlined,color:_blue),
        title:Text('${t['name']}'),subtitle:Text('${t['email']} · ${t['role']} · ${t['assignedCount']} öğrenci'),
      )),const SizedBox(height:8)],
      if(staff.isEmpty)const PusulaEmpty(title:'Ekip bağlantısı yok',description:'Henüz veli veya asistan bağlantısı yok.',icon:Icons.group_outlined),
    ]);
  }

  Future<void> _newTeam() async {
    if(students.isEmpty){_notify('Önce bir öğrenci oluşturun.');return;}
    final name=TextEditingController();final email=TextEditingController();
    var role='parent';var chosen='${students.first['id']}';var editable=false;
    try{await showFormSheet<void>(context:context,isScrollControlled:true,showDragHandle:true,
      builder:(outer)=>StatefulBuilder(builder:(ctx,setSheet)=>_sheet(ctx,'Ekip / veli daveti',Column(mainAxisSize:MainAxisSize.min,children:[
        _field(name,'Ad soyad',required:true),_field(email,'E-posta',required:true,email:true),
        _dropdown('Rol',role,['parent','assistant'],(v)=>setSheet(()=>role=v)),
        _dropdown('Atanacak öğrenci',chosen,students.map((s)=>'${s['id']}').toList(),
          (v)=>setSheet(()=>chosen=v),labels:{for(final s in students)'${s['id']}':'${s['name']}'}),
        if(role=='assistant')SwitchListTile(title:const Text('Düzenleme yetkisi'),value:editable,
          onChanged:(v)=>setSheet(()=>editable=v)),
        FilledButton(onPressed:()async{
          if(name.text.trim().length<2||!email.text.contains('@')){_notify('Ad ve e-posta girin.');return;}
          try{final res=await widget.api.createTeamMember({'name':name.text.trim(),
            'email':email.text.trim().toLowerCase(),'role':role,'studentIds':[chosen],
            'canEdit':role=='assistant'&&editable});
            if(ctx.mounted)Navigator.pop(ctx);await refresh();
            await _showInvitation(email.text, res['invitation'] as String?);}
          catch(e){_notify('$e');}
        },child:const Text('Daveti oluştur')),
      ]))));
    }finally{name.dispose();email.dispose();}
  }

  Widget _sheet(BuildContext ctx,String title,Widget content) => SafeArea(
    child:SingleChildScrollView(padding:EdgeInsets.fromLTRB(20,8,20,MediaQuery.viewInsetsOf(ctx).bottom+28),
      child:Column(mainAxisSize:MainAxisSize.min,crossAxisAlignment:CrossAxisAlignment.stretch,children:[
        Text(title,style:const TextStyle(fontSize:22,fontWeight:FontWeight.w900,)),
        const SizedBox(height:14),content,
      ])));

  Widget _field(TextEditingController c,String label,{bool required=false,bool numeric=false,
    bool email=false,int maxLines=1}) => Padding(padding:const EdgeInsets.only(bottom:12),
      child:TextFormField(controller:c,maxLines:maxLines,keyboardType:numeric ?
        const TextInputType.numberWithOptions(decimal:true):email?TextInputType.emailAddress:TextInputType.text,
        decoration:InputDecoration(labelText:label),
        validator:(v){if(required&&(v??'').trim().isEmpty)return 'Zorunlu alan';
          if(email && (v??'').isNotEmpty && !RegExp(r'^[^\s@]+@[^\s@]+\.[^\s@]+$').hasMatch(v!))return 'Geçersiz e-posta';
          return null;},
      ));

  Widget _dropdown(String label,String value,List<String> values,void Function(String) change,
    {Map<String,String>? labels}) => Padding(padding:const EdgeInsets.only(bottom:12),
      child:DropdownButtonFormField<String>(key:ValueKey('$label-$value'),initialValue:value,
        isExpanded:true,menuMaxHeight:360,decoration:InputDecoration(labelText:label),
        items:values.map((v)=>DropdownMenuItem<String>(value:v,child:Text(labels?[v]??v,overflow:TextOverflow.ellipsis))).toList(),
        onChanged:(v){if(v!=null)change(v);}));
}

