import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:google_colab_mobile/core/services/project_files_service.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

String gitBlobSha(List<int> bytes) {
  final header = utf8.encode('blob ' + bytes.length.toString() + '\u0000');
  return sha1.convert([...header, ...bytes]).toString();
}

void main() {
  late Directory temporaryDirectory;
  late ProjectFilesService service;

  setUp(() async {
    temporaryDirectory = await Directory.systemTemp.createTemp('project-pull-test-');
  });

  tearDown(() async {
    service.close();
    if (await temporaryDirectory.exists()) {
      await temporaryDirectory.delete(recursive: true);
    }
  });

  test('pull applies remote changes and preserves local edits and conflicts', () async {
    final root = Directory('${temporaryDirectory.path}/project');
    await root.create();

    final oldMain = utf8.encode('void main() {}');
    final remoteMain = utf8.encode('void main() { print("remote"); }');
    final removed = utf8.encode('remove me');
    final localBase = utf8.encode('base local');
    final localEdited = utf8.encode('local edit');
    final conflictBase = utf8.encode('base conflict');
    final conflictEdited = utf8.encode('local conflict');
    final remoteConflict = utf8.encode('remote conflict');
    final added = utf8.encode('new remote file');
    final deleteConflictBase = utf8.encode('base deleted conflict');
    final deleteConflictRemote = utf8.encode('remote deleted conflict');
    final localDeletionBase = utf8.encode('base local deletion');
    final resolvedBase = utf8.encode('old resolved base');
    final resolvedRemote = utf8.encode('already resolved remote');
    final remoteDeleteBase = utf8.encode('base remote deletion');
    final remoteDeleteLocal = utf8.encode('locally modified before remote deletion');

    await File('${root.path}/main.dart').writeAsBytes(oldMain);
    await File('${root.path}/removed.txt').writeAsBytes(removed);
    await File('${root.path}/local.txt').writeAsBytes(localEdited);
    await File('${root.path}/conflict.txt').writeAsBytes(conflictEdited);
    await File('${root.path}/resolved.txt').writeAsBytes(resolvedRemote);
    await File('${root.path}/remote-delete-conflict.txt').writeAsBytes(remoteDeleteLocal);

    final blobs = <String, List<int>>{
      gitBlobSha(remoteMain): remoteMain,
      gitBlobSha(remoteConflict): remoteConflict,
      gitBlobSha(added): added,
      gitBlobSha(deleteConflictRemote): deleteConflictRemote,
    };
    final remoteTree = [
      {'path': 'main.dart', 'type': 'blob', 'sha': gitBlobSha(remoteMain)},
      {'path': 'local.txt', 'type': 'blob', 'sha': gitBlobSha(localBase)},
      {'path': 'conflict.txt', 'type': 'blob', 'sha': gitBlobSha(remoteConflict)},
      {'path': 'new.txt', 'type': 'blob', 'sha': gitBlobSha(added)},
      {'path': 'local-deletion.txt', 'type': 'blob', 'sha': gitBlobSha(localDeletionBase)},
      {'path': 'delete-conflict.txt', 'type': 'blob', 'sha': gitBlobSha(deleteConflictRemote)},
      {'path': 'resolved.txt', 'type': 'blob', 'sha': gitBlobSha(resolvedRemote)},
    ];

    service = ProjectFilesService(
      client: MockClient((request) async {
        if (request.url.path == '/repos/owner/repo') {
          return http.Response(jsonEncode({'default_branch': 'main'}), 200);
        }
        if (request.url.path == '/repos/owner/repo/commits/main') {
          return http.Response(jsonEncode({'sha': 'commit-new', 'commit': {'tree': {'sha': 'tree-new'}}}), 200);
        }
        if (request.url.path == '/repos/owner/repo/git/trees/tree-new') {
          return http.Response(jsonEncode({'truncated': false, 'tree': remoteTree}), 200);
        }
        final blobPrefix = '/repos/owner/repo/git/blobs/';
        if (request.url.path.startsWith(blobPrefix)) {
          final sha = request.url.path.substring(blobPrefix.length);
          final bytes = blobs[sha];
          if (bytes == null) return http.Response('not found', 404);
          return http.Response(
            jsonEncode({'encoding': 'base64', 'content': base64Encode(bytes)}),
            200,
          );
        }
        return http.Response('unexpected request', 404);
      }),
    );

    final result = await service.pullGithubRepository(
      repository: 'owner/repo',
      destination: root.path,
      baseFiles: {
        'main.dart': gitBlobSha(oldMain),
        'removed.txt': gitBlobSha(removed),
        'local.txt': gitBlobSha(localBase),
        'conflict.txt': gitBlobSha(conflictBase),
        'local-deletion.txt': gitBlobSha(localDeletionBase),
        'delete-conflict.txt': gitBlobSha(deleteConflictBase),
        'resolved.txt': gitBlobSha(resolvedBase),
        'remote-delete-conflict.txt': gitBlobSha(remoteDeleteBase),
      },
    );

    expect(result.commitSha, 'commit-new');
    expect(result.updatedFiles, contains('main.dart'));
    expect(result.addedFiles, contains('new.txt'));
    expect(result.deletedFiles, contains('removed.txt'));
    expect(result.preservedLocalChanges, contains('local.txt'));
    expect(result.conflicts, contains('conflict.txt'));
    expect(result.preservedLocalChanges, contains('local-deletion.txt'));
    expect(result.conflicts, contains('delete-conflict.txt'));
    expect(result.conflicts, isNot(contains('resolved.txt')));
    expect(result.conflicts, contains('remote-delete-conflict.txt'));

    expect(await File('${root.path}/main.dart').readAsString(), contains('remote'));
    expect(await File('${root.path}/new.txt').readAsString(), 'new remote file');
    expect(await File('${root.path}/removed.txt').exists(), isFalse);
    expect(await File('${root.path}/local.txt').readAsString(), 'local edit');
    expect(await File('${root.path}/conflict.txt').readAsString(), 'local conflict');
    expect(await File('${root.path}/local-deletion.txt').exists(), isFalse);
    expect(await File('${root.path}/delete-conflict.txt').exists(), isFalse);
    expect(await File('${root.path}/resolved.txt').readAsString(), 'already resolved remote');
    expect(await File('${root.path}/remote-delete-conflict.txt').readAsString(), 'locally modified before remote deletion');
    expect(result.files['main.dart'], gitBlobSha(remoteMain));
    expect(result.files['local.txt'], gitBlobSha(localBase));
    expect(result.files['conflict.txt'], gitBlobSha(conflictBase));
    expect(result.files['local-deletion.txt'], gitBlobSha(localDeletionBase));
    expect(result.files['delete-conflict.txt'], gitBlobSha(deleteConflictBase));
    expect(result.files['resolved.txt'], gitBlobSha(resolvedRemote));
    expect(result.files['remote-delete-conflict.txt'], gitBlobSha(remoteDeleteBase));
  });
}
