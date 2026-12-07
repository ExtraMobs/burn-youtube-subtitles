import 'package:flutter/material.dart';

class ColorPickerField extends StatelessWidget {
  const ColorPickerField({
    super.key,
    required this.hexColor,
    required this.onChanged,
    this.enabled = true,
    this.label = 'Cor preferível da legenda',
  });

  final String? hexColor;
  final ValueChanged<String?> onChanged;
  final bool enabled;
  final String label;

  static Color? parseHex(String? hex) {
    if (hex == null) return null;
    final clean = hex.trim().replaceFirst('#', '');
    if (!RegExp(r'^[0-9a-fA-F]{6}$').hasMatch(clean)) return null;
    final value = int.parse(clean, radix: 16);
    return Color(0xFF000000 | value);
  }

  static String formatHex(Color color) {
    final r = (color.r * 255).round().clamp(0, 255);
    final g = (color.g * 255).round().clamp(0, 255);
    final b = (color.b * 255).round().clamp(0, 255);
    return '#'
        '${r.toRadixString(16).padLeft(2, '0')}'
        '${g.toRadixString(16).padLeft(2, '0')}'
        '${b.toRadixString(16).padLeft(2, '0')}'
        .toUpperCase();
  }

  Future<void> _openPicker(BuildContext context) async {
    if (!enabled) return;
    final result = await showDialog<_ColorPickerResult>(
      context: context,
      builder: (_) => _ColorPickerDialog(initialHex: hexColor),
    );
    if (result != null) {
      onChanged(result.hexColor);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final parsed = parseHex(hexColor);
    final subtitle = parsed == null
        ? 'Padrão da faixa (branco ou cor autoral)'
        : '${formatHex(parsed)} — aplicada quando a faixa não define cor autoral';

    return InputDecorator(
      decoration: InputDecoration(
        labelText: label,
        border: const OutlineInputBorder(),
        isDense: true,
        contentPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      ),
      child: Row(
        children: [
          Container(
            width: 28,
            height: 28,
            decoration: BoxDecoration(
              color: parsed ?? theme.colorScheme.surfaceContainerHighest,
              borderRadius: BorderRadius.circular(6),
              border: Border.all(color: theme.colorScheme.outlineVariant),
            ),
            child: parsed == null
                ? Icon(
                    Icons.palette_outlined,
                    size: 16,
                    color: theme.colorScheme.onSurfaceVariant,
                  )
                : null,
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Text(
              subtitle,
              style: theme.textTheme.bodyMedium?.copyWith(
                color: parsed == null
                    ? theme.colorScheme.onSurfaceVariant
                    : theme.colorScheme.onSurface,
              ),
            ),
          ),
          if (parsed != null)
            IconButton(
              tooltip: 'Usar padrão da faixa',
              onPressed: enabled ? () => onChanged(null) : null,
              icon: const Icon(Icons.clear, size: 18),
            ),
          const SizedBox(width: 4),
          OutlinedButton.icon(
            onPressed: enabled ? () => _openPicker(context) : null,
            icon: const Icon(Icons.colorize, size: 18),
            label: const Text('Escolher cor'),
          ),
        ],
      ),
    );
  }
}

class _ColorPickerResult {
  const _ColorPickerResult(this.hexColor);
  final String? hexColor;
}

class _ColorPickerDialog extends StatefulWidget {
  const _ColorPickerDialog({required this.initialHex});

  final String? initialHex;

  @override
  State<_ColorPickerDialog> createState() => _ColorPickerDialogState();
}

class _ColorPickerDialogState extends State<_ColorPickerDialog> {
  static const _presets = <String>[
    '#FFFFFF',
    '#FFFF00',
    '#FFD54F',
    '#00E5FF',
    '#76FF03',
    '#FF9100',
    '#FF4081',
    '#E0E0E0',
  ];

  late HSVColor _hsv;
  late final TextEditingController _hexCtrl;
  bool _hexValid = true;

  @override
  void initState() {
    super.initState();
    final initial = ColorPickerField.parseHex(widget.initialHex) ?? const Color(0xFFFFFF00);
    _hsv = HSVColor.fromColor(initial);
    _hexCtrl = TextEditingController(text: ColorPickerField.formatHex(initial));
  }

  @override
  void dispose() {
    _hexCtrl.dispose();
    super.dispose();
  }

  void _updateFromHsv(HSVColor next) {
    setState(() {
      _hsv = next;
      _hexCtrl.text = ColorPickerField.formatHex(next.toColor());
      _hexValid = true;
    });
  }

