import 'package:flutter/material.dart';

import '../services/backend_runner.dart';
import '../services/ffmpeg_manager.dart';
import '../state/app_controller.dart';
import '../widgets/path_picker_field.dart';
import '../widgets/section_card.dart';

class EnvironmentView extends StatelessWidget {
  const EnvironmentView({super.key, required this.controller});

  final AppController controller;

  @override
  Widget build(BuildContext context) {
    final c = controller;
    final theme = Theme.of(context);

    return ListView(
      padding: const EdgeInsets.all(20),
      children: [
        Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 880),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                SectionCard(
                  icon: Icons.movie_filter_outlined,
                  title: 'FFmpeg e FFprobe',
                  trailing: _StatusBadge(
                    ok: c.ffmpegStatus.isAvailable,
                    label: c.checkingEnv ? 'Verificando...' : c.ffmpegStatus.label,
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        c.ffmpegStatus.isAvailable
                            ? 'Status: ${c.ffmpegStatus.label}${c.ffmpegStatus.binDir != null ? ' (${c.ffmpegStatus.binDir})' : ''}'
                            : 'FFmpeg não encontrado no sistema. Você pode baixar uma cópia local automática.',
                        style: theme.textTheme.bodyMedium?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant,
                        ),
                      ),
                      const SizedBox(height: 12),
                      Wrap(
                        spacing: 12,
                        runSpacing: 8,
                        children: [
                          FilledButton.tonalIcon(
                            onPressed: c.running ? null : c.downloadFfmpeg,
                            icon: const Icon(Icons.download),
                            label: Text(
                              c.ffmpegStatus.source == FfmpegSource.managedLocal
                                  ? 'Reinstalar FFmpeg local'
                                  : 'Baixar FFmpeg automaticamente',
                            ),
                          ),
                          if (c.ffmpegStatus.binDir != null)
                            OutlinedButton.icon(
                              onPressed: () =>
                                  BackendRunner.openFolder(c.ffmpegStatus.binDir!),
                              icon: const Icon(Icons.folder_open),
                              label: const Text('Abrir pasta'),
                            ),
                        ],
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 12),
                SectionCard(
                  icon: Icons.vpn_key_outlined,
                  title: 'Provedor PO Token (setup-pot)',
                  subtitle:
                      'Ajuda o yt-dlp a baixar vídeos do YouTube sem bloqueios de cliente',
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      PathPickerField(
                        controller: c.setupPotDirCtrl,
                        label: 'Diretório alternativo (opcional)',
                        isDirectory: true,
                        enabled: !c.running,
                      ),
                      const SizedBox(height: 12),
                      FilledButton.tonalIcon(
                        onPressed: c.running ? null : c.startSetupPot,
                        icon: const Icon(Icons.download_for_offline_outlined),
                        label: const Text('Instalar / Atualizar PO Token'),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 12),
                SectionCard(
                  icon: Icons.terminal_outlined,
                  title: 'Executável Backend',
                  trailing: _StatusBadge(
                    ok: c.backend != null,
                    label: c.checkingEnv
                        ? 'Verificando...'
                        : (c.backend != null ? 'Backend OK' : 'Backend ausente'),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        c.backend != null
                            ? 'Em uso: ${c.backend!.displayLabel}'
                            : 'Nenhum binário portátil ou .venv detectado automaticamente.',
                        style: theme.textTheme.bodyMedium?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant,
                        ),
                      ),
                      const SizedBox(height: 12),
                      PathPickerField(
                        controller: c.customBackendCtrl,
                        label: 'Executável portátil customizado (Nuitka)',
                        allowedExtensions: const ['exe'],
                        enabled: !c.running,
                      ),
                      const SizedBox(height: 12),
                      Wrap(
                        spacing: 12,
                        runSpacing: 8,
                        children: [
                          OutlinedButton.icon(
                            onPressed: c.running ? null : c.refreshEnvironment,
                            icon: const Icon(Icons.check),
                            label: const Text('Aplicar'),
                          ),
                          OutlinedButton.icon(
                            onPressed: c.running ? null : c.refreshEnvironment,
                            icon: const Icon(Icons.refresh),
                            label: const Text('Reverificar ambiente'),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}

class _StatusBadge extends StatelessWidget {
  const _StatusBadge({required this.ok, required this.label});

  final bool ok;
  final String label;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      decoration: BoxDecoration(
        color: ok
            ? Colors.green.withValues(alpha: 0.14)
            : theme.colorScheme.errorContainer,
        borderRadius: BorderRadius.circular(20),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(
            ok ? Icons.check_circle : Icons.warning_amber_rounded,
            size: 16,
            color: ok ? Colors.green : theme.colorScheme.onErrorContainer,
          ),
          const SizedBox(width: 6),
          Text(
            label,
            style: theme.textTheme.labelMedium?.copyWith(
              color: ok ? null : theme.colorScheme.onErrorContainer,
            ),
          ),
        ],
      ),
    );
  }
}
