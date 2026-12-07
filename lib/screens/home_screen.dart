import 'package:flutter/material.dart';

import '../state/app_controller.dart';
import '../widgets/activity_bar.dart';
import 'burn_view.dart';
import 'environment_view.dart';
import 'tools_view.dart';

class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key, required this.controller});

  final AppController controller;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);

    return ListenableBuilder(
      listenable: controller,
      builder: (context, _) {
        final showEnvWarning =
            !controller.checkingEnv && !controller.isEnvironmentReady;

        return Scaffold(
          appBar: AppBar(
            titleSpacing: 16,
            title: Row(
              children: [
                Icon(
                  Icons.closed_caption_outlined,
                  color: theme.colorScheme.primary,
                ),
                const SizedBox(width: 10),
                const Text('Burn YouTube Subtitle'),
              ],
            ),
            actions: [
              Text(
                _sectionTitle(controller.activeSection),
                style: theme.textTheme.labelLarge?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
              const SizedBox(width: 16),
            ],
          ),
          body: Column(
            children: [
              const Divider(height: 1),
              Expanded(
                child: Row(
                  children: [
                    NavigationRail(
                      selectedIndex: controller.activeSection.index,
                      onDestinationSelected: (index) =>
                          controller.setSection(AppSection.values[index]),
                      labelType: NavigationRailLabelType.all,
                      destinations: [
                        const NavigationRailDestination(
                          icon: Icon(Icons.subtitles_outlined),
                          selectedIcon: Icon(Icons.subtitles),
                          label: Text('Queimar'),
                        ),
                        const NavigationRailDestination(
                          icon: Icon(Icons.build_circle_outlined),
                          selectedIcon: Icon(Icons.build_circle),
                          label: Text('Ferramentas'),
                        ),
                        NavigationRailDestination(
                          icon: Badge(
                            isLabelVisible: showEnvWarning,
                            child: const Icon(Icons.settings_suggest_outlined),
                          ),
                          selectedIcon: Badge(
                            isLabelVisible: showEnvWarning,
                            child: const Icon(Icons.settings_suggest),
                          ),
                          label: const Text('Ambiente'),
                        ),
                      ],
                      trailing: Expanded(
                        child: Align(
                          alignment: Alignment.bottomCenter,
                          child: Padding(
                            padding: const EdgeInsets.only(bottom: 12),
                            child: Column(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                IconButton(
                                  tooltip: controller.themeModeLabel,
                                  onPressed: controller.cycleThemeMode,
                                  icon: Icon(controller.themeModeIcon),
                                ),
                                const SizedBox(height: 4),
                                IconButton(
                                  tooltip: 'Reverificar ambiente',
                                  onPressed: controller.running
                                      ? null
                                      : controller.refreshEnvironment,
                                  icon: const Icon(Icons.refresh),
                                ),
                              ],
                            ),
                          ),
                        ),
                      ),
                    ),
                    const VerticalDivider(width: 1),
                    Expanded(
                      child: Column(
                        children: [
                          if (showEnvWarning &&
                              controller.activeSection != AppSection.environment)
                            _EnvironmentWarningBanner(controller: controller),
                          Expanded(
                            child: switch (controller.activeSection) {
                              AppSection.burn => BurnView(controller: controller),
                              AppSection.tools => ToolsView(controller: controller),
                              AppSection.environment =>
                                EnvironmentView(controller: controller),
                            },
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
              ActivityBar(controller: controller),
            ],
          ),
        );
      },
    );
  }

  String _sectionTitle(AppSection section) => switch (section) {
        AppSection.burn => 'Queimar Legenda',
        AppSection.tools => 'Ferramentas',
        AppSection.environment => 'Ambiente',
      };
}

class _EnvironmentWarningBanner extends StatelessWidget {
  const _EnvironmentWarningBanner({required this.controller});

  final AppController controller;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final missingBackend = controller.backend == null;
    final missingFfmpeg = !controller.ffmpegStatus.isAvailable;

    final message = switch ((missingBackend, missingFfmpeg)) {
      (true, true) => 'Backend e FFmpeg não detectados neste ambiente.',
      (true, false) => 'Backend Python/Nuitka não encontrado.',
      (false, true) => 'FFmpeg não encontrado no sistema.',
      (false, false) => '',
    };

    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
      decoration: BoxDecoration(
        color: theme.colorScheme.secondaryContainer,
        border: Border(
          bottom: BorderSide(color: theme.colorScheme.outlineVariant),
        ),
      ),
      child: Wrap(
        spacing: 12,
        runSpacing: 6,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          Icon(
            Icons.warning_amber_rounded,
            size: 18,
            color: theme.colorScheme.onSecondaryContainer,
          ),
          Text(
            message,
            style: theme.textTheme.bodySmall?.copyWith(
              color: theme.colorScheme.onSecondaryContainer,
              fontWeight: FontWeight.w500,
            ),
          ),
          if (!missingBackend && missingFfmpeg)
            FilledButton.tonalIcon(
              onPressed: controller.running ? null : controller.downloadFfmpeg,
              icon: const Icon(Icons.download, size: 16),
              label: const Text('Baixar FFmpeg'),
            ),
          OutlinedButton(
            onPressed: () => controller.setSection(AppSection.environment),
            child: const Text('Abrir Ambiente'),
          ),
        ],
      ),
    );
  }
}
