import 'dart:convert';
import 'dart:io';

class AppPreferences {
  const AppPreferences({
    this.themeMode = 'system',
    this.language = 'pt-BR',
    this.allowAutoCaptions = false,
    this.outputDir = '',
    this.overwrite = false,
    this.alphaOnly = false,
    this.fontFile = '',
    this.preferredTextColor,
    this.bold = false,
    this.deduplicateLines = false,
    this.transitionEnabled = false,
    this.transitionFade = true,
    this.transitionMoveX = 0,
    this.transitionMoveY = 0,
    this.transitionInDuration = 0.25,
    this.transitionOutDuration = 0.25,
    this.transitionOverlapMode = 'sequential',
    this.scalePercent = 100.0,
    this.transparencyPercent = 100.0,
    this.hwaccel = 'auto',
    this.preset = 'medium',
    this.crf = 18,
    this.verbose = false,
  });

  static const Set<String> _validThemeModes = {'system', 'light', 'dark'};
  static const Set<String> _validHwaccels = {'auto', 'nvenc', 'qsv', 'amf', 'none'};
  static const Set<String> _validPresets = {
    'ultrafast',
    'veryfast',
    'fast',
    'medium',
    'slow',
    'veryslow',
  };

  static const Set<String> _validOverlapModes = {
    'sequential',
    'sync',
    'overlap',
  };

  final String themeMode;
  final String language;
  final bool allowAutoCaptions;
  final String outputDir;
  final bool overwrite;
  final bool alphaOnly;
  final String fontFile;
  final String? preferredTextColor;
  final bool bold;
  final bool deduplicateLines;
  final bool transitionEnabled;
  final bool transitionFade;
  final int transitionMoveX;
  final int transitionMoveY;
  final double transitionInDuration;
  final double transitionOutDuration;
  final String transitionOverlapMode;
  final double scalePercent;
  final double transparencyPercent;
  final String hwaccel;
  final String preset;
  final int crf;
  final bool verbose;

  Map<String, dynamic> toJson() => <String, dynamic>{
        'themeMode': themeMode,
        'language': language,
        'allowAutoCaptions': allowAutoCaptions,
        'outputDir': outputDir,
        'overwrite': overwrite,
        'alphaOnly': alphaOnly,
        'fontFile': fontFile,
        'preferredTextColor': preferredTextColor,
        'bold': bold,
        'deduplicateLines': deduplicateLines,
        'transitionEnabled': transitionEnabled,
        'transitionFade': transitionFade,
        'transitionMoveX': transitionMoveX,
        'transitionMoveY': transitionMoveY,
        'transitionInDuration': transitionInDuration,
        'transitionOutDuration': transitionOutDuration,
        'transitionOverlapMode': transitionOverlapMode,
        'scalePercent': scalePercent,
        'transparencyPercent': transparencyPercent,
        'hwaccel': hwaccel,
        'preset': preset,
        'crf': crf,
        'verbose': verbose,
      };

  factory AppPreferences.fromJson(Map<String, dynamic> json) {
    final rawTheme = (json['themeMode'] ?? 'system').toString();
    final rawHwaccel = (json['hwaccel'] ?? 'auto').toString();
    final rawPreset = (json['preset'] ?? 'medium').toString();
    final rawLanguage = (json['language'] ?? 'pt-BR').toString().trim();
    final rawColor = json['preferredTextColor']?.toString().trim();
    final rawOverlap = (json['transitionOverlapMode'] ?? 'sequential').toString();

    return AppPreferences(
      themeMode: _validThemeModes.contains(rawTheme) ? rawTheme : 'system',
      language: rawLanguage.isEmpty ? 'pt-BR' : rawLanguage,
      allowAutoCaptions: json['allowAutoCaptions'] == true,
      outputDir: (json['outputDir'] ?? '').toString(),
      overwrite: json['overwrite'] == true,
      alphaOnly: json['alphaOnly'] == true,
      fontFile: (json['fontFile'] ?? '').toString(),
      preferredTextColor:
          (rawColor == null || rawColor.isEmpty) ? null : rawColor,
      bold: json['bold'] == true,
      deduplicateLines: json['deduplicateLines'] == true,
      transitionEnabled: json['transitionEnabled'] == true,
      transitionFade: json['transitionFade'] != false,
      transitionMoveX: _toInt(json['transitionMoveX'], 0).clamp(-2000, 2000),
      transitionMoveY: _toInt(json['transitionMoveY'], 0).clamp(-2000, 2000),
      transitionInDuration: _toDouble(
        json['transitionInDuration'] ?? json['transitionDuration'],
        0.25,
      ).clamp(0.0, 2.0),
      transitionOutDuration: _toDouble(
        json['transitionOutDuration'] ?? json['transitionDuration'],
        0.25,
      ).clamp(0.0, 2.0),
      transitionOverlapMode:
          _validOverlapModes.contains(rawOverlap) ? rawOverlap : 'sequential',
      scalePercent: _toDouble(json['scalePercent'], 100.0).clamp(25.0, 250.0),
      transparencyPercent: _toDouble(json['transparencyPercent'], 100.0).clamp(0.0, 100.0),
      hwaccel: _validHwaccels.contains(rawHwaccel) ? rawHwaccel : 'auto',
      preset: _validPresets.contains(rawPreset) ? rawPreset : 'medium',
      crf: _toInt(json['crf'], 18).clamp(0, 51),
      verbose: json['verbose'] == true,
    );
  }

  static double _toDouble(Object? value, double fallback) {
    if (value is num) return value.toDouble();
    return fallback;
  }

  static int _toInt(Object? value, int fallback) {
    if (value is num) return value.round();
    return fallback;
  }
}

class PreferencesStore {
  const PreferencesStore({this.file});

  final File? file;

  File resolveFile() {
    if (file != null) return file!;
    if (Platform.isWindows) {
      final base = Platform.environment['LOCALAPPDATA'] ??
          Platform.environment['USERPROFILE'] ??
          Directory.current.path;
      return File('$base\\burn_youtube_subtitle\\preferences.json');
    }
    final xdgConfig = Platform.environment['XDG_CONFIG_HOME'];
    final home = Platform.environment['HOME'] ?? Directory.current.path;
    final baseDir = (xdgConfig != null && xdgConfig.isNotEmpty)
        ? xdgConfig
        : '$home/.config';
    return File('$baseDir/burn_youtube_subtitle/preferences.json');
  }

  Future<AppPreferences?> load() async {
    try {
      final file = resolveFile();
      if (!await file.exists()) return null;
      final contents = await file.readAsString();
      final decoded = jsonDecode(contents);
      if (decoded is! Map<String, dynamic>) return null;
      return AppPreferences.fromJson(decoded);
    } catch (_) {
      return null;
    }
  }

  Future<void> save(AppPreferences prefs) async {
    try {
      final file = resolveFile();
      if (!await file.parent.exists()) {
        await file.parent.create(recursive: true);
      }
      const encoder = JsonEncoder.withIndent('  ');
      await file.writeAsString(encoder.convert(prefs.toJson()));
    } catch (_) {
      // Non-critical persistence errors should never interrupt user flow.
    }
  }
}
