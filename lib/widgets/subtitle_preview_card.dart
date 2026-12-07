import 'dart:async';
import 'dart:io';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../services/system_fonts.dart';
import 'color_picker_field.dart';

class SubtitlePreviewCard extends StatefulWidget {
  const SubtitlePreviewCard({
    super.key,
    required this.fontPath,
    this.fontDisplayName,
    this.preferredTextColor,
    required this.bold,
    required this.scalePercent,
    required this.transparencyPercent,
    this.transitionEnabled = false,
    this.transitionFade = true,
    this.transitionMoveX = 0,
    this.transitionMoveY = 0,
    this.transitionInDuration = 0.25,
    this.transitionOutDuration = 0.25,
    this.transitionOverlapMode = 'sequential',
  });

  final String fontPath;
  final String? fontDisplayName;
  final String? preferredTextColor;
  final bool bold;
  final double scalePercent;
  final double transparencyPercent;
  final bool transitionEnabled;
  final bool transitionFade;
  final int transitionMoveX;
  final int transitionMoveY;
  final double transitionInDuration;
  final double transitionOutDuration;
  final String transitionOverlapMode;

  @override
  State<SubtitlePreviewCard> createState() => _SubtitlePreviewCardState();
}

class _PreviewCueWindow {
  const _PreviewCueWindow({
    required this.text,
    required this.renderStart,
    required this.enterEnd,
    required this.exitStart,
    required this.renderEnd,
  });

  final String text;
  final double renderStart;
  final double enterEnd;
  final double exitStart;
  final double renderEnd;
}

