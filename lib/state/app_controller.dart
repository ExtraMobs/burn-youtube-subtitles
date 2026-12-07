import 'dart:async';

import 'package:flutter/material.dart';

import '../models/burn_config.dart';
import '../services/backend_runner.dart';
import '../services/ffmpeg_manager.dart';
import '../services/preferences_store.dart';

enum AppSection { burn, tools, environment }

class AppController extends ChangeNotifier {
  AppController({
    PreferencesStore? preferencesStore,
    bool autoLoad = true,
    bool autoCheckEnvironment = true,
  }) : _preferencesStore = preferencesStore ?? PreferencesStore() {
    _registerListeners();
    if (autoLoad) {
      unawaited(_loadPreferences());
    }
    if (autoCheckEnvironment) {
      unawaited(refreshEnvironment());
    }
  }

  final BackendRunner _runner = BackendRunner();
  final PreferencesStore _preferencesStore;

  Timer? _saveDebounceTimer;
  bool _hydratingPreferences = false;
  bool _syncingTransitionCtrl = false;
  bool _disposed = false;

  // Navigation & Theme
  AppSection _activeSection = AppSection.burn;
  ThemeMode _themeMode = ThemeMode.system;

  AppSection get activeSection => _activeSection;
  ThemeMode get themeMode => _themeMode;

  // Environment status
  BackendResolution? _backend;
  FfmpegStatus _ffmpegStatus = const FfmpegStatus(source: FfmpegSource.missing);
  bool _checkingEnv = false;
  final TextEditingController customBackendCtrl = TextEditingController();

  BackendResolution? get backend => _backend;
  FfmpegStatus get ffmpegStatus => _ffmpegStatus;
  bool get checkingEnv => _checkingEnv;
  bool get isEnvironmentReady => _backend != null && _ffmpegStatus.isAvailable;

  // Burn source state (F01–F11)
  InputSourceMode _sourceMode = InputSourceMode.youtubeUrl;
  final TextEditingController youtubeUrlCtrl = TextEditingController();
  final TextEditingController languageCtrl = TextEditingController(text: 'pt-BR');
  bool _allowAutoCaptions = false;
  final TextEditingController cookiesCtrl = TextEditingController();
  final TextEditingController cookiesBrowserCtrl = TextEditingController();
  final TextEditingController potDirCtrl = TextEditingController();
  final TextEditingController downloadDirCtrl = TextEditingController();

  final TextEditingController videoFileCtrl = TextEditingController();
  final TextEditingController captionsFileCtrl = TextEditingController();
  final TextEditingController captionStylesCtrl = TextEditingController();

  InputSourceMode get sourceMode => _sourceMode;
  bool get allowAutoCaptions => _allowAutoCaptions;

  // Output & encoding state (F18–F24)
  final TextEditingController outputDirCtrl = TextEditingController();
  final TextEditingController outputNameCtrl = TextEditingController();
  bool _overwrite = false;
  bool _alphaOnly = false;
  String _hwaccel = 'auto';
  String _preset = 'medium';
  int _crf = 18;

  bool get overwrite => _overwrite;
  bool get alphaOnly => _alphaOnly;
  String get hwaccel => _hwaccel;
  String get preset => _preset;
  int get crf => _crf;

  // Style & treatment state (F12–F17)
  final TextEditingController fontFileCtrl = TextEditingController();
  String? _selectedFontDisplayName;
  String? _preferredTextColor;
  bool _bold = false;
  bool _deduplicateLines = false;
  bool _transitionEnabled = false;
  bool _transitionFade = true;
  int _transitionMoveX = 0;
  int _transitionMoveY = 0;
  final TextEditingController transitionMoveXCtrl = TextEditingController(text: '0');
  final TextEditingController transitionMoveYCtrl = TextEditingController(text: '0');
  double _transitionInDuration = 0.25;
  double _transitionOutDuration = 0.25;
  String _transitionOverlapMode = 'sequential';
  double _scalePercent = 100.0;
  double _transparencyPercent = 100.0;

