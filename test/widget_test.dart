import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:burn_youtube_subtitle_app/main.dart';
import 'package:burn_youtube_subtitle_app/models/burn_config.dart';
import 'package:burn_youtube_subtitle_app/services/backend_runner.dart';
import 'package:burn_youtube_subtitle_app/services/preferences_store.dart';
import 'package:burn_youtube_subtitle_app/services/system_fonts.dart';
import 'package:burn_youtube_subtitle_app/widgets/font_picker_field.dart';

class _MemoryPreferencesStore extends PreferencesStore {
  AppPreferences? _stored;

  @override
  Future<AppPreferences?> load() async => _stored;

  @override
  Future<void> save(AppPreferences prefs) async {
    _stored = prefs;
  }
}

void main() {
  test('BurnJobConfig validates and serializes YouTube URL args', () {
    final config = BurnJobConfig(
      mode: InputSourceMode.youtubeUrl,
      youtubeUrl: 'https://youtu.be/abc123',
      language: 'pt-BR',
      allowAutoCaptions: true,
      alphaOnly: true,
    );

    expect(config.validate(), isNull);
    final args = config.toCliArgs();
    expect(args, containsAllInOrder(['--url', 'https://youtu.be/abc123']));
    expect(args, containsAllInOrder(['--language', 'pt-BR']));
    expect(args, contains('--allow-auto-captions'));
    expect(args, contains('--alpha-only'));
    expect(args, contains('--json-progress'));
  });

  test('BurnJobConfig validates local video mode', () {
    final empty = BurnJobConfig(mode: InputSourceMode.localVideo);
    expect(empty.validate(), isNotNull);

    final valid = BurnJobConfig(
      mode: InputSourceMode.localVideo,
      videoFile: 'video.mp4',
      captionsFile: 'subs.vtt',
      captionStylesFile: 'subs.json3',
      preferredTextColor: '#FFFF00',
      bold: true,
      deduplicateLines: true,
    );
    expect(valid.validate(), isNull);
    final args = valid.toCliArgs();
    expect(args, containsAllInOrder(['--video', 'video.mp4']));
    expect(args, containsAllInOrder(['--captions', 'subs.vtt']));
    expect(args, containsAllInOrder(['--caption-styles', 'subs.json3']));
    expect(args, containsAllInOrder(['--text-color', '#FFFF00']));
    expect(args, contains('--bold'));
    expect(args, contains('--deduplicate-lines'));
    expect(args, isNot(contains('--transition-fade')));
    expect(args, isNot(contains('--transition-x')));
    expect(args, isNot(contains('--transition-y')));
    expect(args, isNot(contains('--transition-in-duration')));
    expect(args, isNot(contains('--transition-out-duration')));
    expect(args, isNot(contains('--transition-overlap')));
  });

  test('BurnJobConfig emits transition CLI args only when enabled', () {
    final disabledWithSavedPrefs = BurnJobConfig(
      mode: InputSourceMode.localVideo,
      videoFile: 'video.mp4',
      captionsFile: 'subs.vtt',
      transitionEnabled: false,
      transitionFade: true,
      transitionMoveX: 40,
      transitionMoveY: -30,
      transitionOverlapMode: 'sync',
    );
    final disabledArgs = disabledWithSavedPrefs.toCliArgs();
    expect(disabledArgs, isNot(contains('--transition-fade')));
    expect(disabledArgs, isNot(contains('--transition-x')));
    expect(disabledArgs, isNot(contains('--transition-y')));
    expect(disabledArgs, isNot(contains('--transition-in-duration')));
    expect(disabledArgs, isNot(contains('--transition-out-duration')));
    expect(disabledArgs, isNot(contains('--transition-overlap')));

    final enabled = BurnJobConfig(
      mode: InputSourceMode.localVideo,
      videoFile: 'video.mp4',
      captionsFile: 'subs.vtt',
      transitionEnabled: true,
      transitionFade: true,
      transitionMoveX: 40,
      transitionMoveY: -30,
      transitionInDuration: 0.45,
      transitionOutDuration: 0.15,
      transitionOverlapMode: 'sync',
    );
    final enabledArgs = enabled.toCliArgs();
    expect(enabledArgs, contains('--transition-fade'));
    expect(enabledArgs, containsAllInOrder(['--transition-x', '40']));
    expect(enabledArgs, containsAllInOrder(['--transition-y', '-30']));
    expect(enabledArgs, containsAllInOrder(['--transition-in-duration', '0.45']));
    expect(enabledArgs, containsAllInOrder(['--transition-out-duration', '0.15']));
    expect(enabledArgs, containsAllInOrder(['--transition-overlap', 'sync']));
  });

  test('BurnJobConfig omits optional color and deduplication when unset', () {
    final defaults = BurnJobConfig(
      mode: InputSourceMode.localVideo,
      videoFile: 'video.mp4',
      captionsFile: 'subs.vtt',
    );
    final args = defaults.toCliArgs();
    expect(args, isNot(contains('--text-color')));
    expect(args, isNot(contains('--bold')));
    expect(args, isNot(contains('--deduplicate-lines')));
  });

  test('BackendProgressEvent parses temp_file events', () {
    final event = BackendProgressEvent.fromJson({
      'type': 'temp_file',
      'path': '/tmp/.out.tmp.mp4',
    });
    expect(event.type, 'temp_file');
    expect(event.path, '/tmp/.out.tmp.mp4');
  });

  testWidgets('Studio shell renders NavigationRail, 2-column Burn view, tools, and environment',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final store = _MemoryPreferencesStore();

    await tester.pumpWidget(
      BurnYoutubeSubtitleApp(
        preferencesStore: store,
        autoCheckEnvironment: false,
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Burn YouTube Subtitle'), findsOneWidget);
    expect(find.text('Queimar'), findsOneWidget);
    expect(find.text('Ferramentas'), findsOneWidget);
    expect(find.text('Ambiente'), findsOneWidget);
    expect(find.text('Prévia da Legenda'), findsOneWidget);
    expect(find.text('Gerar Vídeo Legendado'), findsOneWidget);

    // Language shortcut chip
    await tester.tap(find.text('en'));
    await tester.pumpAndSettle();
    expect(find.text('YouTube (en)'), findsOneWidget);

    // Style controls
    await tester.scrollUntilVisible(
      find.text('Prevenir duplicidade de legenda'),
      300,
      scrollable: find.descendant(
        of: find.byType(SingleChildScrollView).first,
        matching: find.byType(Scrollable),
      ).first,
    );
    expect(find.text('Fontes do sistema'), findsOneWidget);
    expect(find.text('Cor preferível da legenda'), findsOneWidget);
    expect(find.text('Legenda em negrito'), findsOneWidget);
    expect(find.text('Prevenir duplicidade de legenda'), findsOneWidget);

    await tester.ensureVisible(find.text('Escolher cor'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Escolher cor'));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('#FFFF00'));
    await tester.pump();
    await tester.tap(find.text('Aplicar'));
    await tester.pumpAndSettle();

    expect(
      find.text('#FFFF00 — aplicada quando a faixa não define cor autoral'),
      findsOneWidget,
    );

    // Collapsible transition effects section (disabled by default)
    await tester.scrollUntilVisible(
      find.text('Efeitos de Transição'),
      300,
      scrollable: find.descendant(
        of: find.byType(SingleChildScrollView).first,
        matching: find.byType(Scrollable),
      ).first,
    );
    await tester.ensureVisible(find.text('Efeitos de Transição'));
    await tester.pumpAndSettle();
    expect(find.text('Desativado'), findsWidgets);
    await tester.tap(find.text('Efeitos de Transição'));
    await tester.pumpAndSettle();
    expect(find.text('Ativar efeitos de transição'), findsOneWidget);
    await tester.ensureVisible(find.text('Ativar efeitos de transição'));
    await tester.tap(find.text('Ativar efeitos de transição'));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.widgetWithText(TextField, 'Horizontal (px)'));
    await tester.enterText(
      find.widgetWithText(TextField, 'Horizontal (px)'),
      '45',
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('↑ -40px'));
    await tester.pumpAndSettle();
    expect(find.text('Desliza 45 px para direita (→) e 40 px para cima (↑)'), findsOneWidget);
    expect(find.text('Entrada (in): 0.25s'), findsOneWidget);
    expect(find.text('Saída (out): 0.25s'), findsOneWidget);
    expect(find.text('Tipo de sobreposição'), findsOneWidget);
    await tester.ensureVisible(find.text('Sequencial (padrão — espera terminar)'));
    await tester.tap(find.text('Sequencial (padrão — espera terminar)'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Encaixado (saída e entrada ao mesmo tempo)').last);
    await tester.pumpAndSettle();
    expect(
      find.text('Encaixa a saída da legenda atual junto com a entrada da próxima na mesma posição'),
      findsOneWidget,
    );
    expect(find.text('Testar transição'), findsOneWidget);

    // Collapsible encoding section
    await tester.scrollUntilVisible(
      find.text('Codificação e Vídeo'),
      300,
      scrollable: find.descendant(
        of: find.byType(SingleChildScrollView).first,
        matching: find.byType(Scrollable),
      ).first,
    );
    await tester.ensureVisible(find.text('Codificação e Vídeo'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Codificação e Vídeo'));
    await tester.pumpAndSettle();
    expect(find.text('Aceleração (hwaccel)'), findsOneWidget);
    expect(find.text('Preset'), findsOneWidget);
    expect(find.text('Qualidade CRF: 18'), findsOneWidget);

    // Flush preference debounce timer before navigating / tearing down
    await tester.pump(const Duration(milliseconds: 400));

    // Switch to Ferramentas
    await tester.tap(find.text('Ferramentas'));
    await tester.pumpAndSettle();
    expect(find.text('Executar Inspect'), findsOneWidget);
    expect(find.text('Gerar Vídeo Legendado'), findsNothing);

    // Switch to Ambiente
    await tester.tap(find.text('Ambiente'));
    await tester.pumpAndSettle();
    expect(find.text('FFmpeg e FFprobe'), findsOneWidget);
    expect(find.text('Provedor PO Token (setup-pot)'), findsOneWidget);
    expect(find.text('Executável Backend'), findsOneWidget);

    // Theme toggle
    await tester.tap(find.byTooltip('Tema: Sistema'));
    await tester.pumpAndSettle();
    expect(find.byTooltip('Tema: Claro'), findsOneWidget);

    await tester.pump(const Duration(milliseconds: 400));
  });

  testWidgets('BurnView validates empty YouTube URL inline and clears on input',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      BurnYoutubeSubtitleApp(
        preferencesStore: _MemoryPreferencesStore(),
        autoCheckEnvironment: false,
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('Gerar Vídeo Legendado'));
    await tester.pumpAndSettle();
    expect(find.text('Informe a URL do vídeo do YouTube.'), findsOneWidget);

    await tester.enterText(
      find.widgetWithText(TextField, 'URL do YouTube'),
      'https://youtu.be/abc123',
    );
    await tester.pumpAndSettle();
    expect(find.text('Informe a URL do vídeo do YouTube.'), findsNothing);
  });

  testWidgets('Narrow 800x600 layout renders without overflow across views',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(800, 600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      BurnYoutubeSubtitleApp(
        preferencesStore: _MemoryPreferencesStore(),
        autoCheckEnvironment: false,
      ),
    );
    await tester.pumpAndSettle();

    await tester.scrollUntilVisible(
      find.text('Codificação e Vídeo'),
      300,
      scrollable: find.descendant(
        of: find.byType(SingleChildScrollView).first,
        matching: find.byType(Scrollable),
      ).first,
    );
    await tester.ensureVisible(find.text('Codificação e Vídeo'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Codificação e Vídeo'));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Ferramentas'));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Ambiente'));
    await tester.pumpAndSettle();

    expect(tester.takeException(), isNull);
  });

  testWidgets('Maximized 1920x1080 BurnView scroll area spans full left pane width including whitespace',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(1920, 1080);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      BurnYoutubeSubtitleApp(
        preferencesStore: _MemoryPreferencesStore(),
        autoCheckEnvironment: false,
      ),
    );
    await tester.pumpAndSettle();

    final scrollBox = tester.renderObject<RenderBox>(find.byType(SingleChildScrollView).first);
    expect(scrollBox.size.width, greaterThan(1000));
  });

  test('PreferencesStore persists, reloads, and handles corrupt or missing files', () async {
    final tempDir = await Directory.systemTemp.createTemp('burn_prefs_test_');
    addTearDown(() async {
      if (await tempDir.exists()) {
        await tempDir.delete(recursive: true);
      }
    });

    final prefsFile = File('${tempDir.path}${Platform.pathSeparator}prefs.json');
    final store = PreferencesStore(file: prefsFile);

    expect(await store.load(), isNull);

    await store.save(
      const AppPreferences(
        themeMode: 'dark',
        language: 'en',
        allowAutoCaptions: true,
        outputDir: r'D:\Videos',
        overwrite: true,
        alphaOnly: false,
        fontFile: r'C:\Windows\Fonts\arial.ttf',
        preferredTextColor: '#FFFF00',
        bold: true,
        deduplicateLines: true,
        transitionEnabled: true,
        transitionFade: true,
        transitionMoveX: 40,
        transitionMoveY: -30,
        transitionInDuration: 0.45,
        transitionOutDuration: 0.15,
        transitionOverlapMode: 'overlap',
        scalePercent: 125.0,
        transparencyPercent: 50.0,
        hwaccel: 'nvenc',
        preset: 'fast',
        crf: 20,
        verbose: true,
      ),
    );

    final loaded = await store.load();
    expect(loaded, isNotNull);
    expect(loaded!.themeMode, 'dark');
    expect(loaded.language, 'en');
    expect(loaded.allowAutoCaptions, isTrue);
    expect(loaded.outputDir, r'D:\Videos');
    expect(loaded.overwrite, isTrue);
    expect(loaded.fontFile, r'C:\Windows\Fonts\arial.ttf');
    expect(loaded.preferredTextColor, '#FFFF00');
    expect(loaded.bold, isTrue);
    expect(loaded.deduplicateLines, isTrue);
    expect(loaded.transitionEnabled, isTrue);
    expect(loaded.transitionFade, isTrue);
    expect(loaded.transitionMoveX, 40);
    expect(loaded.transitionMoveY, -30);
    expect(loaded.transitionInDuration, 0.45);
    expect(loaded.transitionOutDuration, 0.15);
    expect(loaded.transitionOverlapMode, 'overlap');
    expect(loaded.scalePercent, 125.0);
    expect(loaded.transparencyPercent, 50.0);
    expect(loaded.hwaccel, 'nvenc');
    expect(loaded.preset, 'fast');
    expect(loaded.crf, 20);
    expect(loaded.verbose, isTrue);

    final legacyPrefs = AppPreferences.fromJson({'transitionDuration': 0.6});
    expect(legacyPrefs.transitionInDuration, 0.6);
    expect(legacyPrefs.transitionOutDuration, 0.6);

    await prefsFile.writeAsString('{invalid json');
    expect(await store.load(), isNull);
  });

  test('SystemFonts.parseWindowsRegistryOutput resolves relative and HKCU paths and skips ttc/fon', () {
    const sample = '''
HKEY_LOCAL_MACHINE\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Fonts
    Arial (TrueType)    REG_SZ    arial.ttf
    Cambria & Cambria Math (TrueType)    REG_SZ    cambria.ttc
    Courier Regular (TrueType)    REG_SZ    coure.fon
    My Custom OTF (OpenType)    REG_SZ    C:\\Users\\Alice\\AppData\\Local\\Microsoft\\Windows\\Fonts\\Custom.otf
''';

    final parsed = SystemFonts.parseWindowsRegistryOutput(
      sample,
      windowsFontsDir: r'C:\Windows\Fonts',
    );

    expect(parsed.length, 2);
    expect(parsed[0].name, 'Arial');
    expect(parsed[0].path, r'C:\Windows\Fonts\arial.ttf');
    expect(parsed[1].name, 'My Custom OTF');
    expect(
      parsed[1].path,
      r'C:\Users\Alice\AppData\Local\Microsoft\Windows\Fonts\Custom.otf',
    );
  });

  test('SystemFonts.parseFcListOutput parses families/styles and filters unsupported files', () {
    const sample = '''
/usr/share/fonts/TTF/Roboto-Regular.ttf\tRoboto,Roboto Medium\tRegular,Normal
/usr/share/fonts/TTF/NotoSans-Bold.ttf\tNoto Sans\tBold,Standard
/usr/share/fonts/misc/fixed.pcf.gz\tFixed\tRegular
/usr/share/fonts/TTF/Cambria.ttc\tCambria\tRegular
''';

    final parsed = SystemFonts.parseFcListOutput(sample);

    expect(parsed.length, 2);
    expect(parsed[0].name, 'Roboto');
    expect(parsed[0].path, '/usr/share/fonts/TTF/Roboto-Regular.ttf');
    expect(parsed[1].name, 'Noto Sans Bold');
    expect(parsed[1].path, '/usr/share/fonts/TTF/NotoSans-Bold.ttf');
  });

  test('SystemFonts.deduplicateAndSort keeps first name for duplicate paths and sorts alphabetically', () {
    final result = SystemFonts.deduplicateAndSort([
      const SystemFont(name: 'Segoe UI', path: r'C:\Windows\Fonts\segoeui.ttf'),
      const SystemFont(name: 'Arial', path: r'C:\Windows\Fonts\arial.ttf'),
      const SystemFont(name: 'arial fallback', path: 'c:/windows/fonts/ARIAL.TTF'),
    ], caseInsensitivePaths: true);

    expect(result.map((f) => f.name).toList(), ['Arial', 'Segoe UI']);
  });

  testWidgets('FontPickerField searches, selects a system font, and resets to default',
      (WidgetTester tester) async {
    final ctrl = TextEditingController();
    addTearDown(ctrl.dispose);

    Future<List<SystemFont>> fakeLoader({bool forceRefresh = false}) async => const [
          SystemFont(name: 'Arial', path: r'C:\Windows\Fonts\arial.ttf'),
          SystemFont(name: 'Comic Sans MS', path: r'C:\Windows\Fonts\comic.ttf'),
          SystemFont(name: 'Segoe UI Bold', path: r'C:\Windows\Fonts\segoeuib.ttf'),
        ];

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: Padding(
            padding: const EdgeInsets.all(16),
            child: FontPickerField(
              controller: ctrl,
              fontLoader: fakeLoader,
            ),
          ),
        ),
      ),
    );

    await tester.tap(find.text('Fontes do sistema'));
    await tester.pumpAndSettle();

    expect(find.text('Arial'), findsOneWidget);
    expect(find.text('Comic Sans MS'), findsOneWidget);
    expect(find.text('Segoe UI Bold'), findsOneWidget);

    await tester.enterText(
      find.byWidgetPredicate(
        (w) => w is TextField && w.decoration?.hintText == 'Buscar fonte pelo nome ou arquivo...',
      ),
      'comic',
    );
    await tester.pump();

    expect(find.text('Comic Sans MS'), findsOneWidget);
    expect(find.text('Arial'), findsNothing);
    expect(find.text('Segoe UI Bold'), findsNothing);

    await tester.tap(find.text('Comic Sans MS'));
    await tester.pumpAndSettle();

    expect(ctrl.text, r'C:\Windows\Fonts\comic.ttf');
    expect(find.text('Fonte do sistema: Comic Sans MS'), findsOneWidget);

    await tester.tap(find.text('Fontes do sistema'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Usar fonte padrão'));
    await tester.pumpAndSettle();

    expect(ctrl.text, isEmpty);
    expect(
      find.text('Vazio = padrão (Roboto / famílias autorais do YouTube)'),
      findsOneWidget,
    );
  });
}
