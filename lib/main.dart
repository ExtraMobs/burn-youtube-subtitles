import 'package:flutter/material.dart';

import 'screens/home_screen.dart';
import 'services/preferences_store.dart';
import 'state/app_controller.dart';
import 'theme/app_theme.dart';

void main() {
  runApp(const BurnYoutubeSubtitleApp());
}

class BurnYoutubeSubtitleApp extends StatefulWidget {
  const BurnYoutubeSubtitleApp({
    super.key,
    this.preferencesStore,
    this.autoCheckEnvironment = true,
  });

  final PreferencesStore? preferencesStore;
  final bool autoCheckEnvironment;

  @override
  State<BurnYoutubeSubtitleApp> createState() => _BurnYoutubeSubtitleAppState();
}

class _BurnYoutubeSubtitleAppState extends State<BurnYoutubeSubtitleApp> {
  late final AppController _controller;
  late ThemeMode _themeMode;

  @override
  void initState() {
    super.initState();
    _controller = AppController(
      preferencesStore: widget.preferencesStore,
      autoCheckEnvironment: widget.autoCheckEnvironment,
    );
    _themeMode = _controller.themeMode;
    _controller.addListener(_onControllerChanged);
  }

  void _onControllerChanged() {
    if (_controller.themeMode != _themeMode && mounted) {
      setState(() => _themeMode = _controller.themeMode);
    }
  }

  @override
  void dispose() {
    _controller.removeListener(_onControllerChanged);
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Burn YouTube Subtitle',
      debugShowCheckedModeBanner: false,
      theme: AppTheme.light(),
      darkTheme: AppTheme.dark(),
      themeMode: _themeMode,
      home: HomeScreen(controller: _controller),
    );
  }
}
