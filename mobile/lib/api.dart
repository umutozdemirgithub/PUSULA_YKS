import 'dart:convert';
import 'dart:math';

import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;
import 'native_tools.dart';
import 'local_store.dart';

/// The Pusula backend uses an HttpOnly browser cookie.
/// A native Flutter client carries the same session as a Cookie header and
/// stores it in Android Keystore / iOS Keychain. No passwords are persisted.
class PusulaApi {
  PusulaApi({http.Client? client, FlutterSecureStorage? storage, String? baseAddress})
      : _serverBase = baseAddress ?? configuredBase,
        _client = client ?? http.Client(),
        _storage = storage ?? const FlutterSecureStorage(iOptions: IOSOptions(accessibility: KeychainAccessibility.first_unlock_this_device)),
        _deviceStore = client == null && storage == null && !kIsWeb && {TargetPlatform.android,TargetPlatform.iOS}.contains(defaultTargetPlatform);

  static const String configuredBase = String.fromEnvironment(
    'PUSULA_API_BASE', defaultValue: 'https://pusula.example.invalid');
  static const serverPreferenceKey = 'pusula_active_server_v1';
  String _serverBase;
  bool _retired = false;
  String get serverAddress => _serverBase;
  String get _key => 'pusula_session_cookie_${Uri.encodeComponent(_serverBase)}';
  final http.Client _client;
  final FlutterSecureStorage _storage;
  final bool _deviceStore;
  late final LocalStore _local=LocalStore(_storage);
  Future<T> _guard<T>(Future<T> Function() action) => _deviceStore?_local.serialized(action):action();
  Future<String?> _readLocal(String key) => _deviceStore?_local.read(key):_storage.read(key:key);
  Future<void> _writeLocal(String key,String value) => _deviceStore?_local.write(key,value):_storage.write(key:key,value:value);
  Future<void> _deleteLocal(String key) => _deviceStore?_local.delete(key):_storage.delete(key:key);
  Future<void> _clearScoped() async {
    if(_deviceStore){await _local.clearPrefix('${_coachingKey}_ecosystem_');}
    else {for(final k in (await _storage.readAll()).keys.where((k)=>k.startsWith('${_coachingKey}_ecosystem_'))){await _storage.delete(key:k);}}
  }
  String? _cookie;
  String? _account;
  Map<String,dynamic>? _user;
  bool offline = false;
  bool _backgroundMode = false;
  DateTime? lastSnapshotAt;
  static const offlineLifetime = Duration(hours: 24);
  String get _snapshotKey => '${_key}_snapshot';
  String get _coachingKey => '${_key}_coaching';
  String get _pushKey => '${_key}_push';
  String get _reminderKey => '${_key}_reminders';

  // One encrypted device-local snapshot, bound to the exact saved session.
  // Offline access is bounded; server revocation is checked at reconnection.
  Future<Map<String,dynamic>?> _offlineSnapshot() async {
    if (_cookie == null) return null;
    try {
      final raw = await _readLocal(_snapshotKey);
      if (raw == null) return null;
      final envelope = Map<String,dynamic>.from(jsonDecode(raw) as Map);
      final stamp = DateTime.parse('${envelope['savedAt']}');
      final age = DateTime.now().toUtc().difference(stamp);
      if (envelope['session'] != _cookie || age.isNegative || age >= offlineLifetime) {
        await _deleteLocal(_snapshotKey); return null;
      }
      final cachedUser = Map<String,dynamic>.from(envelope['user'] as Map);
      if (!{'student','parent','coach','assistant'}.contains(cachedUser['role'])) return null;
      if (_user != null && (_user!['id'] != cachedUser['id'] || _user!['role'] != cachedUser['role'])) {
        await _deleteLocal(_snapshotKey); return null;
      }
      _user = cachedUser; _account = '${cachedUser['id']}';
      lastSnapshotAt = stamp; offline = true;
      return Map<String,dynamic>.from(envelope['data'] as Map);
    } catch (_) { return null; }
  }

  Future<Map<String,dynamic>?> restoreWorkspace() async {
    _cookie = await _storage.read(key: _key);
    if (_cookie == null || _cookie!.isEmpty) return null;
    try {
      final user = await me();
      final data = await snapshot();
      return {'user':user,'data':data};
    } on SessionExpired { return null; }
      on NetworkUnavailable {
      final data = await _offlineSnapshot();
      return data == null ? null : {'user':_user,'data':data};
    }
  }
  bool _draftBusy = false;
  bool _queueBusy = false;

  // DEBUG builds only: permit RFC1918 LAN and Tailscale's 100.64.0.0/10 range.
  // 100.64.0.0/10 is CGNAT space; it is not proof that VPN is connected.
  // Production / release builds still require valid HTTPS.
  static bool _isDebugIpv4(String host) {
    final match = RegExp(r'^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$')
        .firstMatch(host);
    if (match == null) return false;
    final octets = List<int>.generate(4, (i) => int.parse(match.group(i + 1)!));
    if (octets.any((part) => part > 255)) return false;
    return octets[0] == 10 ||
        (octets[0] == 172 && octets[1] >= 16 && octets[1] <= 31) ||
        (octets[0] == 192 && octets[1] == 168) ||
        (octets[0] == 100 && octets[1] >= 64 && octets[1] <= 127);
  }

  /// Only origin URLs; no credentials, redirects, query strings or API paths.
  static String validateServerAddress(String value, {bool? debugHttp}) {
    final text = value.trim();
    final base = Uri.tryParse(text);
    if (base == null || !base.hasAuthority || base.host.isEmpty || base.host.contains('_') || base.hasQuery ||
        base.hasFragment || base.userInfo.isNotEmpty || text.contains('@') ||
        text.contains('\\') || RegExp(r'\s').hasMatch(text) ||
        (base.path.isNotEmpty && base.path != '/') || base.port < 1 || base.port > 65535) {
      throw const PusulaException('Yalnızca sunucu kök adresini girin (https://sunucu.example.org).');
    }
    final debugLocal = (debugHttp ?? kDebugMode) && base.scheme == 'http' &&
        (base.host == '10.0.2.2' || base.host == '127.0.0.1' ||
         base.host == 'localhost' || _isDebugIpv4(base.host));
    if (base.scheme != 'https' && !debugLocal) {
      throw const PusulaException('HTTPS gerekir. HTTP yalnızca Debug sürümünde yerel test içindir.');
    }
    return base.origin;
  }

