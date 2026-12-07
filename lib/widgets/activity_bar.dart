import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../services/backend_runner.dart';
import '../state/app_controller.dart';

class ActivityBar extends StatefulWidget {
  const ActivityBar({super.key, required this.controller});

  final AppController controller;

  @override
  State<ActivityBar> createState() => _ActivityBarState();
}

class _ActivityBarState extends State<ActivityBar> {
  final ScrollController _logScrollCtrl = ScrollController();
  int _lastLogCount = 0;

  @override
  void initState() {
    super.initState();
    widget.controller.addListener(_handleControllerChange);
  }

  @override
  void didUpdateWidget(covariant ActivityBar oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.controller != widget.controller) {
      oldWidget.controller.removeListener(_handleControllerChange);
      widget.controller.addListener(_handleControllerChange);
    }
  }

  @override
  void dispose() {
    widget.controller.removeListener(_handleControllerChange);
    _logScrollCtrl.dispose();
    super.dispose();
  }

  void _handleControllerChange() {
    final logsLength = widget.controller.logs.length;
    if (logsLength != _lastLogCount) {
      _lastLogCount = logsLength;
      if (widget.controller.logsExpanded) {
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (_logScrollCtrl.hasClients) {
            _logScrollCtrl.jumpTo(_logScrollCtrl.position.maxScrollExtent);
          }
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.controller;
    final theme = Theme.of(context);
    final isDone = !c.running && c.progressPercent == 1.0 && c.errorMessage == null;

    return Material(
      color: theme.colorScheme.surfaceContainerLow,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const Divider(height: 1),
          if (c.errorMessage != null)
            Container(
              color: theme.colorScheme.errorContainer,
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
              child: Row(
                children: [
                  Icon(
                    Icons.error_outline,
                    size: 18,
                    color: theme.colorScheme.onErrorContainer,
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: SelectableText(
                      c.errorMessage!,
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: theme.colorScheme.onErrorContainer,
                      ),
                    ),
                  ),
                  IconButton(
                    tooltip: 'Fechar aviso',
                    icon: Icon(
                      Icons.close,
                      size: 18,
                      color: theme.colorScheme.onErrorContainer,
                    ),
                    onPressed: c.dismissError,
                  ),
                ],
              ),
            ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
            child: LayoutBuilder(
              builder: (context, constraints) {
                final progressWidget = Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Row(
                      children: [
                        if (c.running)
                          const Padding(
                            padding: EdgeInsets.only(right: 8),
                            child: SizedBox(
                              width: 14,
                              height: 14,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            ),
                          )
                        else if (isDone)
                          const Padding(
                            padding: EdgeInsets.only(right: 8),
                            child: Icon(
                              Icons.check_circle_outline,
                              size: 16,
                              color: Colors.green,
                            ),
                          ),
                        Expanded(
                          child: Text(
                            c.stageText,
                            style: theme.textTheme.bodyMedium?.copyWith(
                              fontWeight: FontWeight.w500,
                            ),
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                        if (c.frameStats.isNotEmpty) ...[
                          const SizedBox(width: 8),
                          Text(
                            c.frameStats,
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: theme.colorScheme.onSurfaceVariant,
                            ),
                          ),
                        ],
                      ],
                    ),
                    const SizedBox(height: 6),
                    ClipRRect(
                      borderRadius: BorderRadius.circular(4),
                      child: LinearProgressIndicator(
                        minHeight: 4,
                        value: c.running ? c.progressPercent : (c.progressPercent ?? 0.0),
                      ),
                    ),
                  ],
                );

                final actions = Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    if (c.outputPath != null && !c.running)
                      OutlinedButton.icon(
                        onPressed: () => BackendRunner.openFolder(c.outputPath!),
                        icon: const Icon(Icons.folder_open, size: 18),
                        label: const Text('Abrir pasta'),
                      ),
                    if (c.running)
                      FilledButton.icon(
                        style: FilledButton.styleFrom(
                          backgroundColor: theme.colorScheme.error,
                          foregroundColor: theme.colorScheme.onError,
                        ),
                        onPressed: c.cancelRunning,
                        icon: const Icon(Icons.stop, size: 18),
                        label: const Text('Cancelar'),
                      ),
                    OutlinedButton.icon(
                      onPressed: c.toggleLogsExpanded,
                      icon: Icon(
                        c.logsExpanded ? Icons.expand_more : Icons.terminal,
                        size: 18,
                      ),
                      label: Text('Logs (${c.logs.length})'),
                    ),
                  ],
                );

                if (constraints.maxWidth >= 680) {
                  return Row(
                    children: [
                      Expanded(child: progressWidget),
                      const SizedBox(width: 16),
                      actions,
                    ],
                  );
                }

                return Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    progressWidget,
                    const SizedBox(height: 8),
                    actions,
                  ],
                );
              },
            ),
          ),
          if (c.logsExpanded) ...[
            const Divider(height: 1),
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Wrap(
                    spacing: 12,
                    runSpacing: 4,
                    alignment: WrapAlignment.spaceBetween,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      Text(
                        'Console técnico',
                        style: theme.textTheme.labelLarge,
                      ),
                      Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          const Text('Verbose (-v)'),
                          const SizedBox(width: 4),
                          Switch(
                            value: c.verbose,
                            onChanged: c.running ? null : c.setVerbose,
                          ),
                          const SizedBox(width: 8),
                          IconButton(
                            tooltip: 'Copiar logs',
                            icon: const Icon(Icons.copy, size: 18),
                            onPressed: c.logs.isEmpty
                                ? null
                                : () {
                                    Clipboard.setData(
                                      ClipboardData(text: c.logs.join('\n')),
                                    );
                                    ScaffoldMessenger.of(context).showSnackBar(
                                      const SnackBar(
                                        content: Text('Logs copiados!'),
                                      ),
                                    );
                                  },
                          ),
                          IconButton(
                            tooltip: 'Limpar logs',
                            icon: const Icon(Icons.delete_outline, size: 18),
                            onPressed: c.logs.isEmpty ? null : c.clearLogs,
                          ),
                        ],
                      ),
                    ],
                  ),
                  const SizedBox(height: 6),
                  Container(
                    height: 160,
                    padding: const EdgeInsets.all(10),
                    decoration: BoxDecoration(
                      color: const Color(0xFF121417),
                      borderRadius: BorderRadius.circular(8),
                    ),
                    child: c.logs.isEmpty
                        ? const Center(
                            child: Text(
                              'Nenhum log registrado nesta sessão.',
                              style: TextStyle(color: Colors.white54, fontSize: 12),
                            ),
                          )
                        : Scrollbar(
                            controller: _logScrollCtrl,
                            thumbVisibility: true,
                            child: ListView.builder(
                              controller: _logScrollCtrl,
                              itemCount: c.logs.length,
                              itemBuilder: (_, index) => SelectableText(
                                c.logs[index],
                                style: const TextStyle(
                                  fontFamily: 'monospace',
                                  fontSize: 12,
                                  color: Colors.white70,
                                ),
                              ),
                            ),
                          ),
                  ),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }
}
