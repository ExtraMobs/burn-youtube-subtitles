import 'package:file_selector/file_selector.dart';
import 'package:flutter/material.dart';

import '../services/system_fonts.dart';

class FontPickerField extends StatefulWidget {
  const FontPickerField({
    super.key,
    required this.controller,
    this.enabled = true,
    this.fontLoader = SystemFonts.listInstalledFonts,
    this.onFontNameChanged,
  });

  final TextEditingController controller;
  final bool enabled;
  final Future<List<SystemFont>> Function({bool forceRefresh}) fontLoader;
  final ValueChanged<String?>? onFontNameChanged;

  @override
  State<FontPickerField> createState() => _FontPickerFieldState();
}

class _FontPickerFieldState extends State<FontPickerField> {
  String? _selectedFontName;
  String? _selectedFontPath;

  void _clearSelection() {
    widget.controller.clear();
    setState(() {
      _selectedFontName = null;
      _selectedFontPath = null;
    });
    widget.onFontNameChanged?.call(null);
  }

  Future<void> _openSystemFontsDialog() async {
    if (!widget.enabled) return;

    final result = await showDialog<_FontPickerResult>(
      context: context,
      builder: (_) => _SystemFontPickerDialog(
        currentPath: widget.controller.text,
        fontLoader: widget.fontLoader,
      ),
    );
    if (!mounted || result == null) return;

    final chosen = result.font;
    if (chosen == null) {
      _clearSelection();
      return;
    }

    widget.controller.text = chosen.path;
    setState(() {
      _selectedFontName = chosen.name;
      _selectedFontPath = chosen.path;
    });
    widget.onFontNameChanged?.call(chosen.name);
  }

  Future<void> _pickFontFile() async {
    if (!widget.enabled) return;

    const typeGroups = <XTypeGroup>[
      XTypeGroup(
        label: 'Fontes (.ttf / .otf)',
        extensions: ['ttf', 'otf'],
      ),
    ];

    final file = await openFile(
      acceptedTypeGroups: typeGroups,
      confirmButtonText: 'Selecionar',
    );
    if (!mounted || file == null) return;

    widget.controller.text = file.path;
    setState(() {
      _selectedFontName = null;
      _selectedFontPath = null;
    });
    widget.onFontNameChanged?.call(null);
  }

  Widget _buildTextField() {
    return ValueListenableBuilder<TextEditingValue>(
      valueListenable: widget.controller,
      builder: (_, value, _) {
        final currentText = value.text.trim();
        final matchesSystemFont =
            _selectedFontName != null &&
            _selectedFontPath != null &&
            currentText == _selectedFontPath;

        return TextField(
          controller: widget.controller,
          enabled: widget.enabled,
          decoration: InputDecoration(
            labelText: 'Fonte da legenda (opcional)',
            hintText: 'Padrão (Roboto / famílias do YouTube)',
            helperText: matchesSystemFont
                ? 'Fonte do sistema: $_selectedFontName'
                : 'Vazio = padrão (Roboto / famílias autorais do YouTube)',
            border: const OutlineInputBorder(),
            isDense: true,
            suffixIcon: value.text.isEmpty || !widget.enabled
                ? const SizedBox.shrink()
                : IconButton(
                    tooltip: 'Usar fonte padrão',
                    icon: const Icon(Icons.clear, size: 18),
                    onPressed: _clearSelection,
                  ),
          ),
        );
      },
    );
  }

  Widget _buildSystemButton() {
    return SizedBox(
      height: 44,
      child: OutlinedButton.icon(
        onPressed: widget.enabled ? _openSystemFontsDialog : null,
        icon: const Icon(Icons.font_download_outlined, size: 18),
        label: const Text('Fontes do sistema'),
      ),
    );
  }

  Widget _buildFileButton() {
    return SizedBox(
      height: 44,
      child: OutlinedButton.icon(
        onPressed: widget.enabled ? _pickFontFile : null,
        icon: const Icon(Icons.attach_file, size: 18),
        label: const Text('Arquivo'),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) {
        if (constraints.maxWidth >= 520) {
          return Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(child: _buildTextField()),
              const SizedBox(width: 8),
              _buildSystemButton(),
              const SizedBox(width: 8),
              _buildFileButton(),
            ],
          );
        }

        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _buildTextField(),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                _buildSystemButton(),
                _buildFileButton(),
              ],
            ),
          ],
        );
      },
    );
  }
}

class _FontPickerResult {
  const _FontPickerResult(this.font);

  final SystemFont? font;
}

class _SystemFontPickerDialog extends StatefulWidget {
  const _SystemFontPickerDialog({
    required this.currentPath,
    required this.fontLoader,
  });

