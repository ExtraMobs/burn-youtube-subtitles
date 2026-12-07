enum InputSourceMode { youtubeUrl, localVideo }

class BurnJobConfig {
  BurnJobConfig({
    this.mode = InputSourceMode.youtubeUrl,
    this.youtubeUrl = '',
    this.language = 'pt-BR',
    this.allowAutoCaptions = false,
    this.cookiesFile = '',
    this.cookiesFromBrowser = '',
    this.potProviderDir = '',
    this.downloadDir = '',
    this.videoFile = '',
    this.captionsFile = '',
    this.captionStylesFile = '',
    this.outputDir = '',
    this.outputName = '',
    this.overwrite = false,
    this.alphaOnly = false,
    this.fontFile = '',
    this.preferredTextColor = '',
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
    this.crf = 18,
    this.preset = 'medium',
    this.hwaccel = 'auto',
    this.styleDiagnosticFile = '',
    this.debugTime = '',
    this.debugDir = '',
    this.debugOnly = false,
    this.verbose = false,
  });

  InputSourceMode mode;

  // YouTube
  String youtubeUrl;
  String language;
  bool allowAutoCaptions;
  String cookiesFile;
  String cookiesFromBrowser;
  String potProviderDir;
  String downloadDir;

  // Local
  String videoFile;
  String captionsFile;
  String captionStylesFile;

  // Output
  String outputDir;
  String outputName;
  bool overwrite;
  bool alphaOnly;

  // Visual & encoding
  String fontFile;
  String preferredTextColor;
  bool bold;
  bool deduplicateLines;
  bool transitionEnabled;
  bool transitionFade;
  int transitionMoveX;
  int transitionMoveY;
  double transitionInDuration;
  double transitionOutDuration;
  String transitionOverlapMode;
  double scalePercent;

  static const List<String> validTransitionOverlapModes = [
    'sequential',
    'sync',
    'overlap',
  ];

  bool get hasActiveTransition =>
      transitionEnabled &&
      (transitionFade || transitionMoveX != 0 || transitionMoveY != 0) &&
      (transitionInDuration > 0 || transitionOutDuration > 0);
  double transparencyPercent;
  int crf;
  String preset;
  String hwaccel;

  // Debug / Diagnostics
  String styleDiagnosticFile;
  String debugTime;
  String debugDir;
  bool debugOnly;
  bool verbose;

  String? validate() {
    if (mode == InputSourceMode.youtubeUrl) {
      if (youtubeUrl.trim().isEmpty) {
        return 'Informe a URL do vídeo do YouTube.';
      }
      if (language.trim().isEmpty) {
        return 'Informe o código de idioma (ex.: pt-BR).';
      }
    } else {
      if (videoFile.trim().isEmpty) {
        return 'Selecione o arquivo de vídeo local.';
      }
      if (captionsFile.trim().isEmpty) {
        return 'Selecione o arquivo de legenda (.vtt ou .json3).';
      }
    }
    if (debugOnly && debugTime.trim().isEmpty) {
      return 'O modo "Somente debug" exige um timestamp em "Tempo de debug".';
    }
    return null;
  }

