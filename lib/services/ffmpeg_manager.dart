import 'dart:async';
import 'dart:io';

enum FfmpegSource { missing, systemPath, managedLocal }

class FfmpegStatus {
  const FfmpegStatus({
    required this.source,
    this.binDir,
  });

  final FfmpegSource source;
  final String? binDir;

  bool get isAvailable => source != FfmpegSource.missing;

  String get label => switch (source) {
        FfmpegSource.systemPath => 'FFmpeg OK (sistema)',
        FfmpegSource.managedLocal => 'FFmpeg OK (local)',
        FfmpegSource.missing => 'FFmpeg ausente',
      };
}

class FfmpegManager {
  static String get _exeSuffix => Platform.isWindows ? '.exe' : '';

  static Directory managedBinDir() {
    if (Platform.isWindows) {
      final localAppData = Platform.environment['LOCALAPPDATA'] ??
          Platform.environment['USERPROFILE'] ??
          Directory.current.path;
      return Directory(
        '$localAppData\\burn_youtube_subtitle\\ffmpeg\\bin',
      );
    }
    final xdgData = Platform.environment['XDG_DATA_HOME'] ??
        '${Platform.environment['HOME'] ?? Directory.current.path}/.local/share';
    return Directory('$xdgData/burn_youtube_subtitle/ffmpeg/bin');
  }

  static Future<FfmpegStatus> checkStatus() async {
    final localDir = managedBinDir();
    final localFfmpeg = File('${localDir.path}${Platform.pathSeparator}ffmpeg$_exeSuffix');
    final localFfprobe = File('${localDir.path}${Platform.pathSeparator}ffprobe$_exeSuffix');

    if (await localFfmpeg.exists() && await localFfprobe.exists()) {
      return FfmpegStatus(
        source: FfmpegSource.managedLocal,
        binDir: localDir.path,
      );
    }

    if (await _hasInSystemPath('ffmpeg') && await _hasInSystemPath('ffprobe')) {
      return const FfmpegStatus(source: FfmpegSource.systemPath);
    }

    return const FfmpegStatus(source: FfmpegSource.missing);
  }

  static Future<bool> _hasInSystemPath(String command) async {
    try {
      final result = await Process.run(
        Platform.isWindows ? 'where' : 'which',
        [command],
      );
      return result.exitCode == 0;
    } catch (_) {
      return false;
    }
  }

  static Future<String> _resolveDownloadUrl() async {
    if (Platform.isWindows) {
      return 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip';
    }
    if (Platform.isLinux) {
      final archResult = await Process.run('uname', ['-m']);
      final arch = archResult.stdout.toString().trim().toLowerCase();
      if (arch == 'aarch64' || arch == 'arm64') {
        return 'https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-arm64-static.tar.xz';
      }
      return 'https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz';
    }
    throw UnsupportedError('Download automático de FFmpeg suportado apenas em Windows e Linux.');
  }

