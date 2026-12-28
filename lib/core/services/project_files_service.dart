import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:http/http.dart' as http;
import 'package:path/path.dart' as p;

class ProjectCloneResult {
  const ProjectCloneResult({
    required this.commitSha,
    required this.branch,
    required this.files,
  });

  final String commitSha;
  final String branch;
  final Map<String, String> files;
}

class ProjectPullResult {
  const ProjectPullResult({
    required this.commitSha,
    required this.branch,
    required this.updatedFiles,
    required this.addedFiles,
    required this.deletedFiles,
    required this.preservedLocalChanges,
    required this.conflicts,
    required this.files,
  });

  final String commitSha;
  final String branch;
  final List<String> updatedFiles;
  final List<String> addedFiles;
  final List<String> deletedFiles;
  final List<String> preservedLocalChanges;
  final List<String> conflicts;
  final Map<String, String> files;
}

class ProjectFilesService {
  ProjectFilesService({http.Client? client}) : _client = client ?? http.Client();

  final http.Client _client;

  String _safeRelativePath(String value) {
    final normalized = p.posix.normalize(value.replaceAll('\\', '/'));
    if (normalized == '.' ||
        normalized.startsWith('/') ||
        normalized == '..' ||
        normalized.startsWith('../') ||
        normalized.split('/').any((part) => part.isEmpty || part == '..')) {
      throw const FormatException('Invalid project path.');
    }
    return normalized;
  }

  Map<String, String> _headers(String? token) => {
        'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
        'User-Agent': 'GoogleColabManager',
        if (token != null && token.isNotEmpty) 'Authorization': 'Bearer $token',
      };

  ({String owner, String repository}) _parseRepository(String repository) {
    final parsed = Uri.tryParse(
      repository.contains('://') ? repository : 'https://github.com/$repository',
    );
    if (parsed == null || parsed.host.toLowerCase() != 'github.com') {
      throw const FormatException('Use a GitHub URL or owner/repository.');
    }
    final parts = parsed.pathSegments.where((part) => part.isNotEmpty).toList();
    if (parts.length < 2) {
      throw const FormatException('Repository URL must include owner and repository.');
    }
    return (
      owner: parts[0],
      repository: parts[1].replaceFirst(RegExp(r'\.git$'), ''),
    );
  }

  Future<Map<String, dynamic>> _getJson(
    Uri uri,
    Map<String, String> headers, {
    Duration timeout = const Duration(seconds: 45),
    String? description,
  }) async {
    final response = await _client.get(uri, headers: headers).timeout(timeout);
    if (response.statusCode != 200) {
      throw HttpException((description ?? 'GitHub request') +
          ' failed (HTTP ' + response.statusCode.toString() + ').');
    }
    return jsonDecode(response.body) as Map<String, dynamic>;
  }

  Future<({String branch, String commitSha, List<Map<String, dynamic>> entries})>
      _fetchRemoteTree({
    required String repository,
    String? branch,
    String? token,
  }) async {
    final parsed = _parseRepository(repository);
    final headers = _headers(token);
    final metadata = await _getJson(
      Uri.https('api.github.com', '/repos/' + parsed.owner + '/' + parsed.repository),
      headers,
      description: 'GitHub repository lookup',
    );
    final selectedBranch = branch?.trim().isNotEmpty == true
        ? branch!.trim()
        : metadata['default_branch'] as String? ?? 'main';
    final commitUri = Uri.https('api.github.com', '/').replace(
      pathSegments: [
        'repos',
        parsed.owner,
        parsed.repository,
        'commits',
        selectedBranch,
      ],
    );
    final commitData = await _getJson(
      commitUri,
      headers,
      description: 'GitHub branch lookup',
    );
    final commitSha = commitData['sha'] as String?;
    final commitObject = commitData['commit'] as Map<String, dynamic>?;
    final treeObject = commitObject?['tree'] as Map<String, dynamic>?;
    final treeSha = treeObject?['sha'] as String?;
    if (commitSha == null || commitSha.isEmpty || treeSha == null || treeSha.isEmpty) {
      throw const FormatException('GitHub did not return commit and tree identifiers for this branch.');
    }
    final treeData = await _getJson(
      Uri.https(
        'api.github.com',
        '/repos/' + parsed.owner + '/' + parsed.repository + '/git/trees/' + treeSha,
        {'recursive': '1'},
      ),
      headers,
      timeout: const Duration(seconds: 60),
      description: 'GitHub repository tree request',
    );
    if (treeData['truncated'] == true) {
      throw const FormatException(
        'GitHub returned a truncated repository tree. Pull was stopped to avoid an incomplete update.',
      );
    }
    final entries = (treeData['tree'] as List<dynamic>? ?? const [])
        .whereType<Map<String, dynamic>>()
        .where((item) => item['type'] == 'blob' && item['path'] is String && item['sha'] is String)
        .toList(growable: false);
    return (branch: selectedBranch, commitSha: commitSha, entries: entries);
  }