  List<String> toCliArgs() {
    final args = <String>[];

    if (mode == InputSourceMode.youtubeUrl) {
      args.addAll(['--url', youtubeUrl.trim()]);
      args.addAll(['--language', language.trim()]);
      if (allowAutoCaptions) args.add('--allow-auto-captions');
      if (cookiesFile.trim().isNotEmpty) {
        args.addAll(['--cookies', cookiesFile.trim()]);
      }
      if (cookiesFromBrowser.trim().isNotEmpty) {
        args.addAll(['--cookies-from-browser', cookiesFromBrowser.trim()]);
      }
      if (potProviderDir.trim().isNotEmpty) {
        args.addAll(['--pot-provider-dir', potProviderDir.trim()]);
      }
      if (downloadDir.trim().isNotEmpty) {
        args.addAll(['--download-dir', downloadDir.trim()]);
      }
    } else {
      args.addAll(['--video', videoFile.trim()]);
      args.addAll(['--captions', captionsFile.trim()]);
      if (captionStylesFile.trim().isNotEmpty) {
        args.addAll(['--caption-styles', captionStylesFile.trim()]);
      }
    }

    if (outputDir.trim().isNotEmpty) {
      args.addAll(['--output-path', outputDir.trim()]);
    }
    if (outputName.trim().isNotEmpty) {
      args.addAll(['--output-name', outputName.trim()]);
    }
    if (overwrite) args.add('--overwrite');
    if (alphaOnly) args.add('--alpha-only');

    if (fontFile.trim().isNotEmpty) {
      args.addAll(['--font', fontFile.trim()]);
    }
    if (preferredTextColor.trim().isNotEmpty) {
      args.addAll(['--text-color', preferredTextColor.trim()]);
    }
    if (bold) args.add('--bold');
    if (deduplicateLines) args.add('--deduplicate-lines');
    if (hasActiveTransition) {
      if (transitionFade) args.add('--transition-fade');
      if (transitionMoveX != 0) {
        args.addAll(['--transition-x', transitionMoveX.toString()]);
      }
      if (transitionMoveY != 0) {
        args.addAll(['--transition-y', transitionMoveY.toString()]);
      }
      args.addAll([
        '--transition-in-duration',
        transitionInDuration.toStringAsFixed(2),
        '--transition-out-duration',
        transitionOutDuration.toStringAsFixed(2),
        '--transition-overlap',
        validTransitionOverlapModes.contains(transitionOverlapMode)
            ? transitionOverlapMode
            : 'sequential',
      ]);
    }
    args.addAll(['--scale', scalePercent.toStringAsFixed(1)]);
    args.addAll(['--transparency', transparencyPercent.toStringAsFixed(1)]);
    args.addAll(['--crf', crf.toString()]);
    args.addAll(['--preset', preset]);
    args.addAll(['--hwaccel', hwaccel]);

    if (styleDiagnosticFile.trim().isNotEmpty) {
      args.addAll(['--style-diagnostic', styleDiagnosticFile.trim()]);
    }
    if (debugTime.trim().isNotEmpty) {
      args.addAll(['--debug-time', debugTime.trim()]);
    }
    if (debugDir.trim().isNotEmpty) {
      args.addAll(['--debug-dir', debugDir.trim()]);
    }
    if (debugOnly) args.add('--debug-only');
    if (verbose) args.add('--verbose');

    args.add('--json-progress');
    return args;
  }
}

class InspectJobConfig {
  InspectJobConfig({
    this.url = '',
    this.language = 'pt-BR',
    this.outputFile = '',
    this.duration = '30',
    this.start = '0',
    this.headless = true,
    this.browserChannel = '',
    this.viewport = '',
    this.screenshotsDir = '',
    this.potProviderDir = '',
    this.verbose = false,
  });

  String url;
  String language;
  String outputFile;
  String duration;
  String start;
  bool headless;
  String browserChannel;
  String viewport;
  String screenshotsDir;
  String potProviderDir;
  bool verbose;

  String? validate() {
    if (url.trim().isEmpty) return 'Informe a URL do YouTube para inspecionar.';
    if (language.trim().isEmpty) return 'Informe o código de idioma (ex.: pt-BR).';
    return null;
  }

  List<String> toCliArgs() {
    final args = <String>['inspect', url.trim(), '--language', language.trim()];
    if (outputFile.trim().isNotEmpty) {
      args.addAll(['--output', outputFile.trim()]);
    }
    if (duration.trim().isNotEmpty) {
      args.addAll(['--duration', duration.trim()]);
    }
    if (start.trim().isNotEmpty) {
      args.addAll(['--start', start.trim()]);
    }
    if (headless) args.add('--headless');
    if (browserChannel.trim().isNotEmpty) {
      args.addAll(['--browser-channel', browserChannel.trim()]);
    }
    if (viewport.trim().isNotEmpty) {
      args.addAll(['--viewport', viewport.trim()]);
    }
    if (screenshotsDir.trim().isNotEmpty) {
      args.addAll(['--screenshots', screenshotsDir.trim()]);
    }
    if (potProviderDir.trim().isNotEmpty) {
      args.addAll(['--pot-provider-dir', potProviderDir.trim()]);
    }
    if (verbose) args.add('--verbose');
    args.add('--json-progress');
    return args;
  }
}
