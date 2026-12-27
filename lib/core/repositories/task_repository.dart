import 'package:sqflite/sqflite.dart';
import '../models/task_record.dart';
import '../storage/app_database.dart';
class TaskRepository {
  TaskRepository({AppDatabase? database}):_db=database??AppDatabase.instance;
  final AppDatabase _db;
  Future<List<TaskRecord>> listTasks() async {final rows=await (await _db.database).query('tasks',orderBy:'created_at DESC');return rows.map(TaskRecord.fromMap).toList(growable:false);}
  Future<void> save(TaskRecord task) async {await (await _db.database).insert('tasks',task.toMap(),conflictAlgorithm:ConflictAlgorithm.replace);}
  Future<void> delete(String id) async {await (await _db.database).delete('tasks',where:'id=?',whereArgs:[id]);}
}
