import 'dart:typed_data';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../../core/models/colab_file_entry.dart';
import '../../core/models/colab_runtime.dart';
import '../../core/services/colab_api_client.dart';
import '../../core/services/colab_files_service.dart';

class DriveFileClipboard {
  static String? name;
  static Uint8List? bytes;

  static bool get hasFile => name != null && bytes != null;
}

class DriveBrowserDialog extends StatefulWidget {
  const DriveBrowserDialog({
    super.key,
    required this.runtime,
    required this.colabApi,
    this.rootPath = 'content/drive/MyDrive',
    this.title = 'Google Drive',
  });

  final ColabRuntime runtime;
  final ColabApiClient colabApi;
  final String rootPath;
  final String title;

  @override
  State<DriveBrowserDialog> createState() => _DriveBrowserDialogState();
}

class _DriveBrowserDialogState extends State<DriveBrowserDialog> {
  late final ColabFilesService _files;
  String get _root => widget.rootPath;
  late String _path;
  List<ColabFileEntry> _entries = const [];
  bool _loading = true;
  bool _uploading = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _files = ColabFilesService(colabApi: widget.colabApi);
    _path = _root;
    _load();
  }

  @override
  void dispose() {
    _files.close();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() { _loading = true; _error = null; });
    try {
      final entries = await _files.listDirectory(widget.runtime, _path);
      entries.sort((a, b) {
        if (a.isDirectory != b.isDirectory) {
          return a.isDirectory ? -1 : 1;
        }
        return a.name.toLowerCase().compareTo(b.name.toLowerCase());
      });
      if (mounted) {
        setState(() { _entries = entries; _loading = false; });
      }
    } catch (error) {
      if (mounted) {
        setState(() { _error = error.toString(); _loading = false; });
      }
    }
  }

  Future<void> _openFolder(ColabFileEntry entry) async {
    if (!entry.isDirectory) {
      return;
    }
    setState(() => _path = entry.path);
    await _load();
  }

  Future<void> _goParent() async {
    if (_path == _root) {
      return;
    }
    final segments = _path.split('/');
    segments.removeLast();
    final parent = segments.join('/');
    if (parent != _root && !parent.startsWith('$_root/')) {
      return;
    }
    setState(() => _path = parent);
    await _load();
  }


  Future<void> _createFolder() async {
    final controller = TextEditingController();
    final name = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('New folder'),
        content: TextField(
          controller: controller,
          autofocus: true,
          decoration: const InputDecoration(labelText: 'Folder name'),
          onSubmitted: (value) => Navigator.pop(context, value.trim()),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, controller.text.trim()),
            child: const Text('Create'),
          ),
        ],
      ),
    );
    controller.dispose();
    if (name == null || name.isEmpty || name.contains('/') || name == '.' || name == '..') {
      return;
    }
    try {
      await _files.createDirectory(widget.runtime, '$_path/$name');
      await _load();
    } catch (error) {
      if (mounted) {
        setState(() => _error = error.toString());
      }
    }
  }

  Future<void> _upload() async {
    final result = await FilePicker.platform.pickFiles(
      type: FileType.any,
      withData: true,
    );
    if (!mounted || result == null || result.files.isEmpty) {
      return;
    }
    final file = result.files.single;
    final bytes = file.bytes;
    if (bytes == null) {
      setState(() => _error = 'Could not read the selected file.');
      return;
    }
    if (_entries.any((entry) => !entry.isDirectory && entry.name == file.name)) {
      final replace = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Replace existing file?'),
          content: Text('${file.name} already exists in this folder. Replace it?'),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: const Text('Replace'),
            ),
          ],
        ),
      );
      if (replace != true) {
        return;
      }
    }

    setState(() { _uploading = true; _error = null; });
    try {
      await _files.uploadFile(widget.runtime, '$_path/${file.name}', bytes);
      await _load();
    } catch (error) {
      if (mounted) {
        setState(() => _error = error.toString());
      }
    } finally {
      if (mounted) {
        setState(() => _uploading = false);
      }
    }
  }

  Future<void> _download(ColabFileEntry entry) async {
    try {
      final bytes = await _files.downloadFile(widget.runtime, entry.path);
      final saved = await FilePicker.platform.saveFile(
        dialogTitle: 'Save from Google Drive',
        fileName: entry.name,
        bytes: bytes,
      );
      if (saved == null && mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Download cancelled.')),
        );
      }
    } catch (error) {
      if (mounted) {
        setState(() => _error = error.toString());
      }
    }
  }

  Future<void> _copy(ColabFileEntry entry) async {
    if (entry.isDirectory) {
      return;
    }
    try {
      final bytes = await _files.downloadFile(widget.runtime, entry.path);
      DriveFileClipboard.name = entry.name;
      DriveFileClipboard.bytes = bytes;
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('${entry.name} copied. Open another Drive or device folder and paste.')),
        );
        setState(() {});
      }
    } catch (error) {
      if (mounted) {
        setState(() => _error = error.toString());
      }
    }
  }

  Future<void> _paste() async {
    final name = DriveFileClipboard.name;
    final bytes = DriveFileClipboard.bytes;
    if (name == null || bytes == null) {
      return;
    }
    final safeName = name.split('/').last;
    setState(() { _uploading = true; _error = null; });
    try {
      await _files.uploadFile(widget.runtime, '$_path/$safeName', bytes);
      await _load();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('$safeName pasted into Google Drive.')),
        );
      }
    } catch (error) {
      if (mounted) {
        setState(() => _error = error.toString());
      }
    } finally {
      if (mounted) {
        setState(() => _uploading = false);
      }
    }
  }

  Future<void> _delete(ColabFileEntry entry) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Delete Drive file?'),
        content: Text('Delete ${entry.name} from Google Drive? This cannot be undone.'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (confirmed != true) {
      return;
    }
    try {
      await _files.deleteFile(widget.runtime, entry.path);
      await _load();
    } catch (error) {
      if (mounted) {
        setState(() => _error = error.toString());
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Dialog.fullscreen(
      child: Scaffold(
        appBar: AppBar(
          leading: IconButton(
            tooltip: 'Close Drive browser',
            onPressed: () => Navigator.pop(context),
            icon: const Icon(Icons.close_rounded),
          ),
          title: Text(widget.title),
          actions: [
            IconButton(
              tooltip: DriveFileClipboard.hasFile ? 'Paste copied file' : 'Clipboard is empty',
              onPressed: (_loading || _uploading || !DriveFileClipboard.hasFile) ? null : _paste,
              icon: const Icon(Icons.content_paste_rounded),
            ),
            IconButton(
              tooltip: 'Create folder',
              onPressed: _loading ? null : _createFolder,
              icon: const Icon(Icons.create_new_folder_outlined),
            ),
            IconButton(
              tooltip: 'Upload file',
              onPressed: (_loading || _uploading) ? null : _upload,
              icon: _uploading
                  ? const SizedBox(width: 18, height: 18,
                      child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.upload_file_rounded),
            ),
            IconButton(
              tooltip: 'Refresh',
              onPressed: _loading ? null : _load,
              icon: const Icon(Icons.refresh_rounded),
            ),
          ],
        ),
        body: Column(
          children: [
            Material(
              color: Theme.of(context).colorScheme.surfaceContainerLow,
              child: ListTile(
                leading: IconButton(
                  tooltip: 'Parent folder',
                  onPressed: _path == _root || _loading ? null : _goParent,
                  icon: const Icon(Icons.arrow_upward_rounded),
                ),
                title: const Text('My Drive'),
                subtitle: Text('/${_path.replaceFirst('content/drive/', '')}',
                    maxLines: 1, overflow: TextOverflow.ellipsis),
              ),
            ),
            if (_error != null)
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(12),
                color: Theme.of(context).colorScheme.errorContainer,
                child: Text(_error!,
                    style: TextStyle(
                      color: Theme.of(context).colorScheme.onErrorContainer,
                    )),
              ),
            Expanded(
              child: _loading
                  ? const Center(child: CircularProgressIndicator())
                  : _entries.isEmpty
                      ? const Center(child: Text('This folder is empty.'))
                      : ListView.separated(
                          itemCount: _entries.length,
                          separatorBuilder: (_, __) => const Divider(height: 1),
                          itemBuilder: (context, index) {
                            final entry = _entries[index];
                            return ListTile(
                              leading: Icon(entry.isDirectory
                                  ? Icons.folder_rounded
                                  : Icons.insert_drive_file_outlined),
                              title: Text(entry.name,
                                  maxLines: 1, overflow: TextOverflow.ellipsis),
                              subtitle: entry.isDirectory
                                  ? const Text('Folder')
                                  : Text(entry.size == null
                                      ? 'File'
                                      : '${entry.size} bytes'),
                              onTap: entry.isDirectory ? () => _openFolder(entry) : null,
                              trailing: entry.isDirectory
                                  ? const Icon(Icons.chevron_right_rounded)
                                  : PopupMenuButton<String>(
                                      onSelected: (value) {
                                        if (value == 'copy') {
                                          _copy(entry);
                                        }
                                        if (value == 'download') {
                                          _download(entry);
                                        }
                                        if (value == 'delete') {
                                          _delete(entry);
                                        }
                                      },
                                      itemBuilder: (_) => const [
                                        PopupMenuItem(
                                          value: 'copy',
                                          child: Text('Copy'),
                                        ),
                                        PopupMenuItem(
                                          value: 'download',
                                          child: Text('Download'),
                                        ),
                                        PopupMenuItem(
                                          value: 'delete',
                                          child: Text('Delete'),
                                        ),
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
