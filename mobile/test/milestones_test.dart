import 'package:flutter_test/flutter_test.dart';
import 'package:pusula_yks_mobile/metrics.dart';
void main(){
 test('confirmed task milestone only at a transition',(){
  Map<String,dynamic> snap(int done)=>{'students':[{'id':'s','name':'Ada'}],'tasks':[for(var i=0;i<3;i++){'studentId':'s','id':'$i','date':'2026-11-25','done':i<done}]};
  final date=DateTime(2026,11,25);
  expect(confirmedMilestones(null,snap(3),clock:date),isEmpty);
  expect(confirmedMilestones(snap(2),snap(3),clock:date),hasLength(2));
  expect(confirmedMilestones(snap(3),snap(3),clock:date),isEmpty);
 });
}
