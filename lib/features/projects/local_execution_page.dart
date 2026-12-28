import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:path/path.dart' as p;

import '../../core/services/local_python_execution_service.dart';

class LocalExecutionPage extends StatefulWidget {
  const LocalExecutionPage({
    super.key,
    required this.file,
    required this.projectRoot,
  });

  final File file;
  final String projectRoot;

  @override
  State<LocalExecutionPage> createState() => _LocalExecutionPageState();
}

class _LocalExecutionPageState extends State<LocalExecutionPage> {
  static const MethodChannel _inputChannel = MethodChannel(
    'com.bulanramadhan.googlecolabmanager/local_python',
  );
  final _execution = LocalPythonExecutionService();
  bool _running = false;
  bool _hasRun = false;
  LocalPythonExecutionResult? _result;
  String? _error;

  @override
  void initState() {
    super.initState();
    _inputChannel.setMethodCallHandler(_handleNativeCall);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _run();
    });
  }

  Future<dynamic> _handleNativeCall(MethodCall call) async {
    if (call.method == 'requestInput') {
      final arguments = call.arguments;
      final prompt = arguments is Map
          ? arguments['prompt']?.toString() ?? ''
          : '';
      return _requestInput(prompt);
    }
    throw MissingPluginException('Unknown local Python callback: ${call.method}');
  }

  Future<String?> _requestInput(String prompt) async {
    if (!mounted) return null;
    final controller = TextEditingController();
    try {
      return await showDialog<String>(
        context: context,
        barrierDismissible: false,
        builder: (dialogContext) => AlertDialog(
          title: const Text('Python input required'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (prompt.isNotEmpty) SelectableText(prompt),
              if (prompt.isNotEmpty) const SizedBox(height: 12),
              TextField(
                controller: controller,
                autofocus: true,
                textInputAction: TextInputAction.done,
                onSubmitted: (value) => Navigator.pop(dialogContext, value),
                decoration: const InputDecoration(
                  labelText: 'Your response',
                  border: OutlineInputBorder(),
                ),
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialogContext),
              child: const Text('Cancel execution'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(dialogContext, controller.text),
              child: const Text('Submit'),
            ),
          ],
        ),
      );
    } finally {
      controller.dispose();
    }
  }

  Future<void> _run() async {
    if (_running) return;
    setState(() {
      _running = true;
      _hasRun = true;
      _result = null;
      _error = null;
    });
    try {
      final result = await _execution.runFile(widget.file, projectRoot: widget.projectRoot);
      if (mounted) setState(() => _result = result);
    } catch (error) {
      if (mounted) setState(() => _error = error.toString());
    } finally {
      if (mounted) setState(() => _running = false);
    }
  }

  @override
  void dispose() {
    _inputChannel.setMethodCallHandler(null);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final result = _result;
    final successful = result?.success == true;
    final output = result?.output ?? _error ?? '';
    return Scaffold(
      appBar: AppBar(
        title: const Text('Local execution'),
        actions: [
          IconButton(
            tooltip: 'Run again',
            onPressed: _running ? null : _run,
            icon: const Icon(Icons.refresh_rounded),
          ),
        ],
      ),
      body: SafeArea(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    p.basename(widget.file.path),
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                  const SizedBox(height: 4),
                  Text(
                    'On-device Python · ${result?.pythonVersion ?? 'Python 3.13'}',
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                  const SizedBox(height: 8),
                  const Text(
                    'Runs with this app’s Android permissions. Third-party Python packages are not bundled by default.',
                    style: TextStyle(fontSize: 12),
                  ),
                ],
              ),
            ),
            const Divider(height: 1),
            if (_running)
              const LinearProgressIndicator(),
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 10, 16, 8),
              child: Row(
                children: [
                  Icon(
                    _running
                        ? Icons.hourglass_top_rounded
                        : !_hasRun
                            ? Icons.play_circle_outline_rounded
                            : successful
                                ? Icons.check_circle_outline_rounded
                                : Icons.error_outline_rounded,
                    color: _running
                        ? null
                        : !_hasRun
                            ? null
                            : successful
                                ? Colors.green
                                : Theme.of(context).colorScheme.error,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      _running
                          ? 'Executing locally…'
                          : !_hasRun
                              ? 'Ready'
                              : successful
                                  ? 'Execution completed'
                                  : 'Execution failed',
                      style: Theme.of(context).textTheme.titleSmall,
                    ),
                  ),
                  if (!_running)
                    FilledButton.icon(
                      onPressed: _run,
                      icon: const Icon(Icons.play_arrow_rounded),
                      label: Text(_hasRun ? 'Run again' : 'Run'),
                    ),
                ],
              ),
            ),
            Expanded(
              child: Container(
                width: double.infinity,
                margin: const EdgeInsets.fromLTRB(12, 0, 12, 12),
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: Theme.of(context).colorScheme.surfaceContainerLow,
                  borderRadius: BorderRadius.circular(12),
                ),
                child: SingleChildScrollView(
                  child: SelectableText(
                    _running && output.isEmpty
                        ? 'Starting embedded Python…'
                        : output.isEmpty
                            ? (_hasRun ? 'No output.' : 'Execution output will appear here.')
                            : output,
                    style: const TextStyle(
                      fontFamily: 'monospace',
                      fontSize: 12,
                    ),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