class _SubtitlePreviewCardState extends State<SubtitlePreviewCard>
    with SingleTickerProviderStateMixin {
  static final Map<String, String> _loadedFamilies = <String, String>{};
  static int _familyCounter = 0;
  static const double _holdSeconds = 0.55;
  static const String _secondSampleText = 'Próxima legenda na sequência';

  final TextEditingController _sampleCtrl = TextEditingController(
    text: 'Exemplo de legenda no vídeo\nSegunda linha para prévia',
  );
  late final AnimationController _animCtrl;

  bool _editingSample = false;
  String? _activeFontFamily;

  bool get _hasActiveTransition =>
      widget.transitionEnabled &&
      (widget.transitionFade ||
          widget.transitionMoveX != 0 ||
          widget.transitionMoveY != 0) &&
      (widget.transitionInDuration > 0 || widget.transitionOutDuration > 0);

  @override
  void initState() {
    super.initState();
    _animCtrl = AnimationController(vsync: this, duration: _cycleDuration())
      ..addStatusListener((status) {
        if (status == AnimationStatus.completed && mounted) {
          setState(() => _animCtrl.value = 0.0);
        }
      });
    unawaited(_ensureFontLoaded());
  }

  @override
  void didUpdateWidget(covariant SubtitlePreviewCard oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.fontPath != widget.fontPath) {
      unawaited(_ensureFontLoaded());
    }
    if (oldWidget.transitionInDuration != widget.transitionInDuration ||
        oldWidget.transitionOutDuration != widget.transitionOutDuration ||
        oldWidget.transitionOverlapMode != widget.transitionOverlapMode) {
      _animCtrl.duration = _cycleDuration();
    }
    if (!_hasActiveTransition && _animCtrl.isAnimating) {
      _animCtrl.reset();
    }
  }

  @override
  void dispose() {
    _animCtrl.dispose();
    _sampleCtrl.dispose();
    super.dispose();
  }

  ({List<_PreviewCueWindow> windows, double totalSeconds}) _previewSchedule(
    String primaryText,
  ) {
    final inDur = widget.transitionInDuration;
    final outDur = widget.transitionOutDuration;

    if (widget.transitionOverlapMode == 'sequential') {
      final firstEnd = inDur + _holdSeconds + outDur;
      final secondEnd = firstEnd + inDur + _holdSeconds + outDur;
      return (
        windows: [
          _PreviewCueWindow(
            text: primaryText,
            renderStart: 0.0,
            enterEnd: inDur,
            exitStart: inDur + _holdSeconds,
            renderEnd: firstEnd,
          ),
          _PreviewCueWindow(
            text: _secondSampleText,
            renderStart: firstEnd,
            enterEnd: firstEnd + inDur,
            exitStart: firstEnd + inDur + _holdSeconds,
            renderEnd: secondEnd,
          ),
        ],
        totalSeconds: secondEnd,
      );
    }

    final cut = inDur + _holdSeconds;
    final firstEnd = cut + outDur;
    final secondEnd = cut + inDur + _holdSeconds + outDur;
    return (
      windows: [
        _PreviewCueWindow(
          text: primaryText,
          renderStart: 0.0,
          enterEnd: inDur,
          exitStart: cut,
          renderEnd: firstEnd,
        ),
        _PreviewCueWindow(
          text: _secondSampleText,
          renderStart: cut,
          enterEnd: cut + inDur,
          exitStart: cut + inDur + _holdSeconds,
          renderEnd: secondEnd,
        ),
      ],
      totalSeconds: math.max(firstEnd, secondEnd),
    );
  }

  Duration _cycleDuration() {
    final schedule = _previewSchedule('Exemplo');
    final totalMs = (schedule.totalSeconds * 1000).round();
    return Duration(milliseconds: totalMs.clamp(250, 15000));
  }

  void _playTransitionPreview() {
    if (!_hasActiveTransition) return;
    _animCtrl.duration = _cycleDuration();
    _animCtrl.forward(from: 0.0);
  }

  Future<void> _ensureFontLoaded() async {
    final trimmed = widget.fontPath.trim();
    if (trimmed.isEmpty) {
      if (_activeFontFamily != null && mounted) {
        setState(() => _activeFontFamily = null);
      }
      return;
    }

    final key = SystemFonts.normalizePathKey(trimmed);
    final cachedFamily = _loadedFamilies[key];
    if (cachedFamily != null) {
      if (_activeFontFamily != cachedFamily && mounted) {
        setState(() => _activeFontFamily = cachedFamily);
      }
      return;
    }

    try {
      final file = File(trimmed);
      if (!await file.exists()) {
        if (_activeFontFamily != null && mounted) {
          setState(() => _activeFontFamily = null);
        }
        return;
      }

      final bytes = await file.readAsBytes();
      final family = 'PreviewFont_${_familyCounter++}';
      final loader = FontLoader(family)
        ..addFont(Future<ByteData>.value(ByteData.sublistView(bytes)));
      await loader.load();
      _loadedFamilies[key] = family;

      if (!mounted) return;
      if (SystemFonts.normalizePathKey(widget.fontPath) == key) {
        setState(() => _activeFontFamily = family);
      }
    } catch (_) {
      if (!mounted) return;
      setState(() => _activeFontFamily = null);
    }
  }

  String _resolvedFontLabel() {
    final trimmed = widget.fontPath.trim();
    if (trimmed.isEmpty) return 'Padrão (Roboto / YouTube)';
    if (widget.fontDisplayName != null &&
        widget.fontDisplayName!.trim().isNotEmpty) {
      return widget.fontDisplayName!.trim();
    }
    return SystemFont(name: '', path: trimmed).fileName;
  }

  ({double alpha, Offset offset}) _evaluateWindow(
    double at,
    _PreviewCueWindow window,
    double frameHeight,
  ) {
    final inDur = math.max(0.0, window.enterEnd - window.renderStart);
    final outDur = math.max(0.0, window.renderEnd - window.exitStart);
    final previewScale = frameHeight / 1080.0;
    final moveX = widget.transitionMoveX * previewScale;
    final moveY = widget.transitionMoveY * previewScale;

    final elapsed = at - window.renderStart;
    final remainingTime = window.renderEnd - at;

    if (inDur > 0 && elapsed < inDur) {
      final p = (elapsed / inDur).clamp(0.0, 1.0);
      final eased = 1.0 - math.pow(1.0 - p, 3).toDouble();
      final rem = 1.0 - eased;
      return (
        alpha: widget.transitionFade ? eased : 1.0,
        offset: Offset(-moveX * rem, -moveY * rem),
      );
    }

    if (outDur > 0 && at >= window.exitStart && remainingTime > 0) {
      final p = (remainingTime / outDur).clamp(0.0, 1.0);
      final exitT = math.pow(1.0 - p, 3).toDouble();
      return (
        alpha: widget.transitionFade ? (1.0 - exitT) : 1.0,
        offset: Offset(moveX * exitT, moveY * exitT),
      );
    }

    return (alpha: 1.0, offset: Offset.zero);
  }

  Widget _buildCaptionPill({
    required String text,
    required double fontSize,
    required Color textColor,
    required double boxAlpha,
    required double opacity,
    required Offset offset,
  }) {
    return Transform.translate(
      offset: offset,
      child: Opacity(
        opacity: opacity.clamp(0.0, 1.0),
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
          decoration: BoxDecoration(
            color: Colors.black.withValues(alpha: boxAlpha),
            borderRadius: BorderRadius.circular(4),
          ),
          child: Text(
            text,
            textAlign: TextAlign.center,
            maxLines: 3,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(
              fontFamily: _activeFontFamily,
              fontSize: fontSize,
              height: 1.25,
              color: textColor,
              fontWeight: widget.bold ? FontWeight.w700 : FontWeight.w400,
              shadows: const [
                Shadow(
                  offset: Offset(1, 1),
                  blurRadius: 2.5,
                  color: Colors.black87,
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final textColor =
        ColorPickerField.parseHex(widget.preferredTextColor) ?? Colors.white;
    final boxAlpha = (1.0 - (widget.transparencyPercent / 100.0)).clamp(
      0.0,
      1.0,
    );
    final sampleText = _sampleCtrl.text.trim().isEmpty
        ? 'Exemplo de legenda'
        : _sampleCtrl.text;

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Icon(
                  Icons.subtitles_outlined,
                  size: 18,
                  color: theme.colorScheme.primary,
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    'Prévia da Legenda',
                    style: theme.textTheme.titleSmall?.copyWith(
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
                IconButton(
                  tooltip: _editingSample
                      ? 'Concluir texto'
                      : 'Editar frase de teste',
                  icon: Icon(
                    _editingSample ? Icons.check : Icons.edit_outlined,
                    size: 18,
                  ),
                  onPressed: () =>
                      setState(() => _editingSample = !_editingSample),
                ),
              ],
            ),
            if (_editingSample) ...[
              const SizedBox(height: 8),
              TextField(
                controller: _sampleCtrl,
                maxLines: 2,
                decoration: const InputDecoration(
                  labelText: 'Texto da prévia',
                  isDense: true,
                ),
                onChanged: (_) => setState(() {}),
              ),
            ],
            const SizedBox(height: 8),
            ClipRRect(
              borderRadius: BorderRadius.circular(8),
              child: AspectRatio(
                aspectRatio: 16 / 9,
                child: LayoutBuilder(
                  builder: (context, constraints) {
                    final fontSize =
                        (constraints.maxWidth *
                                0.038 *
                                (widget.scalePercent / 100.0))
                            .clamp(9.0, 38.0);

                    return DecoratedBox(
                      decoration: const BoxDecoration(
                        gradient: LinearGradient(
                          begin: Alignment.topLeft,
                          end: Alignment.bottomRight,
                          colors: [Color(0xFF1A222E), Color(0xFF101318)],
                        ),
                      ),
                      child: Padding(
                        padding: const EdgeInsets.fromLTRB(12, 12, 12, 14),
                        child: Align(
                          alignment: Alignment.bottomCenter,
                          child: AnimatedBuilder(
                            animation: _animCtrl,
                            builder: (context, _) {
                              if (!_hasActiveTransition ||
                                  !_animCtrl.isAnimating) {
                                return _buildCaptionPill(
                                  text: sampleText,
                                  fontSize: fontSize,
                                  textColor: textColor,
                                  boxAlpha: boxAlpha,
                                  opacity: 1.0,
                                  offset: Offset.zero,
                                );
                              }

                              final schedule = _previewSchedule(sampleText);
                              final at =
                                  _animCtrl.value * schedule.totalSeconds;
                              final activePills = <Widget>[];
                              for (final window in schedule.windows) {
                                if (at >= window.renderStart &&
                                    at < window.renderEnd) {
                                  final motion = _evaluateWindow(
                                    at,
                                    window,
                                    constraints.maxHeight,
                                  );
                                  activePills.add(
                                    _buildCaptionPill(
                                      text: window.text,
                                      fontSize: fontSize,
                                      textColor: textColor,
                                      boxAlpha: boxAlpha,
                                      opacity: motion.alpha,
                                      offset: motion.offset,
                                    ),
                                  );
                                }
                              }

                              if (activePills.isEmpty) {
                                return const SizedBox.shrink();
                              }
                              if (activePills.length == 1) {
                                return activePills.first;
                              }
                              if (widget.transitionOverlapMode == 'sync') {
                                return Stack(
                                  alignment: Alignment.bottomCenter,
                                  children: activePills,
                                );
                              }
                              return Column(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  for (
                                    var i = activePills.length - 1;
                                    i >= 0;
                                    i--
                                  ) ...[
                                    if (i < activePills.length - 1)
                                      const SizedBox(height: 6),
                                    activePills[i],
                                  ],
                                ],
                              );
                            },
                          ),
                        ),
                      ),
                    );
                  },
                ),
              ),
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 6,
              alignment: WrapAlignment.spaceBetween,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                Text(
                  'Fonte: ${_resolvedFontLabel()} · Escala ${widget.scalePercent.toStringAsFixed(0)}%${widget.bold ? ' · Negrito' : ''}',
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: theme.colorScheme.onSurfaceVariant,
                  ),
                ),
                if (_hasActiveTransition)
                  FilledButton.tonalIcon(
                    onPressed: _playTransitionPreview,
                    icon: const Icon(Icons.play_arrow_outlined, size: 16),
                    label: const Text('Testar transição'),
                    style: FilledButton.styleFrom(
                      visualDensity: VisualDensity.compact,
                    ),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
