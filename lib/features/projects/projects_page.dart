import 'dart:io';

import 'package:flutter/material.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';
import 'package:uuid/uuid.dart';

import '../../core/models/project_record.dart';
import '../../core/repositories/project_repository.dart';
import '../../core/services/project_files_service.dart';
import 'project_editor_page.dart';
import '../tasks/tasks_page.dart';

class ProjectsPage extends StatefulWidget {
  const ProjectsPage({super.key});

  @override
  State<ProjectsPage> createState() => _ProjectsPageState();
}

class _ProjectsPageState extends State<ProjectsPage> {
  final _repository = ProjectRepository();
  final _files = ProjectFilesService();
  List<ProjectRecord> _projects = const [];
  bool _loading = true;
  bool _busy = false;
  int _cloneCompleted = 0;
  int _cloneTotal = 0;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _files.close();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final projects = await _repository.listProjects();
      if (mounted) setState(() { _projects = projects; _loading = false; });
    } catch (error) {
      if (mounted) {
        setState(() => _loading = false);
        _message('Could not load projects: $error');
      }
    }
  }

  void _message(String value) {
    if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(value)));
  }

  Future<void> _createProject() async {
    final nameController = TextEditingController();
    final descriptionController = TextEditingController();
    final result = await showDialog<({String name, String description})>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('New project'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            TextField(controller: nameController, autofocus: true, decoration: const InputDecoration(labelText: 'Project name')),
            const SizedBox(height: 10),
            TextField(controller: descriptionController, decoration: const InputDecoration(labelText: 'Description (optional)')),
          ],
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
          FilledButton(
            onPressed: () {
              final name = nameController.text.trim();
              if (name.isNotEmpty) Navigator.pop(context, (name: name, description: descriptionController.text.trim()));
            },
            child: const Text('Create'),
          ),
        ],
      ),
    );
    nameController.dispose();
    descriptionController.dispose();
    if (result == null) return;
    try {
      final id = const Uuid().v4();
      final support = await getApplicationSupportDirectory();
      final root = Directory(p.join(support.path, 'projects', id));
      await root.create(recursive: true);
      final now = DateTime.now();
      await _repository.save(ProjectRecord(
        id: id,
        name: result.name,
        rootPath: root.path,
        description: result.description,
        createdAt: now,
        updatedAt: now,
      ));
      await _load();
    } catch (error) {
      _message('Could not create project: $error');
    }
  }

  Future<void> _cloneProject() async {
    final repositoryController = TextEditingController();
    final branchController = TextEditingController();
    final tokenController = TextEditingController();
    final result = await showDialog<({String repository, String branch, String token})>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Clone GitHub repository'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(controller: repositoryController, autofocus: true, decoration: const InputDecoration(labelText: 'Repository URL or owner/repository', hintText: 'https://github.com/owner/repo')),
              const SizedBox(height: 10),
              TextField(controller: branchController, decoration: const InputDecoration(labelText: 'Branch (optional)')),
              const SizedBox(height: 10),
              TextField(controller: tokenController, obscureText: true, decoration: const InputDecoration(labelText: 'GitHub token (private repositories)')),
            ],
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
          FilledButton(
            onPressed: () {
              final value = repositoryController.text.trim();
              if (value.isNotEmpty) {
                Navigator.pop(context, (repository: value, branch: branchController.text.trim(), token: tokenController.text.trim()));
              }
            },
            child: const Text('Clone'),
          ),
        ],
      ),
    );
    repositoryController.dispose();
    branchController.dispose();
    tokenController.dispose();
    if (result == null) return;

    final id = const Uuid().v4();
    final support = await getApplicationSupportDirectory();
    final root = p.join(support.path, 'projects', id);
    setState(() { _busy = true; _cloneCompleted = 0; _cloneTotal = 0; });
    try {
      final clone = await _files.cloneGithubRepository(
        repository: result.repository,
        destination: root,
        branch: result.branch.isEmpty ? null : result.branch,
        token: result.token.isEmpty ? null : result.token,
        onProgress: (completed, total) {
          if (mounted) setState(() { _cloneCompleted = completed; _cloneTotal = total; });
        },
      );
      final now = DateTime.now();
      await _repository.save(ProjectRecord(
        id: id,
        name: result.repository.split('/').last.replaceFirst(RegExp(r'\.git
      await _load();
      _message('Repository cloned successfully.');
    } catch (error) {
      try { await Directory(root).delete(recursive: true); } catch (_) {}
      _message('Clone failed: $error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _renameProject(ProjectRecord project) async {
    final controller = TextEditingController(text: project.name);
    final value = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Rename project'),
        content: TextField(controller: controller, autofocus: true, decoration: const InputDecoration(labelText: 'Project name')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, controller.text.trim()), child: const Text('Save')),
        ],
      ),
    );
    controller.dispose();
    if (value == null || value.isEmpty) return;
    await _repository.save(project.copyWith(name: value));
    await _load();
  }

  Future<void> _deleteProject(ProjectRecord project) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Delete project?'),
        content: Text('Delete "${project.name}" and all files stored inside it? This cannot be undone.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Delete')),
        ],
      ),
    );
    if (confirmed != true) return;
    try {
      final directory = Directory(project.rootPath);
      if (await directory.exists()) await directory.delete(recursive: true);
      await _repository.delete(project.id);
      await _load();
    } catch (error) {
      _message('Could not delete project: $error');
    }
  }

  Future<void> _open(ProjectRecord project) async {
    await Navigator.of(context).push(MaterialPageRoute(
      builder: (_) => ProjectWorkspacePage(project: project, files: _files),
    ));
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
                  Expanded(child: Text('Projects', style: Theme.of(context).textTheme.headlineMedium?.copyWith(fontWeight: FontWeight.w800))),
                  PopupMenuButton<String>(
                    enabled: !_busy,
                    onSelected: (value) {
                      if (value == 'new') {
                        _createProject();
                      } else if (value == 'clone') {
                        _cloneProject();
                      } else {
                        Navigator.of(context).push(MaterialPageRoute(builder: (_) => const TasksPage()));
                      }
                    },
                    itemBuilder: (_) => const [
                      PopupMenuItem(value: 'new', child: ListTile(leading: Icon(Icons.create_new_folder_outlined), title: Text('New project'))),
                      PopupMenuItem(value: 'clone', child: ListTile(leading: Icon(Icons.cloud_download_outlined), title: Text('Clone from GitHub'))),
                      PopupMenuItem(value: 'runner', child: ListTile(leading: Icon(Icons.play_circle_outline), title: Text('Script runner'))),
                    ],
                    child: const Padding(
                      padding: EdgeInsets.all(10),
                      child: Icon(Icons.add_circle_outline_rounded, size: 28),
                    ),
                  ),
                ]),
                const SizedBox(height: 8),
                const Text('Keep source files and folders together, clone complete GitHub repositories, and edit code directly in a project.'),
                if (_busy) ...[
                  const SizedBox(height: 16),
                  LinearProgressIndicator(value: _cloneTotal == 0 ? null : _cloneCompleted / _cloneTotal),
                  const SizedBox(height: 6),
                  Text(_cloneTotal == 0 ? 'Preparing repository…' : 'Downloading $_cloneCompleted of $_cloneTotal files'),
                ],
                const SizedBox(height: 12),
              ]),
            ),
            if (_loading)
              const SliverFillRemaining(hasScrollBody: false, child: Center(child: CircularProgressIndicator()))
            else if (_projects.isEmpty)
              SliverFillRemaining(
                hasScrollBody: false,
                child: Center(
                  child: Padding(
                    padding: const EdgeInsets.all(28),
                    child: Column(mainAxisSize: MainAxisSize.min, children: [
                      Icon(Icons.folder_copy_outlined, size: 58, color: Theme.of(context).colorScheme.primary),
                      const SizedBox(height: 12),
                      Text('No projects yet', style: Theme.of(context).textTheme.titleLarge),
                      const SizedBox(height: 6),
                      const Text('Create a blank project or clone a complete repository from GitHub.', textAlign: TextAlign.center),
                      const SizedBox(height: 18),
                      FilledButton.icon(onPressed: _busy ? null : _createProject, icon: const Icon(Icons.add), label: const Text('Create project')),
                      TextButton.icon(onPressed: _busy ? null : _cloneProject, icon: const Icon(Icons.cloud_download), label: const Text('Clone from GitHub')),
                    ]),
                  ),
                ),
              )
            else
              SliverPadding(
                padding: const EdgeInsets.fromLTRB(16, 0, 16, 24),
                sliver: SliverList.separated(
                  itemCount: _projects.length,
                  separatorBuilder: (_, __) => const SizedBox(height: 8),
                  itemBuilder: (context, index) {
                    final project = _projects[index];
                    return Card(
                      child: ListTile(
                        onTap: () => _open(project),
                        leading: const CircleAvatar(child: Icon(Icons.folder_open_rounded)),
                        title: Text(project.name, maxLines: 1, overflow: TextOverflow.ellipsis),
                        subtitle: Text(
                          project.sourceRepository == null
                              ? (project.description.isEmpty ? 'Local project' : project.description)
                              : 'GitHub · ${project.sourceRepository}',
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                        ),
                        trailing: PopupMenuButton<String>(
                          onSelected: (value) => value == 'rename' ? _renameProject(project) : _deleteProject(project),
                          itemBuilder: (_) => const [
                            PopupMenuItem(value: 'rename', child: Text('Rename')),
                            PopupMenuItem(value: 'delete', child: Text('Delete')),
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

class ProjectWorkspacePage extends StatefulWidget {
  const ProjectWorkspacePage({super.key, required this.project, required this.files});

  final ProjectRecord project;
  final ProjectFilesService files;

  @override
  State<ProjectWorkspacePage> createState() => _ProjectWorkspacePageState();
}

class _ProjectWorkspacePageState extends State<ProjectWorkspacePage> {
  String _directory = '';
  List<FileSystemEntity> _entries = const [];
  bool _loading = true;
  bool _pulling = false;
  int _pullCompleted = 0;
  int _pullTotal = 0;
  final _repository = ProjectRepository();

  @override
  void initState() {
    super.initState();
    _refresh();
  }

  Future<void> _pullProject() async {
    final repositoryUrl = widget.project.sourceRepository;
    if (repositoryUrl == null || _pulling) return;
    final branchController = TextEditingController(text: widget.project.sourceBranch ?? '');
    final tokenController = TextEditingController();
    final credentials = await showDialog<({String branch, String token})>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Pull from GitHub'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            TextField(
              controller: branchController,
              decoration: const InputDecoration(labelText: 'Branch', hintText: 'Leave blank to use default'),
            ),
            const SizedBox(height: 8),
            TextField(
              controller: tokenController,
              obscureText: true,
              decoration: const InputDecoration(labelText: 'GitHub token (private repositories)'),
            ),
            const SizedBox(height: 8),
            const Text(
              'Local edits are checked before files are updated. Changed files that would conflict are preserved.',
              style: TextStyle(fontSize: 12),
            ),
          ],
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(dialogContext), child: const Text('Cancel')),
          FilledButton(
            onPressed: () => Navigator.pop(
              dialogContext,
              (branch: branchController.text.trim(), token: tokenController.text.trim()),
            ),
            child: const Text('Pull'),
          ),
        ],
      ),
    );
    branchController.dispose();
    tokenController.dispose();
    if (credentials == null) return;

    setState(() {
      _pulling = true;
      _pullCompleted = 0;
      _pullTotal = 0;
    });
    try {
      final baseline = await _repository.getSyncFiles(widget.project.id);
      final result = await widget.files.pullGithubRepository(
        repository: repositoryUrl,
        destination: widget.project.rootPath,
        baseFiles: baseline,
        branch: credentials.branch.isEmpty ? null : credentials.branch,
        token: credentials.token.isEmpty ? null : credentials.token,
        onProgress: (completed, total) {
          if (mounted) {
            setState(() {
              _pullCompleted = completed;
              _pullTotal = total;
            });
          }
        },
      );
      await _repository.saveSyncState(
        projectId: widget.project.id,
        commitSha: result.commitSha,
        files: result.files,
      );
      await _repository.save(widget.project.copyWith(
        sourceBranch: result.branch,
        lastSyncedCommit: result.commitSha,
      ));
      await _refresh();
      if (!mounted) return;
      final summary = StringBuffer()
        ..writeln('Branch: ${result.branch}')
        ..writeln('Updated: ${result.updatedFiles.length}')
        ..writeln('Added: ${result.addedFiles.length}')
        ..writeln('Deleted: ${result.deletedFiles.length}')
        ..writeln('Local-only edits preserved: ${result.preservedLocalChanges.length}')
        ..writeln('Conflicts preserved: ${result.conflicts.length}');
      if (result.conflicts.isNotEmpty) {
        summary
          ..writeln()
          ..writeln('Resolve these files manually before the next Pull:')
          ..write(result.conflicts.take(12).join('\n'));
        if (result.conflicts.length > 12) {
          summary.write('\n…and ${result.conflicts.length - 12} more');
        }
      }
      await showDialog<void>(
        context: context,
        builder: (dialogContext) => AlertDialog(
          title: const Text('Pull completed'),
          content: SingleChildScrollView(child: Text(summary.toString())),
          actions: [
            FilledButton(
              onPressed: () => Navigator.pop(dialogContext),
              child: const Text('Done'),
            ),
          ],
        ),
      );
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Pull failed: $error')),
        );
      }
    } finally {
      if (mounted) setState(() => _pulling = false);
    }
  }

  Future<void> _refresh() async {
    setState(() => _loading = true);
    try {
      final entries = await widget.files.listDirectory(widget.project.rootPath, _directory);
      if (mounted) setState(() { _entries = entries; _loading = false; });
    } catch (error) {
      if (mounted) {
        setState(() => _loading = false);
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(error.toString())));
      }
    }
  }

  String _relative(FileSystemEntity entity) => p.relative(entity.path, from: widget.project.rootPath).replaceAll('\\', '/');

  Future<String?> _nameDialog({required String title, String initial = '', required String label}) async {
    final controller = TextEditingController(text: initial);
    final value = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(title),
        content: TextField(controller: controller, autofocus: true, decoration: InputDecoration(labelText: label)),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, controller.text.trim()), child: const Text('Save')),
        ],
      ),
    );
    controller.dispose();
    return value;
  }

  Future<void> _createEntry(bool folder) async {
    final name = await _nameDialog(title: folder ? 'New folder' : 'New file', label: folder ? 'Folder name' : 'File name');
    if (name == null || name.isEmpty) return;
    try {
      final relative = _directory.isEmpty ? name : '$_directory/$name';
      if (folder) {
        await widget.files.createProjectDirectory(
          _directory.isEmpty ? widget.project.rootPath : p.join(widget.project.rootPath, _directory),
          name,
        );
      } else {
        await widget.files.createProjectFile(widget.project.rootPath, relative);
      }
      await _refresh();
    } catch (error) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Could not create item: $error')));
    }
  }

  Future<void> _openEntry(FileSystemEntity entity) async {
    if (entity is Directory) {
      setState(() => _directory = _relative(entity));
      await _refresh();
      return;
    }
    if (entity is File) {
      try {
        final length = await entity.length();
        if (length > 2 * 1024 * 1024) {
          throw const FormatException('Files larger than 2 MB cannot be opened in the built-in text editor.');
        }
        await entity.readAsString();
        if (!mounted) return;
        await Navigator.of(context).push(MaterialPageRoute(builder: (_) => ProjectEditorPage(file: entity)));
        await _refresh();
      } catch (error) {
        if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Cannot open this file as text: $error')));
      }
    }
  }

  Future<void> _rename(FileSystemEntity entity) async {
    final oldName = p.basename(entity.path);
    final newName = await _nameDialog(title: 'Rename item', initial: oldName, label: 'New name');
    if (newName == null || newName.isEmpty || newName == oldName) return;
    if (newName.contains('/') || newName.contains('\\') || newName == '.' || newName == '..') {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Enter a valid name.')));
      return;
    }
    try {
      final target = p.join(p.dirname(entity.path), newName);
      if (await FileSystemEntity.type(target) != FileSystemEntityType.notFound) {
        throw const FileSystemException('An item with that name already exists.');
      }
      await entity.rename(target);
      await _refresh();
    } catch (error) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Rename failed: $error')));
    }
  }

  Future<void> _delete(FileSystemEntity entity) async {
    final isFolder = entity is Directory;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text('Delete ${isFolder ? 'folder' : 'file'}?'),
        content: Text('Delete "${p.basename(entity.path)}"${isFolder ? ' and everything inside it' : ''}?'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Delete')),
        ],
      ),
    );
    if (confirmed != true) return;
    try {
      await widget.files.deleteEntry(widget.project.rootPath, _relative(entity));
      await _refresh();
    } catch (error) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Delete failed: $error')));
    }
  }

  @override
  Widget build(BuildContext context) {
    final parts = _directory.isEmpty ? <String>[] : _directory.split('/');
    return Scaffold(
      appBar: AppBar(
        title: Text(widget.project.name, maxLines: 1, overflow: TextOverflow.ellipsis),
        actions: [
          if (widget.project.sourceRepository != null)
            IconButton(
              tooltip: 'Pull latest changes from GitHub',
              onPressed: _pulling ? null : _pullProject,
              icon: _pulling
                  ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.sync_rounded),
            ),
          PopupMenuButton<String>(
            enabled: !_pulling,
            onSelected: (value) => _createEntry(value == 'folder'),
            itemBuilder: (_) => const [
              PopupMenuItem(value: 'file', child: ListTile(leading: Icon(Icons.note_add_outlined), title: Text('New file'))),
              PopupMenuItem(value: 'folder', child: ListTile(leading: Icon(Icons.create_new_folder_outlined), title: Text('New folder'))),
            ],
          ),
        ],
      ),
      body: Column(
        children: [
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(children: [
              TextButton.icon(
                onPressed: _directory.isEmpty ? null : () { setState(() => _directory = ''); _refresh(); },
                icon: const Icon(Icons.home_outlined, size: 18),
                label: const Text('Root'),
              ),
              for (var i = 0; i < parts.length; i++)
                TextButton(
                  onPressed: () {
                    setState(() => _directory = parts.take(i + 1).join('/'));
                    _refresh();
                  },
                  child: Text(parts[i]),
                ),
            ]),
          ),
          const Divider(height: 1),
          if (_pulling)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 4),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  LinearProgressIndicator(
                    value: _pullTotal == 0 ? null : _pullCompleted / _pullTotal,
                  ),
                  const SizedBox(height: 4),
                  Text(
                    _pullTotal == 0 ? 'Checking GitHub changes…' : 'Checking $_pullCompleted of $_pullTotal files',
                    style: Theme.of(context).textTheme.labelSmall,
                  ),
                ],
              ),
            ),
          Expanded(
            child: _loading
                ? const Center(child: CircularProgressIndicator())
                : _entries.isEmpty
                    ? Center(
                        child: Column(mainAxisSize: MainAxisSize.min, children: [
                          const Icon(Icons.folder_open_outlined, size: 48),
                          const SizedBox(height: 8),
                          const Text('This folder is empty'),
                          const SizedBox(height: 12),
                          Wrap(spacing: 8, children: [
                            OutlinedButton.icon(onPressed: () => _createEntry(true), icon: const Icon(Icons.create_new_folder_outlined), label: const Text('Folder')),
                            FilledButton.icon(onPressed: () => _createEntry(false), icon: const Icon(Icons.note_add_outlined), label: const Text('File')),
                          ]),
                        ]),
                      )
                    : ListView.separated(
                        itemCount: _entries.length,
                        separatorBuilder: (_, __) => const Divider(height: 1, indent: 68),
                        itemBuilder: (context, index) {
                          final entity = _entries[index];
                          final folder = entity is Directory;
                          return ListTile(
                            leading: Icon(folder ? Icons.folder_rounded : Icons.insert_drive_file_outlined),
                            title: Text(p.basename(entity.path), maxLines: 1, overflow: TextOverflow.ellipsis),
                            subtitle: folder ? const Text('Folder') : Text(p.extension(entity.path).isEmpty ? 'File' : p.extension(entity.path).substring(1).toUpperCase()),
                            onTap: () => _openEntry(entity),
                            trailing: PopupMenuButton<String>(
                              onSelected: (value) => value == 'rename' ? _rename(entity) : _delete(entity),
                              itemBuilder: (_) => const [
                                PopupMenuItem(value: 'rename', child: Text('Rename')),
                                PopupMenuItem(value: 'delete', child: Text('Delete')),
                              ],
                            ),
                          );
                        },
                      ),
          ),
        ],
      ),
    );
  }
}
), ''),
        rootPath: root,
        sourceRepository: result.repository,
        sourceBranch: result.branch.isEmpty ? null : result.branch,
        createdAt: now,
        updatedAt: now,
      ));
      await _load();
      _message('Repository cloned successfully.');
    } catch (error) {
      try { await Directory(root).delete(recursive: true); } catch (_) {}
      _message('Clone failed: $error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _renameProject(ProjectRecord project) async {
    final controller = TextEditingController(text: project.name);
    final value = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Rename project'),
        content: TextField(controller: controller, autofocus: true, decoration: const InputDecoration(labelText: 'Project name')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, controller.text.trim()), child: const Text('Save')),
        ],
      ),
    );
    controller.dispose();
    if (value == null || value.isEmpty) return;
    await _repository.save(project.copyWith(name: value));
    await _load();
  }

  Future<void> _deleteProject(ProjectRecord project) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Delete project?'),
        content: Text('Delete "${project.name}" and all files stored inside it? This cannot be undone.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Delete')),
        ],
      ),
    );
    if (confirmed != true) return;
    try {
      final directory = Directory(project.rootPath);
      if (await directory.exists()) await directory.delete(recursive: true);
      await _repository.delete(project.id);
      await _load();
    } catch (error) {
      _message('Could not delete project: $error');
    }
  }

  Future<void> _open(ProjectRecord project) async {
    await Navigator.of(context).push(MaterialPageRoute(
      builder: (_) => ProjectWorkspacePage(project: project, files: _files),
    ));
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
                  Expanded(child: Text('Projects', style: Theme.of(context).textTheme.headlineMedium?.copyWith(fontWeight: FontWeight.w800))),
                  PopupMenuButton<String>(
                    enabled: !_busy,
                    onSelected: (value) => value == 'new' ? _createProject() : _cloneProject(),
                    itemBuilder: (_) => const [
                      PopupMenuItem(value: 'new', child: ListTile(leading: Icon(Icons.create_new_folder_outlined), title: Text('New project'))),
                      PopupMenuItem(value: 'clone', child: ListTile(leading: Icon(Icons.cloud_download_outlined), title: Text('Clone from GitHub'))),
                    ],
                    child: const Padding(
                      padding: EdgeInsets.all(10),
                      child: Icon(Icons.add_circle_outline_rounded, size: 28),
                    ),
                  ),
                ]),
                const SizedBox(height: 8),
                const Text('Keep source files and folders together, clone complete GitHub repositories, and edit code directly in a project.'),
                if (_busy) ...[
                  const SizedBox(height: 16),
                  LinearProgressIndicator(value: _cloneTotal == 0 ? null : _cloneCompleted / _cloneTotal),
                  const SizedBox(height: 6),
                  Text(_cloneTotal == 0 ? 'Preparing repository…' : 'Downloading $_cloneCompleted of $_cloneTotal files'),
                ],
                const SizedBox(height: 12),
              ]),
            ),
            if (_loading)
              const SliverFillRemaining(hasScrollBody: false, child: Center(child: CircularProgressIndicator()))
            else if (_projects.isEmpty)
              SliverFillRemaining(
                hasScrollBody: false,
                child: Center(
                  child: Padding(
                    padding: const EdgeInsets.all(28),
                    child: Column(mainAxisSize: MainAxisSize.min, children: [
                      Icon(Icons.folder_copy_outlined, size: 58, color: Theme.of(context).colorScheme.primary),
                      const SizedBox(height: 12),
                      Text('No projects yet', style: Theme.of(context).textTheme.titleLarge),
                      const SizedBox(height: 6),
                      const Text('Create a blank project or clone a complete repository from GitHub.', textAlign: TextAlign.center),
                      const SizedBox(height: 18),
                      FilledButton.icon(onPressed: _busy ? null : _createProject, icon: const Icon(Icons.add), label: const Text('Create project')),
                      TextButton.icon(onPressed: _busy ? null : _cloneProject, icon: const Icon(Icons.cloud_download), label: const Text('Clone from GitHub')),
                    ]),
                  ),
                ),
              )
            else
              SliverPadding(
                padding: const EdgeInsets.fromLTRB(16, 0, 16, 24),
                sliver: SliverList.separated(
                  itemCount: _projects.length,
                  separatorBuilder: (_, __) => const SizedBox(height: 8),
                  itemBuilder: (context, index) {
                    final project = _projects[index];
                    return Card(
                      child: ListTile(
                        onTap: () => _open(project),
                        leading: const CircleAvatar(child: Icon(Icons.folder_open_rounded)),
                        title: Text(project.name, maxLines: 1, overflow: TextOverflow.ellipsis),
                        subtitle: Text(
                          project.sourceRepository == null
                              ? (project.description.isEmpty ? 'Local project' : project.description)
                              : 'GitHub · ${project.sourceRepository}',
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                        ),
                        trailing: PopupMenuButton<String>(
                          onSelected: (value) => value == 'rename' ? _renameProject(project) : _deleteProject(project),
                          itemBuilder: (_) => const [
                            PopupMenuItem(value: 'rename', child: Text('Rename')),
                            PopupMenuItem(value: 'delete', child: Text('Delete')),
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

), ''),
        rootPath: root,
        sourceRepository: result.repository,
        sourceBranch: clone.branch,
        lastSyncedCommit: clone.commitSha,
        createdAt: now,
        updatedAt: now,
      ));
      await _repository.saveSyncState(
        projectId: id,
        commitSha: clone.commitSha,
        files: clone.files,
      );
      await _load();
      _message('Repository cloned successfully.');
    } catch (error) {
      try { await Directory(root).delete(recursive: true); } catch (_) {}
      _message('Clone failed: $error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _renameProject(ProjectRecord project) async {
    final controller = TextEditingController(text: project.name);
    final value = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Rename project'),
        content: TextField(controller: controller, autofocus: true, decoration: const InputDecoration(labelText: 'Project name')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, controller.text.trim()), child: const Text('Save')),
        ],
      ),
    );
    controller.dispose();
    if (value == null || value.isEmpty) return;
    await _repository.save(project.copyWith(name: value));
    await _load();
  }

  Future<void> _deleteProject(ProjectRecord project) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Delete project?'),
        content: Text('Delete "${project.name}" and all files stored inside it? This cannot be undone.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Delete')),
        ],
      ),
    );
    if (confirmed != true) return;
    try {
      final directory = Directory(project.rootPath);
      if (await directory.exists()) await directory.delete(recursive: true);
      await _repository.delete(project.id);
      await _load();
    } catch (error) {
      _message('Could not delete project: $error');
    }
  }

  Future<void> _open(ProjectRecord project) async {
    await Navigator.of(context).push(MaterialPageRoute(
      builder: (_) => ProjectWorkspacePage(project: project, files: _files),
    ));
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
                  Expanded(child: Text('Projects', style: Theme.of(context).textTheme.headlineMedium?.copyWith(fontWeight: FontWeight.w800))),
                  PopupMenuButton<String>(
                    enabled: !_busy,
                    onSelected: (value) {
                      if (value == 'new') {
                        _createProject();
                      } else if (value == 'clone') {
                        _cloneProject();
                      } else {
                        Navigator.of(context).push(MaterialPageRoute(builder: (_) => const TasksPage()));
                      }
                    },
                    itemBuilder: (_) => const [
                      PopupMenuItem(value: 'new', child: ListTile(leading: Icon(Icons.create_new_folder_outlined), title: Text('New project'))),
                      PopupMenuItem(value: 'clone', child: ListTile(leading: Icon(Icons.cloud_download_outlined), title: Text('Clone from GitHub'))),
                      PopupMenuItem(value: 'runner', child: ListTile(leading: Icon(Icons.play_circle_outline), title: Text('Script runner'))),
                    ],
                    child: const Padding(
                      padding: EdgeInsets.all(10),
                      child: Icon(Icons.add_circle_outline_rounded, size: 28),
                    ),
                  ),
                ]),
                const SizedBox(height: 8),
                const Text('Keep source files and folders together, clone complete GitHub repositories, and edit code directly in a project.'),
                if (_busy) ...[
                  const SizedBox(height: 16),
                  LinearProgressIndicator(value: _cloneTotal == 0 ? null : _cloneCompleted / _cloneTotal),
                  const SizedBox(height: 6),
                  Text(_cloneTotal == 0 ? 'Preparing repository…' : 'Downloading $_cloneCompleted of $_cloneTotal files'),
                ],
                const SizedBox(height: 12),
              ]),
            ),
            if (_loading)
              const SliverFillRemaining(hasScrollBody: false, child: Center(child: CircularProgressIndicator()))
            else if (_projects.isEmpty)
              SliverFillRemaining(
                hasScrollBody: false,
                child: Center(
                  child: Padding(
                    padding: const EdgeInsets.all(28),
                    child: Column(mainAxisSize: MainAxisSize.min, children: [
                      Icon(Icons.folder_copy_outlined, size: 58, color: Theme.of(context).colorScheme.primary),
                      const SizedBox(height: 12),
                      Text('No projects yet', style: Theme.of(context).textTheme.titleLarge),
                      const SizedBox(height: 6),
                      const Text('Create a blank project or clone a complete repository from GitHub.', textAlign: TextAlign.center),
                      const SizedBox(height: 18),
                      FilledButton.icon(onPressed: _busy ? null : _createProject, icon: const Icon(Icons.add), label: const Text('Create project')),
                      TextButton.icon(onPressed: _busy ? null : _cloneProject, icon: const Icon(Icons.cloud_download), label: const Text('Clone from GitHub')),
                    ]),
                  ),
                ),
              )
            else
              SliverPadding(
                padding: const EdgeInsets.fromLTRB(16, 0, 16, 24),
                sliver: SliverList.separated(
                  itemCount: _projects.length,
                  separatorBuilder: (_, __) => const SizedBox(height: 8),
                  itemBuilder: (context, index) {
                    final project = _projects[index];
                    return Card(
                      child: ListTile(
                        onTap: () => _open(project),
                        leading: const CircleAvatar(child: Icon(Icons.folder_open_rounded)),
                        title: Text(project.name, maxLines: 1, overflow: TextOverflow.ellipsis),
                        subtitle: Text(
                          project.sourceRepository == null
                              ? (project.description.isEmpty ? 'Local project' : project.description)
                              : 'GitHub · ${project.sourceRepository}',
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                        ),
                        trailing: PopupMenuButton<String>(
                          onSelected: (value) => value == 'rename' ? _renameProject(project) : _deleteProject(project),
                          itemBuilder: (_) => const [
                            PopupMenuItem(value: 'rename', child: Text('Rename')),
                            PopupMenuItem(value: 'delete', child: Text('Delete')),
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

class ProjectWorkspacePage extends StatefulWidget {
  const ProjectWorkspacePage({super.key, required this.project, required this.files});

  final ProjectRecord project;
  final ProjectFilesService files;

  @override
  State<ProjectWorkspacePage> createState() => _ProjectWorkspacePageState();
}

class _ProjectWorkspacePageState extends State<ProjectWorkspacePage> {
  String _directory = '';
  List<FileSystemEntity> _entries = const [];
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _refresh();
  }

  Future<void> _refresh() async {
    setState(() => _loading = true);
    try {
      final entries = await widget.files.listDirectory(widget.project.rootPath, _directory);
      if (mounted) setState(() { _entries = entries; _loading = false; });
    } catch (error) {
      if (mounted) {
        setState(() => _loading = false);
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(error.toString())));
      }
    }
  }

  String _relative(FileSystemEntity entity) => p.relative(entity.path, from: widget.project.rootPath).replaceAll('\\', '/');

  Future<String?> _nameDialog({required String title, String initial = '', required String label}) async {
    final controller = TextEditingController(text: initial);
    final value = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(title),
        content: TextField(controller: controller, autofocus: true, decoration: InputDecoration(labelText: label)),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, controller.text.trim()), child: const Text('Save')),
        ],
      ),
    );
    controller.dispose();
    return value;
  }

  Future<void> _createEntry(bool folder) async {
    final name = await _nameDialog(title: folder ? 'New folder' : 'New file', label: folder ? 'Folder name' : 'File name');
    if (name == null || name.isEmpty) return;
    try {
      final relative = _directory.isEmpty ? name : '$_directory/$name';
      if (folder) {
        await widget.files.createProjectDirectory(
          _directory.isEmpty ? widget.project.rootPath : p.join(widget.project.rootPath, _directory),
          name,
        );
      } else {
        await widget.files.createProjectFile(widget.project.rootPath, relative);
      }
      await _refresh();
    } catch (error) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Could not create item: $error')));
    }
  }

  Future<void> _openEntry(FileSystemEntity entity) async {
    if (entity is Directory) {
      setState(() => _directory = _relative(entity));
      await _refresh();
      return;
    }
    if (entity is File) {
      try {
        final length = await entity.length();
        if (length > 2 * 1024 * 1024) {
          throw const FormatException('Files larger than 2 MB cannot be opened in the built-in text editor.');
        }
        await entity.readAsString();
        if (!mounted) return;
        await Navigator.of(context).push(MaterialPageRoute(builder: (_) => ProjectEditorPage(file: entity)));
        await _refresh();
      } catch (error) {
        if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Cannot open this file as text: $error')));
      }
    }
  }

  Future<void> _rename(FileSystemEntity entity) async {
    final oldName = p.basename(entity.path);
    final newName = await _nameDialog(title: 'Rename item', initial: oldName, label: 'New name');
    if (newName == null || newName.isEmpty || newName == oldName) return;
    if (newName.contains('/') || newName.contains('\\') || newName == '.' || newName == '..') {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Enter a valid name.')));
      return;
    }
    try {
      final target = p.join(p.dirname(entity.path), newName);
      if (await FileSystemEntity.type(target) != FileSystemEntityType.notFound) {
        throw const FileSystemException('An item with that name already exists.');
      }
      await entity.rename(target);
      await _refresh();
    } catch (error) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Rename failed: $error')));
    }
  }

  Future<void> _delete(FileSystemEntity entity) async {
    final isFolder = entity is Directory;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text('Delete ${isFolder ? 'folder' : 'file'}?'),
        content: Text('Delete "${p.basename(entity.path)}"${isFolder ? ' and everything inside it' : ''}?'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Delete')),
        ],
      ),
    );
    if (confirmed != true) return;
    try {
      await widget.files.deleteEntry(widget.project.rootPath, _relative(entity));
      await _refresh();
    } catch (error) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Delete failed: $error')));
    }
  }

  @override
  Widget build(BuildContext context) {
    final parts = _directory.isEmpty ? <String>[] : _directory.split('/');
    return Scaffold(
      appBar: AppBar(
        title: Text(widget.project.name, maxLines: 1, overflow: TextOverflow.ellipsis),
        actions: [
          PopupMenuButton<String>(
            onSelected: (value) => _createEntry(value == 'folder'),
            itemBuilder: (_) => const [
              PopupMenuItem(value: 'file', child: ListTile(leading: Icon(Icons.note_add_outlined), title: Text('New file'))),
              PopupMenuItem(value: 'folder', child: ListTile(leading: Icon(Icons.create_new_folder_outlined), title: Text('New folder'))),
            ],
          ),
        ],
      ),
      body: Column(
        children: [
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(children: [
              TextButton.icon(
                onPressed: _directory.isEmpty ? null : () { setState(() => _directory = ''); _refresh(); },
                icon: const Icon(Icons.home_outlined, size: 18),
                label: const Text('Root'),
              ),
              for (var i = 0; i < parts.length; i++)
                TextButton(
                  onPressed: () {
                    setState(() => _directory = parts.take(i + 1).join('/'));
                    _refresh();
                  },
                  child: Text(parts[i]),
                ),
            ]),
          ),
          const Divider(height: 1),
          Expanded(
            child: _loading
                ? const Center(child: CircularProgressIndicator())
                : _entries.isEmpty
                    ? Center(
                        child: Column(mainAxisSize: MainAxisSize.min, children: [
                          const Icon(Icons.folder_open_outlined, size: 48),
                          const SizedBox(height: 8),
                          const Text('This folder is empty'),
                          const SizedBox(height: 12),
                          Wrap(spacing: 8, children: [
                            OutlinedButton.icon(onPressed: () => _createEntry(true), icon: const Icon(Icons.create_new_folder_outlined), label: const Text('Folder')),
                            FilledButton.icon(onPressed: () => _createEntry(false), icon: const Icon(Icons.note_add_outlined), label: const Text('File')),
                          ]),
                        ]),
                      )
                    : ListView.separated(
                        itemCount: _entries.length,
                        separatorBuilder: (_, __) => const Divider(height: 1, indent: 68),
                        itemBuilder: (context, index) {
                          final entity = _entries[index];
                          final folder = entity is Directory;
                          return ListTile(
                            leading: Icon(folder ? Icons.folder_rounded : Icons.insert_drive_file_outlined),
                            title: Text(p.basename(entity.path), maxLines: 1, overflow: TextOverflow.ellipsis),
                            subtitle: folder ? const Text('Folder') : Text(p.extension(entity.path).isEmpty ? 'File' : p.extension(entity.path).substring(1).toUpperCase()),
                            onTap: () => _openEntry(entity),
                            trailing: PopupMenuButton<String>(
                              onSelected: (value) => value == 'rename' ? _rename(entity) : _delete(entity),
                              itemBuilder: (_) => const [
                                PopupMenuItem(value: 'rename', child: Text('Rename')),
                                PopupMenuItem(value: 'delete', child: Text('Delete')),
                              ],
                            ),
                          );
                        },
                      ),
          ),
        ],
      ),
    );
  }
}
), ''),
        rootPath: root,
        sourceRepository: result.repository,
        sourceBranch: result.branch.isEmpty ? null : result.branch,
        createdAt: now,
        updatedAt: now,
      ));
      await _load();
      _message('Repository cloned successfully.');
    } catch (error) {
      try { await Directory(root).delete(recursive: true); } catch (_) {}
      _message('Clone failed: $error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _renameProject(ProjectRecord project) async {
    final controller = TextEditingController(text: project.name);
    final value = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Rename project'),
        content: TextField(controller: controller, autofocus: true, decoration: const InputDecoration(labelText: 'Project name')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, controller.text.trim()), child: const Text('Save')),
        ],
      ),
    );
    controller.dispose();
    if (value == null || value.isEmpty) return;
    await _repository.save(project.copyWith(name: value));
    await _load();
  }

  Future<void> _deleteProject(ProjectRecord project) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Delete project?'),
        content: Text('Delete "${project.name}" and all files stored inside it? This cannot be undone.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Delete')),
        ],
      ),
    );
    if (confirmed != true) return;
    try {
      final directory = Directory(project.rootPath);
      if (await directory.exists()) await directory.delete(recursive: true);
      await _repository.delete(project.id);
      await _load();
    } catch (error) {
      _message('Could not delete project: $error');
    }
  }

  Future<void> _open(ProjectRecord project) async {
    await Navigator.of(context).push(MaterialPageRoute(
      builder: (_) => ProjectWorkspacePage(project: project, files: _files),
    ));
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
                  Expanded(child: Text('Projects', style: Theme.of(context).textTheme.headlineMedium?.copyWith(fontWeight: FontWeight.w800))),
                  PopupMenuButton<String>(
                    enabled: !_busy,
                    onSelected: (value) => value == 'new' ? _createProject() : _cloneProject(),
                    itemBuilder: (_) => const [
                      PopupMenuItem(value: 'new', child: ListTile(leading: Icon(Icons.create_new_folder_outlined), title: Text('New project'))),
                      PopupMenuItem(value: 'clone', child: ListTile(leading: Icon(Icons.cloud_download_outlined), title: Text('Clone from GitHub'))),
                    ],
                    child: const Padding(
                      padding: EdgeInsets.all(10),
                      child: Icon(Icons.add_circle_outline_rounded, size: 28),
                    ),
                  ),
                ]),
                const SizedBox(height: 8),
                const Text('Keep source files and folders together, clone complete GitHub repositories, and edit code directly in a project.'),
                if (_busy) ...[
                  const SizedBox(height: 16),
                  LinearProgressIndicator(value: _cloneTotal == 0 ? null : _cloneCompleted / _cloneTotal),
                  const SizedBox(height: 6),
                  Text(_cloneTotal == 0 ? 'Preparing repository…' : 'Downloading $_cloneCompleted of $_cloneTotal files'),
                ],
                const SizedBox(height: 12),
              ]),
            ),
            if (_loading)
              const SliverFillRemaining(hasScrollBody: false, child: Center(child: CircularProgressIndicator()))
            else if (_projects.isEmpty)
              SliverFillRemaining(
                hasScrollBody: false,
                child: Center(
                  child: Padding(
                    padding: const EdgeInsets.all(28),
                    child: Column(mainAxisSize: MainAxisSize.min, children: [
                      Icon(Icons.folder_copy_outlined, size: 58, color: Theme.of(context).colorScheme.primary),
                      const SizedBox(height: 12),
                      Text('No projects yet', style: Theme.of(context).textTheme.titleLarge),
                      const SizedBox(height: 6),
                      const Text('Create a blank project or clone a complete repository from GitHub.', textAlign: TextAlign.center),
                      const SizedBox(height: 18),
                      FilledButton.icon(onPressed: _busy ? null : _createProject, icon: const Icon(Icons.add), label: const Text('Create project')),
                      TextButton.icon(onPressed: _busy ? null : _cloneProject, icon: const Icon(Icons.cloud_download), label: const Text('Clone from GitHub')),
                    ]),
                  ),
                ),
              )
            else
              SliverPadding(
                padding: const EdgeInsets.fromLTRB(16, 0, 16, 24),
                sliver: SliverList.separated(
                  itemCount: _projects.length,
                  separatorBuilder: (_, __) => const SizedBox(height: 8),
                  itemBuilder: (context, index) {
                    final project = _projects[index];
                    return Card(
                      child: ListTile(
                        onTap: () => _open(project),
                        leading: const CircleAvatar(child: Icon(Icons.folder_open_rounded)),
                        title: Text(project.name, maxLines: 1, overflow: TextOverflow.ellipsis),
                        subtitle: Text(
                          project.sourceRepository == null
                              ? (project.description.isEmpty ? 'Local project' : project.description)
                              : 'GitHub · ${project.sourceRepository}',
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                        ),
                        trailing: PopupMenuButton<String>(
                          onSelected: (value) => value == 'rename' ? _renameProject(project) : _deleteProject(project),
                          itemBuilder: (_) => const [
                            PopupMenuItem(value: 'rename', child: Text('Rename')),
                            PopupMenuItem(value: 'delete', child: Text('Delete')),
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

