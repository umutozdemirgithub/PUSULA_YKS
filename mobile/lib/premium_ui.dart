import 'package:flutter/material.dart';

/// Connection state reflects last successful API snapshot, not connectivity guesses.
class SyncStatus extends StatelessWidget {
  const SyncStatus({super.key, required this.lastSync, required this.failed});
  final DateTime? lastSync;
  final bool failed;
  @override
  Widget build(BuildContext context) {
    final local = lastSync?.toLocal();
    final stamp = local == null ? 'Henüz eşitlenmedi' :
        'Son eşitleme: ${TimeOfDay.fromDateTime(local).format(context)}';
    final scheme = Theme.of(context).colorScheme;
    return Card(child: Padding(padding: const EdgeInsets.all(12), child: Row(children: [
      Icon(failed ? Icons.cloud_off : Icons.cloud_done_outlined,
          color: failed ? scheme.error : scheme.primary),
      const SizedBox(width: 8), Expanded(child: Text(failed ?
        'Sunucuya ulaşılamadı. $stamp. Bekleyen işlemler için sunucu onayı gerekir.' : stamp)),
    ])));
  }
}

class EvidenceSteps extends StatelessWidget {
  const EvidenceSteps({super.key, required this.stage, this.readyDate});
  final String stage;
  final String? readyDate;
  @override
  Widget build(BuildContext context) {
    final level = ['initial','waiting','retention','ready','approved'].indexOf(stage);
    const labels = ['İlk test','Bekleme','Tekrar','Koç onayı'];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Row(children: [for (var i=0;i<4;i++) Expanded(child: Column(children: [
        Icon(level>i ? Icons.check_circle : level==i ? Icons.radio_button_checked : Icons.radio_button_unchecked,
          color: level>i ? Colors.teal : Theme.of(context).colorScheme.primary),
        const SizedBox(height:4),Text(labels[i],textAlign:TextAlign.center,style:const TextStyle(fontSize:10)),
      ]))]),
      if(stage=='waiting' && readyDate!=null) Text('En erken tekrar: $readyDate'),
    ]);
  }
}

class QuestionResultBar extends StatelessWidget {
  const QuestionResultBar({super.key, required this.correct, required this.wrong, required this.blank});
  final int correct, wrong, blank;
  @override
  Widget build(BuildContext context) {
    final total=correct+wrong+blank;
    if(total==0)return const Text('Soru verisi yok');
    return Column(crossAxisAlignment:CrossAxisAlignment.start,children:[
      ClipRRect(borderRadius:BorderRadius.circular(12),child:SizedBox(height:10,child:Row(children:[
        if(correct>0)Expanded(flex:correct,child:Container(color:const Color(0xFF138665))),
        if(wrong>0)Expanded(flex:wrong,child:Container(color:const Color(0xFFD35054))),
        if(blank>0)Expanded(flex:blank,child:Container(color:Colors.grey)),
      ]))),
      const SizedBox(height:6),Text('$correct doğru · $wrong yanlış · $blank boş · %${(100*correct/total).toStringAsFixed(1)} doğruluk'),
    ]);
  }
}
