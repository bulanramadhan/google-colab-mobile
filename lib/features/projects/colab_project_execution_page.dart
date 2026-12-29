import 'dart:io';

import 'package:flutter/material.dart';
import 'package:path/path.dart' as p;
import 'package:shared_preferences/shared_preferences.dart';

import '../../core/models/colab_runtime.dart';
import '../../core/models/connected_account.dart';
import '../../core/repositories/account_repository.dart';
import '../../core/services/colab_api_client.dart';
import '../../core/services/colab_session_recovery_service.dart';
import '../../core/services/google_identity_service.dart';
import '../../core/services/jupyter_execution_service.dart';
import 'python_input_dialog.dart';

class _ProjectColabRuntime {
  const _ProjectColabRuntime({required this.account, required this.runtime});
  final ConnectedAccount account;
  final ColabRuntime runtime;
}

class ColabProjectExecutionPage extends StatefulWidget {
  const ColabProjectExecutionPage({super.key, required this.file});

  final File file;

  @override
  State<ColabProjectExecutionPage> createState() => _ColabProjectExecutionPageState();
}

class _ColabProjectExecutionPageState extends State<ColabProjectExecutionPage> {
  static const _autoRecoverKey = 'auto_recover_colab_session';

  final _identity = GoogleIdentityService.instance;
  final _accounts = AccountRepository();
  late final ColabApiClient _api;
  late final JupyterExecutionService _execution;
  late final ColabSessionRecoveryService _recovery;
  final _output = StringBuffer();
  List<_ProjectColabRuntime> _runtimes = const [];
  String? _selectedRuntimeName;
  String? _selectedAccountId;
  String? _error;
  bool _loading = true;
  bool _running = false;
  bool _finished = false;

  @override
  void initState() {
    super.initState();
    _api = ColabApiClient(
      accessTokenProvider: _identity.accessTokenForColab,
      accountAccessTokenProvider: (id) => _identity.accessTokenForColab(
        accountId: id,
        activateIfNeeded: false,
      ),
      invalidTokenHandler: (token, id) =>
          _identity.invalidateColabAccessToken(token, accountId: id),
    );
    _execution = JupyterExecutionService(colabApi: _api);
    _recovery = ColabSessionRecoveryService(
      listRuntimes: (accountId) => _api.listRuntimes(accountId: accountId),
      getRuntime: (runtimeName, accountId) =>
          _api.getRuntime(runtimeName, accountId: accountId),
      createRuntime: (spec, accountId) =>
          _api.createRuntime(spec, accountId: accountId),
    );
    _loadRuntimes();
  }

  @override
  void dispose() {
    _execution.close();
    _api.close();
    super.dispose();
  }

  Future<void> _loadRuntimes() async {
    setState(() { _loading = true; _error = null; });
    try {
      await _identity.initialize();
      final accounts = await _accounts.listAccounts();
      if (accounts.isEmpty) {
        throw const ColabApiException('No saved Google accounts. Add an account in Accounts first.');
      }
      final found = <_ProjectColabRuntime>[];
      final failures = <String>[];
      for (final account in accounts) {
        try {
          final sessions = await _api.listRuntimes(accountId: account.id);
          found.addAll(sessions.map((runtime) =>
              _ProjectColabRuntime(account: account, runtime: runtime)));
        } catch (error) {
          failures.add('${account.email}: $error');
        }
      }
      if (!mounted) return;
      setState(() {
        _runtimes = found;
        if (found.length == 1) {
          _selectedRuntimeName = found.single.runtime.name;
          _selectedAccountId = found.single.account.id;
        }
        _loading = false;
        if (found.isEmpty) {
          _error = failures.isEmpty
              ? 'No active Colab sessions were found for your saved Google accounts.'
              : failures.join('\n');
        }
      });
    } catch (error) {
      if (mounted) setState(() { _error = error.toString(); _loading = false; });
    }
  }

  _ProjectColabRuntime? get _selected {
    for (final item in _runtimes) {
      if (item.runtime.name == _selectedRuntimeName &&
          item.account.id == _selectedAccountId) {
        return item;
      }
    }
    return null;
  }

  Future<String?> _requestInput(String prompt) {
    if (!mounted) return Future.value(null);
    return showPythonInputDialog(
      context,
      title: 'Colab input required',
      prompt: prompt,
    );
  }