  Uri _url(String path) => Uri.parse(validateServerAddress(_serverBase)).resolve(path);

  /// Restore the chosen origin before reading any session or offline records.
  /// Older installations used the exact compile-time URL as a storage namespace.
  Future<void> loadServerAddress() => _guard(_loadServerAddressLocked);
  Future<void> _loadServerAddressLocked() async {
    if (_retired) throw const SessionExpired();
    final saved = await _storage.read(key:serverPreferenceKey);
    if (saved != null) {
      _serverBase = saved;
      validateServerAddress(saved);
      return;
    }
    final keys = await _storage.readAll();
    final candidates = <String>{};
    const prefix = 'pusula_session_cookie_';
    for (final key in keys.keys.where((k)=>k.startsWith(prefix))) {
      try {
        final original = Uri.decodeComponent(key.substring(prefix.length));
        validateServerAddress(original);
        if (keys[key]?.startsWith('pusula_session=') == true) {
          candidates.add(original);
        }
      } catch (_) { /* Non-session keys have a suffix; ignore them. */ }
    }
    // Queues may survive logout. Recover their original namespace if unique.
    for (final key in await _allLocalKeys()) {
      if (!key.startsWith('pusula_queue_') && !key.startsWith('pusula_assessment_')) continue;
      final encoded = key.split('_');
      if (encoded.length < 4) continue;
      try {
        final original = Uri.decodeComponent(encoded[2]);
        validateServerAddress(original);
        candidates.add(original);
      } catch (_) { /* Unrecognized legacy namespace remains untouched. */ }
    }
    if (candidates.length == 1) {
      _serverBase = candidates.single;
    }
    // Do not destroy other legacy namespaces. User may select their old URL.
    await _storage.write(key:serverPreferenceKey,value:_serverBase);
  }

  Future<Set<String>> _allLocalKeys() async {
    final keys = (await _storage.readAll()).keys.toSet();
    if (_deviceStore) keys.addAll(await _local.keys());
    return keys;
  }

  /// Anonymous, no cookie, password or redirect. A health response is not a
  /// trust assertion: users must verify the intended host independently.
  Future<String> probeServer(String address) async {
    final origin = validateServerAddress(address);
    final request = http.Request('GET',Uri.parse(origin).resolve('/api/health'))
      ..followRedirects = false;
    request.headers['Accept'] = 'application/json';
    late http.Response response;
    try {
      response = await _client.send(request).then(http.Response.fromStream)
          .timeout(const Duration(seconds:10));
    } catch (_) { throw const NetworkUnavailable(); }
    if (response.statusCode != 200) {
      throw PusulaException('Sağlık kontrolü başarısız (${response.statusCode}).');
    }
    try {
      final body = _json(response);
      if (body['status'] == 'ok' && body['version'] == '10.0.1') return '10.0.1';
    } catch (_) { /* Invalid or non-Pusula response. */ }
    throw const PusulaException('Uyumlu Pusula YKS v10.0.1 sağlık yanıtı alınamadı.');
  }

  Future<bool> _hasPendingForServer() async {
    // Include all accounts on this origin, including drafts left after logout.
    String? origin;
    try {origin=validateServerAddress(_serverBase,debugHttp:true);}catch(_) { /* Exact key check remains. */ }
    for (final key in await _allLocalKeys()) {
      if (!key.startsWith('pusula_queue_') && !key.startsWith('pusula_assessment_')) continue;
      final parts=key.split('_');
      if(parts.length<4)continue;
      final namespace=Uri.decodeComponent(parts[2]);
      var matches=namespace==_serverBase;
      if(!matches && origin!=null){try{matches=validateServerAddress(namespace,debugHttp:true)==origin;}catch(_) { /* Other origin. */ }}
      if(!matches)continue;
      if (key.startsWith('pusula_assessment_')) return true;
      if (key.startsWith('pusula_queue_')) {
        // Image chunks are not queue envelopes. A surviving chunk is preserved.
        if (RegExp(r'_image_\d+$').hasMatch(key)) continue;
        if ((await _readQueue(key)).isNotEmpty) return true;
      }
    }
    return false;
  }

  /// Switch is serialized with headless replay. Keep this instance bound to the
  /// old server forever; the UI creates a fresh client after a successful switch.
  Future<void> changeServerAddress(String address) => _guard(() async {
    if (_retired) throw const SessionExpired();
    final next = validateServerAddress(address);
    String? oldOrigin;
    try {oldOrigin=validateServerAddress(_serverBase,debugHttp:true);}catch(_) { /* Recover invalid saved URL. */ }
    if (next == oldOrigin) return;
    if (_draftBusy || _queueBusy || await _hasPendingForServer()) {
      throw const PusulaException('Bu sunucuda bekleyen çevrimdışı kayıt var. Önce eski sunucuda eşitleyin veya bekleyen işlemleri çözümleyin.');
    }
    await probeServer(next);
    _cookie ??= await _storage.read(key:_key);
    if (_cookie != null) {
      await _logoutLocked();
    } else {
      await _clear();
    }
    // Reuse an exact legacy namespace when returning to a previous server.
    // Otherwise store the normalized URL. Never move records between origins.
    var namespace = next;
    final keys = await _allLocalKeys();
    for (final key in keys) {
      if (!key.startsWith('pusula_queue_') && !key.startsWith('pusula_assessment_')) continue;
      final parts = key.split('_');
      if (parts.length < 4) continue;
      try {
        final original = Uri.decodeComponent(parts[2]);
        if (validateServerAddress(original) == next) { namespace = original; break; }
      } catch (_) { /* Leave unrelated legacy records in place. */ }
    }
    // Never replay a stale destination session before explicit login.
    await _storage.delete(key:'pusula_session_cookie_${Uri.encodeComponent(namespace)}');
    await _storage.write(key:serverPreferenceKey,value:namespace);
    _retired = true;
  });

