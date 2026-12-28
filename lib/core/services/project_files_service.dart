import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:path/path.dart' as p;

class ProjectFilesService {
  ProjectFilesService({http.Client? client}) : _client = client ?? http.Client();

  final http.Client _client;

  String _safeRelativePath(String value) {
    final normalized = p.posix.normalize(value.replaceAll('\\', '/'));
    if (normalized == '.' || normalized.startsWith('/') ||
        normalized == '..' || normalized.startsWith('../') ||
        normalized.split('/').any((part) => part.isEmpty || part == '..')) {
      throw const FormatException('Invalid project path.');
    }
    return normalized;
  }

  Future<Directory> createProjectDirectory(String parent, String name) async {
    final safeName = name.trim();
    if (safeName.isEmpty || safeName == '.' || safeName == '..' ||
        safeName.contains('/') || safeName.contains('\\')) {
      throw const FormatException('Enter a valid folder name.');
    }
    final directory = Directory(p.join(parent, safeName));
    if (await directory.exists()) throw const FileSystemException('A folder with that name already exists.');
    return directory..createSync(recursive: true);
  }

  Future<File> createProjectFile(String root, String relativePath) async {
    final target = File(p.join(root, _safeRelativePath(relativePath)));
    if (await target.exists()) throw const FileSystemException('A file with that name already exists.');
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
    final directory = Directory(relativePath.isEmpty ? root : p.join(root, _safeRelativePath(relativePath)));
    if (!await directory.exists()) return const [];
    final entries = await directory.list(followLinks: false).toList();
    entries.sort((a, b) {
      final aDir = a is Directory ? 0 : 1;
      final bDir = b is Directory ? 0 : 1;
      final byType = aDir.compareTo(bDir);
      return byType != 0 ? byType : p.basename(a.path).toLowerCase().compareTo(p.basename(b.path).toLowerCase());
    });
    return entries;
  }

  File _resolve(String root, String relativePath) =>
      File(p.join(root, _safeRelativePath(relativePath)));

  Future<void> cloneGithubRepository({
    required String repository,
    required String destination,
    String? branch,
    String? token,
    void Function(int completed, int total)? onProgress,
  }) async {
    final parsed = Uri.tryParse(repository.contains('://') ? repository : 'https://github.com/$repository');
    if (parsed == null || parsed.host.toLowerCase() != 'github.com') {
      throw const FormatException('Use a GitHub URL or owner/repository.');
    }
    final parts = parsed.pathSegments.where((part) => part.isNotEmpty).toList();
    if (parts.length < 2) throw const FormatException('Repository URL must include owner and repository.');
    final owner = parts[0];
    final repo = parts[1].replaceFirst(RegExp(r'\.git$'), '');
    final headers = <String, String>{
      'Accept': 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28',
      'User-Agent': 'GoogleColabManager',
      if (token != null && token.isNotEmpty) 'Authorization': 'Bearer $token',
    };
    final repoResponse = await _client.get(
      Uri.https('api.github.com', '/repos/$owner/$repo'),
      headers: headers,
    ).timeout(const Duration(seconds: 30));
    if (repoResponse.statusCode != 200) {
      throw HttpException('GitHub repository lookup failed (HTTP ${repoResponse.statusCode}). Check repository access and token.');
    }
    final metadata = jsonDecode(repoResponse.body) as Map<String, dynamic>;
    final selectedBranch = branch?.trim().isNotEmpty == true
        ? branch!.trim()
        : metadata['default_branch'] as String? ?? 'main';
    final treeResponse = await _client.get(
      Uri.https('api.github.com', '/repos/$owner/$repo/git/trees/$selectedBranch', {'recursive': '1'}),
      headers: headers,
    ).timeout(const Duration(seconds: 60));
    if (treeResponse.statusCode != 200) {
      throw HttpException('GitHub tree request failed (HTTP ${treeResponse.statusCode}).');
    }
    final treeData = jsonDecode(treeResponse.body) as Map<String, dynamic>;
    if (treeData['truncated'] == true) {
      throw const FormatException('GitHub returned a truncated repository tree. Clone this repository using a smaller subdirectory or another method.');
    }
    final entries = (treeData['tree'] as List<dynamic>? ?? const [])
        .whereType<Map<String, dynamic>>()
        .where((item) => item['type'] == 'blob' && item['path'] is String)
        .toList(growable: false);
    final root = Directory(destination);
    if (await root.exists() && !(await root.list().take(1).isEmpty)) {
      throw const FileSystemException('Project destination is not empty.');
    }
    await root.create(recursive: true);
    var completed = 0;
    try {
      for (final entry in entries) {
        final relative = _safeRelativePath(entry['path'] as String);
        final file = File(p.join(root.path, relative));
        await file.parent.create(recursive: true);
        final blobUrl = Uri.https('api.github.com', '/repos/$owner/$repo/git/blobs/${entry['sha']}');
        final blobResponse = await _client.get(blobUrl, headers: headers)
            .timeout(const Duration(seconds: 45));
        if (blobResponse.statusCode != 200) {
          throw HttpException('Could not download $relative (HTTP ${blobResponse.statusCode}).');
        }
        final blob = jsonDecode(blobResponse.body) as Map<String, dynamic>;
        if (blob['encoding'] != 'base64' || blob['content'] is! String) {
          throw FormatException('Unsupported GitHub blob encoding for $relative.');
        }
        final encoded = (blob['content'] as String).replaceAll(RegExp(r'\s'), '');
        await file.writeAsBytes(base64Decode(encoded), flush: true);
        completed++;
        onProgress?.call(completed, entries.length);
      }
    } catch (_) {
      try { await root.delete(recursive: true); } catch (_) {}
      rethrow;
    }
  }