  Future<List<int>> _downloadBlob(
    String owner,
    String repository,
    String sha,
    Map<String, String> headers,
    String relativePath,
  ) async {
    final blob = await _getJson(
      Uri.https('api.github.com', '/repos/' + owner + '/' + repository + '/git/blobs/' + sha),
      headers,
      timeout: const Duration(seconds: 60),
      description: 'Download of ' + relativePath,
    );
    if (blob['encoding'] != 'base64' || blob['content'] is! String) {
      throw FormatException('Unsupported GitHub blob encoding for ' + relativePath + '.');
    }
    final encoded = (blob['content'] as String).replaceAll(RegExp(r'\s'), '');
    return base64Decode(encoded);
  }

  String _gitBlobSha(List<int> bytes) {
    final header = utf8.encode('blob ' + bytes.length.toString() + '\u0000');
    return sha1.convert([...header, ...bytes]).toString();
  }

  Future<bool> _hasUnsafeAncestor(String root, String relativePath) async {
    var current = Directory(root).absolute.path;
    final parts = _safeRelativePath(relativePath).split('/');
    for (var index = 0; index < parts.length; index++) {
      current = p.join(current, parts[index]);
      final type = await FileSystemEntity.type(current, followLinks: false);
      if (type == FileSystemEntityType.link) return true;
      if (index < parts.length - 1 &&
          type != FileSystemEntityType.notFound &&
          type != FileSystemEntityType.directory) {
        return true;
      }
    }
    return false;
  }

  Future<Directory> createProjectDirectory(String parent, String name) async {
    final safeName = name.trim();
    if (safeName.isEmpty ||
        safeName == '.' ||
        safeName == '..' ||
        safeName.contains('/') ||
        safeName.contains('\\')) {
      throw const FormatException('Enter a valid folder name.');
    }
    final directory = Directory(p.join(parent, safeName));
    if (await directory.exists()) {
      throw const FileSystemException('A folder with that name already exists.');
    }
    return directory..createSync(recursive: true);
  }

  Future<File> createProjectFile(String root, String relativePath) async {
    final target = File(p.join(root, _safeRelativePath(relativePath)));
    if (await target.exists()) {
      throw const FileSystemException('A file with that name already exists.');
    }
    await target.parent.create(recursive: true);
    return target..createSync();
  }

  Future<void> deleteEntry(String root, String relativePath) async {
    final target = _resolve(root, relativePath);
    final type = await FileSystemEntity.type(target.path, followLinks: false);
    if (type == FileSystemEntityType.notFound) {
      throw const FileSystemException('The selected item no longer exists.');
    }
    if (type == FileSystemEntityType.directory) {
      await Directory(target.path).delete(recursive: true);
    } else if (type == FileSystemEntityType.link) {
      await Link(target.path).delete();
    } else {
      await File(target.path).delete();
    }
  }

  Future<List<FileSystemEntity>> listDirectory(String root, String relativePath) async {
    final directory = Directory(
      relativePath.isEmpty ? root : p.join(root, _safeRelativePath(relativePath)),
    );
    if (!await directory.exists()) return const [];
    final entries = await directory.list(followLinks: false).toList();
    entries.sort((a, b) {
      final aDir = a is Directory ? 0 : 1;
      final bDir = b is Directory ? 0 : 1;
      final byType = aDir.compareTo(bDir);
      return byType != 0
          ? byType
          : p.basename(a.path).toLowerCase().compareTo(p.basename(b.path).toLowerCase());
    });
    return entries;
  }

