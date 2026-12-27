import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';
import 'package:uuid/uuid.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../core/models/colab_runtime.dart';
import '../../core/models/task_record.dart';
import '../../core/repositories/task_repository.dart';
import '../../core/services/colab_api_client.dart';
import '../../core/services/google_identity_service.dart';
import '../../core/services/jupyter_execution_service.dart';

class TasksPage extends StatefulWidget {
  const TasksPage({super.key});

  @override
  State<TasksPage> createState() => _TasksPageState();
}

class _TasksPageState extends State<TasksPage> {
  final TaskRepository _repository = TaskRepository();
  final GoogleIdentityService _identity = GoogleIdentityService.instance;
  late final ColabApiClient _colabApi;
  late final JupyterExecutionService _execution;
  List<TaskRecord> _tasks = const [];
  bool _loading = true;
  bool _startupRecoveryDone = false;

  @override
  void initState() {
    super.initState();
    _colabApi = ColabApiClient(accessTokenProvider: _identity.accessTokenForColab);
    _execution = JupyterExecutionService(colabApi: _colabApi);
    _load(recoverStale: true);
  }

  @override
  void dispose() {
    _execution.close();
    _colabApi.close();
    super.dispose();
  }

  Future<void> _load({bool recoverStale = false}) async {
    try {
      var tasks = await _repository.listTasks();
      if (recoverStale && !_startupRecoveryDone) {
        _startupRecoveryDone = true;
        for (final task in tasks.where((item) => item.state == TaskState.running)) {
          await _repository.save(_withState(
            task,
            TaskState.interrupted,
            'The app restarted before the remote execution state could be confirmed. Check the selected Colab runtime before retrying.',
          ));
        }
        tasks = await _repository.listTasks();
      }
      if (mounted) setState(() { _tasks = tasks; _loading = false; });
    } catch (_) {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _addTask() async {
    final result = await FilePicker.platform.pickFiles(
      type: FileType.custom,
      allowedExtensions: ['py', 'sh'],
      withData: true,
    );
    if (result == null) return;
    final file = result.files.single;
    final extension = file.extension?.toLowerCase();
    if (extension != 'py' && extension != 'sh') return;

    final id = const Uuid().v4();
    final support = await getApplicationSupportDirectory();
    final scriptsDirectory = Directory(p.join(support.path, 'scripts'));
    await scriptsDirectory.create(recursive: true);
    final destination = File(p.join(scriptsDirectory.path, '${id}_${p.basename(file.name)}'));
    final bytes = file.bytes ?? (file.path != null ? await File(file.path!).readAsBytes() : null);
    if (bytes == null) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Could not read the selected script file.')),
        );
      }
      return;
    }
    await destination.writeAsBytes(bytes, flush: true);