  Future<void> _tryRecoverConnection(_ProjectColabRuntime selected) async {
    final preferences = await SharedPreferences.getInstance();
    if (!(preferences.getBool(_autoRecoverKey) ?? true)) return;

    final result = await _recovery.recover(
      accountId: selected.account.id,
      runtimeName: selected.runtime.name,
    );
    if (!mounted) return;

    if (result.status == SessionRecoveryStatus.reconnected &&
        result.runtime != null) {
      final refreshed = result.runtime!;
      setState(() {
        _runtimes = _runtimes.map((item) {
          if (item.account.id == selected.account.id &&
              item.runtime.name == selected.runtime.name) {
            return _ProjectColabRuntime(
              account: item.account,
              runtime: refreshed,
            );
          }
          return item;
        }).toList(growable: false);
        _output.writeln(
          '\n[Recovery] Runtime masih tersedia. Koneksi Colab berhasil diperbarui.',
        );
        _output.writeln(
          '[Recovery] Periksa output di atas sebelum menjalankan ulang kode. Kode tidak dijalankan otomatis.',
        );
      });
    } else {
      final detail = result.message ?? 'Could not restore the Colab connection.';
      setState(() {
        _output.writeln('\n[Recovery] $detail');
        if (result.status == SessionRecoveryStatus.runtimeMissing) {
          _output.writeln(
            '[Recovery] Runtime baru tidak dibuat otomatis. Buat sesi baru secara manual agar penggunaan kuota tetap dalam kendali Anda.',
          );
        }
      });
    }
  }

  Future<void> _run() async {
    final selected = _selected;
    if (selected == null || _running) return;
    setState(() {
      _running = true;
      _finished = false;
      _error = null;
      _output.clear();
      _output.writeln('Connecting to ${selected.account.email}…');
      _output.writeln('Runtime: ${selected.runtime.id}');
    });
    try {
      final result = await _execution.runFile(
        runtime: selected.runtime,
        accountId: selected.account.id,
        localPath: widget.file.path,
        onOutput: (chunk) {
          if (mounted) setState(() => _output.write(chunk));
        },
        onInputRequest: _requestInput,
      );
      if (!mounted) return;
      setState(() {
        _output.writeln(result.success
            ? '\nExecution completed successfully.'
            : '\nExecution failed.');
        _finished = true;
      });
    } catch (error) {
      if (mounted) {
        setState(() {
          _error = error.toString();
          _output.writeln('\nERROR: $error');
          _finished = true;
        });
      }
      final recoverableTransportFailure = error is SocketException ||
          (error is ColabApiException &&
              (error.statusCode == null ||
                  error.statusCode == 404 ||
                  error.statusCode! >= 500));
      if (recoverableTransportFailure) {
        await _tryRecoverConnection(selected);
      }
    } finally {
      if (mounted) setState(() => _running = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final selected = _selected;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Run on Colab'),
        actions: [
          IconButton(
            tooltip: 'Refresh sessions',
            onPressed: _loading || _running ? null : _loadRuntimes,
            icon: const Icon(Icons.refresh_rounded),
          ),
        ],
      ),
      body: SafeArea(
        child: _loading
            ? const Center(child: CircularProgressIndicator())
            : ListView(
                padding: const EdgeInsets.all(16),
                children: [
                  Card(
                    child: ListTile(
                      leading: const Icon(Icons.code_rounded),
                      title: Text(p.basename(widget.file.path)),
                      subtitle: Text('${p.extension(widget.file.path).toUpperCase().replaceFirst('.', '')} · Executes directly from Projects'),
                    ),
                  ),
                  const SizedBox(height: 12),
                  Text('Active Colab session', style: Theme.of(context).textTheme.titleMedium),
                  const SizedBox(height: 8),
                  if (_runtimes.isEmpty)
                    Card(child: Padding(
                      padding: const EdgeInsets.all(16),
                      child: Text(_error ?? 'No active Colab sessions found.'),
                    ))
                  else
                    ..._runtimes.map((item) {
                      final value = '${item.account.id}|${item.runtime.name}';
                      final current = selected == item;
                      return Card(
                        child: RadioListTile<String>(
                          value: value,
                          groupValue: current ? value : (_selected == null ? null : '${_selected!.account.id}|${_selected!.runtime.name}'),
                          onChanged: _running ? null : (_) => setState(() {
                            _selectedAccountId = item.account.id;
                            _selectedRuntimeName = item.runtime.name;
                          }),
                          title: Text(item.runtime.id),
                          subtitle: Text('${item.account.email}\n${item.runtime.variant.replaceFirst('VARIANT_', '')} · ${item.runtime.accelerator}'),
                          isThreeLine: true,
                        ),
                      );
                    }),
                  if (_error != null && _runtimes.isNotEmpty) ...[
                    const SizedBox(height: 8),
                    Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
                  ],
                  const SizedBox(height: 12),
                  FilledButton.icon(
                    onPressed: selected == null || _running ? null : _run,
                    icon: _running
                        ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                        : const Icon(Icons.play_arrow_rounded),
                    label: Text(_running ? 'Executing…' : 'Execute on Colab'),
                  ),
                  if (_output.isNotEmpty) ...[
                    const SizedBox(height: 20),
                    Row(children: [
                      Expanded(child: Text('Execution output', style: Theme.of(context).textTheme.titleMedium)),
                      if (_finished) const Chip(label: Text('Finished')),
                    ]),
                    const SizedBox(height: 8),
                    Container(
                      width: double.infinity,
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: Theme.of(context).colorScheme.surfaceContainerHighest,
                        borderRadius: BorderRadius.circular(12),
                      ),
                      child: SelectableText(_output.toString(),
                          style: const TextStyle(fontFamily: 'monospace', fontSize: 12)),
                    ),
                  ],
                ],
              ),
      ),
    );
  }
}
