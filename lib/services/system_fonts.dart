import 'dart:io';

class SystemFont {
  const SystemFont({required this.name, required this.path});

  final String name;
  final String path;

  String get fileName {
    final normalized = path.replaceAll('\\', '/');
    final slashIndex = normalized.lastIndexOf('/');
    return slashIndex == -1 ? path : normalized.substring(slashIndex + 1);
  }
}

class SystemFonts {
  static const Set<String> supportedExtensions = {'.ttf', '.otf'};

  static final RegExp _registryLineRegex = RegExp(
    r'^\s*(.+?)\s+REG_SZ\s+(.+?)\s*$',
  );
  static final RegExp _registryTypeSuffixRegex = RegExp(
    r'\s*\((?:TrueType|OpenType)\)\s*$',
    caseSensitive: false,
  );
  static final RegExp _windowsAbsolutePathRegex = RegExp(r'^[a-zA-Z]:[\\/]');

  static Future<List<SystemFont>>? _cachedLoad;

  static void clearCache() {
    _cachedLoad = null;
  }

  static bool isSupportedFontPath(String path) {
    final lower = path.trim().toLowerCase();
    return supportedExtensions.any(lower.endsWith);
  }

  static String normalizePathKey(String path, {bool? caseInsensitive}) {
    final normalized = path.trim().replaceAll('\\', '/');
    final foldCase = caseInsensitive ?? Platform.isWindows;
    return foldCase ? normalized.toLowerCase() : normalized;
  }

  static List<SystemFont> parseWindowsRegistryOutput(
    String output, {
    required String windowsFontsDir,
  }) {
    final fonts = <SystemFont>[];
    final trimmedBase = windowsFontsDir.replaceAll(RegExp(r'[\\/]+$'), '');

    for (final rawLine in output.split(RegExp(r'\r?\n'))) {
      final match = _registryLineRegex.firstMatch(rawLine);
      if (match == null) continue;

      final rawName = match.group(1)!.trim();
      final rawValue = match.group(2)!.trim();
      if (rawName.isEmpty || !isSupportedFontPath(rawValue)) continue;

      final cleanName = rawName.replaceAll(_registryTypeSuffixRegex, '').trim();
      final displayName = cleanName.isEmpty ? rawName : cleanName;

      final isAbsolute =
          _windowsAbsolutePathRegex.hasMatch(rawValue) ||
          rawValue.startsWith(r'\\') ||
          rawValue.startsWith('/');
      final fullPath = isAbsolute
          ? rawValue
          : '$trimmedBase\\${rawValue.replaceFirst(RegExp(r'^[\\/]+'), '')}';

      fonts.add(SystemFont(name: displayName, path: fullPath));
    }

    return fonts;
  }

  static List<SystemFont> parseFcListOutput(String output) {
    final fonts = <SystemFont>[];

    for (final rawLine in output.split(RegExp(r'\r?\n'))) {
      final line = rawLine.trim();
      if (line.isEmpty) continue;

      final parts = line.split('\t');
      if (parts.length < 2) continue;

      final filePath = parts[0].trim();
      if (!isSupportedFontPath(filePath)) continue;

      final rawFamily = parts[1].trim();
      final firstFamily = rawFamily
          .split(',')
          .map((part) => part.trim())
          .firstWhere((part) => part.isNotEmpty, orElse: () => '');
      final baseName = firstFamily.isEmpty
          ? fallbackNameFromFilePath(filePath)
          : firstFamily;

      final rawStyle = parts.length >= 3 ? parts[2].trim() : '';
      final firstStyle = rawStyle
          .split(',')
          .map((part) => part.trim())
          .firstWhere((part) => part.isNotEmpty, orElse: () => '');

      final displayName =
          firstStyle.isNotEmpty &&
              firstStyle.toLowerCase() != 'regular' &&
              !baseName.toLowerCase().contains(firstStyle.toLowerCase())
          ? '$baseName $firstStyle'
          : baseName;

      fonts.add(SystemFont(name: displayName, path: filePath));
    }

    return fonts;
  }

  static String fallbackNameFromFilePath(String path) {
    final normalized = path.replaceAll('\\', '/');
    final slashIndex = normalized.lastIndexOf('/');
    final fileName = slashIndex == -1
        ? normalized
        : normalized.substring(slashIndex + 1);
    final dotIndex = fileName.lastIndexOf('.');
    final stem = dotIndex <= 0 ? fileName : fileName.substring(0, dotIndex);
    return stem.replaceAll(RegExp(r'[_-]+'), ' ').replaceAll(RegExp(r'\s+'), ' ').trim();
  }