  String? get selectedFontDisplayName => _selectedFontDisplayName;
  String? get preferredTextColor => _preferredTextColor;
  bool get bold => _bold;
  bool get deduplicateLines => _deduplicateLines;
  bool get transitionEnabled => _transitionEnabled;
  bool get transitionFade => _transitionFade;
  int get transitionMoveX => _transitionMoveX;
  int get transitionMoveY => _transitionMoveY;
  double get transitionInDuration => _transitionInDuration;
  double get transitionOutDuration => _transitionOutDuration;
  String get transitionOverlapMode => _transitionOverlapMode;
  bool get hasActiveTransition =>
      _transitionEnabled &&
      (_transitionFade || _transitionMoveX != 0 || _transitionMoveY != 0) &&
      (_transitionInDuration > 0 || _transitionOutDuration > 0);
  double get scalePercent => _scalePercent;
  double get transparencyPercent => _transparencyPercent;

  // Debug state (F31)
  final TextEditingController styleDiagnosticCtrl = TextEditingController();
  final TextEditingController debugTimeCtrl = TextEditingController();
  final TextEditingController debugDirCtrl = TextEditingController();
  bool _debugOnly = false;
  bool _debugSectionExpanded = false;

  bool get debugOnly => _debugOnly;
  bool get debugSectionExpanded => _debugSectionExpanded;

  // Inspect state (F32)
  final TextEditingController inspectUrlCtrl = TextEditingController();
  final TextEditingController inspectLangCtrl = TextEditingController(text: 'pt-BR');
  final TextEditingController inspectOutputCtrl = TextEditingController();
  final TextEditingController inspectDurationCtrl = TextEditingController(text: '30');
  final TextEditingController inspectStartCtrl = TextEditingController(text: '0');
  bool _inspectHeadless = true;
  final TextEditingController inspectChannelCtrl = TextEditingController();
  final TextEditingController inspectViewportCtrl = TextEditingController();
  final TextEditingController inspectScreenshotsCtrl = TextEditingController();
  final TextEditingController inspectPotDirCtrl = TextEditingController();

  bool get inspectHeadless => _inspectHeadless;

  // Setup-POT state (F33)
  final TextEditingController setupPotDirCtrl = TextEditingController();

  // Execution & activity state (F25–F29)
  bool _running = false;
  String _stageText = 'Pronto para iniciar';
  double? _progressPercent;
  String _frameStats = '';
  String? _outputPath;
  String? _errorMessage;
  final List<String> _logs = <String>[];
  bool _verbose = false;
  bool _logsExpanded = false;

  bool get running => _running;
  String get stageText => _stageText;
  double? get progressPercent => _progressPercent;
  String get frameStats => _frameStats;
  String? get outputPath => _outputPath;
  String? get errorMessage => _errorMessage;
  List<String> get logs => List.unmodifiable(_logs);
  bool get verbose => _verbose;
  bool get logsExpanded => _logsExpanded;

  // Inline validation errors
  final Map<String, String> _fieldErrors = <String, String>{};

  String? fieldError(String key) => _fieldErrors[key];

  void clearFieldError(String key) {
    if (_fieldErrors.remove(key) != null) {
      _notify();
    }
  }

  String get encodingSummary {
    if (_alphaOnly) return 'Somente Alpha (.mkv FFV1)';
    final accelLabel = switch (_hwaccel) {
      'auto' => 'Auto (GPU)',
      'nvenc' => 'NVENC',
      'qsv' => 'QSV',
      'amf' => 'AMF',
      'none' => 'CPU (libx264)',
      _ => _hwaccel,
    };
    return '$accelLabel · $_preset · CRF $_crf';
  }

  String get transitionSummary {
    if (!hasActiveTransition) return 'Desativado';
    final parts = <String>[];
    if (_transitionFade) parts.add('Fade');
    if (_transitionMoveX != 0) {
      parts.add('X ${_signedPx(_transitionMoveX)}px');
    }
    if (_transitionMoveY != 0) {
      parts.add('Y ${_signedPx(_transitionMoveY)}px');
    }
    final inLabel = _transitionInDuration.toStringAsFixed(2);
    final outLabel = _transitionOutDuration.toStringAsFixed(2);
    if (inLabel == outLabel) {
      parts.add('${inLabel}s');
    } else {
      parts.add('In ${inLabel}s / Out ${outLabel}s');
    }
    if (_transitionOverlapMode == 'sync') {
      parts.add('Encaixado');
    } else if (_transitionOverlapMode == 'overlap') {
      parts.add('Sobrepor');
    }
    return parts.join(' · ');
  }