    await _repository.save(TaskRecord(
      id: id,
      title: file.name,
      scriptPath: destination.path,
      scriptType: extension!,
      state: TaskState.queued,
      createdAt: DateTime.now(),
      logText: 'Ready to run on a selected Colab runtime.',
    ));
    await _load();
  }

  TaskRecord _withState(TaskRecord task, TaskState state, String log, {String? sessionId}) =>
      TaskRecord(
        id: task.id,
        title: task.title,
        scriptPath: task.scriptPath,
        scriptType: task.scriptType,
        state: state,
        createdAt: task.createdAt,
        sessionId: sessionId ?? task.sessionId,
        logText: log,
      );

  Future<ColabRuntime?> _chooseRuntime() async {
    final runtimes = await _colabApi.listRuntimes();
    if (!mounted || runtimes.isEmpty) return null;
    return showModalBottomSheet<ColabRuntime>(
      context: context,
      showDragHandle: true,
      builder: (context) => SafeArea(
        child: ListView(
          shrinkWrap: true,
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
          children: [
            Padding(
              padding: const EdgeInsets.all(8),
              child: Text('Choose Colab runtime',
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
        title: const Text('Colab needs input'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SelectableText(prompt),
            const SizedBox(height: 12),
            TextField(
              controller: controller,
              autofocus: true,
              decoration: const InputDecoration(hintText: 'Enter response'),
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


  Future<void> _ensureDriveMounted(
    ColabRuntime runtime,
    void Function(String chunk) onOutput,
  ) async {
    final directory = await Directory.systemTemp.createTemp('colab-auto-drive-');
    try {
      final script = File('${directory.path}/ensure_drive.py');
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
        raise RuntimeError('Google Drive mount could not be confirmed.')
""");
      final result = await _execution.runFile(
        runtime: runtime,
        localPath: script.path,
        onOutput: onOutput,
        onInputRequest: _requestInput,
      );
      final confirmed = result.output.contains('GOOGLE_DRIVE_ALREADY_MOUNTED') ||
          result.output.contains('GOOGLE_DRIVE_MOUNTED');
      if (!result.success || !confirmed) {
        throw const ColabApiException('Google Drive could not be mounted on the selected runtime.');
      }
    } finally {
      try { await directory.delete(recursive: true); } catch (_) {}
    }
  }

  Future<void> _runTask(TaskRecord task) async {
    ColabRuntime? runtime;
    try {
      runtime = await _chooseRuntime();
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(error.toString())),
        );
      }
      return;
    }
    if (runtime == null) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('No active runtime selected.')),
        );
      }
      return;
    }

    final log = ValueNotifier<String>('Connecting to Google Colab...\n');
    final completed = ValueNotifier<bool>(false);
    final cancelAction = ValueNotifier<Future<void> Function()?>(null);
    var cancelRequested = false;
    Future<void>? dialog;
    try {
      await _repository.save(_withState(
        task,
        TaskState.running,
        'Starting remote kernel...',
        sessionId: runtime.id,
      ));
      await _load();
      if (!mounted) {
        log.dispose();
        completed.dispose();
        cancelAction.dispose();
        return;
      }

      dialog = showDialog<void>(
        context: context,
        barrierDismissible: false,
        builder: (context) => AlertDialog(
          title: Text('Running ${task.title}'),
          content: SizedBox(
            width: 480,
            height: 300,
            child: ValueListenableBuilder<String>(
              valueListenable: log,
              builder: (context, value, _) => SingleChildScrollView(
                child: SelectableText(value),
              ),
            ),
          ),
          actions: [
            ValueListenableBuilder<Future<void> Function()?>(
              valueListenable: cancelAction,
              builder: (context, cancel, _) => TextButton(
                onPressed: (cancel == null || completed.value)
                    ? null
                    : () async {
                        final confirmed = await showDialog<bool>(
                          context: context,
                          builder: (context) => AlertDialog(
                            title: const Text('Stop this task?'),
                            content: const Text('Send an interrupt request to the remote Colab kernel?'),
                            actions: [
                              TextButton(
                                onPressed: () => Navigator.pop(context, false),
                                child: const Text('Continue'),
                              ),
                              FilledButton(
                                onPressed: () => Navigator.pop(context, true),
                                child: const Text('Stop task'),
                              ),
                            ],
                          ),
                        );
                        if (confirmed == true) {
                          try {
                            await cancel();
                            cancelRequested = true;
                            log.value += '\nInterrupt requested...\n';
                          } catch (error) {
                            log.value += '\nCould not stop task: $error\n';
                          }
                        }
                      },
                child: const Text('Stop'),
              ),
            ),
            ValueListenableBuilder<bool>(
              valueListenable: completed,
              builder: (context, done, _) => TextButton(
                onPressed: done ? () => Navigator.pop(context) : null,
                child: const Text('Close'),
              ),
            ),
          ],
        ),
      );

      final preferences = await SharedPreferences.getInstance();
      if (preferences.getBool('auto_mount_drive') ?? true) {
        log.value += 'Checking Google Drive mount...\n';
        await _ensureDriveMounted(runtime, (chunk) => log.value += chunk);
        log.value += 'Google Drive is ready.\n';
      }

      final result = await _execution.runFile(
        runtime: runtime,
        localPath: task.scriptPath,
        onOutput: (chunk) => log.value += chunk,
        onInputRequest: _requestInput,
        onCancelReady: (cancel) => cancelAction.value = cancel,
      );

      final finalState = result.success
          ? TaskState.succeeded
          : cancelRequested
              ? TaskState.cancelled
              : TaskState.failed;
      final finalLog = result.output.isEmpty
          ? (result.success ? 'Task completed.' : 'Task failed.')
          : result.output;
      await _repository.save(_withState(
        task,
        finalState,
        finalLog,
        sessionId: runtime.id,
      ));
      log.value += '\n${result.success ? 'Task completed successfully.' : 'Task failed.'}\n';
      if (mounted) await _load();
    } catch (error) {
      log.value += '\nERROR: $error\n';
      await _repository.save(_withState(
        task,
        cancelRequested ? TaskState.cancelled : TaskState.failed,
        log.value,
        sessionId: runtime.id,
      ));
      if (dialog == null && mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(error.toString())),
        );
      }
      if (mounted) await _load();
    } finally {
      cancelAction.value = null;
      completed.value = true;
    }

    if (dialog != null) await dialog;
    log.dispose();
    completed.dispose();
    cancelAction.dispose();
  }

  Future<void> _showTaskLog(TaskRecord task) async {
    await showDialog<void>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(task.title),
        content: SizedBox(
          width: 480,
          height: 300,
          child: SingleChildScrollView(
            child: SelectableText(
              task.logText.isEmpty ? 'No output recorded.' : task.logText,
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
  }

  Future<void> _delete(TaskRecord task) async {
    await _repository.delete(task.id);
    final script = File(task.scriptPath);
    if (await script.exists()) {
      try { await script.delete(); } catch (_) {}
    }
    await _load();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: CustomScrollView(
          slivers: [
            SliverPadding(
              padding: const EdgeInsets.fromLTRB(20, 20, 20, 12),
              sliver: SliverList.list(children: [
                Row(children: [
                  Expanded(
                    child: Text('Tasks',
                        style: Theme.of(context).textTheme.headlineMedium?.copyWith(
                              fontWeight: FontWeight.w800,
                            )),
                  ),
                  FilledButton.icon(
                    onPressed: _addTask,
                    icon: const Icon(Icons.add_rounded),
                    label: const Text('Add script'),
                  ),
                ]),
                const SizedBox(height: 8),
                const Text(
                  'Run Python or shell scripts on a selected Colab runtime. Output is streamed from the remote Jupyter kernel.',
                ),
                const SizedBox(height: 18),
              ]),
            ),
            if (_loading)
              const SliverFillRemaining(
                hasScrollBody: false,
                child: Center(child: CircularProgressIndicator()),
              )
            else if (_tasks.isEmpty)
              SliverFillRemaining(
                hasScrollBody: false,
                child: Center(
                  child: Padding(
                    padding: const EdgeInsets.all(28),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Icon(Icons.playlist_add_rounded,
                            size: 54,
                            color: Theme.of(context).colorScheme.primary),
                        const SizedBox(height: 12),
                        Text('No tasks yet',
                            style: Theme.of(context).textTheme.titleLarge),
                        const SizedBox(height: 6),
                        const Text('Add a .py or .sh file to run it on Colab.'),
                      ],
                    ),
                  ),
                ),
              )
            else
              SliverPadding(
                padding: const EdgeInsets.fromLTRB(20, 0, 20, 24),
                sliver: SliverList.separated(
                  itemCount: _tasks.length,
                  separatorBuilder: (_, __) => const SizedBox(height: 10),
                  itemBuilder: (context, index) {
                    final task = _tasks[index];
                    final running = task.state == TaskState.running;
                    return Card(
                      child: ListTile(
                        onTap: () => _showTaskLog(task),
                        leading: CircleAvatar(
                          child: Icon(task.scriptType == 'py'
                              ? Icons.code_rounded
                              : Icons.terminal_rounded),
                        ),
                        title: Text(task.title,
                            maxLines: 1, overflow: TextOverflow.ellipsis),
                        subtitle: Text(
                          '${task.scriptType.toUpperCase()} · ${task.state.name.toUpperCase()}',
                          maxLines: 2,
                        ),
                        trailing: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            if (running)
                              const SizedBox(
                                width: 22,
                                height: 22,
                                child: CircularProgressIndicator(strokeWidth: 2),
                              )
                            else
                              IconButton(
                                tooltip: 'Run on Colab',
                                onPressed: () => _runTask(task),
                                icon: const Icon(Icons.play_circle_outline_rounded),
                              ),
                            IconButton(
                              tooltip: 'Remove task',
                              onPressed: running ? null : () => _delete(task),
                              icon: const Icon(Icons.delete_outline_rounded),
                            ),
                          ],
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
