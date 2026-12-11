import 'dart:convert';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:pusula_yks_mobile/api.dart';

void main() {
  for (final photo in <String?>[null, '', 'cGhvdG8=']) {
    test('createStudent preserves optional photo payload: $photo', () async {
      var requests = 0;
      final client = MockClient((request) async {
        requests++;
        expect(request.method, 'POST');
        expect(request.url.path, '/api/coach/students');
        final body = jsonDecode(request.body) as Map<String, dynamic>;
        expect(body['name'], 'Student');
        expect(body['email'], 'student@example.test');
        expect(body.containsKey('photoBase64'), photo != null);
        if (photo != null) expect(body['photoBase64'], photo);
        return http.Response('{"id":"synthetic"}', 201);
      });
      final api = PusulaApi(client: client, baseAddress: 'https://qa.example.test');
      addTearDown(api.dispose);
      final result = await api.createStudent(
        name: ' Student ', email: ' STUDENT@example.test ', grade: '12',
        track: 'Sayisal', target: '', theme: 'burgundy', photoBase64: photo,
      );
      expect(result['id'], 'synthetic');
      expect(requests, 1);
    });
  }
}
