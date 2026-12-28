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
              TextField(
                controller: repositoryController,
                autofocus: true,
                decoration: const InputDecoration(
                  labelText: 'Repository URL or owner/repository',
                  hintText: 'https://github.com/owner/repo',
                ),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: branchController,
                decoration: const InputDecoration(labelText: 'Branch (optional)'),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: tokenController,
                obscureText: true,
                decoration: const InputDecoration(labelText: 'GitHub token (private repositories)'),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
          FilledButton(
            onPressed: () {
              final value = repositoryController.text.trim();
              if (value.isNotEmpty) {
                Navigator.pop(
                  context,
                  (
                    repository: value,
                    branch: branchController.text.trim(),
                    token: tokenController.text.trim(),
                  ),
                );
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
    setState(() {
      _busy = true;
      _cloneCompleted = 0;
      _cloneTotal = 0;
    });
    try {
      final clone = await _files.cloneGithubRepository(
        repository: result.repository,
        destination: root,
        branch: result.branch.isEmpty ? null : result.branch,
        token: result.token.isEmpty ? null : result.token,
        onProgress: (completed, total) {
          if (mounted) {
            setState(() {
              _cloneCompleted = completed;
              _cloneTotal = total;
            });
          }
        },
      );
      final now = DateTime.now();
      await _repository.save(ProjectRecord(
        id: id,
        name: result.repository.split('/').last.replaceFirst(RegExp(r'\.git$'