  bool get offlineExpired => offline && (lastSnapshotAt == null || DateTime.now().toUtc().difference(lastSnapshotAt!).isNegative || DateTime.now().toUtc().difference(lastSnapshotAt!) >= offlineLifetime);

  Future<bool> restore() async {
    _cookie = await _storage.read(key: _key);
    if (_cookie == null || _cookie!.isEmpty) return false;
    try {
      await me();
      return true;
    } on SessionExpired {
      await _clear();
      return false;
    } on PusulaException {
      return false;
    }
  }

  Future<void> _clear() async {
    _cookie = null;
    _account = null; _user = null; offline = false; lastSnapshotAt = null;
    await _storage.delete(key: _key);
    await _deleteLocal(_snapshotKey);
    await _deleteLocal(_coachingKey);
    await _clearScoped();
    await _storage.delete(key: _reminderKey);
    await NativeTools.cancelReminders();
    await _storage.delete(key:_pushKey);
    try{await NativeTools.cacheClear();}catch(_) {}
    try{await NativeTools.pushDelete();}catch(_) {}
  }

  Future<http.Response> _send(String method, String path, [Map<String, dynamic>? data, String? replayActor, String? draftActor]) async {
    if (_retired) throw const SessionExpired();
    final request = http.Request(method, _url(path))..followRedirects=false;
    request.headers.addAll({
      'Accept': 'application/json',
      'X-Pusula-Request': '1',
    });
    final requestCookie=_cookie;
    if (requestCookie != null) request.headers['Cookie'] = requestCookie;
    if (replayActor != null) request.headers['X-Pusula-Replay-Actor']=replayActor;
    if (draftActor != null) request.headers['X-Pusula-Draft-Actor']=draftActor;
    if (data != null) request.headers['Content-Type'] = 'application/json';
    if (data != null) request.body = jsonEncode(data);
    late http.Response response;
    try {
      response = await _client.send(request).then(http.Response.fromStream).timeout(Duration(seconds: _backgroundMode ? 8 : 18));
    } catch (e) {
      offline = true;
      throw const NetworkUnavailable();
    }
    if (_retired || requestCookie!=_cookie) throw const SessionExpired();
    if (response.statusCode == 401 && path != '/api/auth/login') {
      await _clear();
      throw const SessionExpired();
    }
    if (response.statusCode >= 300) {
      var message = 'İşlem başarısız (${response.statusCode}).';
      try {
        final body = jsonDecode(utf8.decode(response.bodyBytes));
        final detail = body['detail'];
        if (detail is String) message = detail;
        if (detail is List) message = 'Gönderilen bilgileri kontrol edin.';
      } catch (_) {}
      throw PusulaException(message, status:response.statusCode);
    }
    return response;
  }

  Map<String, dynamic> _json(http.Response response) =>
      jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;

  Future<Map<String, dynamic>> login(String email, String password) => _guard(()=>_loginLocked(email,password));
  Future<Map<String, dynamic>> _loginLocked(String email, String password) async {
    final response = await _send('POST', '/api/auth/login',
        {'email': email.trim().toLowerCase(), 'password': password});
    final setCookie = response.headers['set-cookie'] ?? '';
    final cookie = RegExp(r'(?:^|[,;]\s*)(pusula_session=[A-Za-z0-9_-]+)')
        .firstMatch(setCookie)?.group(1);
    if (cookie == null) {
      throw const PusulaException('Sunucu oturum çerezi göndermedi.');
    }
    await _storage.delete(key: _key);
    await _deleteLocal(_snapshotKey);
    await _deleteLocal(_coachingKey);
    await _clearScoped();
    await _storage.delete(key: _reminderKey);
    await NativeTools.cancelReminders();
    await _storage.delete(key:_pushKey);
    try{await NativeTools.cacheClear();}catch(_) {}
    try{await NativeTools.pushDelete();}catch(_) {}
    _cookie = cookie; offline = false;
    await _storage.write(key: _key, value: cookie);
    final user = _json(response)['user'] as Map<String, dynamic>;
    _account = '${user['id']}'; _user = user;
    return user;
  }

  Future<void> activate(String email, String invitation, String password) async {
    await _send('POST', '/api/auth/activate', {
      'email': email.trim().toLowerCase(),
      'invitation': invitation.trim(),
      'password': password,
    });
  }

  Future<Map<String, dynamic>> me() async {
    final user = _json(await _send('GET', '/api/auth/me'))['user'] as Map<String, dynamic>;
    _account = '${user['id']}'; _user = user;
    return user;
  }

  Future<Map<String, dynamic>> snapshot() async {
    final session = _cookie;
    // Revalidate identity and role before using an offline workspace again.
    if (offline) {
      final previous = _user;
      final current = await me();
      if (previous != null && (previous['id'] != current['id'] || previous['role'] != current['role'])) {
        await _clear(); throw const SessionExpired();
      }
    }
    final data = _json(await _send('GET', '/api/v1/snapshot'));
    if (session != _cookie || session == null) throw const SessionExpired();
    offline = false; lastSnapshotAt = DateTime.now().toUtc();
    if (_user != null) {
      try { await _writeLocal(_snapshotKey,jsonEncode({
        'session':session,'savedAt':lastSnapshotAt!.toIso8601String(),'user':_user,'data':data
      })); } catch (_) { /* Online operation remains available if device storage is full. */ }
    }
    try {if(NativeTools.supported && _user?['role']=='student' && await _storage.read(key:_reminderKey)==session && _cookie==session) {await NativeTools.reminders(_reminderTimes(data),askPermission:false);}} catch (_) {}
    try {if(await _storage.read(key:_pushKey)==session && session==_cookie) await enablePush(askPermission:false);}catch(_) {}
    return data;
  }

