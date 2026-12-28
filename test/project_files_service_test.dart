import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:google_colab_mobile/core/services/project_files_service.dart';

void main() {
  late Directory temporaryDirectory;
  late ProjectFilesService service;

  setUp(() async {
    temporaryDirectory = await Directory.systemTemp.createTemp('projects-test-');
    service = ProjectFilesService();
  });

  tearDown(() async {
    service.close();
    if (await temporaryDirectory.exists()) {
      await temporaryDirectory.delete(recursive: true);
    }
  });

  test('creates and lists nested project folders and files', () async {
    final projectRoot = Directory('${temporaryDirectory.path}/project');
    await projectRoot.create();
    await service.createProjectDirectory(projectRoot.path, 'lib');
    await service.createProjectFile(projectRoot.path, 'lib/main.dart');

    final rootEntries = await service.listDirectory(projectRoot.path, '');
    final libEntries = await service.listDirectory(projectRoot.path, 'lib');

    expect(rootEntries, hasLength(1));
    expect(rootEntries.single, isA<Directory>());
    expect(libEntries, hasLength(1));
    expect(libEntries.single, isA<File>());
    expect(await File('${projectRoot.path}/lib/main.dart').exists(), isTrue);
  });

  test('rejects paths that escape the project root', () async {
    final projectRoot = Directory('${temporaryDirectory.path}/project');
    await projectRoot.create();

    expect(
      () => service.createProjectFile(projectRoot.path, '../outside.txt'),
      throwsA(isA<FormatException>()),
    );
    expect(
      () => service.listDirectory(projectRoot.path, '../../'),
      throwsA(isA<FormatException>()),
    );
  });

  test('deletes a folder recursively', () async {
    final projectRoot = Directory('${temporaryDirectory.path}/project');
    await projectRoot.create();
    await service.createProjectDirectory(projectRoot.path, 'nested');
    await service.createProjectFile(projectRoot.path, 'nested/file.txt');

    await service.deleteEntry(projectRoot.path, 'nested');

    expect(await Directory('${projectRoot.path}/nested').exists(), isFalse);
  });
}
