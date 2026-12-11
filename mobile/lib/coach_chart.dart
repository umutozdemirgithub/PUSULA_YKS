part of 'coach_home.dart';

class _SparkChart extends StatelessWidget {
  const _SparkChart({required this.values});
  final List<double> values;
  @override
  Widget build(BuildContext context)=>SizedBox(height:180,
    child:CustomPaint(painter:_SparkPainter(values)));
}

class _SparkPainter extends CustomPainter {
  _SparkPainter(this.values);
  final List<double> values;
  @override
  void paint(Canvas canvas,Size size){
    if(values.isEmpty)return;
    final minValue=values.fold<double>(0.0,(a,b)=>a<b?a:b);
    final maxValue=values.fold<double>(1.0,(a,b)=>a>b?a:b);
    final span=maxValue-minValue;final range=span<1.0?1.0:span;
    final width=size.width>41?size.width-40:1.0;final height=size.height>43?size.height-42:1.0;
    final line=Paint()..color=_blue..strokeWidth=3..style=PaintingStyle.stroke;
    final path=Path();
    for(var i=0;i<values.length;i++){
      final x=18+(values.length==1?width/2:width*i/(values.length-1));
      final y=12+height*(1-(values[i]-minValue)/range);
      if(i==0){path.moveTo(x,y);}else{path.lineTo(x,y);}
      canvas.drawCircle(Offset(x,y),4,Paint()..color=_mint);
      final painter=TextPainter(text:TextSpan(text:values[i].toStringAsFixed(1),
        style:const TextStyle(fontSize:10,color:_navy)),textDirection:TextDirection.ltr)..layout();
      painter.paint(canvas,Offset((x-painter.width/2).clamp(0.0,size.width-painter.width).toDouble(),y+8));
    }
    canvas.drawPath(path,line);
  }
  @override
  bool shouldRepaint(covariant _SparkPainter old)=>old.values!=values;
}
