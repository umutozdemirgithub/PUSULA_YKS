import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pusula_yks_mobile/api.dart';
import 'package:pusula_yks_mobile/main.dart';

class FixtureApi extends PusulaApi {
  FixtureApi(this.role);
  final String role;
  @override
  Future<Map<String,dynamic>?> restoreWorkspace() async => {
    'user': {'id':'fixture','role':role,'name':'Test'},
    'data': {
      'students': [{'id':'student','name':'Test Öğrenci','grade':'12','track':'Sayısal','profileTheme':'mint'}],
      'meetings':[{'studentId':'student','topic':'Haftalık görüşme','date':'2026-11-25','time':'14:00','sharedSummary':'Paylaşılan özet'}],
      'periodGoals':[{'studentId':'student','periodType':'week','periodStart':'2026-11-23','minutesGoal':600,'questionsGoal':120,'examsGoal':2}],
    },
  };
}

void main() {
  for(final role in ['student','parent']) {
    testWidgets('$role role-specific compact navigation', (tester) async {
      await tester.binding.setSurfaceSize(const Size(390, 1000));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpWidget(PusulaApp(apiOverride:FixtureApi(role)));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      expect(find.byType(NavigationDestination), findsNWidgets(5));
      await tester.tap(find.byTooltip('Çalışma alanı işlemleri'));
      await tester.pumpAndSettle();
      expect(find.text('Bekleyen işlemler'), findsOneWidget);
      expect(find.text('Görünüm: Koyu'), findsOneWidget);
      expect(find.text('Çıkış yap'), findsOneWidget);
      await tester.tap(find.text('Görünüm: Sistem'));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      await tester.tap(find.text('Diğer'));
      await tester.pumpAndSettle();
      expect(find.text('Koç geri bildirimleri'), role=='student'?findsOneWidget:findsNothing);
      expect(find.text('Görüşmeler'), findsOneWidget);
      await tester.tap(find.text('Görüşmeler'));
      await tester.pumpAndSettle();
      expect(find.text('Haftalık görüşme'), findsOneWidget);
      expect(find.textContaining('Paylaşılan özet'), findsOneWidget);
      await tester.tap(find.text('Diğer menülere dön'));
      await tester.pumpAndSettle();
      expect(find.text('Gelişim'), findsOneWidget);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox.shrink());
    });
  }
}