  Future<void> enablePush({bool askPermission=true}) async {
    final session=_cookie;if(session==null||offline)throw const PusulaException('Çevrimiçi oturum gerekli.');
    final cfg=_json(await _send('GET','/api/v1/push/config'));
    if(cfg['fcm']!=true)throw const PusulaException('Sunucu FCM için yapılandırılmamış.');
    final token=await NativeTools.pushToken(askPermission:askPermission);
    if(token==null)throw const PusulaException('Bu cihazda FCM desteklenmiyor.');
    if(session!=_cookie)throw const SessionExpired();
    await _send('POST','/api/v1/push/devices',{'provider':'fcm','endpoint':token});
    if(session!=_cookie)throw const SessionExpired();
    await _storage.write(key:_pushKey,value:session);
  }
  Future<void> disablePush() async {
    if(offline)throw const PusulaException('Cihaz aboneliğini kapatmak için bağlanın.');
    final session=_cookie;
    final status=_json(await _send('GET','/api/v1/push/status'));
    for(final d in (status['devices'] as List).where((d)=>d['provider']=='fcm')) {
      if(session!=_cookie)throw const SessionExpired();
      await _send('DELETE','/api/v1/push/devices/${Uri.encodeComponent(d['id'].toString())}');
    }
    await _storage.delete(key:_pushKey);await NativeTools.pushDelete();
  }

  List<int> _reminderTimes(Map<String,dynamic> data) {
    final dates=<int>[];
    Iterable<Map> rows(String key)=>(data[key] is List)?(data[key] as List).whereType<Map>():const <Map>[];
    final prefs=data['notificationPreferences'];
    final qs=prefs is Map ? ((prefs['quiet_start'] as num?)?.toInt() ?? 1260) : 1260;
    final qe=prefs is Map ? ((prefs['quiet_end'] as num?)?.toInt() ?? 540) : 540;
    void add(DateTime? d){if(d==null||!d.isAfter(DateTime.now()))return;
      final tr=d.toUtc().add(const Duration(hours:3));final minute=tr.hour*60+tr.minute;
      final quiet=qs==qe?false:qs<qe?minute>=qs&&minute<qe:minute>=qs||minute<qe;
      if(!quiet)dates.add(d.millisecondsSinceEpoch);
    }
    for(final t in rows('studentTopics')){if(t['nextReview']!=null)add(DateTime.tryParse('${t['nextReview']}T09:00:00+03:00'));}
    for(final t in rows('tasks')){if(t['reviewStatus']=='assigned')add(DateTime.tryParse('${t['date']}T09:00:00+03:00'));}
    for(final m in rows('meetings')){final time='${m['time']}';final d=DateTime.tryParse('${m['date']}T${time.length==5?'$time:00':time}+03:00');add(d?.subtract(const Duration(minutes:30)));}
    return dates.toSet().toList()..sort();
  }
  Future<bool> enableReminders(Map<String,dynamic> data) async {
    final session=_cookie;
    if(offline||_user?['role']!='student'||session==null)throw const PusulaException('Çevrimiçi öğrenci oturumu gerekli.');
    final allowed=await NativeTools.reminders(_reminderTimes(data));
    if(_cookie!=session){await NativeTools.cancelReminders();throw const SessionExpired();}
    if(allowed)await _storage.write(key:_reminderKey,value:session);
    return allowed;
  }
  Future<void> disableReminders() async {await _storage.delete(key:_reminderKey);await NativeTools.cancelReminders();}

  /// Explainable plans and explicit coach-approved actions.
  Future<Map<String, dynamic>> decisionSupport(String sid) async =>
      _json(await _send('GET',
          '/api/v1/students/${Uri.encodeComponent(sid)}/decision-support'));

  Future<Map<String, dynamic>> coachToday() async =>
      Map<String,dynamic>.from(await _scopedRead('/api/v1/coach/today') as Map);

  Future<Map<String, dynamic>> quickTopicTask(String sid, String tid,
      {int minutes = 45, int questionGoal = 25}) async =>
      _json(await _send('POST',
          '/api/v1/students/${Uri.encodeComponent(sid)}/topics/${Uri.encodeComponent(tid)}/quick-task',
          {'minutes': minutes, 'questionGoal': questionGoal}));

  Future<Map<String, dynamic>> bulkTask(Map<String, dynamic> payload) async =>
      _json(await _send('POST', '/api/v1/coach/tasks/bulk', payload));

  Future<void> reviewTask(String id, String decision, String feedback, int version) async {
    await _write('POST', '/api/v1/tasks/${Uri.encodeComponent(id)}/review', {'decision':decision,'feedback':feedback,'expectedTaskVersion':version});
  }
  Future<void> reviewExam(String id, String decision, String feedback) async {
    await _write('POST', '/api/v1/exam-submissions/${Uri.encodeComponent(id)}/review', {'decision':decision,'feedback':feedback});
  }

  Future<void> saveTaskWork(String taskId, Map<String, dynamic> payload) async {
    await _queuedWrite('PUT', '/api/v1/tasks/${Uri.encodeComponent(taskId)}/work', payload,'Görev ve çalışma günlüğü');
  }

  // One encrypted, account- and student-scoped assessment draft. Only an explicit
  // user action retries it; no background submission or unverified success.
  String _assessmentDraftKey(String sid) {
    if (_account == null || _cookie == null) throw const SessionExpired();
    return 'pusula_assessment_${Uri.encodeComponent(_serverBase)}_${Uri.encodeComponent(_account!)}_${Uri.encodeComponent(sid)}';
  }
  Future<Map<String,dynamic>?> pendingAssessment(String sid) async {
    final raw = await _storage.read(key:_assessmentDraftKey(sid));
    return raw == null ? null : Map<String,dynamic>.from(jsonDecode(raw) as Map);
  }
  Future<void> discardAssessment(String sid) async {
    if (_draftBusy) throw const PusulaException('Ölçüm gönderimi devam ediyor.');
    await _storage.delete(key:_assessmentDraftKey(sid));
  }
  Future<void> _sendAssessmentDraft(String key, Map<String,dynamic> draft) async {
    if(key != _assessmentDraftKey('${draft['studentId']}')) throw const SessionExpired();
    await _write('POST', '/api/v1/topic-assessments', draft);
    await _storage.delete(key:key);
  }
  Future<void> retryAssessment(String sid) async {
    if (_draftBusy) throw const PusulaException('Ölçüm gönderimi devam ediyor.');
    _draftBusy = true;
    try {
      final key = _assessmentDraftKey(sid);
      final draft = await pendingAssessment(sid);
      if(draft == null) throw const PusulaException('Bekleyen ölçüm yok.');
      if(draft['studentId'] != sid) throw const PusulaException('Ölçüm öğrenciyle eşleşmiyor.');
      await _sendAssessmentDraft(key,draft);
    } finally {_draftBusy = false;}
  }
  Future<void> saveTopicAssessment(Map<String, dynamic> payload) async {
    if (_user?['role'] != 'student') throw const PusulaException('Ölçüm yalnızca öğrenciye aittir.');
    if(await pendingAssessment('${payload['studentId']}') != null) throw const PusulaException('Önce önceki ölçüm taslağını çözümleyin.');
    await _queuedWrite('POST', '/api/v1/topic-assessments', payload, 'Konu ölçümü');
  }

