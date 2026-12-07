import 'package:flutter/material.dart';

import '../state/app_controller.dart';
import '../widgets/path_picker_field.dart';
import '../widgets/section_card.dart';

class ToolsView extends StatelessWidget {
  const ToolsView({super.key, required this.controller});

  final AppController controller;

  @override
  Widget build(BuildContext context) {
    final c = controller;

    return ListView(
      padding: const EdgeInsets.all(20),
      children: [
        Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 880),
            child: SectionCard(
              icon: Icons.biotech_outlined,
              title: 'Inspecionar Player do YouTube (Playwright)',
              subtitle:
                  'Captura estilos e comportamento reais do player para calibrar a renderização',
              child: LayoutBuilder(
                builder: (context, constraints) {
                  final wide = constraints.maxWidth >= 560;

                  return Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      if (wide)
                        Row(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Expanded(
                              flex: 3,
                              child: TextField(
                                controller: c.inspectUrlCtrl,
                                enabled: !c.running,
                                decoration: InputDecoration(
                                  labelText: 'URL do YouTube',
                                  hintText: 'https://www.youtube.com/watch?v=...',
                                  errorText: c.fieldError('inspectUrl'),
                                ),
                              ),
                            ),
                            const SizedBox(width: 12),
                            Expanded(
                              child: TextField(
                                controller: c.inspectLangCtrl,
                                enabled: !c.running,
                                decoration: InputDecoration(
                                  labelText: 'Idioma',
                                  hintText: 'pt-BR',
                                  errorText: c.fieldError('inspectLanguage'),
                                ),
                              ),
                            ),
                          ],
                        )
                      else ...[
                        TextField(
                          controller: c.inspectUrlCtrl,
                          enabled: !c.running,
                          decoration: InputDecoration(
                            labelText: 'URL do YouTube',
                            hintText: 'https://www.youtube.com/watch?v=...',
                            errorText: c.fieldError('inspectUrl'),
                          ),
                        ),
                        const SizedBox(height: 12),
                        TextField(
                          controller: c.inspectLangCtrl,
                          enabled: !c.running,
                          decoration: InputDecoration(
                            labelText: 'Idioma',
                            hintText: 'pt-BR',
                            errorText: c.fieldError('inspectLanguage'),
                          ),
                        ),
                      ],
                      const SizedBox(height: 12),
                      if (wide)
                        Row(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Expanded(
                              child: TextField(
                                controller: c.inspectStartCtrl,
                                enabled: !c.running,
                                decoration: const InputDecoration(
                                  labelText: 'Início (s ou HH:MM:SS)',
                                ),
                              ),
                            ),
                            const SizedBox(width: 12),
                            Expanded(
                              child: TextField(
                                controller: c.inspectDurationCtrl,
                                enabled: !c.running,
                                decoration: const InputDecoration(
                                  labelText: 'Duração (s)',
                                ),
                              ),
                            ),
                            const SizedBox(width: 12),
                            Expanded(
                              child: TextField(
                                controller: c.inspectViewportCtrl,
                                enabled: !c.running,
                                decoration: const InputDecoration(
                                  labelText: 'Viewport (ex: 1280x720)',
                                ),
                              ),
                            ),
                          ],
                        )
                      else ...[
                        TextField(
                          controller: c.inspectStartCtrl,
                          enabled: !c.running,
                          decoration: const InputDecoration(
                            labelText: 'Início (s ou HH:MM:SS)',
                          ),
                        ),
                        const SizedBox(height: 12),
                        TextField(
                          controller: c.inspectDurationCtrl,
                          enabled: !c.running,
                          decoration: const InputDecoration(
                            labelText: 'Duração (s)',
                          ),
                        ),
                        const SizedBox(height: 12),
                        TextField(
                          controller: c.inspectViewportCtrl,
                          enabled: !c.running,
                          decoration: const InputDecoration(
                            labelText: 'Viewport (ex: 1280x720)',
                          ),
                        ),
                      ],
                      const SizedBox(height: 12),
                      if (wide)
                        Row(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Expanded(
                              child: TextField(
                                controller: c.inspectChannelCtrl,
                                enabled: !c.running,
                                decoration: const InputDecoration(
                                  labelText: 'Browser channel (opcional)',
                                  hintText: 'chrome, msedge...',
                                ),
                              ),
                            ),
                            const SizedBox(width: 12),
                            Expanded(
                              flex: 2,
                              child: PathPickerField(
                                controller: c.inspectOutputCtrl,
                                label: 'Arquivo JSON de saída (opcional)',
                                allowedExtensions: const ['json'],
                                enabled: !c.running,
                              ),
                            ),
                          ],
                        )
                      else ...[
                        TextField(
                          controller: c.inspectChannelCtrl,
                          enabled: !c.running,
                          decoration: const InputDecoration(
                            labelText: 'Browser channel (opcional)',
                            hintText: 'chrome, msedge...',
                          ),
                        ),
                        const SizedBox(height: 12),
                        PathPickerField(
                          controller: c.inspectOutputCtrl,
                          label: 'Arquivo JSON de saída (opcional)',
                          allowedExtensions: const ['json'],
                          enabled: !c.running,
                        ),
                      ],
                      const SizedBox(height: 12),
                      PathPickerField(
                        controller: c.inspectScreenshotsCtrl,
                        label: 'Pasta para screenshots (opcional)',
                        isDirectory: true,
                        enabled: !c.running,
                      ),
                      const SizedBox(height: 10),
                      Wrap(
                        spacing: 12,
                        runSpacing: 8,
                        alignment: WrapAlignment.spaceBetween,
                        crossAxisAlignment: WrapCrossAlignment.center,
                        children: [
                          SizedBox(
                            width: 220,
                            child: CheckboxListTile(
                              contentPadding: EdgeInsets.zero,
                              title: const Text('Modo headless'),
                              value: c.inspectHeadless,
                              onChanged: c.running
                                  ? null
                                  : (v) => c.setInspectHeadless(v ?? true),
                            ),
                          ),
                          FilledButton.icon(
                            onPressed: c.running ? null : c.startInspect,
                            icon: const Icon(Icons.search),
                            label: const Text('Executar Inspect'),
                          ),
                        ],
                      ),
                    ],
                  );
                },
              ),
            ),
          ),
        ),
      ],
    );
  }
}
