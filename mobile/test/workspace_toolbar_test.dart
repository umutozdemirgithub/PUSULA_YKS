import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pusula_yks_mobile/api.dart';
import 'package:pusula_yks_mobile/push_ui.dart';

void main() {
  for (final width in [320.0, 360.0, 390.0, 430.0]) {
    testWidgets('workspace toolbar at $width logical pixels', (tester) async {
      await tester.binding.setSurfaceSize(Size(width, 850));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final api = PusulaApi();
      addTearDown(api.dispose);
      var refreshed = 0;
      var loggedOut = false;
      ThemeMode? theme;
      await tester.pumpWidget(MaterialApp(home: Scaffold(
        appBar: AppBar(
          title: const Text('Pusula | Koç', maxLines: 1, overflow: TextOverflow.ellipsis),
          actions: [
            IconButton(tooltip: 'Yenile', onPressed: () { refreshed++; }, icon: const Icon(Icons.refresh)),
            WorkspaceActionMenu(api: api, refresh: () async { refreshed++; },
              onLogout: () async { loggedOut = true; },
              onThemeChanged: (mode) async { theme = mode; }),
          ],
        ),
      )));
      expect(tester.takeException(), isNull);
      await tester.tap(find.byTooltip('Yenile'));
      expect(refreshed, 1);
      await tester.tap(find.byTooltip('Çalışma alanı işlemleri'));
      await tester.pumpAndSettle();
      expect(find.text('Bekleyen işlemler'), findsOneWidget);
      await tester.tap(find.text('Görünüm: Koyu'));
      await tester.pumpAndSettle();
      expect(theme, ThemeMode.dark);
      await tester.tap(find.byTooltip('Çalışma alanı işlemleri'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Çıkış yap'));
      await tester.pumpAndSettle();
      expect(loggedOut, isTrue);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox.shrink());
    });
  }
}
