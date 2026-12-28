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
    await (await _database.database).insert(
      'projects',
      project.toMap(),
      conflictAlgorithm: ConflictAlgorithm.replace,
    );
  }

  Future<void> delete(String id) async {
    await (await _database.database)
        .delete('projects', where: 'id = ?', whereArgs: [id]);
  }
}
