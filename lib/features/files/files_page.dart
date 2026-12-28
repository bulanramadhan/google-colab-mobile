import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../core/models/colab_runtime.dart';
import '../../core/models/connected_account.dart';
import '../../core/repositories/account_repository.dart';
import '../../core/services/colab_api_client.dart';
import '../../core/services/google_identity_service.dart';
import '../../core/services/jupyter_execution_service.dart';
import 'drive_browser_dialog.dart';

class _DriveSource {
  const _DriveSource(this.account, this.runtime);
  final ConnectedAccount account;
  final ColabRuntime runtime;
}

class FilesPage extends StatefulWidget {
  const FilesPage({super.key});
  @override
  State<FilesPage> createState() => _FilesPageState();
}

class _FilesPageState extends State<FilesPage> {
  final _identity = GoogleIdentityService.instance;
  final _accountsRepository = AccountRepository();
  List<ConnectedAccount> _accounts = const [];
  List<_DriveSource> _sources = const [];
  Map<String, String> _sessionNames = {};
  final Map<String, String> _accountErrors = {};
  bool _loading = true;
  bool _localLoading = false;
  String? _error;
  String? _localRoot;
  String? _localPath;
  List<FileSystemEntity> _localEntries = const [];

  ColabApiClient _apiFor(String id) => ColabApiClient(
        accessTokenProvider: () => _identity.accessTokenForColab(
          accountId: id,
          activateIfNeeded: false,
        ),
        invalidTokenHandler: (token, accountId) =>
            _identity.invalidateColabAccessToken(token, accountId: accountId),
      );

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    if (mounted) {
      setState(() { _loading = true; _error = null; });
    }
    try {
      await _identity.initialize();
      final accounts = await _accountsRepository.listAccounts();
      final preferences = await SharedPreferences.getInstance();
      final sources = <_DriveSource>[];
      _accountErrors.clear();
      for (final account in accounts) {
        if (!_identity.hasCachedAccount(account.id)) {
          _accountErrors[account.id] = 'Google authorization is not restored in this app process. Choose this account when creating a session to reconnect it.';
          continue;
        }
        final api = _apiFor(account.id);
        try {
          final runtimes = await api.listRuntimes();
          sources.addAll(runtimes.map((runtime) => _DriveSource(account, runtime)));
        } catch (error) {
          _accountErrors[account.id] = error.toString();
        } finally {
          api.close();
        }
      }
      final sessionNames = <String, String>{};
      for (final source in sources) {
        final saved = preferences.getString('session_name_${source.runtime.name}');
        if (saved != null && saved.trim().isNotEmpty) sessionNames[source.runtime.name] = saved.trim();
      }
      if (mounted) {
        setState(() { _accounts = accounts; _sources = sources; _sessionNames = sessionNames; _loading = false; });
      }
    } catch (error) {
      if (mounted) {
        setState(() { _error = error.toString(); _loading = false; });
      }
    }
  }

  Future<void> _openColabLocal(_DriveSource source) async {
    final api = _apiFor(source.account.id);
    try {
      await showDialog<void>(
        context: context,
        builder: (context) => DriveBrowserDialog(
          runtime: source.runtime,
          colabApi: api,
          rootPath: 'content',
          title: 'Colab Local · ${source.account.email}',
        ),
      );
    } finally {
      api.close();
    }
  }

  Future<String?> _requestDriveInput(String prompt) async {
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
              decoration: const InputDecoration(hintText: 'Paste authorization code if requested'),
              onSubmitted: (value) => Navigator.pop(context, value),
            ),
          ],
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, controller.text), child: const Text('Submit')),
        ],
      ),
    );
    controller.dispose();
    return value;
  }

  Future<void> _openDrive(_DriveSource source) async {
    final api = _apiFor(source.account.id);
    final execution = JupyterExecutionService(colabApi: api);
    Directory? temp;
    try {
      temp = await Directory.systemTemp.createTemp('colab-drive-check-');
      final script = File('${temp.path}/mount_drive.py');
      await script.writeAsString("""
from pathlib import Path
_drive_root = Path('/content/drive/MyDrive')
if not _drive_root.is_dir():
    from google.colab import drive
    drive.mount('/content/drive')
if not _drive_root.is_dir():
    raise RuntimeError('Google Drive mount was not confirmed')
print('DRIVE_MOUNTED')
""");
      final result = await execution.runFile(
        runtime: source.runtime,
        localPath: script.path,
        onOutput: (_) {},
        onInputRequest: _requestDriveInput,
      );
      if (!result.success) {
        throw const ColabApiException('Google Drive could not be mounted on this runtime.');
      }
      if (!mounted) {
        return;
      }
      await showDialog<void>(
        context: context,
        builder: (context) => DriveBrowserDialog(runtime: source.runtime, colabApi: api),
      );
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(error.toString())));
      }
    } finally {
      if (temp != null) {
        try { await temp.delete(recursive: true); } catch (_) {}
      }
      execution.close();
      api.close();
    }
  }

  Future<void> _chooseLocalFolder() async {
    try {
      final path = await FilePicker.platform.getDirectoryPath();
      if (path == null || !mounted) {
        return;
      }
      setState(() { _localRoot = path; _localPath = path; });
      await _loadLocal();
    } catch (error) {
      if (mounted) {
        setState(() => _error = 'Could not open device storage: $error');
      }
    }
  }

  Future<void> _loadLocal() async {
    final path = _localPath;
    if (path == null) {
      return;
    }
    setState(() { _localLoading = true; _error = null; });
    try {
      final entries = await Directory(path).list(followLinks: false).toList();
      entries.sort((a, b) {
        final ad = a is Directory, bd = b is Directory;
        if (ad != bd) {
          return ad ? -1 : 1;
        }
        return a.path.toLowerCase().compareTo(b.path.toLowerCase());
      });
      if (mounted) {
        setState(() { _localEntries = entries; _localLoading = false; });
      }
    } catch (error) {
      if (mounted) {
        setState(() { _error = 'Cannot read this device folder: $error'; _localLoading = false; });
      }
    }
  }

  Future<void> _openLocalFolder(Directory directory) async {
    setState(() => _localPath = directory.path);
    await _loadLocal();
  }

  Future<void> _localParent() async {
    final root = _localRoot, path = _localPath;
    if (root == null || path == null || path == root) {
      return;
    }
    final parent = Directory(path).parent.path;
    if (parent != root && !parent.startsWith('$root/')) {
      return;
    }
    setState(() => _localPath = parent);
    await _loadLocal();
  }

  Future<void> _copyLocalFile(File file) async {
    try {
      DriveFileClipboard.name = file.uri.pathSegments.last;
      DriveFileClipboard.bytes = await file.readAsBytes();
      if (mounted) {
        setState(() {});
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('${DriveFileClipboard.name} copied. Paste into any Drive or device folder.')),
        );
      }
    } catch (error) {
      if (mounted) {
        setState(() => _error = error.toString());
      }
    }
  }

  Future<void> _pasteLocal() async {
    final path = _localPath, name = DriveFileClipboard.name, bytes = DriveFileClipboard.bytes;
    if (path == null || name == null || bytes == null) {
      return;
    }
    final safeName = name.split('/').last;
    final target = File('$path/$safeName');
    final targetExists = await target.exists();
    if (!mounted) {
      return;
    }
    if (targetExists) {
      final replace = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Replace existing file?'),
          content: Text('$safeName already exists. Replace it?'),
          actions: [
            TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
            FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Replace')),
          ],
        ),
      );
      if (replace != true) {
        return;
      }
    }
    try {
      await target.writeAsBytes(bytes, flush: true);
      await _loadLocal();
    } catch (error) {
      if (mounted) {
        setState(() => _error = 'Could not paste file: $error');
      }
    }
  }

  Future<void> _createLocalFolder() async {
    final path = _localPath;
    if (path == null) {
      return;
    }
    final controller = TextEditingController();
    final name = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('New folder'),
        content: TextField(controller: controller, autofocus: true, decoration: const InputDecoration(labelText: 'Folder name')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, controller.text.trim()), child: const Text('Create')),
        ],
      ),
    );
    controller.dispose();
    if (name == null || name.isEmpty || name.contains('/') || name == '.' || name == '..') {
      return;
    }
    try {
      await Directory('$path/$name').create();
      await _loadLocal();
    } catch (error) {
      if (mounted) {
        setState(() => _error = error.toString());
      }
    }
  }

  Future<void> _deleteLocal(FileSystemEntity entity) async {
    final name = entity.uri.pathSegments.where((part) => part.isNotEmpty).last;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Delete from device?'),
        content: Text('Delete $name? This cannot be undone.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Delete')),
        ],
      ),
    );
    if (confirmed != true) {
      return;
    }
    try {
      await entity.delete(recursive: entity is Directory);
      await _loadLocal();
    } catch (error) {
      if (mounted) {
        setState(() => _error = error.toString());
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final grouped = <String, List<_DriveSource>>{};
    for (final source in _sources) {
      grouped.putIfAbsent(source.account.id, () => []).add(source);
    }
    return Scaffold(
      body: SafeArea(
        child: CustomScrollView(
          slivers: [
            SliverPadding(
              padding: const EdgeInsets.fromLTRB(20, 20, 20, 16),
              sliver: SliverList.list(children: [
                Row(children: [
                  Expanded(child: Text('Drive & Files', style: Theme.of(context).textTheme.headlineMedium?.copyWith(fontWeight: FontWeight.w800))),
                  IconButton(tooltip: 'Refresh all accounts', onPressed: _loading ? null : _load, icon: const Icon(Icons.refresh_rounded)),
                ]),
                const SizedBox(height: 8),
                const Text('Manage files across Google Drive, Colab Local, and Android storage.'),
                const SizedBox(height: 14),
                Text('Quick switch', style: Theme.of(context).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700)),
                const SizedBox(height: 8),
                if (_loading)
                  const LinearProgressIndicator()
                else
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      for (final source in _sources)
                        ActionChip(
                          avatar: const Icon(Icons.cloud_outlined, size: 18),
                          label: Text('Drive · ${source.account.email} · ${_sessionNames[source.runtime.name] ?? source.runtime.id}', overflow: TextOverflow.ellipsis),
                          onPressed: () => _openDrive(source),
                        ),
                      for (final source in _sources)
                        ActionChip(
                          avatar: const Icon(Icons.terminal_rounded, size: 18),
                          label: Text('Local · ${source.account.email} · ${_sessionNames[source.runtime.name] ?? source.runtime.id}', overflow: TextOverflow.ellipsis),
                          onPressed: () => _openColabLocal(source),
                        ),
                      ActionChip(
                        avatar: const Icon(Icons.phone_android_rounded, size: 18),
                        label: const Text('Device storage'),
                        onPressed: _chooseLocalFolder,
                      ),
                    ],
                  ),
                if (_error != null) ...[
                  const SizedBox(height: 12),
                  Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
                ],
                const SizedBox(height: 18),
                Row(children: [
                  Expanded(child: Text('Google Drive', style: Theme.of(context).textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w800))),
                  Text('${_sources.length} runtimes', style: Theme.of(context).textTheme.labelMedium),
                ]),
              ]),
            ),
            if (_loading) const SliverToBoxAdapter(child: LinearProgressIndicator()),
            if (!_loading)
              SliverPadding(
                padding: const EdgeInsets.symmetric(horizontal: 20),
                sliver: SliverList(
                  delegate: SliverChildListDelegate([
                    for (final account in _accounts) ...[
                      Padding(
                        padding: const EdgeInsets.only(top: 12, bottom: 6),
                        child: Row(children: [
                          const Icon(Icons.account_circle_outlined),
                          const SizedBox(width: 8),
                          Expanded(child: Text(account.email, style: Theme.of(context).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700))),
                          Text('${grouped[account.id]?.length ?? 0}'),
                        ]),
                      ),
                      if (_accountErrors.containsKey(account.id))
                        Card(child: ListTile(leading: const Icon(Icons.info_outline_rounded), title: const Text('Drive list unavailable'), subtitle: Text(_accountErrors[account.id]!))),
                      for (final source in grouped[account.id] ?? const <_DriveSource>[])
                        Card(
                          child: ListTile(
                            leading: const CircleAvatar(child: Icon(Icons.cloud_done_rounded)),
                            title: Text(_sessionNames[source.runtime.name] ?? 'Colab · ${source.runtime.id}'),
                            subtitle: Text('${source.account.email} · ${source.runtime.variant.replaceFirst('VARIANT_', '')} · Open My Drive'),
                            trailing: const Icon(Icons.chevron_right_rounded),
                            onTap: () => _openDrive(source),
                          ),
                        ),
                    ],
                    if (_accounts.isEmpty)
                      const Padding(padding: EdgeInsets.all(16), child: Text('Add a Google account to see its Colab Drive mounts.')),
                  ]),
                ),
              ),
            SliverPadding(
              padding: const EdgeInsets.fromLTRB(20, 24, 20, 12),
              sliver: SliverList.list(children: [
                Row(children: [
                  Expanded(child: Text('Colab Local', style: Theme.of(context).textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w800))),
                  Text('${_sources.length} runtimes', style: Theme.of(context).textTheme.labelMedium),
                ]),
                const SizedBox(height: 8),
                const Text('Browse each runtime’s local /content storage. This is separate from Google Drive and is usually temporary.'),
              ]),
            ),
            if (_loading)
              const SliverToBoxAdapter(child: LinearProgressIndicator()),
            if (!_loading && _sources.isEmpty)
              const SliverToBoxAdapter(child: Padding(padding: EdgeInsets.symmetric(horizontal: 20, vertical: 8), child: Text('No active Colab runtimes available. Create a session to access Colab Local.'))),
            if (!_loading && _sources.isNotEmpty)
              SliverPadding(
                padding: const EdgeInsets.symmetric(horizontal: 20),
                sliver: SliverList(
                  delegate: SliverChildListDelegate([
                    for (final source in _sources)
                      Card(
                        child: ListTile(
                          leading: const CircleAvatar(child: Icon(Icons.terminal_rounded)),
                          title: Text(_sessionNames[source.runtime.name] ?? 'Colab · ${source.runtime.id}'),
                          subtitle: Text('${source.account.email} · /content'),
                          trailing: const Icon(Icons.chevron_right_rounded),
                          onTap: () => _openColabLocal(source),
                        ),
                      ),
                  ]),
                ),
              ),
            SliverPadding(
              padding: const EdgeInsets.fromLTRB(20, 24, 20, 12),
              sliver: SliverList.list(children: [
                Row(children: [
                  Expanded(child: Text('Device storage', style: Theme.of(context).textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w800))),
                  if (_localPath != null) ...[
                    IconButton(tooltip: 'Create folder', onPressed: _createLocalFolder, icon: const Icon(Icons.create_new_folder_outlined)),
                    IconButton(tooltip: 'Paste copied file', onPressed: DriveFileClipboard.hasFile ? _pasteLocal : null, icon: const Icon(Icons.content_paste_rounded)),
                  ],
                  FilledButton.tonalIcon(onPressed: _chooseLocalFolder, icon: const Icon(Icons.folder_open_rounded), label: Text(_localPath == null ? 'Open' : 'Change')),
                ]),
                if (_localPath != null) ...[
                  Row(children: [
                    IconButton(tooltip: 'Parent folder', onPressed: _localPath == _localRoot ? null : _localParent, icon: const Icon(Icons.arrow_upward_rounded)),
                    Expanded(child: Text(_localPath!, maxLines: 1, overflow: TextOverflow.ellipsis, style: Theme.of(context).textTheme.bodySmall)),
                    IconButton(tooltip: 'Refresh folder', onPressed: _localLoading ? null : _loadLocal, icon: const Icon(Icons.refresh_rounded)),
                  ]),
                ],
              ]),
            ),
            if (_localPath == null)
              const SliverToBoxAdapter(child: Padding(padding: EdgeInsets.fromLTRB(20, 0, 20, 24), child: Text('Choose a device folder to browse, copy, paste, and delete local files.')))
            else if (_localLoading)
              const SliverToBoxAdapter(child: LinearProgressIndicator())
            else if (_localEntries.isEmpty)
              const SliverToBoxAdapter(child: Padding(padding: EdgeInsets.fromLTRB(20, 0, 20, 24), child: Text('This device folder is empty.')))
            else
              SliverPadding(
                padding: const EdgeInsets.fromLTRB(20, 0, 20, 24),
                sliver: SliverList.separated(
                  itemCount: _localEntries.length,
                  separatorBuilder: (_, __) => const Divider(height: 1),
                  itemBuilder: (context, index) {
                    final entity = _localEntries[index];
                    final isDirectory = entity is Directory;
                    final name = entity.uri.pathSegments.where((part) => part.isNotEmpty).last;
                    return ListTile(
                      leading: Icon(isDirectory ? Icons.folder_rounded : Icons.insert_drive_file_outlined),
                      title: Text(name, maxLines: 1, overflow: TextOverflow.ellipsis),
                      subtitle: Text(isDirectory ? 'Folder' : 'Device file'),
                      onTap: isDirectory ? () => _openLocalFolder(entity) : null,
                      trailing: PopupMenuButton<String>(
                        onSelected: (value) {
                          if (value == 'copy' && entity is File) {
                            _copyLocalFile(entity);
                          }
                          if (value == 'delete') {
                            _deleteLocal(entity);
                          }
                        },
                        itemBuilder: (_) => [
                          if (!isDirectory) const PopupMenuItem(value: 'copy', child: Text('Copy')),
                          const PopupMenuItem(value: 'delete', child: Text('Delete')),
                        ],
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
