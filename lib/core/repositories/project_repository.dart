import 'package:sqflite/sqflite.dart';

import '../models/project_record.dart';
import '../storage/app_database.dart';

class ProjectRepository {
  ProjectRepository({AppDatabase? database})
      : _database = database ?? AppDatabase.instance;

  final AppDatabase _database;

  Future<List<ProjectRecord>> listProjects() async {
    final rows = await (await _database.database)
        .query('projects', orderBy: 'updated_at DESC');
    return rows.map(ProjectRecord.fromMap).toList(growable: false);
  }

  Future<void> save(ProjectRecord project) async {
    final db = await _database.database;
    await db.transaction((transaction) async {
      await transaction.insert(
        'projects',
        project.toMap(),
        conflictAlgorithm: ConflictAlgorithm.ignore,
      );
      await transaction.update(
        'projects',
        project.toMap(),
        where: 'id = ?',
        whereArgs: [project.id],
      );
    });
  }

  Future<Map<String, String>> getSyncFiles(String projectId) async {
    final rows = await (await _database.database).query(
      'project_sync_files',
      columns: ['path', 'blob_sha'],
      where: 'project_id = ?',
      whereArgs: [projectId],
    );
    return {
      for (final row in rows)
        row['path']! as String: row['blob_sha']! as String,
    };
  }

  Future<void> saveSyncState({
    required String projectId,
    required String commitSha,
    required Map<String, String> files,
  }) async {
    final db = await _database.database;
    await db.transaction((transaction) async {
      await transaction.delete(
        'project_sync_files',
        where: 'project_id = ?',
        whereArgs: [projectId],
      );
      final batch = transaction.batch();
      for (final entry in files.entries) {
        batch.insert('project_sync_files', {
          'project_id': projectId,
          'path': entry.key,
          'blob_sha': entry.value,
        });
      }
      await batch.commit(noResult: true);
      await transaction.update(
        'projects',
        {
          'last_synced_commit': commitSha,
          'updated_at': DateTime.now().toIso8601String(),
        },
        where: 'id = ?',
        whereArgs: [projectId],
      );
    });
  }

  Future<void> delete(String id) async {
    final db = await _database.database;
    await db.transaction((transaction) async {
      await transaction.delete(
        'project_sync_files',
        where: 'project_id = ?',
        whereArgs: [id],
      );
      await transaction.delete('projects', where: 'id = ?', whereArgs: [id]);
    });
  }
}
