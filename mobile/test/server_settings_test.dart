import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;
import 'package:pusula_yks_mobile/api.dart';
import 'package:pusula_yks_mobile/server_settings.dart';

class RecordingClient extends http.BaseClient {
  final requests=<http.BaseRequest>[];
  int status=200;
  String body='{"status":"ok","version":"10.0.1"}';
  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) async {
    requests.add(request);
    return http.StreamedResponse(Stream.value(utf8.encode(body)),status);
  }
}

void main(){
  TestWidgetsFlutterBinding.ensureInitialized();
  const old='https://old.example.org';
  const next='https://new.example.org';
  const storage=FlutterSecureStorage();
  setUp(()=>FlutterSecureStorage.setMockInitialValues({}));

  test('valid origins and release HTTP restrictions',(){
    expect(PusulaApi.validateServerAddress(' HTTPS://Example.org:443/ '), 'https://example.org');
    expect(PusulaApi.validateServerAddress('http://100.64.1.2:8000',debugHttp:true),'http://100.64.1.2:8000');
    for(final bad in ['http://example.org','https://user:pw@example.org','https://example.org/api','https://example.org?x=1','https://example.org/#x','file:///tmp/test']){
      expect(()=>PusulaApi.validateServerAddress(bad,debugHttp:true),throwsA(isA<PusulaException>()));
    }
    expect(()=>PusulaApi.validateServerAddress('http://10.0.2.2:8000',debugHttp:false),throwsA(isA<PusulaException>()));
  });

  test('probe is anonymous, no redirect, exact health contract',()async{
    final client=RecordingClient();
    final api=PusulaApi(client:client,storage:storage,baseAddress:old);
    addTearDown(api.dispose);
    expect(await api.probeServer(next),'10.0.1');
    final req=client.requests.single;
    expect(req.url.toString(),'$next/api/health');
    expect(req.method,'GET');
    expect(req.followRedirects,isFalse);
    expect(req.headers.keys.map((x)=>x.toLowerCase()),isNot(contains('cookie')));
    client.status=302;
    await expectLater(api.probeServer(next),throwsA(isA<PusulaException>()));
    client.status=200;client.body='{"status":"ok","version":"7.0.0"}';
    await expectLater(api.probeServer(next),throwsA(isA<PusulaException>()));
  });

  test('switch persists destination, retires old client and removes stale cookies',()async{
    final client=RecordingClient();
    final api=PusulaApi(client:client,storage:storage,baseAddress:old);
    addTearDown(api.dispose);
    final oldKey='pusula_session_cookie_${Uri.encodeComponent(old)}';
    final newKey='pusula_session_cookie_${Uri.encodeComponent(next)}';
    await storage.write(key:oldKey,value:'pusula_session=oldToken');
    await storage.write(key:newKey,value:'pusula_session=otherToken');
    await api.changeServerAddress(next);
    expect(await storage.read(key:PusulaApi.serverPreferenceKey),next);
    expect(await storage.read(key:oldKey),isNull);
    expect(await storage.read(key:newKey),isNull);
    expect(client.requests.first.url.toString(),'$next/api/health');
    expect(client.requests.first.headers['Cookie'],isNull);
    expect(client.requests.last.url.toString(),'$old/api/auth/logout');
    expect(client.requests.last.headers['Cookie'],'pusula_session=oldToken');
    await expectLater(api.me(),throwsA(isA<SessionExpired>()));
    final restored=PusulaApi(client:RecordingClient(),storage:storage,baseAddress:old);
    addTearDown(restored.dispose);
    await restored.loadServerAddress();
    expect(restored.serverAddress,next);
  });

  test('pending old origin queue blocks switch without touching records',()async{
    final client=RecordingClient();
    final api=PusulaApi(client:client,storage:storage,baseAddress:old);
    addTearDown(api.dispose);
    final key='pusula_queue_${Uri.encodeComponent('$old/')}_student';
    const data='[{"id":"pending"}]';
    await storage.write(key:key,value:data);
    await expectLater(api.changeServerAddress(next),throwsA(isA<PusulaException>()));
    expect(await storage.read(key:key),data);
    expect(client.requests,isEmpty);
    expect(await storage.read(key:PusulaApi.serverPreferenceKey),isNull);
  });

  test('legacy URL with slash restored without renaming its session namespace',()async{
    final legacy='$old/';
    final key='pusula_session_cookie_${Uri.encodeComponent(legacy)}';
    await storage.write(key:key,value:'pusula_session=legacyToken');
    final api=PusulaApi(client:RecordingClient(),storage:storage,baseAddress:next);
    addTearDown(api.dispose);
    await api.loadServerAddress();
    expect(api.serverAddress,legacy);
    expect(await storage.read(key:key),'pusula_session=legacyToken');
  });

  test('failed health check leaves current origin and cookie intact',()async{
    final client=RecordingClient()..status=503;
    final api=PusulaApi(client:client,storage:storage,baseAddress:old);
    addTearDown(api.dispose);
    final key='pusula_session_cookie_${Uri.encodeComponent(old)}';
    await storage.write(key:key,value:'pusula_session=oldToken');
    await expectLater(api.changeServerAddress(next),throwsA(isA<PusulaException>()));
    expect(await storage.read(key:key),'pusula_session=oldToken');
    expect(await storage.read(key:PusulaApi.serverPreferenceKey),isNull);
    expect(client.requests.length,1);
  });

  testWidgets('server settings page fits a narrow phone and probes address',(tester)async{
    await tester.binding.setSurfaceSize(const Size(320,800));
    addTearDown(()=>tester.binding.setSurfaceSize(null));
    final api=PusulaApi(client:RecordingClient(),storage:storage,baseAddress:old);
    addTearDown(api.dispose);
    await tester.pumpWidget(MaterialApp(home:ServerSettingsPage(api:api)));
    await tester.enterText(find.byKey(const Key('server-address')),next);
    await tester.ensureVisible(find.text('Bağlantıyı test et'));
    await tester.tap(find.text('Bağlantıyı test et'));
    await tester.pumpAndSettle();
    expect(find.text('Bağlantı başarılı · Pusula YKS v10.0.1'),findsOneWidget);
    expect(tester.takeException(),isNull);
  });
}
