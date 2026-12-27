import 'package:sqflite/sqflite.dart';

import '../models/connected_account.dart';
import '../storage/app_database.dart';

class AccountRepository {
  AccountRepository({AppDatabase? database})
      : _database = database ?? AppDatabase.instance;

  final AppDatabase _database;

  Future<List<ConnectedAccount>> listAccounts() async {
    final db = await _database.database;
    final rows = await db.query(
      'accounts',
      orderBy: 'is_default DESC, created_at DESC',
    );
    return rows.map(ConnectedAccount.fromMap).toList(growable: false);
  }

  Future<void> saveAccount({
    required String id,
    required String email,
    required String displayName,
  }) async {
    final db = await _database.database;
    await db.insert(
      'accounts',
      ConnectedAccount(
        id: id,
        email: email,
        displayName: displayName,
        createdAt: DateTime.now(),
      ).toMap(),
      conflictAlgorithm: ConflictAlgorithm.replace,
    );
  }

  Future<void> setDefault(String accountId) async {
    final db = await _database.database;
    await db.transaction((txn) async {
      await txn.update('accounts', {'is_default': 0});
      final changed = await txn.update(
        'accounts',
        {'is_default': 1},
        where: 'id = ?',
        whereArgs: [accountId],
      );
      if (changed != 1) throw StateError('Account not found.');
    });
  }

  Future<void> removeAccount(String accountId) async {
    final db = await _database.database;
    await db.delete('accounts', where: 'id = ?', whereArgs: [accountId]);
  }
}