  String _queueKey() {
    if (_account == null || _cookie == null) throw const SessionExpired();
    return 'pusula_queue_${Uri.encodeComponent(_serverBase)}_${Uri.encodeComponent(_account!)}';
  }
  Future<List<Map<String,dynamic>>> _readQueue(String key) async {
    final raw = await _readLocal(key);
    return raw == null ? [] : (jsonDecode(raw) as List).map((x)=>Map<String,dynamic>.from(x as Map)).toList();
  }
  Future<List<Map<String,dynamic>>> pendingOperations() async => _readQueue(_queueKey());
  Future<void> _saveQueue(String key,List<Map<String,dynamic>> items) async {
    if(items.isEmpty) {await _deleteLocal(key);}
    else {await _writeLocal(key,jsonEncode(items));}
  }
  bool _studentOperation(String method,String path) =>
    (method=='PUT' && RegExp(r'^/api/v1/tasks/[^/]+/work$').hasMatch(path)) ||
    (method=='POST' && {'/api/v1/study-sessions','/api/v1/topic-assessments','/api/v1/exams','/api/v1/coaching/errors','/api/v1/coaching/proposals'}.contains(path)) ||
    (method=='PUT' && path=='/api/v1/coaching/checkins') ||
    (method=='POST' && RegExp(r'^/api/v1/coaching/tasks/[^/]+/reschedule$').hasMatch(path)) ||
    (method=='POST' && RegExp(r'^/api/v1/ecosystem/(students/[^/]+/messages|repeats/[^/]+/result)$').hasMatch(path));
  Future<void> _deliver(String key,Map<String,dynamic> item) async {
    if(key != _queueKey() || (_deviceStore && await _storage.read(key:_key)!=_cookie)) throw const SessionExpired();
    final body=Map<String,dynamic>.from(item['body'] as Map);
    final role=_user?['role'];
    if(item['role']!=null && item['role']!=role) throw const PusulaException('Kuyruk oluşturulduktan sonra hesap rolü değişmiş.');
    if(role=='student' && !_studentOperation('${item['method']}','${item['path']}')) throw const PusulaException('Öğrenci kuyruğunda yetkisiz işlem.');
    if(!{'student','coach','assistant'}.contains(role)) throw const PusulaException('Bu rol işlem gönderemez.');
    final parts=item['imageParts'] as int? ?? 0;
    if(parts>0) {
      final image=StringBuffer();
      for(var i=0;i<parts;i++) {
        final part=await _storage.read(key:'${key}_${item['id']}_image_$i');
        if(part==null)throw const PusulaException('Fotoğraf kaydı eksik. İşlem gönderilmedi.');
        image.write(part);
      }
      body['imageBase64']=image.toString();
    }
    if(key != _queueKey()) throw const SessionExpired();
    await _send('${item['method']}','${item['path']}',body,_user?['role']=='student'?_account:null,role!='student'&&item['method']=='POST'&&item['path']=='/api/v1/tasks'?_account:null);
    final items=await _readQueue(key);
    items.removeWhere((x)=>x['id']==item['id']);
    await _saveQueue(key,items);
    await _deleteImage(key,item);
  }
  Future<void> _deleteImage(String key,Map<String,dynamic> item) async {
    for(var i=0;i<(item['imageParts'] as int? ?? 0);i++) {
      try {await _storage.delete(key:'${key}_${item['id']}_image_$i');} catch (_) {}
    }
  }
  Future<void> _queuedWrite(String method,String path,Map<String,dynamic> body,String label) => _guard(()=>_queuedWriteLocked(method,path,body,label));
  Future<void> _queuedWriteLocked(String method,String path,Map<String,dynamic> body,String label) async {
    if(_queueBusy) throw const PusulaException('Başka bir gönderim devam ediyor.');
    _queueBusy=true;
    try {
      final key=_queueKey();
      if(!{'student','coach','assistant'}.contains(_user?['role'])) throw const PusulaException('Bu rol işlem gönderemez.');
      if(_user?['role']=='student' && !_studentOperation(method,path)) throw const PusulaException('Öğrenci kuyruğunda yetkisiz işlem.');
      final items=await _readQueue(key);
      if(offline && _user?['role']!='student') {
        if(method!='POST'||path!='/api/v1/tasks')throw const PusulaException('Koç onayları ve diğer yönetim işlemleri çevrimiçi bağlantı gerektirir.');
      }
      if(offlineExpired) throw const PusulaException('Çevrimdışı çalışma süresi doldu.');
      for(final x in items.where((x)=>x['path']==path)) {
        final previous=Map<String,dynamic>.from(x['body'] as Map)..remove('clientRequestId');
        final next=Map<String,dynamic>.from(body);
        final photo=next.remove('imageBase64');
        previous.remove('imageBase64');
        if(jsonEncode(previous)!=jsonEncode(next))continue;
        final parts=x['imageParts'] as int? ?? 0;
        if(parts==0&&(photo==null||photo==''))throw const PusulaException('Aynı işlem zaten kuyrukta.');
        if(parts>0&&photo is String) {
          final existing=StringBuffer();
          for(var i=0;i<parts;i++){existing.write(await _storage.read(key:'${key}_${x['id']}_image_$i')??'');}
          if(existing.toString()==photo)throw const PusulaException('Aynı fotoğraflı işlem zaten kuyrukta.');
        }
      }
      if(items.length>=100) throw const PusulaException('Bekleyen işlem sınırı doldu. Önce kuyruğu inceleyin.');
      if(method!='POST' && items.any((x)=>x['path']==path && (path!='/api/v1/coaching/checkins'||(x['body'] as Map)['day']==body['day']))) throw const PusulaException('Bu görev için bekleyen işlem var. Önce kuyruğu çözümleyin.');
      final random=Random.secure();
      final id=List.generate(16,(_)=>random.nextInt(256).toRadixString(16).padLeft(2,'0')).join();
      final item=<String,dynamic>{'id':id,'method':method,'path':path,'label':label,'role':_user?['role'],'body':{...body,'clientRequestId':id},'created':DateTime.now().toUtc().toIso8601String()};
      final photo=body['imageBase64'];
      if(photo is String && photo.isNotEmpty) {
        if(photo.length>1400000)throw const PusulaException('Fotoğraf çok büyük.');
        if(items.fold<int>(0,(sum,x)=>sum+(x['imageParts'] as int? ?? 0))+(photo.length/48000).ceil()>250)throw const PusulaException('Çevrimdışı fotoğraf alanı doldu. Önce bekleyen kayıtları eşitleyin.');
        // Store encrypted chunks separately, not in the queue JSON.
        final payload=Map<String,dynamic>.from(item['body'] as Map)..remove('imageBase64');
        item['body']=payload; item['imageParts']=(photo.length/48000).ceil();
        try {
          for(var i=0;i<(item['imageParts'] as int);i++) {
            await _storage.write(key:'${key}_${id}_image_$i',value:photo.substring(i*48000,min((i+1)*48000,photo.length)));
          }
        } catch (_) {await _deleteImage(key,item);rethrow;}
      }
      items.add(item);
      try {await _saveQueue(key,items);} catch (_) {await _deleteImage(key,item);rethrow;}
      if(offline || items.length>1) throw const QueuedLocally();
      try {await _deliver(key,item);}
      on NetworkUnavailable {throw const QueuedLocally();}
      on PusulaException catch(e) {
        // A definitive validation/authorization conflict is never silently retried.
        if(e.status!=null && e.status!>=400 && e.status!<500 && e.status!=429 && e.status!=401) {
          item['blocked']=true; item['error']=e.message; await _saveQueue(key,items);
        }
        rethrow;
      }
    } finally {_queueBusy=false;}
  }
  Future<void> retryOperation(String id) => _guard(()=>_retryOperationLocked(id));
  Future<void> _retryOperationLocked(String id) async {
    await _verifyReplayIdentity();
    if(_queueBusy) throw const PusulaException('Başka bir gönderim devam ediyor.');
    _queueBusy=true;
    try {
      final key=_queueKey(); final items=await _readQueue(key);
      final item=items.firstWhere((x)=>x['id']==id);
      if(items.first['id']!=id) throw const PusulaException('Önce kuyruk başındaki işlemi çözümleyin.');
      if(item['blocked']==true) throw const PusulaException('Çakışan işlem yeniden gönderilemez. Güncel veriyi inceleyip yeni işlem oluşturun.');
      try {await _deliver(key,item);}
      on PusulaException catch(e) {
        if(e.status!=null && e.status!>=400 && e.status!<500 && e.status!=429 && e.status!=401) {
          item['blocked']=true;item['error']=e.message;await _saveQueue(key,items);
        }
        rethrow;
      }
    } finally {_queueBusy=false;}
  }
  /// Foreground recovery; identity is checked again before any replay.
  Future<int> autoSyncStudent() async {
    if (_queueBusy || _user?['role']!='student' || _cookie==null) return 0;
    if((await pendingOperations()).isEmpty) return 0;
    final owner=_account;
    final current=await me();
    if (current['role']!='student'||current['id'].toString()!=owner) throw const SessionExpired();
    return retryPendingOperations();
  }
  /// Explicit, ordered retry. Stop on the first conflict/network failure.
  /// Keep all unconfirmed items; never synthesize an academic success.
  Future<int> retryPendingOperations() => _guard(() async {await _verifyReplayIdentity();return _retryPendingLocked();});
  Future<void> _verifyReplayIdentity() async {
    final owner=_account, role=_user?['role'];
    final current=await me();
    if(current['id'].toString()!=owner||current['role']!=role)throw const SessionExpired();
    offline=false;
  }
  Future<int> _retryPendingLocked({int? limit}) async {
    if(_queueBusy) throw const PusulaException('Başka bir gönderim devam ediyor.');
    _queueBusy=true;
    var sent=0;
    try {
      final key=_queueKey();
      final items=await _readQueue(key);
      for(final item in items) {
        if(item['blocked']==true || (limit!=null && sent>=limit)) break;
        try {await _deliver(key,item);sent++;}
        on PusulaException catch(e) {
          if(e.status!=null && e.status!>=400 && e.status!<500 && e.status!=429 && e.status!=401) {
            final remaining=await _readQueue(key);
            for(final row in remaining) {if(row['id']==item['id']) {row['blocked']=true;row['error']=e.message;}}
            await _saveQueue(key,remaining);
          }
          rethrow;
        }
      }
      return sent;
    } finally {_queueBusy=false;}
  }
  Future<void> discardOperation(String id) => _guard(()=>_discardOperationLocked(id));
  Future<void> _discardOperationLocked(String id) async {
    if(_queueBusy) throw const PusulaException('Başka bir gönderim devam ediyor.');
    _queueBusy=true;
    try {final key=_queueKey(); final items=await _readQueue(key);final removed=items.where((x)=>x['id']==id).toList();items.removeWhere((x)=>x['id']==id);await _saveQueue(key,items);for(final x in removed){await _deleteImage(key,x);}}
    finally {_queueBusy=false;}
  }