  String get transitionOverlapDescription => switch (_transitionOverlapMode) {
        'sync' =>
          'Encaixa a saída da legenda atual junto com a entrada da próxima na mesma posição',
        'overlap' =>
          'Estende o fade/movimento de saída após o corte deixando empilhar/sobrepor na sequência',
        _ =>
          'Aguarda a transição de saída terminar completamente antes de iniciar a próxima legenda',
      };

  String get transitionMotionDescription {
    if (_transitionMoveX == 0 && _transitionMoveY == 0) {
      return 'Sem movimento (X: 0 px, Y: 0 px)';
    }
    final parts = <String>[];
    if (_transitionMoveX != 0) {
      final dir = _transitionMoveX > 0 ? 'direita (→)' : 'esquerda (←)';
      parts.add('${_transitionMoveX.abs()} px para $dir');
    }
    if (_transitionMoveY != 0) {
      final dir = _transitionMoveY > 0 ? 'baixo (↓)' : 'cima (↑)';
      parts.add('${_transitionMoveY.abs()} px para $dir');
    }
    return 'Desliza ${parts.join(' e ')}';
  }

  static String _signedPx(int value) => value > 0 ? '+$value' : '$value';

  String get debugSummary {
    final parts = <String>[];
    if (styleDiagnosticCtrl.text.trim().isNotEmpty) parts.add('JSON estilo');
    if (debugTimeCtrl.text.trim().isNotEmpty) {
      parts.add('Tempo ${debugTimeCtrl.text.trim()}');
    }
    if (debugDirCtrl.text.trim().isNotEmpty) parts.add('Pasta custom');
    if (_debugOnly) parts.add('Somente debug');
    return parts.isEmpty ? 'Desativado' : parts.join(' · ');
  }

  String get themeModeLabel => switch (_themeMode) {
        ThemeMode.system => 'Tema: Sistema',
        ThemeMode.light => 'Tema: Claro',
        ThemeMode.dark => 'Tema: Escuro',
      };

  IconData get themeModeIcon => switch (_themeMode) {
        ThemeMode.system => Icons.brightness_auto_outlined,
        ThemeMode.light => Icons.light_mode_outlined,
        ThemeMode.dark => Icons.dark_mode_outlined,
      };

  void _registerListeners() {
    youtubeUrlCtrl.addListener(() => _onValidatedFieldChanged('youtubeUrl'));
    languageCtrl.addListener(() {
      _onValidatedFieldChanged('language');
      if (!_hydratingPreferences) _scheduleSave();
    });
    videoFileCtrl.addListener(() => _onValidatedFieldChanged('videoFile'));
    captionsFileCtrl.addListener(() => _onValidatedFieldChanged('captionsFile'));
    debugTimeCtrl.addListener(() {
      _onValidatedFieldChanged('debugTime');
      _notify();
    });
    styleDiagnosticCtrl.addListener(_notify);
    debugDirCtrl.addListener(_notify);
    inspectUrlCtrl.addListener(() => _onValidatedFieldChanged('inspectUrl'));
    inspectLangCtrl.addListener(() => _onValidatedFieldChanged('inspectLanguage'));

    outputDirCtrl.addListener(() {
      if (!_hydratingPreferences) _scheduleSave();
    });
    fontFileCtrl.addListener(() {
      if (!_hydratingPreferences) _scheduleSave();
      _notify();
    });
    transitionMoveXCtrl.addListener(
      () => _syncTransitionAxisFromText(horizontal: true),
    );
    transitionMoveYCtrl.addListener(
      () => _syncTransitionAxisFromText(horizontal: false),
    );
  }

