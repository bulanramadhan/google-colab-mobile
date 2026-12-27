import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../../core/models/colab_runtime.dart';
import '../../core/services/colab_api_client.dart';
import '../../core/services/google_identity_service.dart';
import '../../core/services/jupyter_execution_service.dart';
import 'drive_browser_dialog.dart';

class FilesPage extends StatefulWidget {
  const FilesPage({super.key});

  @override
  State<FilesPage> createState() => _FilesPageState();
}

class _FilesPageState extends State<FilesPage> {
  final List<PlatformFile> _selected = [];
  final GoogleIdentityService _identity = GoogleIdentityService.instance;
  late final ColabApiClient _colabApi;
  late final JupyterExecutionService _execution;
  bool _mounting = false;

  @override
  void initState() {
    super.initState();
    _colabApi = ColabApiClient(accessTokenProvider: _identity.accessTokenForColab);
    _execution = JupyterExecutionService(colabApi: _colabApi);
  }

  @override
  void dispose() {
    _execution.close();
    _colabApi.close();
    super.dispose();
  }

  Future<void> _pickFiles() async {
    final result = await FilePicker.platform.pickFiles(
      allowMultiple: true,
      type: FileType.any,
    );
    if (result == null) return;
    setState(() {
      for (final file in result.files) {
        if (!_selected.any((item) => item.path == file.path)) {
          _selected.add(file);
        }
      }
    });
  }

  Future<ColabRuntime?> _chooseRuntime() async {
    final runtimes = await _colabApi.listRuntimes();
    if (!mounted || runtimes.isEmpty) return null;
    return showModalBottomSheet<ColabRuntime>(
      context: context,
      showDragHandle: true,
      builder: (context) => SafeArea(
        child: ListView(
          shrinkWrap: true,
          padding: const EdgeInsets.all(16),
          children: [
            Padding(
              padding: const EdgeInsets.all(8),
              child: Text('Choose runtime for Drive',
                  style: Theme.of(context).textTheme.titleLarge),
            ),
            ...runtimes.map((runtime) => ListTile(
              leading: const Icon(Icons.cloud_done_rounded),
              title: Text(runtime.id),
              subtitle: Text('${runtime.variant.replaceFirst('VARIANT_', '')} · ${runtime.accelerator}'),
              onTap: () => Navigator.pop(context, runtime),
            )),
          ],
        ),
      ),
    );
  }

