import 'dart:convert';
import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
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
  const TasksPage({super.key, this.initialScriptFile});

  final File? initialScriptFile;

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
  bool _initialScriptStarted = false;

  @override
  void initState() {
    super.initState();
    _colabApi = ColabApiClient(
      accessTokenProvider: _identity.accessTokenForColab,
      invalidTokenHandler: (token, accountId) =>
          _identity.invalidateColabAccessToken(token, accountId: accountId),
    );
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
      if (widget.initialScriptFile != null && !_initialScriptStarted) {
        _initialScriptStarted = true;
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (mounted) _runInitialProjectFile(widget.initialScriptFile!);
        });
      }
    } catch (_) {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _saveTaskScript({
    required String name,
    required List<int> bytes,
    String? source,
  }) async {
    final extension = p.extension(name).replaceFirst('.', '').toLowerCase();
    if (extension != 'py' && extension != 'ipynb') {
      throw const FormatException('Only .py and .ipynb files are supported.');
    }
    if (bytes.isEmpty) {
      throw const FormatException('The script is empty.');
    }
    if (extension == 'ipynb') {
      JupyterExecutionService.buildNotebookExecutionCode(bytes);
    }
    final id = const Uuid().v4();
    final support = await getApplicationSupportDirectory();
    final scriptsDirectory = Directory(p.join(support.path, 'scripts'));
    await scriptsDirectory.create(recursive: true);
    final safeName = p.basename(name);
    final destination = File(p.join(scriptsDirectory.path, '${id}_$safeName'));
    await destination.writeAsBytes(bytes, flush: true);
    await _repository.save(TaskRecord(
      id: id,
      title: safeName,
      scriptPath: destination.path,
      scriptType: extension,
      state: TaskState.queued,
      createdAt: DateTime.now(),
      logText: source == null ? 'Ready to run on a selected Colab runtime.' : 'Imported from $source',
    ));
    await _load();
  }

  Future<void> _addUploadedScript() async {
    final result = await FilePicker.platform.pickFiles(
      type: FileType.custom,
      allowedExtensions: ['py', 'ipynb'],
      withData: true,
    );
    if (result == null) {
      return;
    }
    final file = result.files.single;
    try {
      final bytes = file.bytes ?? (file.path != null ? await File(file.path!).readAsBytes() : null);
      if (bytes == null) throw const FormatException('Could not read the selected script file.');
      await _saveTaskScript(name: file.name, bytes: bytes, source: 'device upload');
    } catch (error) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(error.toString())));
    }
  }

  Future<void> _addManualScript() async {
    final nameController = TextEditingController(text: 'my_script.py');
    final codeController = TextEditingController();
    final result = await showDialog<Map<String, String>>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Write a script'),
        content: SizedBox(
          width: 560,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: nameController,
                decoration: const InputDecoration(labelText: 'File name (.py)'),
              ),
              const SizedBox(height: 12),
              SizedBox(
                height: 300,
                child: TextField(
                  controller: codeController,
                  expands: true,
                  minLines: null,
                  maxLines: null,
                  textAlignVertical: TextAlignVertical.top,
                  keyboardType: TextInputType.multiline,
                  style: const TextStyle(fontFamily: 'monospace', fontSize: 13),
                  decoration: const InputDecoration(
                    labelText: 'Script content',
                    hintText: 'Write Python code here...',
                    alignLabelWithHint: true,
                    border: OutlineInputBorder(),
                  ),
                ),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
          FilledButton(
            onPressed: () => Navigator.pop(context, {
              'name': nameController.text.trim(),
              'code': codeController.text,
            }),
            child: const Text('Save task'),
          ),
        ],
      ),
    );
    nameController.dispose();
    codeController.dispose();
    if (result == null) return;
    try {
      await _saveTaskScript(
        name: result['name'] ?? '',
        bytes: utf8.encode(result['code'] ?? ''),
        source: 'manual editor',
      );
    } catch (error) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(error.toString())));
    }
  }

  Future<String?> _requestGithubValue({
    required String title,
    required String label,
    String? hint,
    bool secret = false,
  }) async {
    final controller = TextEditingController();
    final value = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(title),
        content: TextField(
          controller: controller,
          autofocus: true,
          obscureText: secret,
          decoration: InputDecoration(labelText: label, hintText: hint),
          onSubmitted: (value) => Navigator.pop(context, value.trim()),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, controller.text.trim()), child: const Text('Continue')),
        ],
      ),
    );
    controller.dispose();
    return value == null || value.isEmpty ? null : value;
  }

  Future<void> _addGithubScript() async {
    final repositoryInput = await _requestGithubValue(
      title: 'Import from GitHub',
      label: 'Repository URL or owner/repository',
      hint: 'https://github.com/owner/repository',
    );
    if (repositoryInput == null) {
      return;
    }
    final token = await _requestGithubValue(
      title: 'GitHub access (optional)',
      label: 'Personal access token',
      hint: 'Required only for private repositories',
      secret: true,
    );
    if (!mounted) {
      return;
    }
    try {
      final parsed = Uri.tryParse(repositoryInput);
      String owner;
      String repository;
      String? requestedBranch;
      String? requestedPath;
      if (parsed != null && parsed.host.toLowerCase() == 'github.com') {
        final parts = parsed.pathSegments.where((part) => part.isNotEmpty).toList();
        if (parts.length < 2) throw const FormatException('Enter a repository URL such as https://github.com/owner/repo.');
        owner = parts[0];
        repository = parts[1].replaceFirst(RegExp(r'\.git$'), '');
        if (parts.length >= 4 && parts[2] == 'tree') {
          requestedBranch = parts[3];
          if (parts.length > 4) requestedPath = parts.skip(4).join('/');
        } else if (parts.length >= 4 && parts[2] == 'blob') {
          requestedBranch = parts[3];
          requestedPath = parts.skip(4).join('/');
        }
      } else {
        final parts = repositoryInput.split('/');
        if (parts.length != 2) throw const FormatException('Use owner/repository or a GitHub repository URL.');
        owner = parts[0];
        repository = parts[1].replaceFirst(RegExp(r'\.git$'), '');
      }
      final headers = <String, String>{
        'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
        'User-Agent': 'GoogleColabManager',
        if (token != null) 'Authorization': 'Bearer $token',
      };
      final client = http.Client();
      try {
        final repoResponse = await client.get(
          Uri.https('api.github.com', '/repos/$owner/$repository'),
          headers: headers,
        ).timeout(const Duration(seconds: 25));
        if (repoResponse.statusCode != 200) {
          throw Exception('GitHub repository lookup failed (HTTP ${repoResponse.statusCode}). Check the URL and private-repository token.');
        }
        final repoData = jsonDecode(repoResponse.body) as Map<String, dynamic>;
        final branch = requestedBranch ?? repoData['default_branch'] as String? ?? 'main';
        final treeResponse = await client.get(
          Uri.https('api.github.com', '/repos/$owner/$repository/git/trees/$branch', {'recursive': '1'}),
          headers: headers,
        ).timeout(const Duration(seconds: 30));
        if (treeResponse.statusCode != 200) {
          throw Exception('Could not list repository files (HTTP ${treeResponse.statusCode}).');
        }
        final treeData = jsonDecode(treeResponse.body) as Map<String, dynamic>;
        final entries = (treeData['tree'] as List<dynamic>? ?? [])
            .whereType<Map<String, dynamic>>()
            .where((item) {
              final path = item['path'] as String? ?? '';
              final ext = p.extension(path).toLowerCase();
              return item['type'] == 'blob' && (ext == '.py' || ext == '.ipynb') &&
                  (requestedPath == null || path.startsWith(requestedPath));
            }).toList();
        if (entries.isEmpty) throw const FormatException('No .py or .ipynb files found in this repository/path.');
        if (!mounted) {
          return;
        }
        final selected = await showModalBottomSheet<Map<String, dynamic>>(
          context: context,
          isScrollControlled: true,
          showDragHandle: true,
          builder: (context) => SafeArea(
            child: SizedBox(
              height: MediaQuery.of(context).size.height * 0.7,
              child: Column(
                children: [
                  Padding(
                    padding: const EdgeInsets.all(16),
                    child: Text('$owner/$repository · $branch', style: Theme.of(context).textTheme.titleMedium),
                  ),
                  Expanded(
                    child: ListView.builder(
                      itemCount: entries.length,
                      itemBuilder: (context, index) {
                        final item = entries[index];
                        final path = item['path'] as String;
                        return ListTile(
                          leading: Icon(p.extension(path).toLowerCase() == '.ipynb' ? Icons.menu_book_rounded : Icons.code_rounded),
                          title: Text(p.basename(path)),
                          subtitle: Text(path, maxLines: 2, overflow: TextOverflow.ellipsis),
                          onTap: () => Navigator.pop(context, item),
                        );
                      },
                    ),
                  ),
                ],
              ),
            ),
          ),
        );
        if (selected == null || !mounted) {
          return;
        }
        final filePath = selected['path'] as String;
        final contentResponse = await client.get(
          Uri.https('api.github.com', '/repos/$owner/$repository/contents/$filePath', {'ref': branch}),
          headers: {...headers, 'Accept': 'application/vnd.github.raw+json'},
        ).timeout(const Duration(seconds: 30));
        if (contentResponse.statusCode != 200) {
          throw Exception('Could not download script (HTTP ${contentResponse.statusCode}).');
        }
        await _saveTaskScript(
          name: p.basename(filePath),
          bytes: contentResponse.bodyBytes,
          source: 'GitHub $owner/$repository/$branch/$filePath',
        );
      } finally {
        client.close();
      }
    } catch (error) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(error.toString())));
    }
  }

  Future<void> _showAddTaskOptions() async {
    await showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (context) => SafeArea(
        child: Wrap(
          children: [
            ListTile(
              leading: const Icon(Icons.edit_note_rounded),
              title: const Text('Write script manually'),
              subtitle: const Text('Create a Python script in the editor'),
              onTap: () {
                Navigator.pop(context);
                _addManualScript();
              },
            ),
            ListTile(
              leading: const Icon(Icons.upload_file_rounded),
              title: const Text('Upload from device'),
              subtitle: const Text('Import a .py or .ipynb file'),
              onTap: () {
                Navigator.pop(context);
                _addUploadedScript();
              },
            ),
            ListTile(
              leading: const Icon(Icons.code_rounded),
              title: const Text('Import from GitHub'),
              subtitle: const Text('Browse public or private repositories'),
              onTap: () {
                Navigator.pop(context);
                _addGithubScript();
              },
            ),
          ],
        ),
      ),
    );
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

  Future<void> _runInitialProjectFile(File source) async {
    try {
      if (!await source.exists()) throw const FileSystemException('The project script no longer exists.');
      final extension = p.extension(source.path).replaceFirst('.', '').toLowerCase();
      if (extension != 'py' && extension != 'ipynb') {
        throw const FormatException('Only .py and .ipynb files can run on Colab.');
      }
      if (extension == 'ipynb') {
        JupyterExecutionService.buildNotebookExecutionCode(await source.readAsBytes());
      }
      final support = await getApplicationSupportDirectory();
      final scriptsDirectory = Directory(p.join(support.path, 'scripts'));
      await scriptsDirectory.create(recursive: true);
      final id = const Uuid().v4();
      final safeName = p.basename(source.path);
      final executionCopy = File(p.join(scriptsDirectory.path, '${id}_$safeName'));
      await source.copy(executionCopy.path);
      final task = TaskRecord(
        id: id,
        title: safeName,
        scriptPath: executionCopy.path,
        scriptType: extension,
        state: TaskState.queued,
        createdAt: DateTime.now(),
        logText: 'Executed from Projects: ${source.path}',
      );
      await _repository.save(task);
      await _load();
      if (mounted) await _runTask(task);
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Could not start project script: $error')));
      }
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
                    onPressed: _showAddTaskOptions,
                    icon: const Icon(Icons.add_rounded),
                    label: const Text('Add task'),
                  ),
                ]),
                const SizedBox(height: 8),
                const Text(
                  'Run Python scripts and Jupyter notebooks on a selected Colab runtime. Output is streamed from the remote Jupyter kernel.',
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
                        const Text('Write a script, upload one from your device, or import it from GitHub.'),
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
                    final runnable = task.scriptType == 'py' || task.scriptType == 'ipynb';
                    return Card(
                      child: ListTile(
                        onTap: () => _showTaskLog(task),
                        leading: CircleAvatar(
                          child: Icon(task.scriptType == 'ipynb' ? Icons.menu_book_rounded : Icons.code_rounded),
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
                            else if (runnable)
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