  void _syncTransitionAxisFromText({required bool horizontal}) {
    if (_syncingTransitionCtrl) return;
    final raw =
        (horizontal ? transitionMoveXCtrl : transitionMoveYCtrl).text.trim();
    final parsed = (raw.isEmpty || raw == '-') ? 0 : (int.tryParse(raw) ?? 0);
    final clamped = parsed.clamp(-2000, 2000);
    if (horizontal) {
      if (_transitionMoveX == clamped) return;
      _transitionMoveX = clamped;
    } else {
      if (_transitionMoveY == clamped) return;
      _transitionMoveY = clamped;
    }
    if (!_hydratingPreferences) _scheduleSave();
    _notify();
  }

  void _onValidatedFieldChanged(String key) {
    if (_fieldErrors.remove(key) != null) {
      _notify();
    }
  }

  Future<void> _loadPreferences() async {
    final prefs = await _preferencesStore.load();
    if (_disposed || prefs == null) return;

    _hydratingPreferences = true;
    _syncingTransitionCtrl = true;
    try {
      _themeMode = switch (prefs.themeMode) {
        'light' => ThemeMode.light,
        'dark' => ThemeMode.dark,
        _ => ThemeMode.system,
      };
      languageCtrl.text = prefs.language;
      _allowAutoCaptions = prefs.allowAutoCaptions;
      outputDirCtrl.text = prefs.outputDir;
      _overwrite = prefs.overwrite;
      _alphaOnly = prefs.alphaOnly;
      fontFileCtrl.text = prefs.fontFile;
      _preferredTextColor = prefs.preferredTextColor;
      _bold = prefs.bold;
      _deduplicateLines = prefs.deduplicateLines;
      _transitionEnabled = prefs.transitionEnabled;
      _transitionFade = prefs.transitionFade;
      _transitionMoveX = prefs.transitionMoveX;
      _transitionMoveY = prefs.transitionMoveY;
      transitionMoveXCtrl.text = prefs.transitionMoveX.toString();
      transitionMoveYCtrl.text = prefs.transitionMoveY.toString();
      _transitionInDuration = prefs.transitionInDuration;
      _transitionOutDuration = prefs.transitionOutDuration;
      _transitionOverlapMode = prefs.transitionOverlapMode;
      _scalePercent = prefs.scalePercent;
      _transparencyPercent = prefs.transparencyPercent;
      _hwaccel = prefs.hwaccel;
      _preset = prefs.preset;
      _crf = prefs.crf;
      _verbose = prefs.verbose;
    } finally {
      _syncingTransitionCtrl = false;
      _hydratingPreferences = false;
    }
    _notify();
  }

  AppPreferences _snapshotPreferences() {
    final themeString = switch (_themeMode) {
      ThemeMode.light => 'light',
      ThemeMode.dark => 'dark',
      ThemeMode.system => 'system',
    };
    return AppPreferences(
      themeMode: themeString,
      language: languageCtrl.text.trim().isEmpty ? 'pt-BR' : languageCtrl.text.trim(),
      allowAutoCaptions: _allowAutoCaptions,
      outputDir: outputDirCtrl.text,
      overwrite: _overwrite,
      alphaOnly: _alphaOnly,
      fontFile: fontFileCtrl.text,
      preferredTextColor: _preferredTextColor,
      bold: _bold,
      deduplicateLines: _deduplicateLines,
      transitionEnabled: _transitionEnabled,
      transitionFade: _transitionFade,
      transitionMoveX: _transitionMoveX,
      transitionMoveY: _transitionMoveY,
      transitionInDuration: _transitionInDuration,
      transitionOutDuration: _transitionOutDuration,
      transitionOverlapMode: _transitionOverlapMode,
      scalePercent: _scalePercent,
      transparencyPercent: _transparencyPercent,
      hwaccel: _hwaccel,
      preset: _preset,
      crf: _crf,
      verbose: _verbose,
    );
  }

  void _scheduleSave() {
    if (_hydratingPreferences || _disposed) return;
    _saveDebounceTimer?.cancel();
    _saveDebounceTimer = Timer(const Duration(milliseconds: 350), () {
      if (_disposed) return;
      unawaited(_preferencesStore.save(_snapshotPreferences()));
    });
  }

