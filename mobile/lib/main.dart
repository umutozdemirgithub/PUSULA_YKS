import 'dart:math' as math;
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'premium_ui.dart';
import 'design_system.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'api.dart';
import 'background_sync.dart';
import 'push_ui.dart';
import 'server_settings.dart';
import 'coaching_ui.dart';
import 'metrics.dart';
import 'coach_home.dart';
import 'measurement_ui.dart';
import 'form_routes.dart';

part 'net_chart.dart';
part 'invite_activation.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const PusulaApp());
}

const ink = Color(0xFF17284B);
const blue = Color(0xFF2C79F4);
const roseNeon = Color(0xFFEC4CB5);
const skyNeon = Color(0xFF3B8DFF);
const mintNeon = Color(0xFF04C9B6);
const soft = Color(0xFFF1F5FC);
const green = Color(0xFF16826F);
const coral = Color(0xFFD66343);

String taskReviewLabel(dynamic status) => const {'assigned':'Öğrenci girişi bekleniyor','submitted':'Koç onayı bekliyor','returned':'Düzeltme istendi','approved':'Koç onayladı','legacy':'Geçmiş kayıt'}[status] ?? 'Durum bilinmiyor';

class PusulaApp extends StatefulWidget {
  const PusulaApp({super.key, this.apiOverride});
  final PusulaApi? apiOverride;
  @override
  State<PusulaApp> createState() => _PusulaAppState();
}