  /// Called by an OS-scheduled headless engine. Never opens the UI or replays
  /// coach operations. Server identity is rechecked inside the shared lock.
  Future<bool> backgroundSync() => _guard(() async {
    _backgroundMode=true;
    try {
      await _loadServerAddressLocked();
      _cookie=await _storage.read(key:_key);
      if(_cookie==null)return true;
      final user=await me();
      if(user['role']!='student')return true;
      final queue=await _readQueue(_queueKey());
      if(queue.isEmpty||queue.first['blocked']==true)return true;
      await _retryPendingLocked(limit:1);
      return true;
    } on SessionExpired {return true;}
      on PusulaException catch(e){return e.status!=null && e.status!>=400 && e.status!<500 && e.status!=429;}
    finally {_backgroundMode=false;}
  });

  Future<void> verifyTopic(String sid, String tid, {
    required String firstAssessmentId,
    required String secondAssessmentId,
  }) async {
    await _write('POST', '/api/v1/students/${Uri.encodeComponent(sid)}/topics/${Uri.encodeComponent(tid)}/verify', {
      'firstAssessmentId': firstAssessmentId,
      'secondAssessmentId': secondAssessmentId,
    });
  }

  Future<void> addStudy(String studentId, String subject, int minutes, String note, {String? topicId}) async {
    final now = DateTime.now();
    final today = '${now.year.toString().padLeft(4, '0')}-'
        '${now.month.toString().padLeft(2, '0')}-${now.day.toString().padLeft(2, '0')}';
    await _queuedWrite('POST', '/api/v1/study-sessions', {
      'studentId': studentId,
      'date': today,
      'subject': subject,
      'minutes': minutes,
      'note': note.trim(),
      'topicId': topicId,
    },'Çalışma kaydı');
  }