  void setSection(AppSection section) {
    if (_activeSection == section) return;
    _activeSection = section;
    _notify();
  }

  void cycleThemeMode() {
    final next = switch (_themeMode) {
      ThemeMode.system => ThemeMode.light,
      ThemeMode.light => ThemeMode.dark,
      ThemeMode.dark => ThemeMode.system,
    };
    setThemeMode(next);
  }

  void setThemeMode(ThemeMode mode) {
    if (_themeMode == mode) return;
    _themeMode = mode;
    _scheduleSave();
    _notify();
  }

  void setSourceMode(InputSourceMode mode) {
    if (_sourceMode == mode) return;
    _sourceMode = mode;
    _fieldErrors.remove('youtubeUrl');
    _fieldErrors.remove('language');
    _fieldErrors.remove('videoFile');
    _fieldErrors.remove('captionsFile');
    _notify();
  }

  void setLanguage(String value) {
    languageCtrl.text = value;
    clearFieldError('language');
    _scheduleSave();
    _notify();
  }

  void setAllowAutoCaptions(bool value) {
    if (_allowAutoCaptions == value) return;
    _allowAutoCaptions = value;
    _scheduleSave();
    _notify();
  }

  void setOverwrite(bool value) {
    if (_overwrite == value) return;
    _overwrite = value;
    _scheduleSave();
    _notify();
  }

  void setAlphaOnly(bool value) {
    if (_alphaOnly == value) return;
    _alphaOnly = value;
    _scheduleSave();
    _notify();
  }

  void setHwaccel(String value) {
    if (_hwaccel == value) return;
    _hwaccel = value;
    _scheduleSave();
    _notify();
  }

  void setPreset(String value) {
    if (_preset == value) return;
    _preset = value;
    _scheduleSave();
    _notify();
  }

  void setCrf(int value) {
    final clamped = value.clamp(0, 51);
    if (_crf == clamped) return;
    _crf = clamped;
    _scheduleSave();
    _notify();
  }

  void setSelectedFontDisplayName(String? name) {
    if (_selectedFontDisplayName == name) return;
    _selectedFontDisplayName = name;
    _notify();
  }

  void setPreferredTextColor(String? value) {
    if (_preferredTextColor == value) return;
    _preferredTextColor = value;
    _scheduleSave();
    _notify();
  }

  void setBold(bool value) {
    if (_bold == value) return;
    _bold = value;
    _scheduleSave();
    _notify();
  }

  void setDeduplicateLines(bool value) {
    if (_deduplicateLines == value) return;
    _deduplicateLines = value;
    _scheduleSave();
    _notify();
  }

  void setTransitionEnabled(bool value) {
    if (_transitionEnabled == value) return;
    _transitionEnabled = value;
    _scheduleSave();
    _notify();
  }

  void setTransitionFade(bool value) {
    if (_transitionFade == value) return;
    _transitionFade = value;
    _scheduleSave();
    _notify();
  }

  void setTransitionMove({int? x, int? y}) {
    _syncingTransitionCtrl = true;
    try {
      if (x != null) {
        final clamped = x.clamp(-2000, 2000);
        _transitionMoveX = clamped;
        final text = clamped.toString();
        if (transitionMoveXCtrl.text != text) {
          transitionMoveXCtrl.text = text;
        }
      }
      if (y != null) {
        final clamped = y.clamp(-2000, 2000);
        _transitionMoveY = clamped;
        final text = clamped.toString();
        if (transitionMoveYCtrl.text != text) {
          transitionMoveYCtrl.text = text;
        }
      }
    } finally {
      _syncingTransitionCtrl = false;
    }
    if (!_hydratingPreferences) _scheduleSave();
    _notify();
  }

  void setTransitionInDuration(double value) {
    final clamped = value.clamp(0.0, 2.0);
    if (_transitionInDuration == clamped) return;
    _transitionInDuration = clamped;
    _scheduleSave();
    _notify();
  }

  void setTransitionOutDuration(double value) {
    final clamped = value.clamp(0.0, 2.0);
    if (_transitionOutDuration == clamped) return;
    _transitionOutDuration = clamped;
    _scheduleSave();
    _notify();
  }