  File _resolve(String root, String relativePath) =>
      File(p.join(root, _safeRelativePath(relativePath)));

  Future<ProjectCloneResult> cloneGithubRepository({
    required String repository,
    required String destination,
    String? branch,
    String? token,
    void Function(int completed, int total)? onProgress,
  }) async {
    final parsed = _parseRepository(repository);
    final remote = await _fetchRemoteTree(
      repository: repository,
      branch: branch,
      token: token,
    );
    final headers = _headers(token);
    final root = Directory(destination);
    if (await root.exists() && !(await root.list().take(1).isEmpty)) {
      throw const FileSystemException('Project destination is not empty.');
    }
    await root.create(recursive: true);
    final manifest = <String, String>{};
    var completed = 0;
    try {
      for (final entry in remote.entries) {
        final relative = _safeRelativePath(entry['path'] as String);
        final sha = entry['sha'] as String;
        final bytes = await _downloadBlob(
          parsed.owner,
          parsed.repository,
          sha,
          headers,
          relative,
        );
        final file = File(p.join(root.path, relative));
        await file.parent.create(recursive: true);
        await file.writeAsBytes(bytes, flush: true);
        manifest[relative] = sha;
        completed++;
        onProgress?.call(completed, remote.entries.length);
      }
    } catch (_) {
      try {
        await root.delete(recursive: true);
      } catch (_) {}
      rethrow;
    }
    return ProjectCloneResult(
      commitSha: remote.commitSha,
      branch: remote.branch,
      files: manifest,
    );
  }