  static List<SystemFont> deduplicateAndSort(
    Iterable<SystemFont> fonts, {
    bool? caseInsensitivePaths,
  }) {
    final seen = <String, SystemFont>{};
    for (final font in fonts) {
      final key = normalizePathKey(
        font.path,
        caseInsensitive: caseInsensitivePaths,
      );
      seen.putIfAbsent(key, () => font);
    }

    final result = seen.values.toList();
    result.sort((a, b) {
      final byName = a.name.toLowerCase().compareTo(b.name.toLowerCase());
      if (byName != 0) return byName;
      return a.path.toLowerCase().compareTo(b.path.toLowerCase());
    });
    return result;
  }

  static Future<List<SystemFont>> listInstalledFonts({
    bool forceRefresh = false,
  }) {
    if (forceRefresh || _cachedLoad == null) {
      final future = _discoverInstalledFonts();
      _cachedLoad = future;
      future.catchError((Object _) {
        if (identical(_cachedLoad, future)) {
          _cachedLoad = null;
        }
        return <SystemFont>[];
      });
    }
    return _cachedLoad!;
  }

  static Future<List<SystemFont>> _discoverInstalledFonts() async {
    if (Platform.isWindows) {
      return _discoverWindowsFonts();
    }
    if (Platform.isLinux) {
      return _discoverLinuxFonts();
    }
    if (Platform.isMacOS) {
      return _discoverMacOsFonts();
    }
    return const [];
  }

  static Future<List<SystemFont>> _discoverWindowsFonts() async {
    final winDir = Platform.environment['WINDIR'] ?? r'C:\Windows';
    final systemFontsDir = '$winDir\\Fonts';
    final localAppData = Platform.environment['LOCALAPPDATA'];
    final userFontsDir = (localAppData != null && localAppData.isNotEmpty)
        ? '$localAppData\\Microsoft\\Windows\\Fonts'
        : null;

    final collected = <SystemFont>[];
    const registryKeys = [
      r'HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts',
      r'HKCU\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts',
    ];

    for (final key in registryKeys) {
      try {
        final result = await Process.run(
          'reg',
          ['query', key],
          stdoutEncoding: systemEncoding,
        );
        if (result.exitCode == 0 && result.stdout is String) {
          final parsed = parseWindowsRegistryOutput(
            result.stdout as String,
            windowsFontsDir: systemFontsDir,
          );
          for (final font in parsed) {
            if (File(font.path).existsSync()) {
              collected.add(font);
            }
          }
        }
      } catch (_) {
        // Fallback to directory scan below if reg.exe fails.
      }
    }

    await _scanFontDirectory(systemFontsDir, collected, recursive: false);
    if (userFontsDir != null) {
      await _scanFontDirectory(userFontsDir, collected, recursive: false);
    }

    return deduplicateAndSort(collected, caseInsensitivePaths: true);
  }

  static Future<List<SystemFont>> _discoverLinuxFonts() async {
    final collected = <SystemFont>[];

    try {
      final result = await Process.run(
        'fc-list',
        ['-f', '%{file}\t%{family}\t%{style}\n'],
      );
      if (result.exitCode == 0 && result.stdout is String) {
        for (final font in parseFcListOutput(result.stdout as String)) {
          if (File(font.path).existsSync()) {
            collected.add(font);
          }
        }
      }
    } catch (_) {
      // Fallback to directory scan below if fc-list is unavailable.
    }

    final home = Platform.environment['HOME'];
    final dirs = <String>[
      '/usr/share/fonts',
      '/usr/local/share/fonts',
      if (home != null && home.isNotEmpty) '$home/.local/share/fonts',
      if (home != null && home.isNotEmpty) '$home/.fonts',
    ];
    for (final dir in dirs) {
      await _scanFontDirectory(dir, collected, recursive: true);
    }

    return deduplicateAndSort(collected, caseInsensitivePaths: false);
  }

  static Future<List<SystemFont>> _discoverMacOsFonts() async {
    final collected = <SystemFont>[];
    final home = Platform.environment['HOME'];
    final dirs = <String>[
      '/System/Library/Fonts',
      '/Library/Fonts',
      if (home != null && home.isNotEmpty) '$home/Library/Fonts',
    ];
    for (final dir in dirs) {
      await _scanFontDirectory(dir, collected, recursive: true);
    }
    return deduplicateAndSort(collected);
  }

  static Future<void> _scanFontDirectory(
    String directoryPath,
    List<SystemFont> target, {
    required bool recursive,
  }) async {
    final dir = Directory(directoryPath);
    if (!await dir.exists()) return;

    try {
      await for (final entity in dir.list(recursive: recursive, followLinks: false)) {
        if (entity is! File) continue;
        if (!isSupportedFontPath(entity.path)) continue;
        target.add(
          SystemFont(
            name: fallbackNameFromFilePath(entity.path),
            path: entity.path,
          ),
        );
      }
    } catch (_) {
      // Ignore permission errors in protected font subdirectories.
    }
  }
}