  final String currentPath;
  final Future<List<SystemFont>> Function({bool forceRefresh}) fontLoader;

  @override
  State<_SystemFontPickerDialog> createState() => _SystemFontPickerDialogState();
}

class _SystemFontPickerDialogState extends State<_SystemFontPickerDialog> {
  final _searchCtrl = TextEditingController();
  final _scrollCtrl = ScrollController();

  List<SystemFont> _fonts = const [];
  bool _loading = true;
  String? _errorMessage;
  String _query = '';

  @override
  void initState() {
    super.initState();
    _loadFonts(forceRefresh: false);
  }

  @override
  void dispose() {
    _searchCtrl.dispose();
    _scrollCtrl.dispose();
    super.dispose();
  }

  Future<void> _loadFonts({required bool forceRefresh}) async {
    setState(() {
      _loading = true;
      _errorMessage = null;
    });

    try {
      final loaded = await widget.fontLoader(forceRefresh: forceRefresh);
      if (!mounted) return;
      setState(() {
        _fonts = loaded;
        _loading = false;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _errorMessage = 'Não foi possível listar as fontes do sistema: $error';
      });
    }
  }

  List<SystemFont> _filteredFonts() {
    final trimmed = _query.trim().toLowerCase();
    if (trimmed.isEmpty) return _fonts;
    return _fonts
        .where(
          (font) =>
              font.name.toLowerCase().contains(trimmed) ||
              font.fileName.toLowerCase().contains(trimmed),
        )
        .toList();
  }

  @override
  Widget build(BuildContext context) {
    final filtered = _filteredFonts();
    final selectedKey = widget.currentPath.trim().isEmpty
        ? ''
        : SystemFonts.normalizePathKey(widget.currentPath);

    return AlertDialog(
      title: Row(
        children: [
          const Expanded(child: Text('Fontes instaladas no sistema')),
          IconButton(
            tooltip: 'Atualizar lista',
            onPressed: _loading ? null : () => _loadFonts(forceRefresh: true),
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      content: SizedBox(
        width: 560,
        height: 420,
        child: Column(
          children: [
            TextField(
              controller: _searchCtrl,
              autofocus: true,
              decoration: InputDecoration(
                prefixIcon: const Icon(Icons.search),
                hintText: 'Buscar fonte pelo nome ou arquivo...',
                border: const OutlineInputBorder(),
                isDense: true,
                suffixIcon: _query.isEmpty
                    ? null
                    : IconButton(
                        tooltip: 'Limpar busca',
                        icon: const Icon(Icons.clear, size: 18),
                        onPressed: () {
                          _searchCtrl.clear();
                          setState(() => _query = '');
                        },
                      ),
              ),
              onChanged: (value) => setState(() => _query = value),
            ),
            const SizedBox(height: 12),
            Expanded(
              child: _buildBody(filtered, selectedKey),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () =>
              Navigator.of(context).pop(const _FontPickerResult(null)),
          child: const Text('Usar fonte padrão'),
        ),
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Cancelar'),
        ),
      ],
    );
  }

  Widget _buildBody(List<SystemFont> filtered, String selectedKey) {
    if (_loading) {
      return const Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            CircularProgressIndicator(),
            SizedBox(height: 12),
            Text('Carregando fontes instaladas...'),
          ],
        ),
      );
    }

    if (_errorMessage != null) {
      return Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(_errorMessage!, textAlign: TextAlign.center),
            const SizedBox(height: 12),
            OutlinedButton.icon(
              onPressed: () => _loadFonts(forceRefresh: true),
              icon: const Icon(Icons.refresh, size: 18),
              label: const Text('Tentar novamente'),
            ),
          ],
        ),
      );
    }

    if (filtered.isEmpty) {
      return const Center(
        child: Text('Nenhuma fonte encontrada.'),
      );
    }

    return Scrollbar(
      controller: _scrollCtrl,
      thumbVisibility: true,
      child: ListView.builder(
        controller: _scrollCtrl,
        itemCount: filtered.length,
        itemBuilder: (context, index) {
          final font = filtered[index];
          final isSelected =
              selectedKey.isNotEmpty &&
              SystemFonts.normalizePathKey(font.path) == selectedKey;

          return ListTile(
            dense: true,
            selected: isSelected,
            title: Text(font.name),
            subtitle: Text(
              font.fileName,
              overflow: TextOverflow.ellipsis,
            ),
            trailing: isSelected ? const Icon(Icons.check, size: 18) : null,
            onTap: () => Navigator.of(context).pop(_FontPickerResult(font)),
          );
        },
      ),
    );
  }
}
