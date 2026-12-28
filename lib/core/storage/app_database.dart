import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';
import 'package:sqflite/sqflite.dart';

class AppDatabase {
  AppDatabase._();

  static final instance = AppDatabase._();
  Database? _db;

  Future<Database> get database async {
    if (_db != null) return _db!;
    final dir = await getApplicationSupportDirectory();
    _db = await openDatabase(
      p.join(dir.path, 'colab_manager.db'),
      version: 3,
      onCreate: (db, _) async {
        await db.execute(
          'CREATE TABLE accounts (id TEXT PRIMARY KEY,email TEXT NOT NULL UNIQUE,display_name TEXT NOT NULL,created_at TEXT NOT NULL,is_default INTEGER NOT NULL DEFAULT 0)',
        );
        await db.execute(
          "CREATE TABLE tasks (id TEXT PRIMARY KEY,title TEXT NOT NULL,script_path TEXT NOT NULL,script_type TEXT NOT NULL,state TEXT NOT NULL,created_at TEXT NOT NULL,session_id TEXT,log_text TEXT NOT NULL DEFAULT '')",
        );
        await db.execute('CREATE INDEX tasks_created_at_idx ON tasks(created_at)');
        await _createProjectsTable(db);
        await db.execute('ALTER TABLE projects ADD COLUMN last_synced_commit TEXT');
        await _createProjectSyncFilesTable(db);
      },
      onUpgrade: (db, oldVersion, newVersion) async {
        if (oldVersion < 2) await _createProjectsTable(db);
        if (oldVersion < 3) {
          await db.execute('ALTER TABLE projects ADD COLUMN last_synced_commit TEXT');
          await _createProjectSyncFilesTable(db);
        }
      },
    );
    return _db!;
  }

  Future<void> _createProjectsTable(DatabaseExecutor db) async {
    await db.execute(
      'CREATE TABLE projects (id TEXT PRIMARY KEY,name TEXT NOT NULL,root_path TEXT NOT NULL,description TEXT NOT NULL DEFAULT '',source_repository TEXT,source_branch TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL)',
    );
    await db.execute('CREATE INDEX projects_updated_at_idx ON projects(updated_at)');
  }

  Future<void> _createProjectSyncFilesTable(DatabaseExecutor db) async {
    await db.execute(
      'CREATE TABLE project_sync_files (project_id TEXT NOT NULL,path TEXT NOT NULL,blob_sha TEXT NOT NULL,PRIMARY KEY(project_id,path),FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE)',
    );
    await db.execute('CREATE INDEX project_sync_files_project_idx ON project_sync_files(project_id)');
  }
}