  void setTransitionOverlapMode(String value) {
    if (!BurnJobConfig.validTransitionOverlapModes.contains(value) ||
        _transitionOverlapMode == value) {
      return;
    }
    _transitionOverlapMode = value;
    _scheduleSave();
    _notify();
  }

  void setScalePercent(double value) {
    final clamped = value.clamp(25.0, 250.0);
    if (_scalePercent == clamped) return;
    _scalePercent = clamped;
    _scheduleSave();
    _notify();
  }

  void setTransparencyPercent(double value) {
    final clamped = value.clamp(0.0, 100.0);
    if (_transparencyPercent == clamped) return;
    _transparencyPercent = clamped;
    _scheduleSave();
    _notify();
  }

  void setDebugOnly(bool value) {
    if (_debugOnly == value) return;
    _debugOnly = value;
    if (!value) _fieldErrors.remove('debugTime');
    _notify();
  }

  void setDebugSectionExpanded(bool expanded) {
    if (_debugSectionExpanded == expanded) return;
    _debugSectionExpanded = expanded;
    _notify();
  }

  void setInspectHeadless(bool value) {
    if (_inspectHeadless == value) return;
    _inspectHeadless = value;
    _notify();
  }

  void setVerbose(bool value) {
    if (_verbose == value) return;
    _verbose = value;
    _scheduleSave();
    _notify();
  }

  void setLogsExpanded(bool expanded) {
    if (_logsExpanded == expanded) return;
    _logsExpanded = expanded;
    _notify();
  }

  void toggleLogsExpanded() => setLogsExpanded(!_logsExpanded);

  void clearLogs() {
    if (_logs.isEmpty) return;
    _logs.clear();
    _notify();
  }

  void dismissError() {
    if (_errorMessage == null) return;
    _errorMessage = null;
    _notify();
  }

  BurnJobConfig buildBurnConfig() {
    return BurnJobConfig(
      mode: _sourceMode,
      youtubeUrl: youtubeUrlCtrl.text,
      language: languageCtrl.text,
      allowAutoCaptions: _allowAutoCaptions,
      cookiesFile: cookiesCtrl.text,
      cookiesFromBrowser: cookiesBrowserCtrl.text,
      potProviderDir: potDirCtrl.text,
      downloadDir: downloadDirCtrl.text,
      videoFile: videoFileCtrl.text,
      captionsFile: captionsFileCtrl.text,
      captionStylesFile: captionStylesCtrl.text,
      outputDir: outputDirCtrl.text,
      outputName: outputNameCtrl.text,
      overwrite: _overwrite,
      alphaOnly: _alphaOnly,
      fontFile: fontFileCtrl.text,
      preferredTextColor: _preferredTextColor ?? '',
      bold: _bold,
      deduplicateLines: _deduplicateLines,
      transitionEnabled: _transitionEnabled,
      transitionFade: _transitionFade,
      transitionMoveX: _transitionMoveX,
      transitionMoveY: _transitionMoveY,
      transitionInDuration: _transitionInDuration,
      transitionOutDuration: _transitionOutDuration,
      transitionOverlapMode: _transitionOverlapMode,
      scalePercent: _scalePercent,
      transparencyPercent: _transparencyPercent,
      crf: _crf,
      preset: _preset,
      hwaccel: _hwaccel,
      styleDiagnosticFile: styleDiagnosticCtrl.text,
      debugTime: debugTimeCtrl.text,
      debugDir: debugDirCtrl.text,
      debugOnly: _debugOnly,
      verbose: _verbose,
    );
  }

  InspectJobConfig buildInspectConfig() {
    return InspectJobConfig(
      url: inspectUrlCtrl.text,
      language: inspectLangCtrl.text,
      outputFile: inspectOutputCtrl.text,
      duration: inspectDurationCtrl.text,
      start: inspectStartCtrl.text,
      headless: _inspectHeadless,
      browserChannel: inspectChannelCtrl.text,
      viewport: inspectViewportCtrl.text,
      screenshotsDir: inspectScreenshotsCtrl.text,
      potProviderDir: inspectPotDirCtrl.text,
      verbose: _verbose,
    );
  }