  Future<ProjectPullResult> pullGithubRepository({
    required String repository,
    required String destination,
    required Map<String, String> baseFiles,
    String? branch,
    String? token,
    void Function(int completed, int total)? onProgress,
  }) async {
    final parsed = _parseRepository(repository);
    final remote = await _fetchRemoteTree(
      repository: repository,
      branch: branch,
      token: token,
    );
    final headers = _headers(token);
    final root = Directory(destination);
    if (!await root.exists()) {
      throw const FileSystemException('The local project directory no longer exists.');
    }

    final remoteFiles = <String, String>{};
    for (final entry in remote.entries) {
      remoteFiles[_safeRelativePath(entry['path'] as String)] = entry['sha'] as String;
    }

    final nextManifest = <String, String>{};
    final updated = <String>[];
    final added = <String>[];
    final deleted = <String>[];
    final preserved = <String>[];
    final conflicts = <String>[];
    final staged = <String, File>{};
    final stagingRoot = Directory(
      root.absolute.path + '.pull-staging-' + DateTime.now().microsecondsSinceEpoch.toString(),
    );
    await stagingRoot.create(recursive: true);

    try {
      var completed = 0;
      final total = remoteFiles.length +
          baseFiles.keys.where((path) => !remoteFiles.containsKey(path)).length;

      for (final entry in remoteFiles.entries) {
        final relative = entry.key;
        final remoteSha = entry.value;
        final baseSha = baseFiles[relative];
        final targetPath = p.join(root.path, relative);
        final type = await FileSystemEntity.type(targetPath, followLinks: false);

        if (await _hasUnsafeAncestor(root.path, relative) ||
            type == FileSystemEntityType.link ||
            type == FileSystemEntityType.directory) {
          conflicts.add(relative);
          if (baseSha != null) nextManifest[relative] = baseSha;
          completed++;
          onProgress?.call(completed, total);
          continue;
        }

        final exists = type == FileSystemEntityType.file;
        final localSha = exists ? _gitBlobSha(await File(targetPath).readAsBytes()) : null;
        if (exists && localSha == remoteSha) {
          // A previous conflict may already have been resolved by keeping the remote version.
          nextManifest[relative] = remoteSha;
          completed++;
          onProgress?.call(completed, total);
          continue;
        }
        final localDirty = baseSha != null && (!exists || localSha != baseSha) ||
            exists && baseSha == null;
        final remoteChanged = baseSha == null || remoteSha != baseSha;

        if (localDirty) {
          if (remoteChanged) {
            conflicts.add(relative);
          } else {
            preserved.add(relative);
          }
          if (baseSha != null) nextManifest[relative] = baseSha;
          completed++;
          onProgress?.call(completed, total);
          continue;
        }

        if (!exists || remoteChanged) {
          final bytes = await _downloadBlob(
            parsed.owner,
            parsed.repository,
            remoteSha,
            headers,
            relative,
          );
          final stagedFile = File(p.join(stagingRoot.path, relative));
          await stagedFile.parent.create(recursive: true);
          await stagedFile.writeAsBytes(bytes, flush: true);
          staged[relative] = stagedFile;
          if (exists) {
            updated.add(relative);
          } else {
            added.add(relative);
          }
        }
        nextManifest[relative] = remoteSha;
        completed++;
        onProgress?.call(completed, total);
      }

      for (final entry in baseFiles.entries) {
        final relative = _safeRelativePath(entry.key);
        if (remoteFiles.containsKey(relative)) continue;
        final targetPath = p.join(root.path, relative);
        final type = await FileSystemEntity.type(targetPath, followLinks: false);
        if (type == FileSystemEntityType.notFound) {
          completed++;
          onProgress?.call(completed, total);
          continue;
        }
        if (await _hasUnsafeAncestor(root.path, relative) ||
            type == FileSystemEntityType.link ||
            type == FileSystemEntityType.directory) {
          conflicts.add(relative);
          nextManifest[relative] = entry.value;
          completed++;
          onProgress?.call(completed, total);
          continue;
        }
        final localSha = _gitBlobSha(await File(targetPath).readAsBytes());
        if (localSha == entry.value) {
          deleted.add(relative);
        } else {
          conflicts.add(relative);
          nextManifest[relative] = entry.value;
        }
        completed++;
        onProgress?.call(completed, total);
      }

      // Stage every remote blob before modifying the working tree.
      for (final entry in staged.entries) {
        final relative = entry.key;
        final targetPath = p.join(root.path, relative);
        final type = await FileSystemEntity.type(targetPath, followLinks: false);
        final baseSha = baseFiles[relative];
        if (await _hasUnsafeAncestor(root.path, relative) ||
            type == FileSystemEntityType.link ||
            type == FileSystemEntityType.directory) {
          conflicts.add(relative);
          if (baseSha != null) nextManifest[relative] = baseSha;
          updated.remove(relative);
          added.remove(relative);
          continue;
        }
        if (type == FileSystemEntityType.notFound && baseSha != null) {
          conflicts.add(relative);
          nextManifest[relative] = baseSha;
          updated.remove(relative);
          added.remove(relative);
          continue;
        }
        if (type == FileSystemEntityType.file) {
          final latestLocalSha = _gitBlobSha(await File(targetPath).readAsBytes());
          if (baseSha == null || latestLocalSha != baseSha) {
            conflicts.add(relative);
            if (baseSha != null) nextManifest[relative] = baseSha;
            updated.remove(relative);
            added.remove(relative);
            continue;
          }
        }
        final target = File(targetPath);
        await target.parent.create(recursive: true);
        await entry.value.copy(target.path);
      }

      for (final relative in deleted.toList()) {
        final targetPath = p.join(root.path, relative);
        final type = await FileSystemEntity.type(targetPath, followLinks: false);
        final baseSha = baseFiles[relative];
        if (type == FileSystemEntityType.notFound) continue;
        if (type != FileSystemEntityType.file ||
            await _hasUnsafeAncestor(root.path, relative)) {
          conflicts.add(relative);
          if (baseSha != null) nextManifest[relative] = baseSha;
          deleted.remove(relative);
          continue;
        }
        final latestLocalSha = _gitBlobSha(await File(targetPath).readAsBytes());
        if (latestLocalSha != baseSha) {
          conflicts.add(relative);
          if (baseSha != null) nextManifest[relative] = baseSha;
          deleted.remove(relative);
          continue;
        }
        await File(targetPath).delete();
      }

      return ProjectPullResult(
        commitSha: remote.commitSha,
        branch: remote.branch,
        updatedFiles: updated,
        addedFiles: added,
        deletedFiles: deleted,
        preservedLocalChanges: preserved,
        conflicts: conflicts.toSet().toList(growable: false),
        files: nextManifest,
      );
    } finally {
      if (await stagingRoot.exists()) {
        try {
          await stagingRoot.delete(recursive: true);
        } catch (_) {}
      }
    }
  }

  void close() => _client.close();
}