  static Future<FfmpegStatus> downloadAndInstall({
    required void Function(String stage, double? progress) onProgress,
    required void Function(String log) onLog,
  }) async {
    final url = await _resolveDownloadUrl();
    final targetDir = managedBinDir();
    await targetDir.create(recursive: true);

    final tempDir = await Directory.systemTemp.createTemp('ffmpeg-download-');
    final archiveName = Platform.isWindows ? 'ffmpeg.zip' : 'ffmpeg.tar.xz';
    final archiveFile = File('${tempDir.path}${Platform.pathSeparator}$archiveName');

    final client = HttpClient()..autoUncompress = false;
    try {
      onProgress('Baixando FFmpeg...', null);
      onLog('Baixando FFmpeg de: $url');

      final request = await client.getUrl(Uri.parse(url));
      request.followRedirects = true;
      request.maxRedirects = 8;
      final response = await request.close();
      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw HttpException(
          'Falha ao baixar FFmpeg (HTTP ${response.statusCode})',
          uri: Uri.parse(url),
        );
      }

      final totalBytes = response.contentLength;
      var receivedBytes = 0;
      var lastReportedPercent = -1;
      final sink = archiveFile.openWrite();
      try {
        await for (final chunk in response) {
          sink.add(chunk);
          receivedBytes += chunk.length;
          if (totalBytes > 0) {
            final ratio = receivedBytes / totalBytes;
            final percentInt = (ratio * 100).floor();
            if (percentInt != lastReportedPercent) {
              lastReportedPercent = percentInt;
              final mbDone = (receivedBytes / (1024 * 1024)).toStringAsFixed(1);
              final mbTotal = (totalBytes / (1024 * 1024)).toStringAsFixed(1);
              onProgress('Baixando FFmpeg ($mbDone / $mbTotal MB)...', ratio);
            }
          } else {
            final mbDone = (receivedBytes / (1024 * 1024)).toStringAsFixed(1);
            onProgress('Baixando FFmpeg ($mbDone MB)...', null);
          }
        }
      } finally {
        await sink.close();
      }

      onProgress('Extraindo ffmpeg e ffprobe...', null);
      onLog('Extraindo arquivo em ${tempDir.path}...');

      final extractDir = Directory('${tempDir.path}${Platform.pathSeparator}extracted');
      await extractDir.create(recursive: true);

      if (Platform.isWindows) {
        final extractResult = await Process.run(
          'powershell',
          [
            '-NoProfile',
            '-Command',
            "Expand-Archive -Path '${archiveFile.path}' -DestinationPath '${extractDir.path}' -Force",
          ],
        );
        if (extractResult.exitCode != 0) {
          throw ProcessException(
            'powershell',
            ['Expand-Archive'],
            'Falha ao extrair ZIP: ${extractResult.stderr}',
            extractResult.exitCode,
          );
        }
      } else {
        final extractResult = await Process.run(
          'tar',
          ['-xf', archiveFile.path, '-C', extractDir.path],
        );
        if (extractResult.exitCode != 0) {
          throw ProcessException(
            'tar',
            ['-xf'],
            'Falha ao extrair tar.xz: ${extractResult.stderr}',
            extractResult.exitCode,
          );
        }
      }

      final ffmpegBin = await _findBinary(extractDir, 'ffmpeg$_exeSuffix');
      final ffprobeBin = await _findBinary(extractDir, 'ffprobe$_exeSuffix');
      if (ffmpegBin == null || ffprobeBin == null) {
        throw StateError('Não foi possível localizar ffmpeg/ffprobe dentro do arquivo baixado.');
      }

      final destFfmpeg = File('${targetDir.path}${Platform.pathSeparator}ffmpeg$_exeSuffix');
      final destFfprobe = File('${targetDir.path}${Platform.pathSeparator}ffprobe$_exeSuffix');
      await ffmpegBin.copy(destFfmpeg.path);
      await ffprobeBin.copy(destFfprobe.path);

      if (!Platform.isWindows) {
        await Process.run('chmod', ['+x', destFfmpeg.path, destFfprobe.path]);
      }

      final verifyResult = await Process.run(destFfmpeg.path, ['-version']);
      if (verifyResult.exitCode != 0) {
        throw StateError('FFmpeg instalado falhou ao executar (-version).');
      }

      onLog('FFmpeg instalado com sucesso em ${targetDir.path}');
      onProgress('FFmpeg instalado!', 1.0);
      return FfmpegStatus(
        source: FfmpegSource.managedLocal,
        binDir: targetDir.path,
      );
    } finally {
      client.close(force: true);
      if (await tempDir.exists()) {
        await tempDir.delete(recursive: true);
      }
    }
  }

  static Future<File?> _findBinary(Directory root, String fileName) async {
    await for (final entity in root.list(recursive: true, followLinks: false)) {
      if (entity is File) {
        final name = entity.uri.pathSegments.isNotEmpty
            ? entity.uri.pathSegments.last
            : '';
        if (name.toLowerCase() == fileName.toLowerCase()) {
          return entity;
        }
      }
    }
    return null;
  }
}