  void _onHexChanged(String value) {
    final parsed = ColorPickerField.parseHex(value);
    if (parsed == null) {
      setState(() => _hexValid = false);
      return;
    }
    setState(() {
      _hsv = HSVColor.fromColor(parsed);
      _hexValid = true;
    });
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final selected = _hsv.toColor();
    final hueColor = HSVColor.fromAHSV(1.0, _hsv.hue, 1.0, 1.0).toColor();

    return AlertDialog(
      title: const Text('Cor preferível da legenda'),
      content: SizedBox(
        width: 340,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              LayoutBuilder(
                builder: (context, constraints) {
                  final width = constraints.maxWidth;
                  const height = 160.0;

                  void pickAt(Offset local) {
                    final s = (local.dx / width).clamp(0.0, 1.0);
                    final v = (1.0 - local.dy / height).clamp(0.0, 1.0);
                    _updateFromHsv(_hsv.withSaturation(s).withValue(v));
                  }

                  return GestureDetector(
                    onPanDown: (d) => pickAt(d.localPosition),
                    onPanUpdate: (d) => pickAt(d.localPosition),
                    child: ClipRRect(
                      borderRadius: BorderRadius.circular(8),
                      child: SizedBox(
                        width: width,
                        height: height,
                        child: Stack(
                          children: [
                            Positioned.fill(
                              child: DecoratedBox(
                                decoration: BoxDecoration(
                                  gradient: LinearGradient(
                                    colors: [Colors.white, hueColor],
                                  ),
                                ),
                              ),
                            ),
                            const Positioned.fill(
                              child: DecoratedBox(
                                decoration: BoxDecoration(
                                  gradient: LinearGradient(
                                    begin: Alignment.topCenter,
                                    end: Alignment.bottomCenter,
                                    colors: [Colors.transparent, Colors.black],
                                  ),
                                ),
                              ),
                            ),
                            Positioned(
                              left: (_hsv.saturation * width - 8).clamp(0.0, width - 16),
                              top: ((1.0 - _hsv.value) * height - 8).clamp(0.0, height - 16),
                              child: Container(
                                width: 16,
                                height: 16,
                                decoration: BoxDecoration(
                                  shape: BoxShape.circle,
                                  color: selected,
                                  border: Border.all(color: Colors.white, width: 2),
                                  boxShadow: [
                                    BoxShadow(
                                      color: Colors.black.withValues(alpha: 0.5),
                                      blurRadius: 3,
                                    ),
                                  ],
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  );
                },
              ),
              const SizedBox(height: 12),
              Text('Matiz', style: theme.textTheme.labelMedium),
              const SizedBox(height: 4),
              LayoutBuilder(
                builder: (context, constraints) {
                  final width = constraints.maxWidth;
                  void pickHue(Offset local) {
                    final hue = ((local.dx / width).clamp(0.0, 1.0)) * 360.0;
                    _updateFromHsv(_hsv.withHue(hue >= 360.0 ? 0.0 : hue));
                  }

                  return GestureDetector(
                    onPanDown: (d) => pickHue(d.localPosition),
                    onPanUpdate: (d) => pickHue(d.localPosition),
                    child: SizedBox(
                      height: 24,
                      width: width,
                      child: Stack(
                        alignment: Alignment.centerLeft,
                        children: [
                          Container(
                            height: 14,
                            decoration: BoxDecoration(
                              borderRadius: BorderRadius.circular(7),
                              gradient: const LinearGradient(
                                colors: [
                                  Color(0xFFFF0000),
                                  Color(0xFFFFFF00),
                                  Color(0xFF00FF00),
                                  Color(0xFF00FFFF),
                                  Color(0xFF0000FF),
                                  Color(0xFFFF00FF),
                                  Color(0xFFFF0000),
                                ],
                              ),
                            ),
                          ),
                          Positioned(
                            left: ((_hsv.hue / 360.0) * width - 8).clamp(0.0, width - 16),
                            child: Container(
                              width: 16,
                              height: 16,
                              decoration: BoxDecoration(
                                shape: BoxShape.circle,
                                color: hueColor,
                                border: Border.all(color: Colors.white, width: 2),
                                boxShadow: [
                                  BoxShadow(
                                    color: Colors.black.withValues(alpha: 0.45),
                                    blurRadius: 2,
                                  ),
                                ],
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                  );
                },
              ),
              const SizedBox(height: 12),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: _presets.map((hex) {
                  final color = ColorPickerField.parseHex(hex)!;
                  final isCurrent = ColorPickerField.formatHex(selected) == hex;
                  return InkWell(
                    borderRadius: BorderRadius.circular(14),
                    onTap: () => _updateFromHsv(HSVColor.fromColor(color)),
                    child: Tooltip(
                      message: hex,
                      child: Container(
                        width: 28,
                        height: 28,
                        decoration: BoxDecoration(
                          shape: BoxShape.circle,
                          color: color,
                          border: Border.all(
                            color: isCurrent
                                ? theme.colorScheme.primary
                                : theme.colorScheme.outlineVariant,
                            width: isCurrent ? 2.5 : 1,
                          ),
                        ),
                      ),
                    ),
                  );
                }).toList(),
              ),
              const SizedBox(height: 12),
              Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _hexCtrl,
                      onChanged: _onHexChanged,
                      decoration: InputDecoration(
                        labelText: 'Código Hex',
                        hintText: '#FFFF00',
                        errorText: _hexValid ? null : 'Use #RRGGBB',
                        border: const OutlineInputBorder(),
                        isDense: true,
                      ),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                    decoration: BoxDecoration(
                      color: const Color(0xFF121212),
                      borderRadius: BorderRadius.circular(8),
                    ),
                    child: Text(
                      'Exemplo de legenda',
                      style: TextStyle(
                        color: selected,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(const _ColorPickerResult(null)),
          child: const Text('Usar padrão'),
        ),
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Cancelar'),
        ),
        FilledButton(
          onPressed: _hexValid
              ? () => Navigator.of(context).pop(
                    _ColorPickerResult(ColorPickerField.formatHex(selected)),
                  )
              : null,
          child: const Text('Aplicar'),
        ),
      ],
    );
  }
}
