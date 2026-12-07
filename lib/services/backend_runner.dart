import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'ffmpeg_manager.dart';

class BackendResolution {
  const BackendResolution({
    required this.executable,
    required this.baseArgs,
    required this.workingDirectory,
    required this.isPortableBinary,
  });

  final String executable;
  final List<String> baseArgs;
  final String workingDirectory;
  final bool isPortableBinary;

  String get displayLabel => isPortableBinary
      ? 'Binário portátil (${File(executable).uri.pathSegments.last})'
      : 'Python dev ($executable)';
}

class BackendProgressEvent {
  const BackendProgressEvent({
    required this.type,
    this.stage,
    this.message,
    this.current,
    this.total,
    this.percent,
    this.output,
    this.path,
  });

  final String type; // stage | progress | done | error | temp_file
  final String? stage;
  final String? message;
  final int? current;
  final int? total;
  final double? percent;
  final String? output;
  final String? path;

  factory BackendProgressEvent.fromJson(Map<String, dynamic> json) {
    return BackendProgressEvent(
      type: (json['type'] ?? '').toString(),
      stage: json['stage']?.toString(),
      message: json['message']?.toString(),
      current: json['current'] is num ? (json['current'] as num).toInt() : null,
      total: json['total'] is num ? (json['total'] as num).toInt() : null,
      percent: json['percent'] is num ? (json['percent'] as num).toDouble() : null,
      output: json['output']?.toString(),
      path: json['path']?.toString(),
    );
  }
}

class BackendRunner {
  Process? _activeProcess;
  final Set<String> _activeTempFiles = <String>{};

  bool get isRunning => _activeProcess != null;

  static Future<BackendResolution?> resolve({String? customBackendPath}) async {
    final binaryName = Platform.isWindows
        ? 'burn-youtube-subtitle.exe'
        : 'burn-youtube-subtitle';

    if (customBackendPath != null && customBackendPath.trim().isNotEmpty) {
      final customFile = File(customBackendPath.trim());
      if (await customFile.exists()) {
        return BackendResolution(
          executable: customFile.path,
          baseArgs: const [],
          workingDirectory: customFile.parent.path,
          isPortableBinary: true,
        );
      }
    }

    // 1. Portable Nuitka binary next to the Flutter executable
    final exeDir = File(Platform.resolvedExecutable).parent;
    final candidateDirs = <Directory>[
      exeDir,
      Directory('${exeDir.path}${Platform.pathSeparator}backend'),
      Directory.current,
      Directory('${Directory.current.path}${Platform.pathSeparator}dependencies${Platform.pathSeparator}backend${Platform.pathSeparator}dist'),
      Directory('${Directory.current.path}${Platform.pathSeparator}backend${Platform.pathSeparator}dist'),
    ];

    for (final dir in candidateDirs) {
      final candidate = File('${dir.path}${Platform.pathSeparator}$binaryName');
      if (await candidate.exists()) {
        return BackendResolution(
          executable: candidate.path,
          baseArgs: const [],
          workingDirectory: dir.path,
          isPortableBinary: true,
        );
      }
    }

    // 2. Development fallback: walk up to find .venv + dependencies/backend/src/main.py (or backend/src/main.py)
    Directory? probe = Directory.current;
    for (var depth = 0; depth < 6 && probe != null; depth++) {
      for (final relBackend in ['dependencies${Platform.pathSeparator}backend', 'backend']) {
        final backendDir = Directory('${probe.path}${Platform.pathSeparator}$relBackend');
        final mainPy = File(
          '${backendDir.path}${Platform.pathSeparator}src${Platform.pathSeparator}main.py',
        );
        if (await mainPy.exists()) {
          final venvPython = Platform.isWindows
              ? File('${probe.path}${Platform.pathSeparator}.venv${Platform.pathSeparator}Scripts${Platform.pathSeparator}python.exe')
              : File('${probe.path}${Platform.pathSeparator}.venv${Platform.pathSeparator}bin${Platform.pathSeparator}python');
          if (await venvPython.exists()) {
            return BackendResolution(
              executable: venvPython.path,
              baseArgs: const ['-m', 'src.main'],
              workingDirectory: backendDir.path,
              isPortableBinary: false,
            );
          }
        }
      }
      final parent = probe.parent;
      if (parent.path == probe.path) break;
      probe = parent;
    }

    return null;
  }