  Future<void> refreshEnvironment() async {
    _checkingEnv = true;
    _notify();

    final resolution = await BackendRunner.resolve(
      customBackendPath: customBackendCtrl.text,
    );
    final ffmpeg = await BackendRunner.checkFfmpeg();
    if (_disposed) return;

    _backend = resolution;
    _ffmpegStatus = ffmpeg;
    _checkingEnv = false;
    _notify();
  }

  Future<void> downloadFfmpeg() async {
    if (_running) return;
    _running = true;
    _stageText = 'Preparando download do FFmpeg...';
    _progressPercent = null;
    _frameStats = '';
    _outputPath = null;
    _errorMessage = null;
    _logs.clear();
    _notify();

    try {
      final status = await FfmpegManager.downloadAndInstall(
        onProgress: (stage, progress) {
          if (_disposed) return;
          _stageText = stage;
          _progressPercent = progress;
          _notify();
        },
        onLog: _appendLog,
      );
      if (_disposed) return;
      _running = false;
      _ffmpegStatus = status;
      _stageText = 'FFmpeg pronto para uso!';
      _progressPercent = 1.0;
      _notify();
    } catch (error) {
      if (_disposed) return;
      _running = false;
      _errorMessage = 'Falha ao baixar FFmpeg: $error';
      _notify();
    }
  }

  bool validateBurn() {
    _fieldErrors.remove('youtubeUrl');
    _fieldErrors.remove('language');
    _fieldErrors.remove('videoFile');
    _fieldErrors.remove('captionsFile');
    _fieldErrors.remove('debugTime');

    if (_sourceMode == InputSourceMode.youtubeUrl) {
      if (youtubeUrlCtrl.text.trim().isEmpty) {
        _fieldErrors['youtubeUrl'] = 'Informe a URL do vídeo do YouTube.';
      }
      if (languageCtrl.text.trim().isEmpty) {
        _fieldErrors['language'] = 'Informe o código de idioma (ex.: pt-BR).';
      }
    } else {
      if (videoFileCtrl.text.trim().isEmpty) {
        _fieldErrors['videoFile'] = 'Selecione o arquivo de vídeo local.';
      }
      if (captionsFileCtrl.text.trim().isEmpty) {
        _fieldErrors['captionsFile'] = 'Selecione o arquivo de legenda (.vtt ou .json3).';
      }
    }

    if (_debugOnly && debugTimeCtrl.text.trim().isEmpty) {
      _fieldErrors['debugTime'] = 'Informe um timestamp quando "Somente debug" estiver ativo.';
      _debugSectionExpanded = true;
    }

    _notify();
    return !_fieldErrors.keys.any(
      (key) =>
          key == 'youtubeUrl' ||
          key == 'language' ||
          key == 'videoFile' ||
          key == 'captionsFile' ||
          key == 'debugTime',
    );
  }

  bool validateInspect() {
    _fieldErrors.remove('inspectUrl');
    _fieldErrors.remove('inspectLanguage');

    if (inspectUrlCtrl.text.trim().isEmpty) {
      _fieldErrors['inspectUrl'] = 'Informe a URL do YouTube para inspecionar.';
    }
    if (inspectLangCtrl.text.trim().isEmpty) {
      _fieldErrors['inspectLanguage'] = 'Informe o código de idioma (ex.: pt-BR).';
    }

    _notify();
    return !_fieldErrors.containsKey('inspectUrl') &&
        !_fieldErrors.containsKey('inspectLanguage');
  }

  void startBurn() {
    if (_running) return;
    if (!validateBurn()) return;
    final config = buildBurnConfig();
    unawaited(_executeCommand(config.toCliArgs(), 'Iniciando processamento...'));
  }

  void startInspect() {
    if (_running) return;
    if (!validateInspect()) return;
    final config = buildInspectConfig();
    unawaited(
      _executeCommand(config.toCliArgs(), 'Inspecionando player do YouTube...'),
    );
  }

