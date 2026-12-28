import 'package:flutter/material.dart';

/// A prompt dialog whose controller lifetime matches the dialog widget.
///
/// Do not create/dispose a TextEditingController around showDialog(): the
/// returned Future can complete before the route's reverse transition has
/// removed the TextField from the widget tree.
Future<String?> showPythonInputDialog(
  BuildContext context, {
  required String title,
  required String prompt,
  bool barrierDismissible = true,
}) {
  return showDialog<String>(
    context: context,
    barrierDismissible: barrierDismissible,
    builder: (_) => _PythonInputDialog(title: title, prompt: prompt),
  );
}

class _PythonInputDialog extends StatefulWidget {
  const _PythonInputDialog({
    required this.title,
    required this.prompt,
  });

  final String title;
  final String prompt;

  @override
  State<_PythonInputDialog> createState() => _PythonInputDialogState();
}

class _PythonInputDialogState extends State<_PythonInputDialog> {
  late final TextEditingController _controller;

  @override
  void initState() {
    super.initState();
    _controller = TextEditingController();
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _submit() => Navigator.of(context).pop(_controller.text);

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: Text(widget.title),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (widget.prompt.isNotEmpty) SelectableText(widget.prompt),
          if (widget.prompt.isNotEmpty) const SizedBox(height: 12),
          TextField(
            controller: _controller,
            autofocus: true,
            textInputAction: TextInputAction.done,
            onSubmitted: (_) => _submit(),
            decoration: const InputDecoration(
              labelText: 'Your response',
              border: OutlineInputBorder(),
            ),
          ),
        ],
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Cancel'),
        ),
        FilledButton(
          onPressed: _submit,
          child: const Text('Submit'),
        ),
      ],
    );
  }
}