  static Future<FfmpegStatus> checkFfmpeg() => FfmpegManager.checkStatus();

  Future<int> run({
    required BackendResolution resolution,
    required List<String> args,
    required void Function(BackendProgressEvent event) onEvent,
    required void Function(String line) onLog,
    String? ffmpegBinDir,
  }) async {
    if (_activeProcess != null) {
      throw StateError('Já existe um processo em execução.');
    }
    _activeTempFiles.clear();

    final fullArgs = [...resolution.baseArgs, ...args];
    onLog('\$ ${resolution.executable} ${fullArgs.join(' ')}');

    final env = <String, String>{'PYTHONIOENCODING': 'utf-8'};
    if (ffmpegBinDir != null && ffmpegBinDir.isNotEmpty) {
      final pathSeparator = Platform.isWindows ? ';' : ':';
      final currentPath = Platform.environment['PATH'] ?? '';
      env['PATH'] = '$ffmpegBinDir$pathSeparator$currentPath';
      env['FFMPEG_BIN_DIR'] = ffmpegBinDir;
    }

    final process = await Process.start(
      resolution.executable,
      fullArgs,
      workingDirectory: resolution.workingDirectory,
      environment: env,
    );
    _activeProcess = process;

    final stdoutDone = Completer<void>();
    final stderrDone = Completer<void>();

    process.stdout
        .transform(utf8.decoder)
        .transform(const LineSplitter())
        .listen(
      (line) {
        final trimmed = line.trim();
        if (trimmed.startsWith('{') && trimmed.endsWith('}')) {
          try {
            final decoded = jsonDecode(trimmed);
            if (decoded is Map<String, dynamic> && decoded.containsKey('type')) {
              final event = BackendProgressEvent.fromJson(decoded);
              if (event.type == 'temp_file') {
                final tempPath = event.path;
                if (tempPath != null && tempPath.isNotEmpty) {
                  _activeTempFiles.add(tempPath);
                }
                return;
              }
              onEvent(event);
              return;
            }
          } catch (_) {
            // Fall through to raw log
          }
        }
        if (trimmed.isNotEmpty) {
          onLog(line);
        }
      },
      onDone: () => stdoutDone.complete(),
      onError: (_) {
        if (!stdoutDone.isCompleted) stdoutDone.complete();
      },
    );

    process.stderr
        .transform(utf8.decoder)
        .transform(const LineSplitter())
        .listen(
      (line) {
        if (line.trim().isNotEmpty) {
          onLog(line);
        }
      },
      onDone: () => stderrDone.complete(),
      onError: (_) {
        if (!stderrDone.isCompleted) stderrDone.complete();
      },
    );

    final exitCode = await process.exitCode;
    await Future.wait([stdoutDone.future, stderrDone.future]);
    _activeProcess = null;
    if (exitCode == 0) {
      _activeTempFiles.clear();
    }
    return exitCode;
  }

  Future<void> cancel() async {
    final process = _activeProcess;
    final tempFiles = List<String>.from(_activeTempFiles);
    _activeProcess = null;
    _activeTempFiles.clear();

    if (process != null) {
      if (Platform.isWindows) {
        try {
          await Process.run('taskkill', ['/PID', '${process.pid}', '/T', '/F']);
        } catch (_) {
          process.kill();
        }
      } else {
        process.kill(ProcessSignal.sigterm);
        try {
          await process.exitCode.timeout(
            const Duration(seconds: 3),
            onTimeout: () {
              process.kill(ProcessSignal.sigkill);
              return -1;
            },
          );
        } catch (_) {
          process.kill(ProcessSignal.sigkill);
        }
      }
    }

    for (final path in tempFiles) {
      final file = File(path);
      for (var attempt = 0; attempt < 5; attempt++) {
        try {
          if (await file.exists()) {
            await file.delete();
          }
          break;
        } on FileSystemException {
          if (attempt < 4) {
            await Future<void>.delayed(const Duration(milliseconds: 150));
          }
        }
      }
    }
  }

  static Future<void> openFolder(String path) async {
    final entity = FileSystemEntity.typeSync(path);
    final dirPath = entity == FileSystemEntityType.file
        ? File(path).parent.path
        : path;

    if (Platform.isWindows) {
      await Process.start('explorer', [dirPath]);
    } else if (Platform.isLinux) {
      await Process.start('xdg-open', [dirPath]);
    }
  }
}
