import 'package:file_selector/file_selector.dart';
import 'package:flutter/material.dart';

class PathPickerField extends StatelessWidget {
  const PathPickerField({
    super.key,
    required this.controller,
    required this.label,
    this.hint,
    this.helperText,
    this.isDirectory = false,
    this.allowedExtensions = const [],
    this.enabled = true,
    this.errorText,
  });

  final TextEditingController controller;
  final String label;
  final String? hint;
  final String? helperText;
  final bool isDirectory;
  final List<String> allowedExtensions;
  final bool enabled;
  final String? errorText;

  Future<void> _pickPath(BuildContext context) async {
    if (!enabled) return;

    if (isDirectory) {
      final dir = await getDirectoryPath(confirmButtonText: 'Selecionar pasta');
      if (dir != null) {
        controller.text = dir;
      }
      return;
    }

    final typeGroups = allowedExtensions.isEmpty
        ? const <XTypeGroup>[]
        : <XTypeGroup>[
            XTypeGroup(
              label: label,
              extensions: allowedExtensions,
            ),
          ];

    final file = await openFile(
      acceptedTypeGroups: typeGroups,
      confirmButtonText: 'Selecionar',
    );
    if (file != null) {
      controller.text = file.path;
    }
  }

  @override
  Widget build(BuildContext context) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Expanded(
          child: TextField(
            controller: controller,
            enabled: enabled,
            decoration: InputDecoration(
              labelText: label,
              hintText: hint,
              helperText: helperText,
              errorText: errorText,
              border: const OutlineInputBorder(),
              isDense: true,
              suffixIcon: ValueListenableBuilder<TextEditingValue>(
                valueListenable: controller,
                builder: (_, value, _) {
                  if (value.text.isEmpty || !enabled) {
                    return const SizedBox.shrink();
                  }
                  return IconButton(
                    tooltip: 'Limpar',
                    icon: const Icon(Icons.clear, size: 18),
                    onPressed: controller.clear,
                  );
                },
              ),
            ),
          ),
        ),
        const SizedBox(width: 8),
        SizedBox(
          height: 44,
          child: OutlinedButton.icon(
            onPressed: enabled ? () => _pickPath(context) : null,
            icon: Icon(
              isDirectory ? Icons.folder_open : Icons.attach_file,
              size: 18,
            ),
            label: Text(isDirectory ? 'Pasta' : 'Arquivo'),
          ),
        ),
      ],
    );
  }
}