  Future<String?> _requestInput(String prompt) async {
    final controller = TextEditingController();
    final value = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Google Drive authorization'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SelectableText(prompt),
            const SizedBox(height: 12),
            TextField(
              controller: controller,
              autofocus: true,
              decoration: const InputDecoration(
                hintText: 'Paste authorization code if requested',
              ),
              onSubmitted: (value) => Navigator.pop(context, value),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, controller.text),
            child: const Text('Submit'),
          ),
        ],
      ),
    );
    controller.dispose();
    return value;
  }

  Future<void> _mountDrive() async {
    setState(() => _mounting = true);
    final log = ValueNotifier<String>('Checking Google Drive mount state...\n');
    Future<dynamic>? dialog;
    Directory? tempDirectory;
    ColabRuntime? mountedRuntime;
    var driveReady = false;
    try {
      final runtime = await _chooseRuntime();
      if (runtime == null) {
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('No active runtime selected.')),
          );
        }
        log.dispose();
        return;
      }

      mountedRuntime = runtime;
      tempDirectory = await Directory.systemTemp.createTemp('colab-drive-');
      final script = File('${tempDirectory.path}/mount_drive.py');
      await script.writeAsString("""
from pathlib import Path

_drive_root = Path('/content/drive/MyDrive')
if _drive_root.is_dir():
    print('GOOGLE_DRIVE_ALREADY_MOUNTED')
else:
    from google.colab import drive
    drive.mount('/content/drive')
    if _drive_root.is_dir():
        print('GOOGLE_DRIVE_MOUNTED')
    else:
        print('GOOGLE_DRIVE_MOUNT_NOT_CONFIRMED')
""");
      if (!mounted) return;

      dialog = showDialog<void>(
        context: context,
        barrierDismissible: false,
        builder: (context) => AlertDialog(
          title: Text('Google Drive · ${runtime.id}'),
          content: SizedBox(
            width: 480,
            height: 260,
            child: ValueListenableBuilder<String>(
              valueListenable: log,
              builder: (context, value, _) => SingleChildScrollView(
                child: SelectableText(value),
              ),
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Close'),
            ),
          ],
        ),
      );

      final result = await _execution.runFile(
        runtime: runtime,
        localPath: script.path,
        onOutput: (chunk) => log.value += chunk,
        onInputRequest: _requestInput,
      );
      driveReady = result.success &&
          (log.value.contains('GOOGLE_DRIVE_ALREADY_MOUNTED') ||
              log.value.contains('GOOGLE_DRIVE_MOUNTED'));
      log.value += driveReady
          ? '\nDrive is ready. Open the browser to manage files.\n'
          : '\nDrive operation could not be confirmed.\n';
    } catch (error) {
      log.value += '\nERROR: $error\n';
      if (dialog == null && mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(error.toString())),
        );
      }
    } finally {
      if (tempDirectory != null) {
        try {
          await tempDirectory.delete(recursive: true);
        } catch (_) {}
      }
      if (mounted) setState(() => _mounting = false);
    }

    if (dialog != null) await dialog;
    log.dispose();
    if (driveReady && mounted && mountedRuntime != null) {
      await showDialog<void>(
        context: context,
        builder: (context) => DriveBrowserDialog(
          runtime: mountedRuntime!,
          colabApi: _colabApi,
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: CustomScrollView(
          slivers: [
            SliverPadding(
              padding: const EdgeInsets.fromLTRB(20, 20, 20, 16),
              sliver: SliverList.list(children: [
                Row(children: [
                  Expanded(
                    child: Text('Files & Drive',
                        style: Theme.of(context).textTheme.headlineMedium?.copyWith(
                              fontWeight: FontWeight.w800,
                            )),
                  ),
                  FilledButton.icon(
                    onPressed: _pickFiles,
                    icon: const Icon(Icons.folder_open_rounded),
                    label: const Text('Browse'),
                  ),
                ]),
                const SizedBox(height: 8),
                const Text('Choose local files and connect Google Drive to a selected Colab runtime.'),
                const SizedBox(height: 18),
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Row(
                      children: [
                        CircleAvatar(
                          backgroundColor: Theme.of(context).colorScheme.primaryContainer,
                          child: Icon(Icons.cloud_sync_rounded,
                              color: Theme.of(context).colorScheme.onPrimaryContainer),
                        ),
                        const SizedBox(width: 12),
                        const Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text('Google Drive', style: TextStyle(fontWeight: FontWeight.w700)),
                              SizedBox(height: 3),
                              Text('Mounts /content/drive on a Colab runtime. Already-mounted Drive is left untouched.'),
                            ],
                          ),
                        ),
                        const SizedBox(width: 8),
                        IconButton.filled(
                          tooltip: 'Check / mount Drive',
                          onPressed: _mounting ? null : _mountDrive,
                          icon: _mounting
                              ? const SizedBox(width: 18, height: 18,
                                  child: CircularProgressIndicator(strokeWidth: 2))
                              : const Icon(Icons.link_rounded),
                        ),
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: 18),
                Text('Device files',
                    style: Theme.of(context).textTheme.titleLarge?.copyWith(
                          fontWeight: FontWeight.w800,
                        )),
                const SizedBox(height: 10),
              ]),
            ),
            if (_selected.isEmpty)
              const SliverFillRemaining(
                hasScrollBody: false,
                child: Center(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(Icons.folder_open_rounded, size: 56),
                      SizedBox(height: 12),
                      Text('No files selected'),
                      SizedBox(height: 4),
                      Text('Tap Browse to choose files from your phone.'),
                    ],
                  ),
                ),
              )
            else
              SliverPadding(
                padding: const EdgeInsets.fromLTRB(20, 0, 20, 24),
                sliver: SliverList.separated(
                  itemCount: _selected.length,
                  separatorBuilder: (_, __) => const SizedBox(height: 8),
                  itemBuilder: (context, index) {
                    final file = _selected[index];
                    return Card(
                      child: ListTile(
                        leading: const Icon(Icons.insert_drive_file_outlined),
                        title: Text(file.name,
                            maxLines: 1, overflow: TextOverflow.ellipsis),
                        subtitle: Text(file.path ?? 'Path unavailable'),
                        trailing: IconButton(
                          onPressed: () => setState(() => _selected.removeAt(index)),
                          icon: const Icon(Icons.close_rounded),
                        ),
                      ),
                    );
                  },
                ),
              ),
          ],
        ),
      ),
    );
  }
}