class _PusulaAppState extends State<PusulaApp> with WidgetsBindingObserver {
  late PusulaApi api = widget.apiOverride ?? PusulaApi();
  bool _serverSettingsOpen=false;
  bool _serverReady=true;
  final navigatorKey=GlobalKey<NavigatorState>();
  final messengerKey=GlobalKey<ScaffoldMessengerState>();
  ThemeMode themeMode=ThemeMode.system;
  final preferences=const FlutterSecureStorage();
  bool get isDark => themeMode==ThemeMode.dark || (themeMode==ThemeMode.system && WidgetsBinding.instance.platformDispatcher.platformBrightness==Brightness.dark);
  Color get surface => isDark?const Color(0xFF1C2739):Colors.white;
  Future<void> setTheme(ThemeMode mode) async {
    if(mounted)setState(()=>themeMode=mode);
    try{await preferences.write(key:'pusula_theme',value:mode.name);}catch(_){}
  }
  Future<void> restoreTheme() async {
    try{final saved=await preferences.read(key:'pusula_theme');if(mounted)setState(()=>themeMode=ThemeMode.values.firstWhere((x)=>x.name==saved,orElse:()=>ThemeMode.system));}catch(_){}
  }
  Widget themeMenu()=>PopupMenuButton<ThemeMode>(tooltip:'Görünüm',icon:const Icon(Icons.contrast),onSelected:setTheme,itemBuilder:(_)=>const [PopupMenuItem(value:ThemeMode.system,child:Text('Sistem')),PopupMenuItem(value:ThemeMode.light,child:Text('Açık')),PopupMenuItem(value:ThemeMode.dark,child:Text('Koyu'))]);
  final emailInput = TextEditingController();
  final passwordInput = TextEditingController();
  Map<String, dynamic>? user;
  Map<String, dynamic>? data;
  String? studentId;
  String? problem;
  int tab = 0;
  bool loading = true;
  Timer? _offlineExpiryTimer;
  bool _foreground=true;
  DateTime? lastSync;
  bool syncFailed = false;
  bool refreshing = false;
  bool submitting = false;
  String examKind = 'TYT';
  String examSubject = 'Toplam';
  String topicExam = 'TYT';
  String topicLesson = '';

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    restoreTheme();
    _restore();
    _offlineExpiryTimer = Timer.periodic(const Duration(seconds:30), (_) { _checkOfflineExpiry(); if(!_serverSettingsOpen && _foreground && mounted && user?['role']=='student' && !refreshing && !submitting && navigatorKey.currentState?.canPop()==false) { unawaited(_refresh(quiet:true)); } });
  }

  void _checkOfflineExpiry() {
    if(mounted && user!=null && api.offlineExpired) {
      setState(() {user=null; data=null; studentId=null; problem='Çevrimdışı arşiv süresi doldu. Sunucuya bağlanıp yeniden giriş yapın.';});
    }
  }
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _foreground=state==AppLifecycleState.resumed;
    if(_foreground) {
      _checkOfflineExpiry();
      if (!_serverSettingsOpen && user != null && !refreshing && !submitting ) {
        unawaited(_refresh());
      }
    }
  }
  @override
  void didChangePlatformBrightness(){if(mounted&&themeMode==ThemeMode.system)setState((){});}

  @override
  void dispose() {
    _offlineExpiryTimer?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    emailInput.dispose();
    passwordInput.dispose();
    api.dispose();
    super.dispose();
  }

  Future<void> _restore() async {
    try {
      if(widget.apiOverride==null) {
        _serverReady=false;
        await api.loadServerAddress();
        _serverReady=true;
      }
      final workspace = await api.restoreWorkspace();
      if (workspace != null) {
        user = Map<String,dynamic>.from(workspace['user'] as Map);
        if (!{'student','parent','coach','assistant'}.contains(user?['role'])) {
          await api.logout(); user = null;
        } else {
          data = Map<String,dynamic>.from(workspace['data'] as Map);
          lastSync = api.lastSnapshotAt; syncFailed = api.offline;
          _chooseStudent();
        }
      }
    } catch (e) {
      problem = '$e';
      syncFailed = true;
      user = null; data = null;
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  bool _backgroundScheduled=false;
  void _chooseStudent() {
    if(widget.apiOverride==null && user?['role']=='student' && !_backgroundScheduled) {
      _backgroundScheduled=true;
      unawaited(BackgroundSync.schedule().catchError((Object _){_backgroundScheduled=false;}));
    }
    final students = records(data?['students']);
    if (students.isEmpty) {
      studentId = null;
    } else if (!students.any((e) => e['id'] == studentId)) {
      studentId = '${students.first['id']}';
    }
  }

  Future<void> _login() async {
    if (!_serverReady || _serverSettingsOpen || submitting) return;
    if (emailInput.text.trim().isEmpty || passwordInput.text.isEmpty) {
      _message('E-posta ve şifrenizi girin.');
      return;
    }
    setState(() { submitting = true; problem = null; });
    try {
      final next = await api.login(emailInput.text, passwordInput.text);
      if (!{'student', 'parent', 'coach', 'assistant'}.contains(next['role'])) {
        await api.logout();
        throw const PusulaException('Bu kullanıcı rolü desteklenmiyor.');
      }
      final fresh = await api.snapshot();
      if (!mounted) return;
      passwordInput.clear();
      setState(() { user = next; data = fresh; lastSync = DateTime.now(); syncFailed = false; problem = null; tab = 0; _chooseStudent(); });
    } catch (e) {
      if (mounted) setState(() => problem = '$e');
    } finally {
      if (mounted) setState(() => submitting = false);
    }
  }

  Future<void> _refresh({bool quiet=false}) async {
    if(refreshing || _serverSettingsOpen)return;
    final activeUser=user;
    setState(()=>refreshing=true);
    try {
    if(!quiet) await HapticFeedback.selectionClick();
    try {
      var fresh = await api.snapshot();
      if(activeUser?['role']=='student') {
        try { if(await api.autoSyncStudent()>0) fresh=await api.snapshot(); }
        on SessionExpired { rethrow; }
        on PusulaException catch(e) { if(!quiet) _message('$e'); }
      }
      if (!mounted || user!=activeUser) return;
      setState(() { data = fresh; lastSync = api.lastSnapshotAt; syncFailed = api.offline; problem = null; _chooseStudent(); });
    } on SessionExpired {
      if (mounted) setState(() { user = null; data = null; problem = 'Oturum süresi doldu. Yeniden giriş yapın.'; });
    } catch (e) {
      if (mounted) setState(() => syncFailed = true);
      if(!quiet) _message('$e');
    }
    } finally {if(mounted)setState(()=>refreshing=false);}
  }

  Future<void> _logout() async {
    await api.logout();
    _backgroundScheduled=false;
    if(widget.apiOverride==null){try{await BackgroundSync.cancel();}catch(_) {}}
    if (mounted) setState(() { user = null; data = null; studentId = null; tab = 0; lastSync = null; syncFailed = false; });
  }

  Future<void> _openServerSettings() async {
    if(_serverSettingsOpen || submitting || refreshing)return;
    _serverSettingsOpen=true;
    try {
      final old=api;
      final changed=await navigatorKey.currentState!.push<bool>(MaterialPageRoute<bool>(
        builder:(_)=>ServerSettingsPage(api:old)));
      if(!mounted || changed!=true)return;
      // Stop old scheduled work. Headless workers read the saved origin under
      // the shared sync gate, so stale workers cannot select the previous host.
      if(widget.apiOverride==null){try{await BackgroundSync.cancel();}catch(_) {}}
      if(!mounted)return;
      _backgroundScheduled=false;
      final replacement=PusulaApi();
      old.dispose();
      api=replacement;
      _serverReady=false;
      passwordInput.clear();
      emailInput.clear();
      setState((){user=null;data=null;studentId=null;tab=0;lastSync=null;syncFailed=false;problem=null;loading=true;});
      try {await api.loadServerAddress();_serverReady=true;}catch(e){problem='$e';}
      if(mounted)setState(()=>loading=false);
      if(_serverReady)_message('Sunucu adresi kaydedildi. Yeniden giriş yapın.');
    } finally {_serverSettingsOpen=false;}
  }

  void _message(String message) {
    if (!mounted) return;
    messengerKey.currentState?.showSnackBar(SnackBar(content: Text(message)));
  }

  List<Map<String, dynamic>> _rows(String key) => records(data?[key]);
  List<Map<String, dynamic>> _forStudent(String key) =>
      _rows(key).where((r) => r['studentId'] == studentId).toList();
  Map<String, dynamic> get selectedStudent {
    final students = _rows('students');
    return students.firstWhere((r) => r['id'] == studentId, orElse: () => <String, dynamic>{});
  }
  Map<String, dynamic> get insight => _forStudent('insights').isEmpty
      ? <String, dynamic>{}
      : _forStudent('insights').first;
  bool get parent => user?['role'] == 'parent';
  Color get studentAccent {
    switch (selectedStudent['profileTheme']) {
      case 'rose': return roseNeon;
      case 'sky': return skyNeon;
      case 'violet': return const Color(0xffa96aff);
      case 'lime': return const Color(0xff84ed35);
      case 'amber': return const Color(0xffffda32);
      case 'orange': return const Color(0xffff843d);
      case 'red': return const Color(0xffff435f);
      case 'burgundy': return const Color(0xffd52d72);
      case 'lilac': return const Color(0xffc5a0ff);
      case 'cyan': return const Color(0xff15e5ff);
      case 'electric': return const Color(0xff6275ff);
      default: return mintNeon;
    }
  }
  dynamic _goalFor(Map<String, dynamic> student, String examType) {
    const keys = {'TYT': 'targetTytNet', 'AYT': 'targetAytNet', 'YDT': 'targetYdtNet'};
    return student[keys[examType]];
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      debugShowCheckedModeBanner: false,
      title: 'Pusula YKS',
      navigatorKey:navigatorKey,scaffoldMessengerKey:messengerKey,
      theme:pusulaTheme(Brightness.light),darkTheme:pusulaTheme(Brightness.dark),themeMode:themeMode,
      home: loading
          ? const Scaffold(body:SafeArea(child:PusulaSkeleton()))
          : user == null ? _loginScreen() : _dashboard(),
    );
  }

  Widget _loginScreen() => Scaffold(
    body: Container(
      decoration: BoxDecoration(gradient: LinearGradient(
        begin: Alignment.topLeft, end: Alignment.bottomRight,
        colors: isDark?const [Color(0xFF101827),Color(0xFF1C2739),Color(0xFF182D36)]:const [Color(0xFFEBF5FF), Color(0xFFF4F2FF), Color(0xFFEAFDF8)])),
      child: SafeArea(child: Center(child: SingleChildScrollView(padding: const EdgeInsets.all(22),
      child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 420), child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Align(alignment:Alignment.centerRight,child:themeMenu()),
          const SizedBox(height: 18),
          Container(width: 74, height: 74, alignment: Alignment.center,
            decoration: BoxDecoration(
              gradient: const LinearGradient(colors: [mintNeon, blue, Color(0xFF7A6BF1)]),
              borderRadius: BorderRadius.circular(23),
              boxShadow: [BoxShadow(color: blue.withValues(alpha: .22), blurRadius: 28, offset: const Offset(0, 12))]),
            child: const Icon(Icons.explore_rounded, color: Colors.white, size: 40)),
          const SizedBox(height: 22),
          const Text('Pusula YKS', style: TextStyle(fontSize: 35, fontWeight: FontWeight.w900,  letterSpacing: -1)),
          const SizedBox(height: 4),
          const Text('Hedefine giden yolu birlikte yönet.', style: TextStyle()),
          const SizedBox(height: 30),
          TextField(controller: emailInput, keyboardType: TextInputType.emailAddress,
            autocorrect: false, textCapitalization: TextCapitalization.none,
            decoration: const InputDecoration(labelText: 'E-posta', prefixIcon: Icon(Icons.mail_outline))),
          const SizedBox(height: 12),
          TextField(controller: passwordInput, obscureText: true, onSubmitted: (_) => _login(),
            decoration: const InputDecoration(labelText: 'Şifre', prefixIcon: Icon(Icons.lock_outline))),
          if (problem != null) ...[
            const SizedBox(height: 14), Text(problem!, style: const TextStyle(color: coral)),
          ],
          const SizedBox(height: 20),
          FilledButton(onPressed: submitting || !_serverReady ? null : _login,
            style: FilledButton.styleFrom(minimumSize: const Size(0, 52), backgroundColor: blue),
            child: submitting ? const SizedBox(height: 22, width: 22,
              child: CircularProgressIndicator(color: Colors.white, strokeWidth: 2)) : const Text('Giriş yap')),
          const SizedBox(height: 12),
          OutlinedButton(onPressed: submitting || !_serverReady ? null : _openInvitePage, child: const Text('Koçumdan davet kodu aldım')),
          const SizedBox(height: 14),
          OutlinedButton.icon(onPressed:submitting?null:_openServerSettings,icon:const Icon(Icons.dns_outlined),label:const Text('Sunucu ayarları')),
          const SizedBox(height:6),
          Text(api.serverAddress,textAlign:TextAlign.center,style:Theme.of(context).textTheme.bodySmall),
          const SizedBox(height: 28),
          Text('Koç, asistan, öğrenci ve veli girişine açıktır.\n'
            'Gerçek veriler için HTTPS sunucusu gerekir.',
            textAlign: TextAlign.center, style: TextStyle(
              color: Theme.of(context).colorScheme.onSurfaceVariant, fontSize: 12)),
        ],
      )),
    )))),
  );

  Future<void> _openInvitePage() async {
    // A full-screen route is more reliable than a keyboard-overlaid dialog
    // on small Android screens, and keeps form validation visible.
    final activatedEmail = await navigatorKey.currentState!.push<String>(
      MaterialPageRoute<String>(
        builder: (_) => InviteActivationPage(
          api: api,
          initialEmail: emailInput.text.trim(),
        ),
      ),
    );
    if (!mounted || activatedEmail == null) return;
    setState(() {
      emailInput.text = activatedEmail;
      passwordInput.clear();
      problem = null;
    });
    _message('Hesabınız etkinleştirildi. Yeni şifrenizle giriş yapın.');
  }

  Widget _dashboard() {
    if (user?['role'] == 'coach' || user?['role'] == 'assistant') {
      return CoachHome(api: api, user: user!, initialData: data ?? <String, dynamic>{}, onLogout: _logout,onThemeChanged:setTheme,onServerSettings:_openServerSettings);
    }
    final students = _rows('students');
    return Scaffold(
      appBar: AppBar(
        title: const Text('Pusula', maxLines: 1, overflow: TextOverflow.ellipsis,
          style: TextStyle(fontWeight: FontWeight.w900, letterSpacing: -.5)),
        actions: [
          IconButton(onPressed: _refresh, tooltip: 'Yenile', icon: const Icon(Icons.refresh)),
          WorkspaceActionMenu(api: api, refresh: _refresh, onLogout: _logout,
            onThemeChanged: setTheme,onServerSettings:_openServerSettings),
        ],
      ),
      body: RefreshIndicator(onRefresh: _refresh, child: students.isEmpty
          ? ListView(padding:const EdgeInsets.all(20),children: [SyncStatus(lastSync:lastSync,failed:syncFailed),const PusulaEmpty(title:'Henüz bağlı öğrenci yok',description:'Koçunuz hesabınızı öğrenciyle ilişkilendirdiğinde çalışma alanınız burada görünecek.',icon:Icons.person_outline)])
          : ListView(physics: const AlwaysScrollableScrollPhysics(), padding: const EdgeInsets.fromLTRB(16, 8, 16, 30), children: [
              SyncStatus(lastSync:lastSync,failed:syncFailed),
        if(refreshing) const PusulaRefreshSkeleton(),
              const SizedBox(height:12),
              if (parent && students.length > 1) ...[
                DropdownButtonFormField<String>(key: ValueKey(studentId), initialValue: studentId,
                  decoration: const InputDecoration(labelText: 'Öğrenci seçin'),
                  items: students.map<DropdownMenuItem<String>>((s) => DropdownMenuItem<String>(value: '${s['id']}', child: Text('${s['name']}'))).toList(),
                  onChanged: (id) => setState(() { studentId = id; examKind = 'TYT'; examSubject = 'Toplam'; })),
                const SizedBox(height: 14),
              ],
              _studentHeadline(),
              const SizedBox(height: 18),
              if (tab == 0) _overview(),
              if (tab == 1) _tasksPage(),
              if (tab == 2) _examsPage(),
              if (tab == 3) _topicsPage(),
              if (tab == 4) _journalPage(),
              if (tab == 5 && !parent) _feedbackPage(),
              if (tab == 6) _meetingsPage(),
              if (tab == 7) _developmentPage(),
              if (tab == 8) _morePage(),
            ])),
      bottomNavigationBar: NavigationBar(selectedIndex: tab < 4 ? tab : 4,
        onDestinationSelected: (index) { HapticFeedback.selectionClick(); setState(() => tab = index == 4 ? 8 : index); },
        destinations: [
          const NavigationDestination(icon: Icon(Icons.dashboard_outlined), selectedIcon: Icon(Icons.dashboard), label: 'Bugün'),
          NavigationDestination(icon: Icon(Icons.checklist_outlined), selectedIcon: Icon(Icons.checklist), label: 'Görevler'),
          NavigationDestination(icon: Icon(Icons.show_chart), selectedIcon: Icon(Icons.insights), label: 'Denemeler'),
          NavigationDestination(icon: Icon(Icons.menu_book_outlined), selectedIcon: Icon(Icons.menu_book), label: 'Konular'),
          const NavigationDestination(icon:Icon(Icons.more_horiz),label:'Diğer'),
        ]),
    );
  }

  Widget _morePage() => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    _sectionLabel('Çalışma alanı', 'Diğer akademik işlemler'),
    if(studentId!=null) _card(ListTile(leading:const Icon(Icons.tune),title:Text(parent?'Haftalık karne':'Ek çalışmalarım'),onTap:() async {await navigatorKey.currentState!.push(MaterialPageRoute(builder:(_)=>CoachingWorkspace(api:api,role:parent?'parent':'student',studentId:studentId!,snapshot:data??{})));if(mounted)await _refresh();})),
    _card(ListTile(leading: const Icon(Icons.edit_calendar_outlined), title: const Text('Çalışma günlüğü'), trailing: const Icon(Icons.chevron_right), onTap: () => setState(() => tab = 4))),
    if (!parent) _card(ListTile(leading: const Icon(Icons.forum_outlined), title: const Text('Koç geri bildirimleri'), trailing: const Icon(Icons.chevron_right), onTap: () => setState(() => tab = 5))),
    _card(ListTile(leading: const Icon(Icons.calendar_month_outlined), title: const Text('Görüşmeler'), trailing: const Icon(Icons.chevron_right), onTap: () => setState(() => tab = 6))),
    _card(ListTile(leading: const Icon(Icons.insights_outlined), title: const Text('Gelişim'), trailing: const Icon(Icons.chevron_right), onTap: () => setState(() => tab = 7))),
  ]);

  Widget _meetingsPage() {
    final meetings = _forStudent('meetings')..sort((a,b) => '${b['date']} ${b['time']}'.compareTo('${a['date']} ${a['time']}'));
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      _sectionLabel('Görüşmelerim', 'Koçun planladığı görüşmeler ve paylaşılan kararlar'),
      if (meetings.isEmpty) _empty('Henüz görüşme yok', 'Koçun planladığında burada görünecek.', Icons.calendar_month_outlined),
      for (final m in meetings) _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('${m['topic'] ?? 'Görüşme'}', style: const TextStyle(fontWeight: FontWeight.bold)),
        Text('${m['date']} · ${m['time']}'),
        for (final field in ['sharedSummary', if (!parent) ...['agenda','decisions','nextSteps']])
          if ('${m[field] ?? ''}'.trim().isNotEmpty) Padding(padding: const EdgeInsets.only(top: 8), child: Text('${const {'sharedSummary':'Özet','agenda':'Gündem','decisions':'Kararlar','nextSteps':'Sonraki adımlar'}[field]}: ${m[field]}')),
      ])),
      TextButton(onPressed: () => setState(() => tab = 8), child: const Text('Diğer menülere dön')),
    ]);
  }

  Widget _developmentPage() {
    final goals = _forStudent('periodGoals');
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      _sectionLabel('Akademik gelişim', 'Sunucudan alınan çalışma ve deneme göstergeleri'),
      _overview(),
      if (goals.isNotEmpty) _sectionLabel('Dönem hedefleri', 'Koç tarafından belirlenen hedefler'),
      for (final goal in goals) _card(ListTile(title: Text('${goal['periodType'] == 'week' ? 'Haftalık' : 'Aylık'} hedef · ${goal['periodStart'] ?? ''}'), subtitle: Text('${goal['minutesGoal'] ?? 0} dk · ${goal['questionsGoal'] ?? 0} soru · ${goal['examsGoal'] ?? 0} deneme'))),
      TextButton(onPressed: () => setState(() => tab = 8), child: const Text('Diğer menülere dön')),
    ]);
  }

  Widget _studentHeadline() {
    final st = selectedStudent;
    final accent = studentAccent;
    final goalParts = [st['targetUniversity'], st['target']].map((v) => '${v ?? ''}'.trim()).where((v) => v.isNotEmpty).toSet().toList();
    final goalLabel = goalParts.isEmpty ? 'Henüz hedef belirlenmedi' : 'Hedef: ${goalParts.join(' · ')}';
    final subtitle = '${st['grade'] ?? ''}. sınıf  •  ${st['track'] ?? ''}  •  $goalLabel';
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(22),
      decoration: BoxDecoration(
        gradient: LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight,
          colors: [const Color(0xFF16254B), const Color(0xFF253768), Color.lerp(const Color(0xFF183653), accent, .26)!]),
        borderRadius: BorderRadius.circular(22),
        border: Border.all(color: accent.withValues(alpha: .72), width: 1.2),
        boxShadow: [BoxShadow(color: accent.withValues(alpha: .13), blurRadius: 25, offset: const Offset(0, 10))],
      ),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Container(padding: const EdgeInsets.all(8),
            decoration: BoxDecoration(color: accent.withValues(alpha: .18), borderRadius: BorderRadius.circular(12)),
            child: Icon(Icons.auto_awesome_rounded, color: accent, size: 20)),
          const SizedBox(width: 10),
          Expanded(child: Text(parent ? 'VELİ GELİŞİM TAKİBİ' : 'HEDEF YOLCULUĞUM',
            style: const TextStyle(color: Color(0xFF91F0E4), fontWeight: FontWeight.w900, letterSpacing: 1.3, fontSize: 10))),
        ]),
        const SizedBox(height: 15),
        Text('${st['name'] ?? ''}', style: const TextStyle(fontSize: 27, fontWeight: FontWeight.w900,
          letterSpacing: -.7, color: Colors.white)),
        const SizedBox(height: 8),
        Text(subtitle, style: const TextStyle(fontSize: 12, color: Color(0xFFD4E0F7), height: 1.5)),
      ]),
    );
  }

  Map<String,dynamic> get studentDecision => _rows('actionPlans').firstWhere(
    (p) => p['studentId'] == studentId,
    orElse: () => <String,dynamic>{},
  );

  Widget _decisionProgress() {
    if (parent) return const SizedBox.shrink();
    final plan = studentDecision;
    if (plan.isEmpty) return const SizedBox.shrink();
    final gapRows = records(plan['goalGaps']);
    final improvement = plan['bestImprovement'] is Map
        ? Map<String,dynamic>.from(plan['bestImprovement'] as Map)
        : <String,dynamic>{};
    return _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      _heading('Hedefime kalan yol', Icons.auto_graph_outlined),
      const SizedBox(height: 10),
      if (gapRows.isEmpty)
        const Text('Net hedefi veya deneme verisi bulunmuyor.',
            style: TextStyle()),
      for (final gap in gapRows) Padding(
        padding: const EdgeInsets.only(bottom: 13),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('${gap['examType']}: ${gap['current'] ?? 'Deneme yok'} / ${gap['target'] ?? 'Hedef yok'} net',
              style: const TextStyle(fontWeight: FontWeight.w700)),
          if (gap['remaining'] != null) ...[
            const SizedBox(height: 5),
            Text(gap['aboveTarget'] == true ? 'Hedefe ulaşıldı' : '${gap['remaining']} net kaldı',
                style: const TextStyle(color: green, fontSize: 12)),
            const SizedBox(height: 6),
            LinearProgressIndicator(
              value: (((gap['current'] as num?)?.toDouble() ?? 0) /
                      (((gap['target'] as num?)?.toDouble() ?? 1) <= 0
                        ? 1 : ((gap['target'] as num).toDouble()))).clamp(0.0,1.0),
              backgroundColor: const Color(0xFFE6EDF6),
              minHeight: 7, borderRadius: BorderRadius.circular(7),
              color: studentAccent),
          ],
        ]),
      ),
      if (improvement.isNotEmpty) Text(
          'En çok gelişen: ${improvement['examType']} ${improvement['subject']} '
          '(+${improvement['delta']} net, son iki deneme)',
          style: const TextStyle(color: green, fontWeight: FontWeight.w700)),
      const SizedBox(height: 7),
      Text('Tekrar zamanı gelen konu: ${plan['reviewDue'] ?? 0}',
          style: const TextStyle(fontSize: 12, )),
      const SizedBox(height: 7),
      const Text('Yalnızca kayıtlı denemelerden hesaplanır; sıralama tahmini değildir.',
          style: TextStyle(fontSize: 11, )),
    ]));
  }

  Widget _overview() {
    final s = selectedStudent;
    final ins = insight;
    final period = (ins['periods'] is Map) ? Map<String, dynamic>.from(ins['periods'] as Map) : {};
    final week = (period['week'] is Map) ? Map<String, dynamic>.from(period['week'] as Map) : {};
    final complete = (week['done'] as num?)?.toInt() ?? 0;
    final total = (week['tasks'] as num?)?.toInt() ?? 0;
    final recorded = (week['recordedMinutes'] as num?)?.toInt() ?? 0;
    final goal = (week['goalMinutes'] as num?)?.toInt() ?? 0;
    final motivated = _forStudent('motivation');
    final alerts = records(ins['alerts']);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Row(children: [
        Expanded(child: _metric('Çalışma serisi', '${ins['streak'] ?? 0} gün', Icons.local_fire_department, coral)),
        const SizedBox(width: 10),
        Expanded(child: _metric('Haftalık görev', '$complete/$total', Icons.check_circle_outline, green)),
      ]),
      const SizedBox(height: 10),
      _decisionProgress(),
      const SizedBox(height: 10),
      _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        _heading('Haftalık çalışma', Icons.schedule_outlined),
        const SizedBox(height: 8),
        Text('$recorded / $goal dakika', style: const TextStyle(fontSize: 21, fontWeight: FontWeight.bold,  )),
        const SizedBox(height: 10),
        LinearProgressIndicator(value: goal <= 0 ? 0 : (recorded / goal).clamp(0.0, 1.0), minHeight: 9,
          borderRadius: BorderRadius.circular(8), backgroundColor: const Color(0xFFE6EDF6), color: blue),
        const SizedBox(height: 7),
        Text(goal == 0 ? 'Koç henüz hedef belirlemedi.' : 'Gerçek çalışma günlüğünden hesaplanır.',
          style: const TextStyle(fontSize: 12, )),
        if (!parent) ...[
          const SizedBox(height: 14),
          OutlinedButton.icon(onPressed: ()=>setState(()=>tab=4), icon: const Icon(Icons.add_circle_outline),
            label: const Text('Çalışma günlüğünü aç')),
        ],
      ])),
      const SizedBox(height: 10),
      _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        _heading('Hedef netler', Icons.flag_outlined),
        const SizedBox(height: 12),
        for (final typ in ['TYT', 'AYT', 'YDT'])
          if (_goalFor(s, typ) != null)
            Padding(padding: const EdgeInsets.only(bottom: 8), child: Row(children: [
              SizedBox(width: 44, child: Text(typ, style: const TextStyle(fontWeight: FontWeight.bold))),
              Expanded(child: Text('Hedef ${_goalFor(s, typ)} net')),
              Text(_lastTotal(typ), style: const TextStyle(color: blue, fontWeight: FontWeight.bold)),
            ])),
        if (s['rankMin'] != null || s['rankMax'] != null)
          Text('Hedef sıralama: ${s['rankMin'] ?? '—'} – ${s['rankMax'] ?? '—'}',
            style: const TextStyle( fontSize: 12)),
      ])),
      const SizedBox(height: 10),
      if (motivated.isNotEmpty) ...[
        _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          _heading('Koçundan mesaj', Icons.favorite_outline),
          const SizedBox(height: 10), Text('${motivated.first['message'] ?? ''}',
            style: const TextStyle(fontSize: 15,  )),
        ])),
        const SizedBox(height: 10),
      ],
      if (!parent && alerts.isNotEmpty) ...[
        _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          _heading('Dikkat edilecekler', Icons.notifications_active_outlined),
          const SizedBox(height: 10),
          for (final a in alerts.take(4))
            ListTile(contentPadding: EdgeInsets.zero, dense: true,
              leading: const Icon(Icons.info_outline, color: coral),
              title: Text('${a['title'] ?? ''}'), subtitle: Text('${a['detail'] ?? ''}')),
        ])),
        const SizedBox(height: 10),
      ],
      _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        _heading('Son denemeler', Icons.timeline),
        const SizedBox(height: 6),
        for (final kind in ['TYT', 'AYT', 'YDT'])
          ListTile(contentPadding: EdgeInsets.zero, dense: true,
            title: Text(kind, style: const TextStyle(fontWeight: FontWeight.w600)),
            trailing: Text(_lastTotal(kind), style: const TextStyle(color: blue, fontWeight: FontWeight.bold)),
            onTap: () => setState(() { tab = 2; examKind = kind; examSubject = 'Toplam'; })),
      ])),
    ]);
  }

  String _lastTotal(String kind) {
    final es = latestExams(_forStudent('exams'), kind, count: 1);
    return es.isEmpty ? 'Henüz yok' : '${totalNet(es.last).toStringAsFixed(2)} net';
  }

  Future<void> _workChanged() async {
    final before=data;await _refresh();
    final moments=syncFailed||data==null?<String>[]:confirmedMilestones(before,data!);
    if(moments.isNotEmpty){await HapticFeedback.lightImpact();_message(moments.take(2).join(' • '));}
  }

  MeasurementPanel _measure({String mode='all',Set<String>? topicIds}) => MeasurementPanel(api:api,snapshot:data??{},studentId:studentId??'',canInput:!parent,canVerify:false,onChanged:_workChanged,mode:mode,topicIds:topicIds);

  Widget _taskEntry(Map<String,dynamic> t) {
    final linked=_forStudent('studySessions').where((x)=>x['taskId']==t['id']).firstOrNull;
    final editable=!parent&&['assigned','returned'].contains(t['reviewStatus']);
    // The State's context is above MaterialApp; use the tile's route context.
    return _card(Builder(builder:(routeContext)=>ListTile(
      key:ValueKey('task-entry-${t['id']}'),contentPadding:EdgeInsets.zero,
      title:Text('${t['title']}',style:const TextStyle(fontWeight:FontWeight.w700)),
      subtitle:Column(crossAxisAlignment:CrossAxisAlignment.start,mainAxisSize:MainAxisSize.min,children:[
        Text('${t['date']} · ${t['subject']} · Plan: ${t['minutes']} dk / ${t['questionGoal']??0} soru\n${linked!=null?'Gerçek: ${linked['minutes']} dk · ':''}${t['approvalSource']=='automatic'?'Otomatik işlendi':taskReviewLabel(t['reviewStatus'])}'),
        if('${t['resourceName']??''} ${t['pageOrTestRange']??''}'.trim().isNotEmpty)Text('${t['resourceName']??''} ${t['pageOrTestRange']??''}'.trim()),
        if('${t['reviewFeedback']??''}'.trim().isNotEmpty)Text('${t['reviewFeedback']}'),
        if(editable) TextButton.icon(onPressed:()=>_measure().taskWorkDialog(routeContext,t),icon:const Icon(Icons.edit_note),label:Text(t['reviewStatus']=='returned'?'Sonucu düzelt':'Sonuç gir')),
      ]),
      trailing:Icon(t['done']==true?Icons.check_circle_outline:Icons.chevron_right),
      onTap:parent?null:()=>_measure().taskWorkDialog(routeContext,t))));
  }

  Widget _feedbackPage() {
    final tasks=_forStudent('tasks').where((t)=>['submitted','returned','approved'].contains(t['reviewStatus'])).toList();
    final exams=_forStudent('examSubmissions');
    return Column(crossAxisAlignment:CrossAxisAlignment.stretch,children:[
      _sectionLabel('Koç geri bildirimleri','Görev ve deneme değerlendirmeleri'),
      for(final t in tasks) _taskEntry(t),
      for(final e in exams) _card(ListTile(title:Text('${(e['payload'] is Map ? e['payload']['examName'] : null) ?? 'Deneme'}'),subtitle:Text('${e['status']} · ${e['feedback']}'))),
      if(tasks.isEmpty&&exams.isEmpty) _empty('Henüz geri bildirim yok','Koç değerlendirmeleri burada görünür.',Icons.forum_outlined),
    ]);
  }

  Widget _tasksPage() {
    final tasks=_forStudent('tasks')..sort((a,b)=>'${a['date']}'.compareTo('${b['date']}'));
    if(tasks.isEmpty)return _empty('Henüz çalışma görevi yok','Koçunuz program eklediğinde burada görünecek.',Icons.event_note);
    return Column(crossAxisAlignment:CrossAxisAlignment.stretch,children:[
      _sectionLabel('Çalışma programı','${tasks.where((e)=>e['done']==true).length}/${tasks.length} tamamlandı'),
      for(final t in tasks) ...[_taskEntry(t),const SizedBox(height:10)],
    ]);
  }

  Widget _journalPage() {
    final tasks=_forStudent('tasks')..sort((a,b)=>'${a['date']}'.compareTo('${b['date']}'));
    final sessions=_forStudent('studySessions')..sort((a,b)=>'${b['date']}'.compareTo('${a['date']}'));
    return Column(crossAxisAlignment:CrossAxisAlignment.stretch,children:[
      _sectionLabel('Koçun atadığı çalışmalar','${tasks.length} görev'),
      if(tasks.isEmpty)_empty('Henüz atanmış çalışma yok','Koçunuzun görevleri burada görünür.',Icons.event_note),
      for(final t in tasks) ...[_taskEntry(t),const SizedBox(height:10)],
      _sectionLabel('Kayıtlı oturumlar','${sessions.length} kayıt'),
      if(!parent)OutlinedButton.icon(onPressed:_studyDialog,icon:const Icon(Icons.add),label:const Text('Bağımsız çalışma kaydet')),
      for(final s in sessions)_card(ListTile(contentPadding:EdgeInsets.zero,title:Text('${s['subject']} · ${s['minutes']} dk'),subtitle:Text('${s['date']} · ${s['taskId']==null?'Bağımsız':'Göreve bağlı'}${s['note']==null?'':' · ${s['note']}'}'))),
    ]);
  }

  Future<void> _submitExam() async {
    if(parent||studentId==null)return;
    final routeContext=navigatorKey.currentState?.overlay?.context;
    if(routeContext==null||!routeContext.mounted)return;
    final List<(String,int)> sections;
    if(examKind=='TYT'){sections=[('Türkçe',40),('Sosyal',20),('Matematik',40),('Fen',20)];}
    else if(examKind=='YDT'){sections=[('Yabancı Dil',80)];}
    else {sections=switch(selectedStudent['track']){'Sayısal'=>[('Matematik',40),('Fizik',14),('Kimya',13),('Biyoloji',13)],'Eşit Ağırlık'=>[('Matematik',40),('Edebiyat',24),('Tarih-1',10),('Coğrafya-1',6)],'Sözel'=>[('Edebiyat',24),('Tarih-1',10),('Coğrafya-1',6),('Tarih-2',11),('Coğrafya-2',11),('Felsefe',12),('Din',6)],_=>[]};}
    if(sections.isEmpty){_message('Bu alan için sınav türü uygun değil.');return;}
    final name=TextEditingController();final rights=sections.map((_)=>TextEditingController(text:'0')).toList();final wrongs=sections.map((_)=>TextEditingController(text:'0')).toList();
    final times=sections.map((_)=>TextEditingController()).toList();final strategies=sections.map((_)=>'').toList();
    try{
      final date=await showDatePicker(context:routeContext,initialDate:DateTime.now(),firstDate:DateTime.now().subtract(const Duration(days:730)),lastDate:DateTime.now());
      if(date==null||!routeContext.mounted||!mounted)return;
      final ok=await showFormDialog<bool>(context:routeContext,builder:(ctx)=>StatefulBuilder(builder:(ctx,setForm)=>AlertDialog(title:Text('$examKind deneme bildirimi'),content:SingleChildScrollView(child:Column(mainAxisSize:MainAxisSize.min,children:[
        TextField(controller:name,decoration:const InputDecoration(labelText:'Deneme adı'),maxLength:160),
        for(var i=0;i<sections.length;i++)... [Text('${sections[i].$1} · ${sections[i].$2} soru'),Row(children:[Expanded(child:TextField(controller:rights[i],keyboardType:TextInputType.number,decoration:const InputDecoration(labelText:'Doğru'))),Expanded(child:TextField(controller:wrongs[i],keyboardType:TextInputType.number,decoration:const InputDecoration(labelText:'Yanlış')))]),TextField(controller:times[i],keyboardType:TextInputType.number,decoration:const InputDecoration(labelText:'Süre dk (isteğe bağlı)')),DropdownButtonFormField<String>(initialValue:strategies[i],decoration:const InputDecoration(labelText:'Strateji'),items:const [DropdownMenuItem(value:'',child:Text('Belirtilmedi')),DropdownMenuItem(value:'normal',child:Text('Normal')),DropdownMenuItem(value:'second_pass',child:Text('Turlama')),DropdownMenuItem(value:'time_shortage',child:Text('Yetiştiremedim'))],onChanged:(v)=>setForm(()=>strategies[i]=v??''))],
        const Text('Sonuç koç onayı sonrası grafiğe dahil edilir.'),
      ])),actions:[TextButton(onPressed:()=>Navigator.pop(ctx,false),child:const Text('Vazgeç')),FilledButton(onPressed:()=>Navigator.pop(ctx,true),child:const Text('Koça gönder'))])));
      if(ok!=true)return;final results=<Map<String,dynamic>>[];
      for(var i=0;i<sections.length;i++){final c=int.tryParse(rights[i].text),w=int.tryParse(wrongs[i].text);if(c==null||w==null||c<0||w<0||c+w>sections[i].$2){_message('Soru sayıları geçersiz.');return;}final m=int.tryParse(times[i].text);if(times[i].text.isNotEmpty&&(m==null||m<0||m>180)){_message('Süreyi kontrol edin.');return;}results.add({'name':sections[i].$1,'correct':c,'wrong':w,'minutes':?m,if(strategies[i].isNotEmpty)'strategy':strategies[i]});}
      await api.createExam({'studentId':studentId,'date':date.toIso8601String().split('T').first,'type':examKind,'examName':name.text,'subjects':results});await _refresh();_message('Deneme bildirimi gönderildi.');
    }catch(e){_message('$e');}finally{name.dispose();for(final c in [...rights,...wrongs,...times]){c.dispose();}}
  }

  Widget _examsPage() {
    final exams = _forStudent('exams');
    final filtered = latestExams(exams, examKind);
    final source = (insight['series'] is Map) ? Map<String, dynamic>.from(insight['series'] as Map) : {};
    final eKind = (source[examKind] is Map) ? Map<String, dynamic>.from(source[examKind] as Map) : {};
    final subjects = (eKind['subjects'] is Map) ? Map<String, dynamic>.from(eKind['subjects'] as Map) : {};
    final names = <String>['Toplam', ...subjects.keys];
    final selected = names.contains(examSubject) ? examSubject : 'Toplam';
    // Do not invent a zero for exams where the selected subject was not entered.
    final plotted = filtered.where((e) => selected == 'Toplam' ||
        records(e['subjects']).any((s) => s['name'] == selected)).toList();
    final points = plotted.map((e) {
      if (selected == 'Toplam') return totalNet(e);
      final relevant = records(e['subjects']).firstWhere((s) => s['name'] == selected);
      return netOf(relevant);
    }).toList();
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      _sectionLabel('Deneme analizi', 'Onaylı sonuçlar'),
      if(!parent)FilledButton.icon(onPressed:_submitExam,icon:const Icon(Icons.add),label:const Text('Deneme bildir')),
      if(!parent)for(final e in _forStudent('examSubmissions'))_card(ListTile(title:Text('${(e['payload'] is Map ? e['payload']['examName'] : null) ?? 'Deneme'}'),subtitle:Text('${const {'submitted':'Onay bekliyor','approved':'Onaylandı','returned':'İade edildi'}[e['status']]} · ${e['feedback']}'))),
      _card(Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Wrap(spacing: 8, children: [
          for (final typ in ['TYT', 'AYT', 'YDT']) ChoiceChip(label: Text(typ), selected: examKind == typ,
            onSelected: (_) => setState(() { examKind = typ; examSubject = 'Toplam'; })),
        ]),
        const SizedBox(height: 12),
        DropdownButtonFormField<String>(key: ValueKey('exam-$examKind-$selected'), initialValue: selected, isExpanded: true,
          decoration: const InputDecoration(labelText: 'Grafikte gösterilecek ders'),
          items: names.map<DropdownMenuItem<String>>((String n) => DropdownMenuItem<String>(value: n, child: Text(n))).toList(),
          onChanged: (s) => setState(() => examSubject = s ?? 'Toplam')),
        const SizedBox(height: 18),
        if (points.isEmpty) const Padding(padding: EdgeInsets.symmetric(vertical: 36),
          child: Center(child: Text('Bu türde henüz deneme kaydı yok.')))
        else ...[
          SizedBox(height: 210, child: NetChart(values: points, dates: plotted.map((x) => '${x['date']}').toList())),
          const SizedBox(height: 10),
          Text('İlk ${points.first.toStringAsFixed(2)} → Son ${points.last.toStringAsFixed(2)} net',
            style: const TextStyle(fontWeight: FontWeight.w700,  )),
          const SizedBox(height: 5),
          Text('Fark: ${(points.last - points.first).toStringAsFixed(2)} net',
            style: TextStyle(color: points.last >= points.first ? green : coral)),
        ],
      ])),
      const SizedBox(height: 12),
      for (final exam in filtered.reversed) ...[
        _card(ListTile(contentPadding: EdgeInsets.zero,
          title: Text('${exam['examName'] ?? examKind}  •  ${exam['date']}'),
          subtitle: Text(records(exam['subjects']).map((s) => '${s['name']}: ${netOf(s)}').join('  ·  '),
            style: const TextStyle(fontSize: 12)),
          trailing: Text(totalNet(exam).toStringAsFixed(2),
            style: const TextStyle(color: blue, fontSize: 17, fontWeight: FontWeight.bold)))),
        const SizedBox(height: 10),
      ],
      if (filtered.isNotEmpty)
        const Text('Net hesabı: doğru − yanlış/4. Sıralama ve puan tahmini yapılmaz.',
          style: TextStyle( fontSize: 12)),
    ]);
  }

  Widget _topicsPage() {
    final assigned={..._forStudent('studentTopics').map((t)=>'${t['topicId']}'),..._forStudent('tasks').where((t)=>t['topicId']!=null).map((t)=>'${t['topicId']}')};
    final topics=_rows('topics').where((t)=>t['examType']==topicExam&&assigned.contains('${t['id']}')).toList();
    String lesson(Map<String,dynamic> t)=>['Fen','Sosyal'].contains(t['subject'])?'${t['unit']}':'${t['subject']}';
    final lessons=topics.map(lesson).toSet().toList()..sort();
    final selected=lessons.contains(topicLesson)?topicLesson:lessons.firstOrNull??'';
    final shown=topics.where((t)=>lesson(t)==selected).toList();
    final ids=shown.map((t)=>'${t['id']}').toSet();
    final states={for(final r in _forStudent('studentTopics')) '${r['topicId']}':r};
    const labels={'missing':'Eksik','learning':'Çalışılıyor','review':'Tekrar','mastered':'Pekiştirildi'};
    return Column(crossAxisAlignment:CrossAxisAlignment.stretch,children:[
      Wrap(spacing:8,children:[for(final e in ['TYT','AYT','YDT'])ChoiceChip(label:Text(e),selected:topicExam==e,onSelected:(_)=>setState((){topicExam=e;topicLesson='';}))]),
      Wrap(spacing:8,children:[for(final l in lessons)ChoiceChip(label:Text(l),selected:l==selected,onSelected:(_)=>setState(()=>topicLesson=l))]),
      _sectionLabel('$selected · Konu durumları','${shown.length} konu'),
      if(shown.isEmpty)_empty('Tanımlanan konu yok','Koçunuz konu veya görev tanımladığında burada görünür.',Icons.menu_book),
      for(final t in shown) ...[
        _card(ListTile(contentPadding:EdgeInsets.zero,title:Text('${t['title']}'),
          subtitle:Text('${labels[states[t['id']]?['status']]??'İşaretlenmedi'}${states[t['id']]?['nextReview']==null?'':' · Tekrar: ${states[t['id']]?['nextReview']}'}'),
          trailing:null)),
        for(final work in _forStudent('tasks').where((w)=>w['topicId']==t['id'])) _taskEntry(work),
        const SizedBox(height:8),
      ],
      _measure(mode:'topics',topicIds:ids),
    ]);
  }

  Future<void> _studyDialog() async {
    final assignedIds = <String>{
      ..._forStudent('studentTopics').map((t) => '${t['topicId']}'),
      ..._forStudent('tasks').where((t) => t['topicId'] != null).map((t) => '${t['topicId']}'),
    };
    final allTopics = _rows('topics').where((t) => assignedIds.contains('${t['id']}')).toList();
    final subjects = <String>{'Matematik', 'Türkçe', 'Fizik', 'Kimya', 'Biyoloji',
      'Edebiyat', 'Tarih', 'Coğrafya', 'Yabancı Dil', 'Diğer',
      ...allTopics.map((t) => '${t['subject']}')}.toList();
    var subject = subjects.first;
    var selectedTopic = '';
    final minutes = TextEditingController();
    final notes = TextEditingController();
    final form = GlobalKey<FormState>();
    try {
      await showFormSheet<void>(context: navigatorKey.currentState!.overlay!.context, isScrollControlled: true,
        builder: (sheetContext) => StatefulBuilder(builder: (ctx, setSheet) => Padding(
          padding: EdgeInsets.fromLTRB(22, 22, 22, MediaQuery.viewInsetsOf(ctx).bottom + 26),
          child: Form(key: form, child: Column(mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              const Text('Çalışma kaydı', style: TextStyle(fontSize: 22, fontWeight: FontWeight.bold,  )),
              const SizedBox(height: 16),
              DropdownButtonFormField<String>(initialValue: subject,
                items: subjects.map<DropdownMenuItem<String>>((s) => DropdownMenuItem<String>(value: s, child: Text(s))).toList(),
                onChanged: (s) => setSheet(() {subject = s ?? subject; selectedTopic = '';}),
                decoration: const InputDecoration(labelText: 'Ders')),
              const SizedBox(height: 10),
              DropdownButtonFormField<String>(
                key: ValueKey('topic-$subject-$selectedTopic'),
                initialValue: selectedTopic,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'İlişkili konu (isteğe bağlı)'),
                items: [
                  const DropdownMenuItem<String>(value: '', child: Text('Konu seçilmedi')),
                  ...allTopics.where((t) => t['subject'] == subject).map(
                    (t) => DropdownMenuItem<String>(value: '${t['id']}',
                      child: Text('${t['examType']} · ${t['title']}',
                        overflow: TextOverflow.ellipsis))),
                ],
                onChanged: (v) => setSheet(() => selectedTopic = v ?? ''),
              ),
              const SizedBox(height: 10),
              TextFormField(controller: minutes, keyboardType: TextInputType.number,
                decoration: const InputDecoration(labelText: 'Çalışma süresi (dakika)'),
                validator: (v) { final n = int.tryParse(v ?? ''); return n != null && n >= 1 && n <= 900 ? null : '1–900 dakika girin'; }),
              const SizedBox(height: 10),
              TextFormField(controller: notes, maxLength: 400,
                decoration: const InputDecoration(labelText: 'Not (isteğe bağlı)')),
              FilledButton(onPressed: () async {
                if (!(form.currentState?.validate() ?? false)) return;
                try {
                  await api.addStudy(studentId!, subject, int.parse(minutes.text), notes.text,
                    topicId: selectedTopic.isEmpty ? null : selectedTopic);
                  if (sheetContext.mounted) Navigator.pop(sheetContext);
                  await _refresh();
                  _message('Çalışma kaydı eklendi.');
                } catch (e) { _message('$e'); }
              }, child: const Text('Kaydet')),
            ])),
        )));
    } finally {
      await Future<void>.delayed(const Duration(milliseconds: 300));
      minutes.dispose(); notes.dispose();
    }
  }

  Widget _card(Widget child) {
    final accent = studentAccent;
    return Container(
      decoration: BoxDecoration(
        gradient: LinearGradient(colors: [accent.withValues(alpha: .85),
          const Color(0xFF80A5FF).withValues(alpha: .6),
          const Color(0xFFEB88D8).withValues(alpha: .65)]),
        borderRadius: BorderRadius.circular(20),
        boxShadow: [BoxShadow(color: accent.withValues(alpha: .09), blurRadius: 20, offset: const Offset(0, 8))],
      ),
      padding: const EdgeInsets.all(1.25),
      child: Material(
        color: surface,
        borderRadius: BorderRadius.circular(19),
        child: Padding(padding: const EdgeInsets.all(18), child: child),
      ),
    );
  }
  Widget _metric(String title, String value, IconData icon, Color color) => _card(Column(
    crossAxisAlignment: CrossAxisAlignment.start, children: [
      Container(padding: const EdgeInsets.all(8),
        decoration: BoxDecoration(color: color.withValues(alpha: .12), borderRadius: BorderRadius.circular(11)),
        child: Icon(icon, size: 22, color: color)), const SizedBox(height: 13),
      Text(value, style: const TextStyle(fontSize: 24, fontWeight: FontWeight.w900,  )),
      Text(title, style: const TextStyle(fontSize: 12, )),
    ]));
  Widget _heading(String title, IconData icon) => Row(children: [
    Icon(icon, color: studentAccent, size: 21), const SizedBox(width: 9),
    Flexible(child: Text(title, style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w800))),
  ]);
  Widget _sectionLabel(String title, String detail) => Padding(
    padding: const EdgeInsets.only(bottom: 10),
    child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Expanded(child: Text(title, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800))),
      const SizedBox(width: 12),
      Expanded(child: Text(detail, textAlign: TextAlign.end, style: const TextStyle(fontSize: 11))),
    ]),
  );
  Widget _empty(String title, String subtitle, IconData icon) => PusulaEmpty(title:title,description:subtitle,icon:icon);
}