  void close() => _client.close();
}
), '');
    final headers = <String, String>{
      'Accept': 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28',
      'User-Agent': 'GoogleColabManager',
      if (token != null && token.isNotEmpty) 'Authorization': 'Bearer $token',
    };
    final repoResponse = await _client.get(
      Uri.https('api.github.com', '/repos/$owner/$repo'),
      headers: headers,
    ).timeout(const Duration(seconds: 30));
    if (repoResponse.statusCode != 200) {
      throw HttpException('GitHub repository lookup failed (HTTP ${repoResponse.statusCode}). Check repository access and token.');
    }
    final metadata = jsonDecode(repoResponse.body) as Map<String, dynamic>;
    final selectedBranch = branch?.trim().isNotEmpty == true
        ? branch!.trim()
        : metadata['default_branch'] as String? ?? 'main';
    final treeResponse = await _client.get(
      Uri.https('api.github.com', '/repos/$owner/$repo/git/trees/$selectedBranch', {'recursive': '1'}),
      headers: headers,
    ).timeout(const Duration(seconds: 60));
    if (treeResponse.statusCode != 200) {
      throw HttpException('GitHub tree request failed (HTTP ${treeResponse.statusCode}).');
    }
    final treeData = jsonDecode(treeResponse.body) as Map<String, dynamic>;
    if (treeData['truncated'] == true) {
      throw const FormatException('GitHub returned a truncated repository tree. Clone this repository using a smaller subdirectory or another method.');
    }
    final entries = (treeData['tree'] as List<dynamic>? ?? const [])
        .whereType<Map<String, dynamic>>()
        .where((item) => item['type'] == 'blob' && item['path'] is String)
        .toList(growable: false);
    final root = Directory(destination);
    if (await root.exists() && !(await root.list().take(1).isEmpty)) {
      throw const FileSystemException('Project destination is not empty.');
    }
    await root.create(recursive: true);
    var completed = 0;
    try {
      for (final entry in entries) {
        final relative = _safeRelativePath(entry['path'] as String);
        final file = File(p.join(root.path, relative));
        await file.parent.create(recursive: true);
        final blobUrl = Uri.https('api.github.com', '/repos/$owner/$repo/git/blobs/${entry['sha']}');
        final blobResponse = await _client.get(blobUrl, headers: headers)
            .timeout(const Duration(seconds: 45));
        if (blobResponse.statusCode != 200) {
          throw HttpException('Could not download $relative (HTTP ${blobResponse.statusCode}).');
        }
        final blob = jsonDecode(blobResponse.body) as Map<String, dynamic>;
        if (blob['encoding'] != 'base64' || blob['content'] is! String) {
          throw FormatException('Unsupported GitHub blob encoding for $relative.');
        }
        final encoded = (blob['content'] as String).replaceAll(RegExp(r'\s'), '');
        await file.writeAsBytes(base64Decode(encoded), flush: true);
        completed++;
        onProgress?.call(completed, entries.length);
      }
    } catch (_) {
      try { await root.delete(recursive: true); } catch (_) {}
      rethrow;
    }
  }

  void close() => _client.close();
}