  void startSetupPot() {
    if (_running) return;
    final args = <String>['setup-pot'];
    if (setupPotDirCtrl.text.trim().isNotEmpty) {
      args.addAll(['--directory', setupPotDirCtrl.text.trim()]);
    }
    if (_verbose) args.add('--verbose');
    args.add('--json-progress');
    unawaited(_executeCommand(args, 'Configurando provedor PO Token...'));
  }

  void cancelRunning() {
    unawaited(_runner.cancel());
    _running = false;
    _stageText = 'Cancelado pelo usuário';
    _progressPercent = null;
    _notify();
  }

  Future<void> _executeCommand(List<String> args, String initialStage) async {
    final resolution = _backend ??
        await BackendRunner.resolve(customBackendPath: customBackendCtrl.text);
    if (_disposed) return;

    if (resolution == null) {
      _errorMessage =
          'Backend não encontrado. Configure o executável em Ambiente ou verifique a instalação.';
      _notify();
      return;
    }

    _running = true;
    _stageText = initialStage;
    _progressPercent = null;
    _frameStats = '';
    _outputPath = null;
    _errorMessage = null;
    _logs.clear();
    _notify();

    try {
      final exitCode = await _runner.run(
        resolution: resolution,
        args: args,
        ffmpegBinDir: _ffmpegStatus.binDir,
        onEvent: (event) {
          if (_disposed) return;
          switch (event.type) {
            case 'stage':
              _stageText = event.message ?? event.stage ?? 'Processando...';
              _progressPercent = null;
              _frameStats = '';
            case 'progress':
              _progressPercent = (event.percent ?? 0) / 100.0;
              if (event.current != null && event.total != null) {
                _frameStats =
                    '${event.current}/${event.total} frames (${(event.percent ?? 0).toStringAsFixed(1)}%)';
              }
            case 'done':
              _stageText = event.message ?? 'Concluído!';
              _progressPercent = 1.0;
              _outputPath = event.output;
            case 'error':
              _errorMessage = event.message ?? 'Erro desconhecido';
          }
          _notify();
        },
        onLog: _appendLog,
      );

      if (_disposed) return;
      _running = false;
      if (exitCode != 0 && _errorMessage == null) {
        _errorMessage = 'Processo encerrou com código $exitCode. Veja os logs técnicos.';
      } else if (exitCode == 0 && _progressPercent == null) {
        _progressPercent = 1.0;
        _stageText = 'Concluído!';
      }
      _notify();
    } catch (error) {
      if (_disposed) return;
      _running = false;
      _errorMessage = error.toString();
      _notify();
    }
  }

  void _appendLog(String line) {
    if (_disposed) return;
    _logs.add(line);
    _notify();
  }

  void _notify() {
    if (!_disposed) {
      notifyListeners();
    }
  }

  @override
  void dispose() {
    _disposed = true;
    _saveDebounceTimer?.cancel();
    if (_runner.isRunning) {
      unawaited(_runner.cancel());
    }
    customBackendCtrl.dispose();
    youtubeUrlCtrl.dispose();
    languageCtrl.dispose();
    cookiesCtrl.dispose();
    cookiesBrowserCtrl.dispose();
    potDirCtrl.dispose();
    downloadDirCtrl.dispose();
    videoFileCtrl.dispose();
    captionsFileCtrl.dispose();
    captionStylesCtrl.dispose();
    outputDirCtrl.dispose();
    outputNameCtrl.dispose();
    fontFileCtrl.dispose();
    transitionMoveXCtrl.dispose();
    transitionMoveYCtrl.dispose();
    styleDiagnosticCtrl.dispose();
    debugTimeCtrl.dispose();
    debugDirCtrl.dispose();
    inspectUrlCtrl.dispose();
    inspectLangCtrl.dispose();
    inspectOutputCtrl.dispose();
    inspectDurationCtrl.dispose();
    inspectStartCtrl.dispose();
    inspectChannelCtrl.dispose();
    inspectViewportCtrl.dispose();
    inspectScreenshotsCtrl.dispose();
    inspectPotDirCtrl.dispose();
    setupPotDirCtrl.dispose();
    super.dispose();
  }
}
