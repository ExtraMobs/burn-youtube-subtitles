import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../models/burn_config.dart';
import '../state/app_controller.dart';
import '../widgets/color_picker_field.dart';
import '../widgets/font_picker_field.dart';
import '../widgets/path_picker_field.dart';
import '../widgets/section_card.dart';
import '../widgets/subtitle_preview_card.dart';

class BurnView extends StatelessWidget {
  const BurnView({super.key, required this.controller});

  final AppController controller;

  static const List<String> _languageShortcuts = ['pt-BR', 'en', 'es'];

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);

    return LayoutBuilder(
      builder: (context, constraints) {
        final isWide = constraints.maxWidth >= 1040;
        final formAvailableWidth = isWide
            ? (constraints.maxWidth - 361 - 40).clamp(0.0, 760.0)
            : (constraints.maxWidth - 32).clamp(0.0, 900.0);
        final wideFields = formAvailableWidth >= 560;
        final wideEncoding = formAvailableWidth >= 660;

        if (isWide) {
          return Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Expanded(
                child: SingleChildScrollView(
                  padding: const EdgeInsets.all(20),
                  child: Center(
                    child: ConstrainedBox(
                      constraints: const BoxConstraints(maxWidth: 760),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: _buildFormSections(
                          theme,
                          wideFields: wideFields,
                          wideEncoding: wideEncoding,
                        ),
                      ),
                    ),
                  ),
                ),
              ),
              const VerticalDivider(width: 1),
              SizedBox(
                width: 360,
                child: SingleChildScrollView(
                  padding: const EdgeInsets.all(20),
                  child: _buildSidePanel(theme),
                ),
              ),
            ],
          );
        }

        return SingleChildScrollView(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              ..._buildFormSections(
                theme,
                wideFields: wideFields,
                wideEncoding: wideEncoding,
              ),
              const SizedBox(height: 12),
              _buildSidePanel(theme),
            ],
          ),
        );
      },
    );
  }

  List<Widget> _buildFormSections(
    ThemeData theme, {
    required bool wideFields,
    required bool wideEncoding,
  }) {
    return [
      _buildSourceSection(theme, wideFields: wideFields),
      const SizedBox(height: 12),
      _buildStyleSection(theme, wideFields: wideFields),
      const SizedBox(height: 12),
      _buildTransitionsSection(theme, wideFields: wideFields),
      const SizedBox(height: 12),
      _buildOutputSection(wideFields: wideFields),
      const SizedBox(height: 12),
      _buildEncodingSection(theme, wideEncoding: wideEncoding),
      const SizedBox(height: 12),
      _buildDebugSection(wideFields: wideFields),
    ];
  }

  Widget _buildSourceSection(ThemeData theme, {required bool wideFields}) {
    final c = controller;
    return SectionCard(
      icon: Icons.video_library_outlined,
      title: 'Origem do Vídeo',
      trailing: SegmentedButton<InputSourceMode>(
        segments: const [
          ButtonSegment(
            value: InputSourceMode.youtubeUrl,
            icon: Icon(Icons.ondemand_video, size: 18),
            label: Text('YouTube URL'),
          ),
          ButtonSegment(
            value: InputSourceMode.localVideo,
            icon: Icon(Icons.video_file_outlined, size: 18),
            label: Text('Vídeo Local'),
          ),
        ],
        selected: {c.sourceMode},
        onSelectionChanged: c.running
            ? null
            : (selection) => c.setSourceMode(selection.first),
      ),
      child: c.sourceMode == InputSourceMode.youtubeUrl
          ? _buildYoutubeSourceFields(theme, wideFields: wideFields)
          : _buildLocalSourceFields(),
    );
  }

  Widget _buildYoutubeSourceFields(ThemeData theme, {required bool wideFields}) {
    final c = controller;
    final currentLang = c.languageCtrl.text.trim();

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        _ResponsivePair(
          sideBySide: wideFields,
          firstFlex: 3,
          secondFlex: 1,
          first: TextField(
            controller: c.youtubeUrlCtrl,
            enabled: !c.running,
            decoration: InputDecoration(
              labelText: 'URL do YouTube',
              hintText: 'https://www.youtube.com/watch?v=...',
              errorText: c.fieldError('youtubeUrl'),
            ),
          ),
          second: TextField(
            controller: c.languageCtrl,
            enabled: !c.running,
            decoration: InputDecoration(
              labelText: 'Idioma',
              hintText: 'pt-BR',
              errorText: c.fieldError('language'),
            ),
          ),
        ),
        const SizedBox(height: 10),
        Wrap(
          spacing: 8,
          runSpacing: 6,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            Text(
              'Atalhos de idioma:',
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onSurfaceVariant,
              ),
            ),
            for (final code in _languageShortcuts)
              ChoiceChip(
                label: Text(code),
                visualDensity: VisualDensity.compact,
                selected: currentLang == code,
                onSelected: c.running ? null : (_) => c.setLanguage(code),
              ),
          ],
        ),
        const SizedBox(height: 6),
        CheckboxListTile(
          contentPadding: EdgeInsets.zero,
          title: const Text('Aceitar legenda automática se não houver oficial'),
          value: c.allowAutoCaptions,
          onChanged: c.running
              ? null
              : (v) => c.setAllowAutoCaptions(v ?? false),
        ),
        ExpansionTile(
          tilePadding: EdgeInsets.zero,
          title: const Text('Opções de download e autenticação (opcional)'),
          children: [
            const SizedBox(height: 8),
            PathPickerField(
              controller: c.downloadDirCtrl,
              label: 'Preservar download em',
              helperText: 'Opcional — mantém vídeo e legenda baixados na pasta escolhida',
              isDirectory: true,
              enabled: !c.running,
            ),
            const SizedBox(height: 12),
            _ResponsivePair(
              sideBySide: wideFields,
              first: PathPickerField(
                controller: c.cookiesCtrl,
                label: 'Arquivo de cookies (.txt)',
                allowedExtensions: const ['txt'],
                enabled: !c.running,
              ),
              second: TextField(
                controller: c.cookiesBrowserCtrl,
                enabled: !c.running,
                decoration: const InputDecoration(
                  labelText: 'Cookies do navegador',
                  hintText: 'chrome, firefox, edge...',
                ),
              ),
            ),
            const SizedBox(height: 12),
            PathPickerField(
              controller: c.potDirCtrl,
              label: 'Diretório do provedor PO Token',
              isDirectory: true,
              enabled: !c.running,
            ),
            const SizedBox(height: 8),
          ],
        ),
      ],
    );
  }

  Widget _buildLocalSourceFields() {
    final c = controller;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        PathPickerField(
          controller: c.videoFileCtrl,
          label: 'Arquivo de vídeo',
          allowedExtensions: const ['mp4', 'mkv', 'mov', 'webm', 'avi'],
          enabled: !c.running,
          errorText: c.fieldError('videoFile'),
        ),
        const SizedBox(height: 12),
        PathPickerField(
          controller: c.captionsFileCtrl,
          label: 'Arquivo de legenda (.vtt ou .json3)',
          allowedExtensions: const ['vtt', 'webvtt', 'json3', 'json'],
          enabled: !c.running,
          errorText: c.fieldError('captionsFile'),
        ),
        const SizedBox(height: 12),
        PathPickerField(
          controller: c.captionStylesCtrl,
          label: 'Sidecar JSON3 de estilos (opcional)',
          allowedExtensions: const ['json3', 'json'],
          enabled: !c.running,
        ),
      ],
    );
  }

  Widget _buildStyleSection(ThemeData theme, {required bool wideFields}) {
    final c = controller;
    return SectionCard(
      icon: Icons.style_outlined,
      title: 'Estilo e Tratamento da Legenda',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          FontPickerField(
            controller: c.fontFileCtrl,
            enabled: !c.running,
            onFontNameChanged: c.setSelectedFontDisplayName,
          ),
          const SizedBox(height: 12),
          ColorPickerField(
            hexColor: c.preferredTextColor,
            enabled: !c.running,
            onChanged: c.setPreferredTextColor,
          ),
          const SizedBox(height: 6),
          CheckboxListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('Legenda em negrito'),
            subtitle: const Text('Usa Roboto Bold nativamente na fonte padrão'),
            value: c.bold,
            onChanged: c.running ? null : (v) => c.setBold(v ?? false),
          ),
          CheckboxListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('Prevenir duplicidade de legenda'),
            subtitle: const Text(
              'Remove linhas repetidas e mescla legendas idênticas contínuas ou sobrepostas',
            ),
            value: c.deduplicateLines,
            onChanged: c.running
                ? null
                : (v) => c.setDeduplicateLines(v ?? false),
          ),
          const SizedBox(height: 8),
          _ResponsivePair(
            sideBySide: wideFields,
            first: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Escala da legenda: ${c.scalePercent.toStringAsFixed(0)}%',
                  style: theme.textTheme.bodyMedium,
                ),
                Slider(
                  min: 25,
                  max: 250,
                  divisions: 45,
                  value: c.scalePercent,
                  onChanged: c.running ? null : c.setScalePercent,
                ),
              ],
            ),
            second: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Transparência do fundo: ${c.transparencyPercent.toStringAsFixed(0)}% (100 = invisível)',
                  style: theme.textTheme.bodyMedium,
                ),
                Slider(
                  min: 0,
                  max: 100,
                  divisions: 20,
                  value: c.transparencyPercent,
                  onChanged: c.running ? null : c.setTransparencyPercent,
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildTransitionsSection(
    ThemeData theme, {
    required bool wideFields,
  }) {
    final c = controller;
    final controlsEnabled = c.transitionEnabled && !c.running;
    final signedIntegerFormatter = FilteringTextInputFormatter.allow(
      RegExp(r'^-?\d*$'),
    );

    return CollapsibleSectionCard(
      icon: Icons.animation_outlined,
      title: 'Efeitos de Transição',
      summary: c.transitionSummary,
      initiallyExpanded: false,
      hasActiveConfig: c.hasActiveTransition,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('Ativar efeitos de transição'),
            subtitle: const Text(
              'Por padrão fica desativado para preservar transições originais da faixa',
            ),
            value: c.transitionEnabled,
            onChanged: c.running ? null : c.setTransitionEnabled,
          ),
          const SizedBox(height: 4),
          CheckboxListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('Fade (esmaecer entrada e saída)'),
            value: c.transitionFade,
            onChanged: controlsEnabled
                ? (v) => c.setTransitionFade(v ?? true)
                : null,
          ),
          const SizedBox(height: 8),
          Text(
            'Movimento em pixels (X horizontal · Y vertical)',
            style: theme.textTheme.bodyMedium?.copyWith(
              fontWeight: FontWeight.w500,
              color: controlsEnabled
                  ? null
                  : theme.colorScheme.onSurfaceVariant,
            ),
          ),
          const SizedBox(height: 8),
          _ResponsivePair(
            sideBySide: wideFields,
            first: TextField(
              controller: c.transitionMoveXCtrl,
              enabled: controlsEnabled,
              keyboardType: const TextInputType.numberWithOptions(signed: true),
              inputFormatters: [signedIntegerFormatter],
              decoration: const InputDecoration(
                labelText: 'Horizontal (px)',
                hintText: '0',
                suffixText: 'px',
                helperText: 'Negativo = esquerda · Positivo = direita',
              ),
            ),
            second: TextField(
              controller: c.transitionMoveYCtrl,
              enabled: controlsEnabled,
              keyboardType: const TextInputType.numberWithOptions(signed: true),
              inputFormatters: [signedIntegerFormatter],
              decoration: const InputDecoration(
                labelText: 'Vertical (px)',
                hintText: '0',
                suffixText: 'px',
                helperText: 'Negativo = cima · Positivo = baixo',
              ),
            ),
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            runSpacing: 6,
            children: [
              ActionChip(
                label: const Text('↑ -40px'),
                onPressed: controlsEnabled
                    ? () => c.setTransitionMove(y: -40)
                    : null,
              ),
              ActionChip(
                label: const Text('↓ +40px'),
                onPressed: controlsEnabled
                    ? () => c.setTransitionMove(y: 40)
                    : null,
              ),
              ActionChip(
                label: const Text('← -40px'),
                onPressed: controlsEnabled
                    ? () => c.setTransitionMove(x: -40)
                    : null,
              ),
              ActionChip(
                label: const Text('→ +40px'),
                onPressed: controlsEnabled
                    ? () => c.setTransitionMove(x: 40)
                    : null,
              ),
              ActionChip(
                label: const Text('Zerar'),
                onPressed: controlsEnabled
                    ? () => c.setTransitionMove(x: 0, y: 0)
                    : null,
              ),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            c.transitionMotionDescription,
            style: theme.textTheme.bodySmall?.copyWith(
              color: theme.colorScheme.onSurfaceVariant,
            ),
          ),
          const SizedBox(height: 12),
          _ResponsivePair(
            sideBySide: wideFields,
            first: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Entrada (in): ${c.transitionInDuration.toStringAsFixed(2)}s',
                  style: theme.textTheme.bodyMedium,
                ),
                Slider(
                  min: 0.0,
                  max: 1.50,
                  divisions: 30,
                  value: c.transitionInDuration.clamp(0.0, 1.50),
                  onChanged: controlsEnabled ? c.setTransitionInDuration : null,
                ),
              ],
            ),
            second: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Saída (out): ${c.transitionOutDuration.toStringAsFixed(2)}s',
                  style: theme.textTheme.bodyMedium,
                ),
                Slider(
                  min: 0.0,
                  max: 1.50,
                  divisions: 30,
                  value: c.transitionOutDuration.clamp(0.0, 1.50),
                  onChanged:
                      controlsEnabled ? c.setTransitionOutDuration : null,
                ),
              ],
            ),
          ),
          const SizedBox(height: 8),
          DropdownButtonFormField<String>(
            initialValue: c.transitionOverlapMode,
            isExpanded: true,
            decoration: const InputDecoration(
              labelText: 'Tipo de sobreposição',
            ),
            items: const [
              DropdownMenuItem(
                value: 'sequential',
                child: Text('Sequencial (padrão — espera terminar)'),
              ),
              DropdownMenuItem(
                value: 'sync',
                child: Text('Encaixado (saída e entrada ao mesmo tempo)'),
              ),
              DropdownMenuItem(
                value: 'overlap',
                child: Text('Sobrepor na sequência (livre)'),
              ),
            ],
            onChanged: controlsEnabled
                ? (v) => c.setTransitionOverlapMode(v ?? 'sequential')
                : null,
          ),
          const SizedBox(height: 6),
          Text(
            c.transitionOverlapDescription,
            style: theme.textTheme.bodySmall?.copyWith(
              color: theme.colorScheme.onSurfaceVariant,
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildOutputSection({required bool wideFields}) {
    final c = controller;
    return SectionCard(
      icon: Icons.save_alt_outlined,
      title: 'Saída',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          _ResponsivePair(
            sideBySide: wideFields,
            firstFlex: 2,
            secondFlex: 1,
            first: PathPickerField(
              controller: c.outputDirCtrl,
              label: 'Pasta de saída (opcional)',
              isDirectory: true,
              enabled: !c.running,
            ),
            second: TextField(
              controller: c.outputNameCtrl,
              enabled: !c.running,
              decoration: const InputDecoration(
                labelText: 'Nome do arquivo (opcional)',
                hintText: 'Sem extensão',
              ),
            ),
          ),
          const SizedBox(height: 6),
          CheckboxListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('Sobrescrever se já existir'),
            value: c.overwrite,
            onChanged: c.running ? null : (v) => c.setOverwrite(v ?? false),
          ),
        ],
      ),
    );
  }

  Widget _buildEncodingSection(ThemeData theme, {required bool wideEncoding}) {
    final c = controller;
    final hasCustom =
        c.alphaOnly || c.hwaccel != 'auto' || c.preset != 'medium' || c.crf != 18;

    final accelField = DropdownButtonFormField<String>(
      initialValue: c.hwaccel,
      isExpanded: true,
      decoration: const InputDecoration(labelText: 'Aceleração (hwaccel)'),
      items: const [
        DropdownMenuItem(value: 'auto', child: Text('auto (detectar)')),
        DropdownMenuItem(value: 'nvenc', child: Text('nvenc (NVIDIA)')),
        DropdownMenuItem(value: 'qsv', child: Text('qsv (Intel)')),
        DropdownMenuItem(value: 'amf', child: Text('amf (AMD)')),
        DropdownMenuItem(value: 'none', child: Text('none (libx264 CPU)')),
      ],
      onChanged: (c.running || c.alphaOnly)
          ? null
          : (v) => c.setHwaccel(v ?? 'auto'),
    );

    final presetField = DropdownButtonFormField<String>(
      initialValue: c.preset,
      isExpanded: true,
      decoration: const InputDecoration(labelText: 'Preset'),
      items: const [
        DropdownMenuItem(value: 'ultrafast', child: Text('ultrafast')),
        DropdownMenuItem(value: 'veryfast', child: Text('veryfast')),
        DropdownMenuItem(value: 'fast', child: Text('fast')),
        DropdownMenuItem(value: 'medium', child: Text('medium')),
        DropdownMenuItem(value: 'slow', child: Text('slow')),
        DropdownMenuItem(value: 'veryslow', child: Text('veryslow')),
      ],
      onChanged: (c.running || c.alphaOnly)
          ? null
          : (v) => c.setPreset(v ?? 'medium'),
    );

    final crfSlider = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text('Qualidade CRF: ${c.crf}'),
        Slider(
          min: 0,
          max: 51,
          divisions: 51,
          value: c.crf.toDouble(),
          onChanged: (c.running || c.alphaOnly)
              ? null
              : (v) => c.setCrf(v.round()),
        ),
        Text(
          'Menor = maior qualidade e arquivo maior',
          style: theme.textTheme.bodySmall?.copyWith(
            color: theme.colorScheme.onSurfaceVariant,
          ),
        ),
      ],
    );

    return CollapsibleSectionCard(
      icon: Icons.tune_outlined,
      title: 'Codificação e Vídeo',
      summary: c.encodingSummary,
      initiallyExpanded: false,
      hasActiveConfig: hasCustom,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          CheckboxListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('Somente legenda com Alpha (.mkv FFV1)'),
            subtitle: const Text(
              'Exporta apenas a camada transparente de legenda (desativa codec H.264/GPU)',
            ),
            value: c.alphaOnly,
            onChanged: c.running ? null : (v) => c.setAlphaOnly(v ?? false),
          ),
          const SizedBox(height: 12),
          if (wideEncoding)
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(child: accelField),
                const SizedBox(width: 12),
                Expanded(child: presetField),
                const SizedBox(width: 12),
                Expanded(child: crfSlider),
              ],
            )
          else ...[
            accelField,
            const SizedBox(height: 12),
            presetField,
            const SizedBox(height: 12),
            crfSlider,
          ],
        ],
      ),
    );
  }

  Widget _buildDebugSection({required bool wideFields}) {
    final c = controller;
    final hasActive = c.debugSummary != 'Desativado';

    return CollapsibleSectionCard(
      icon: Icons.bug_report_outlined,
      title: 'Diagnóstico e Debug de Frames',
      summary: c.debugSummary,
      expanded: c.debugSectionExpanded,
      onExpansionChanged: c.setDebugSectionExpanded,
      hasActiveConfig: hasActive,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          PathPickerField(
            controller: c.styleDiagnosticCtrl,
            label: 'JSON de estilo (diagnóstico)',
            allowedExtensions: const ['json'],
            enabled: !c.running,
          ),
          const SizedBox(height: 12),
          _ResponsivePair(
            sideBySide: wideFields,
            firstFlex: 1,
            secondFlex: 2,
            first: TextField(
              controller: c.debugTimeCtrl,
              enabled: !c.running,
              decoration: InputDecoration(
                labelText: 'Tempo de debug',
                hintText: 'Ex.: 47.4 ou 00:01:12.500',
                errorText: c.fieldError('debugTime'),
              ),
            ),
            second: PathPickerField(
              controller: c.debugDirCtrl,
              label: 'Pasta de debug',
              isDirectory: true,
              enabled: !c.running,
            ),
          ),
          const SizedBox(height: 6),
          CheckboxListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('Somente gerar frames de debug'),
            value: c.debugOnly,
            onChanged: c.running ? null : (v) => c.setDebugOnly(v ?? false),
          ),
        ],
      ),
    );
  }

  Widget _buildSidePanel(ThemeData theme) {
    final c = controller;
    final sourceLabel = c.sourceMode == InputSourceMode.youtubeUrl
        ? 'YouTube (${c.languageCtrl.text.trim().isEmpty ? 'pt-BR' : c.languageCtrl.text.trim()})'
        : 'Vídeo local';

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        SubtitlePreviewCard(
          fontPath: c.fontFileCtrl.text,
          fontDisplayName: c.selectedFontDisplayName,
          preferredTextColor: c.preferredTextColor,
          bold: c.bold,
          scalePercent: c.scalePercent,
          transparencyPercent: c.transparencyPercent,
          transitionEnabled: c.transitionEnabled,
          transitionFade: c.transitionFade,
          transitionMoveX: c.transitionMoveX,
          transitionMoveY: c.transitionMoveY,
          transitionInDuration: c.transitionInDuration,
          transitionOutDuration: c.transitionOutDuration,
          transitionOverlapMode: c.transitionOverlapMode,
        ),
        const SizedBox(height: 12),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(
                  'Resumo da exportação',
                  style: theme.textTheme.titleSmall?.copyWith(
                    fontWeight: FontWeight.w600,
                  ),
                ),
                const SizedBox(height: 10),
                _SummaryRow(label: 'Origem', value: sourceLabel),
                const SizedBox(height: 6),
                _SummaryRow(label: 'Transição', value: c.transitionSummary),
                const SizedBox(height: 6),
                _SummaryRow(label: 'Codificação', value: c.encodingSummary),
                const SizedBox(height: 6),
                _SummaryRow(
                  label: 'Deduplicação',
                  value: c.deduplicateLines ? 'Ativa' : 'Desativada',
                ),
                const SizedBox(height: 6),
                _SummaryRow(
                  label: 'Sobrescrever',
                  value: c.overwrite ? 'Sim' : 'Não',
                ),
                if (!c.checkingEnv && !c.isEnvironmentReady) ...[
                  const SizedBox(height: 12),
                  Container(
                    padding: const EdgeInsets.all(10),
                    decoration: BoxDecoration(
                      color: theme.colorScheme.secondaryContainer,
                      borderRadius: BorderRadius.circular(8),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'Dependências pendentes para renderizar.',
                          style: theme.textTheme.bodySmall?.copyWith(
                            color: theme.colorScheme.onSecondaryContainer,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                        const SizedBox(height: 4),
                        TextButton(
                          onPressed: () => c.setSection(AppSection.environment),
                          style: TextButton.styleFrom(
                            padding: EdgeInsets.zero,
                            minimumSize: const Size(0, 28),
                            tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                          ),
                          child: const Text('Configurar em Ambiente'),
                        ),
                      ],
                    ),
                  ),
                ],
                const SizedBox(height: 14),
                SizedBox(
                  height: 46,
                  child: c.running
                      ? FilledButton.icon(
                          style: FilledButton.styleFrom(
                            backgroundColor: theme.colorScheme.error,
                            foregroundColor: theme.colorScheme.onError,
                          ),
                          onPressed: c.cancelRunning,
                          icon: const Icon(Icons.stop),
                          label: const Text('Cancelar'),
                        )
                      : FilledButton.icon(
                          onPressed: c.startBurn,
                          icon: const Icon(Icons.movie_creation_outlined),
                          label: const Text('Gerar Vídeo Legendado'),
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

class _ResponsivePair extends StatelessWidget {
  const _ResponsivePair({
    required this.sideBySide,
    required this.first,
    required this.second,
    this.firstFlex = 1,
    this.secondFlex = 1,
  });

  final bool sideBySide;
  final Widget first;
  final Widget second;
  final int firstFlex;
  final int secondFlex;

  @override
  Widget build(BuildContext context) {
    if (sideBySide) {
      return Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Expanded(flex: firstFlex, child: first),
          const SizedBox(width: 12),
          Expanded(flex: secondFlex, child: second),
        ],
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        first,
        const SizedBox(height: 12),
        second,
      ],
    );
  }
}

class _SummaryRow extends StatelessWidget {
  const _SummaryRow({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SizedBox(
          width: 96,
          child: Text(
            label,
            style: theme.textTheme.bodySmall?.copyWith(
              color: theme.colorScheme.onSurfaceVariant,
            ),
          ),
        ),
        Expanded(
          child: Text(
            value,
            style: theme.textTheme.bodySmall?.copyWith(
              fontWeight: FontWeight.w500,
            ),
          ),
        ),
      ],
    );
  }
}