  // Mobil koç ve asistan işlemleri; yetki kararları yalnızca sunucudadır.
  Future<Map<String, dynamic>> _write(
      String method, String path, Map<String, dynamic> body) async =>
      _json(await _send(method, path, body));

  Future<Map<String,dynamic>> commandCenter() async {
    final session=_cookie, owner=_account;
    if(session==null||owner==null||_user?['role']!='coach')throw const SessionExpired();
    final result=_json(await _send('GET','/api/v1/command-center/workspace'));
    if(_cookie!=session||_account!=owner)throw const SessionExpired();
    return result;
  }

  // Only workspace and catalog/summary JSON are cached, never credentials or raw images.
  Future<dynamic> coachingGet(String suffix) async {
    final session=_cookie, owner=_account, role=_user?['role'];
    if(session==null||owner==null)throw const SessionExpired();
    final cacheable=suffix=='workspace'||RegExp(r'^students/[^/]+/(catalog|weekly-summary)$').hasMatch(suffix);
    Future<Map<String,dynamic>> cache() async {
      final raw=await _readLocal(_coachingKey);
      if(raw==null)return {};
      final e=Map<String,dynamic>.from(jsonDecode(raw) as Map);
      if(e['session']!=session||e['owner']!=owner||e['role']!=role)return {};
      return Map<String,dynamic>.from(e['entries'] as Map);
    }
    try {
      final response=await _send('GET','/api/v1/coaching/$suffix');
      final value=jsonDecode(utf8.decode(response.bodyBytes));
      if(cacheable) {try {
        final entries=await cache();
        if(_cookie!=session||_account!=owner)throw const SessionExpired();
        entries[suffix]={'at':DateTime.now().toUtc().toIso8601String(),'value':value};
        await _writeLocal(_coachingKey,jsonEncode({'session':session,'owner':owner,'role':role,'entries':entries}));
      } on SessionExpired {rethrow;} catch (_) {}}
      return value;
    } on NetworkUnavailable {
      if(!cacheable||offlineExpired||_cookie!=session)rethrow;
      final entries=await cache();final item=entries[suffix];
      if(item is! Map)rethrow;
      final age=DateTime.now().toUtc().difference(DateTime.parse('${item['at']}'));
      if(age.isNegative||age>=offlineLifetime||_cookie!=session||_account!=owner||_user?['role']!=role)rethrow;
      return item['value'];
    }
  }
  Future<dynamic> ecosystemGet(String suffix) => _scopedRead('/api/v1/ecosystem/$suffix');
  Future<Map<String,dynamic>> ecosystemWrite(String method,String suffix,Map<String,dynamic> body) async {
    final session=_cookie,owner=_account;
    if(session==null||owner==null)throw const SessionExpired();
    final path='/api/v1/ecosystem/$suffix';
    if(_user?['role']=='student'&&_studentOperation(method,path)){final payload=Map<String,dynamic>.from(body)..remove('clientRequestId');await _queuedWrite(method,path,payload,'Koçluk · $suffix');return {'ok':true};}
    if(offline)throw const PusulaException('Çevrimiçi oturum gerekli.');
    final r=await _write(method,path,body);
    if(_cookie!=session||_account!=owner)throw const SessionExpired();
    return r;
  }
  Future<dynamic> advancedGet(String suffix) => _scopedRead('/api/v1/advanced/$suffix');
  Future<Uint8List> messageAttachment(String id) async => base64Decode(await _scopedRead('/api/v1/advanced/messages/${Uri.encodeComponent(id)}/attachment',binary:true) as String);
  Future<Map<String,dynamic>> advancedWrite(String method,String suffix,Map<String,dynamic> body) async {
    if(offline)throw const PusulaException('Bu işlem çevrimiçi sunucu doğrulaması gerektirir.');
    return _write(method,'/api/v1/advanced/$suffix',body);
  }
  Future<dynamic> _scopedRead(String path,{bool binary=false}) async {
    final session=_cookie,owner=_account,role=_user?['role'];
    if(session==null||owner==null)throw const SessionExpired();
    final key='${_coachingKey}_ecosystem_${Uri.encodeComponent(path)}';
    try {
      if(offline)throw const NetworkUnavailable();
      final response=await _send('GET',path);
      final dynamic value=binary?base64Encode(response.bodyBytes):jsonDecode(utf8.decode(response.bodyBytes));
      if(session!=_cookie||owner!=_account)throw const SessionExpired();
      // Bound per-account encrypted cached entries; avoid unbounded storage.
      try {final envelope=jsonEncode({'session':session,'owner':owner,'role':role,'at':DateTime.now().toUtc().toIso8601String(),'value':value});
        if(_deviceStore){await _writeLocal(key,envelope);}else{
          final keys=(await _storage.readAll()).keys.where((k)=>k.startsWith('${_coachingKey}_ecosystem_')).toList();
          if(keys.length<80||keys.contains(key))await _storage.write(key:key,value:envelope);
        }
      }catch(_) {}
      return value;
    } on NetworkUnavailable {
      if(offlineExpired||session!=_cookie||owner!=_account)rethrow;
      String? raw=await _readLocal(key);if(raw==null&&NativeTools.android){raw=await NativeTools.cacheGet(key);if(raw!=null)await _writeLocal(key,raw);}if(raw==null)rethrow;
      final saved=jsonDecode(raw) as Map;final age=DateTime.now().toUtc().difference(DateTime.parse(saved['at'] as String));
      if(saved['session']!=session||saved['owner']!=owner||saved['role']!=role||age.isNegative||age>=offlineLifetime||session!=_cookie||owner!=_account)rethrow;
      return saved['value'];
    }
  }
  Future<Uint8List> coachingImage(String id) async => base64Decode(await _scopedRead('/api/v1/coaching/errors/${Uri.encodeComponent(id)}/image',binary:true) as String);
  Future<Map<String,dynamic>> coachingWrite(String method, String suffix, Map<String,dynamic> body) async {
    final path='/api/v1/coaching/$suffix';
    if(_user?['role']=='student' && _studentOperation(method,path)) {
      await _queuedWrite(method,path,body,'Koçluk · $suffix');return {'ok':true};
    }
    if (offline) throw const PusulaException('Bu koçluk işlemi çevrimiçi oturum gerektirir.');
    return _write(method,path,body);
  }

