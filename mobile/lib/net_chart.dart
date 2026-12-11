part of 'main.dart';

/// Lightweight net graph, no dependency on a paid chart service.
class NetChart extends StatelessWidget {
  const NetChart({super.key, required this.values, required this.dates});
  final List<double> values;
  final List<String> dates;
  @override
  Widget build(BuildContext context) => CustomPaint(
    painter: _NetPainter(values, dates), child: const SizedBox.expand());
}

class _NetPainter extends CustomPainter {
  _NetPainter(this.values, this.dates);
  final List<double> values;
  final List<String> dates;
  @override
  void paint(Canvas canvas, Size size) {
    if (values.isEmpty) return;
    const left = 38.0; const top = 15.0; const bottom = 38.0; const right = 13.0;
    final width = math.max(1.0, size.width - left - right);
    final height = math.max(1.0, size.height - top - bottom);
    final lo = (values.reduce(math.min) - 3).floorToDouble();
    final hi = (values.reduce(math.max) + 3).ceilToDouble();
    final span = math.max(1.0, hi - lo);
    final grid = Paint()..color = const Color(0xFFE5ECF6)..strokeWidth = 1;
    for (var t = 0; t <= 4; t++) {
      final y = top + height * t / 4;
      canvas.drawLine(Offset(left, y), Offset(left + width, y), grid);
      _label(canvas, (hi - span * t / 4).toStringAsFixed(0), 0, y - 7, size: 10);
    }
    final plotted = <Offset>[];
    for (var i = 0; i < values.length; i++) {
      final x = left + width * (values.length == 1 ? 0.5 : i / (values.length - 1));
      final y = top + height * (hi - values[i]) / span;
      plotted.add(Offset(x, y));
      _label(canvas, dates[i].length >= 10 ? dates[i].substring(5) : dates[i],
        x - 15, top + height + 9, size: 9);
    }
    final line = Paint()..color = blue..strokeWidth = 2.8..style = PaintingStyle.stroke;
    if (plotted.length > 1) {
      final path = Path()..moveTo(plotted.first.dx, plotted.first.dy);
      for (final p in plotted.skip(1)) { path.lineTo(p.dx, p.dy); }
      canvas.drawPath(path, line);
    }
    for (final p in plotted) {
      canvas.drawCircle(p, 4.5, Paint()..color = Colors.white);
      canvas.drawCircle(p, 3.2, Paint()..color = blue);
    }
  }

  void _label(Canvas c, String text, double x, double y, {double size = 11}) {
    final painter = TextPainter(text: TextSpan(text: text,
        style: TextStyle(fontSize: size, color: const Color(0xFF708197))),
      textDirection: TextDirection.ltr)..layout();
    painter.paint(c, Offset(x, y));
  }

  @override
  bool shouldRepaint(covariant _NetPainter old) =>
      old.values != values || old.dates != dates;
}