  Future<Map<String, dynamic>> createStudent({
    required String name, required String email, required String grade,
    required String track, required String target, required String theme,
    int weeklyGoal = 900, String? photoBase64,
  }) => _write('POST', '/api/coach/students', {
    'name': name.trim(), 'email': email.trim().isEmpty ? null : email.trim().toLowerCase(),
    'grade': grade.trim(), 'track': track, 'target': target.trim(),
    'weeklyGoal': weeklyGoal, 'notes': '', 'profileTheme': theme,
    if(photoBase64!=null) 'photoBase64':photoBase64,
  });

  Future<Uint8List> profilePhoto(String studentId) async {
    if(offline)throw const NetworkUnavailable();
    final session=_cookie, owner=_account;
    if(session==null||owner==null)throw const SessionExpired();
    final r=await _send('GET','/api/v1/students/${Uri.encodeComponent(studentId)}/photo');
    if(session!=_cookie||owner!=_account)throw const SessionExpired();
    return r.bodyBytes;
  }

  Future<Map<String, dynamic>> newInvitation(String studentId) =>
      _write('POST', '/api/coach/students/${Uri.encodeComponent(studentId)}/invite', {});

  Future<void> updateProfile(String studentId, Map<String, dynamic> changes) async {
    await _write('PATCH', '/api/v1/students/${Uri.encodeComponent(studentId)}/profile', changes);
  }

  Future<void> createTask(Map<String, dynamic> payload) async {
    await _queuedWrite('POST', '/api/v1/tasks', payload,'Görev oluşturma');
  }

  Future<void> editTask(String taskId, Map<String, dynamic> payload) async {
    await _write('PUT', '/api/v1/tasks/${Uri.encodeComponent(taskId)}', payload);
  }

  Future<void> createExam(Map<String, dynamic> payload) async {
    await _queuedWrite('POST', '/api/v1/exams', payload,'Deneme sonucu');
  }

  Future<void> changeTopic(String studentId, String topicId, Map<String, dynamic> payload) async {
    await _write('PUT', '/api/v1/students/${Uri.encodeComponent(studentId)}/topics/${Uri.encodeComponent(topicId)}', payload);
  }

  Future<void> createTopic(Map<String, dynamic> payload) async {
    await _write('POST', '/api/v1/topics', payload);
  }

  Future<void> saveExamErrors(String examId, List<Map<String, dynamic>> errors) async {
    await _write('PUT', '/api/v1/exams/${Uri.encodeComponent(examId)}/errors', {'errors': errors});
  }

  Future<void> createMeeting(Map<String, dynamic> payload) async {
    await _queuedWrite('POST', '/api/v1/meetings', payload,'Görüşme');
  }

  Future<void> createMotivation(String studentId, String message) async {
    await _queuedWrite('POST', '/api/v1/motivation', {'studentId': studentId, 'message': message},'Motivasyon mesajı');
  }

  Future<void> setGoal(Map<String, dynamic> payload) async {
    await _write('PUT', '/api/v1/period-goals', payload);
  }

  Future<Map<String, dynamic>> suggestions(String studentId) async =>
      _json(await _send('GET', '/api/v1/students/${Uri.encodeComponent(studentId)}/plan-suggestions'));

  Future<Map<String, dynamic>> createTeamMember(Map<String, dynamic> payload) =>
      _write('POST', '/api/v1/coach/team', payload);

  Future<void> markNotificationsRead(List<String> ids) async {
    await _write('PATCH', '/api/v1/notifications/read', {'ids': ids});
  }

  Future<void> logout() => _guard(_logoutLocked);
  Future<void> _logoutLocked() async {
    try {
      await _send('POST', '/api/auth/logout', {});
    } catch (_) {
      // Local token must always be discarded even if the server is offline.
    } finally {
      await _clear();
    }
  }

  void dispose() => _client.close();
}

class PusulaException implements Exception {
  const PusulaException(this.message,{this.status});
  final String message;
  final int? status;
  @override
  String toString() => message;
}

class QueuedLocally extends PusulaException {
  const QueuedLocally():super('Cihaza kaydedildi. Sunucu eşitlemesi bekleniyor.');
}

class SessionExpired extends PusulaException {
  const SessionExpired() : super('Oturum süresi doldu. Yeniden giriş yapın.');
}

class NetworkUnavailable extends PusulaException {
  const NetworkUnavailable():super('Sunucuya erişilemiyor. Adres, HTTPS ve ağı kontrol edin.');
}
