import 'dart:io';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../core/models/colab_runtime.dart';
import '../../core/models/connected_account.dart';
import '../../core/repositories/account_repository.dart';
import '../../core/services/colab_api_client.dart';
import '../../core/services/google_identity_service.dart';
import '../../core/services/jupyter_execution_service.dart';

class _AccountRuntime {
  const _AccountRuntime(this.account, this.runtime);
  final ConnectedAccount account;
  final ColabRuntime runtime;
}

class SessionsPage extends StatefulWidget {
  const SessionsPage({super.key});

  @override
  State<SessionsPage> createState() => _SessionsPageState();
}

class _SessionsPageState extends State<SessionsPage> {
  final GoogleIdentityService _identity = GoogleIdentityService.instance;
  final AccountRepository _accountsRepository = AccountRepository();
  late final ColabApiClient _api;
  List<ConnectedAccount> _accounts = const [];
  List<_AccountRuntime> _runtimes = const [];
  final Map<String, String> _accountErrors = {};
  bool _loading = true;
  bool _creating = false;
  String? _error;
  Map<String, String> _sessionNames = {};

  @override
  void initState() {
    super.initState();
    _api = ColabApiClient(
      accessTokenProvider: _identity.accessTokenForColab,
      accountAccessTokenProvider: (accountId) => _identity.accessTokenForColab(
        accountId: accountId,
        activateIfNeeded: false,
      ),
    );
    _refresh();
  }

  @override
  void dispose() {
    _api.close();
    super.dispose();
  }

  Future<void> _refresh() async {
    if (mounted) {
      setState(() { _loading = true; _error = null; });
    }
    try {
      await _identity.initialize();
      final accounts = await _accountsRepository.listAccounts();
      final preferences = await SharedPreferences.getInstance();
      final all = <_AccountRuntime>[];
      final savedNames = <String, String>{};
      _accountErrors.clear();

      for (final account in accounts) {
        if (!_identity.hasCachedAccount(account.id)) {
          _accountErrors[account.id] =
              'Reconnect this account when creating a session to refresh its Google authorization.';
          continue;
        }
        try {
          final runtimes = await _api.listRuntimes(accountId: account.id);
          all.addAll(runtimes.map((runtime) => _AccountRuntime(account, runtime)));
        } catch (error) {
          _accountErrors[account.id] = error.toString();
        }
      }

      for (final item in all) {
        final saved = preferences.getString('session_name_${item.runtime.name}');
        if (saved != null && saved.trim().isNotEmpty) {
          savedNames[item.runtime.name] = saved.trim();
        }
      }
      if (mounted) {
        setState(() {
          _accounts = accounts;
          _runtimes = all;
          _sessionNames = savedNames;
          _loading = false;
        });
      }
    } catch (error) {
      if (mounted) {
        setState(() { _error = error.toString(); _loading = false; });
      }
    }
  }

  Future<T?> _pushChoicePage<T>({
    required String title,
    required List<Widget> Function(BuildContext routeContext) buildChildren,
  }) {
    return Navigator.of(context).push<T>(
      MaterialPageRoute<T>(
        builder: (routeContext) => Scaffold(
          appBar: AppBar(title: Text(title)),
          body: SafeArea(
            child: ListView(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
              children: buildChildren(routeContext),
            ),
          ),
        ),
      ),
    );
  }

  Future<ConnectedAccount?> _chooseAccount() {
    return _pushChoicePage<ConnectedAccount>(
      title: 'Create session with',
      buildChildren: (routeContext) => _accounts.map((account) => ListTile(
        leading: const Icon(Icons.account_circle_outlined),
        title: Text(account.displayName),
        subtitle: Text(account.email),
        onTap: () => Navigator.of(routeContext).pop(account),
      )).toList(),
    );
  }

  Future<void> _reconnectAccount(ConnectedAccount account) async {
    if (mounted) {
      setState(() {
        _loading = true;
        _accountErrors.remove(account.id);
      });
    }
    try {
      await _identity.activateAccount(account.id);
      await _identity.authorizeColab(accountId: account.id);
      await _refresh();
    } catch (error) {
      if (mounted) {
        setState(() {
          _accountErrors[account.id] = 'Reconnect failed: $error';
          _loading = false;
        });
      }
    }
  }

  Future<String?> _requestDriveInput(String prompt) async {
    final controller = TextEditingController();
    final value = await Navigator.of(context).push<String>(
      MaterialPageRoute<String>(
        builder: (routeContext) => Scaffold(
          appBar: AppBar(
            title: const Text('Google Drive authorization'),
            actions: [
              TextButton(
                onPressed: () => Navigator.of(routeContext).pop(controller.text),
                child: const Text('Submit'),
              ),
            ],
          ),
          body: SafeArea(
            child: ListView(
              padding: const EdgeInsets.all(20),
              children: [
                SelectableText(prompt),
                const SizedBox(height: 16),
                TextField(
                  controller: controller,
                  autofocus: true,
                  decoration: const InputDecoration(
                    hintText: 'Paste authorization code if requested',
                    border: OutlineInputBorder(),
                  ),
                  onSubmitted: (text) => Navigator.of(routeContext).pop(text),
                ),
              ],
            ),
          ),
        ),
      ),
    );
    controller.dispose();
    return value;
  }

  Future<bool> _mountDrive(ConnectedAccount account, ColabRuntime runtime) async {
    final api = ColabApiClient(
      accessTokenProvider: () => _identity.accessTokenForColab(
        accountId: account.id,
        activateIfNeeded: false,
      ),
    );
    final execution = JupyterExecutionService(colabApi: api);
    Directory? temp;
    try {
      temp = await Directory.systemTemp.createTemp('colab-drive-mount-');
      final script = File('${temp.path}/mount_drive.py');
      await script.writeAsString("""
from pathlib import Path
_drive_root = Path('/content/drive/MyDrive')
if not _drive_root.is_dir():
    from google.colab import drive
    drive.mount('/content/drive')
if not _drive_root.is_dir():
    raise RuntimeError('Google Drive mount was not confirmed')
print('DRIVE_MOUNTED')
""");
      final result = await execution.runFile(
        runtime: runtime,
        localPath: script.path,
        onOutput: (_) {},
        onInputRequest: _requestDriveInput,
      );
      return result.success;
    } finally {
      if (temp != null) {
        try { await temp.delete(recursive: true); } catch (_) {}
      }
      execution.close();
      api.close();
    }
  }

  Future<String?> _requestSessionName(String suggested) async {
    final controller = TextEditingController(text: suggested);
    final value = await Navigator.of(context).push<String>(
      MaterialPageRoute<String>(
        builder: (routeContext) => Scaffold(
          appBar: AppBar(
            title: const Text('Name this session'),
            actions: [
              TextButton(
                onPressed: () => Navigator.of(routeContext).pop(controller.text.trim()),
                child: const Text('Continue'),
              ),
            ],
          ),
          body: SafeArea(
            child: Padding(
              padding: const EdgeInsets.all(20),
              child: TextField(
                controller: controller,
                autofocus: true,
                textCapitalization: TextCapitalization.words,
                decoration: const InputDecoration(
                  labelText: 'Session name',
                  hintText: 'e.g. Video Processing',
                  border: OutlineInputBorder(),
                ),
                onSubmitted: (value) => Navigator.of(routeContext).pop(value.trim()),
              ),
            ),
          ),
        ),
      ),
    );
    controller.dispose();
    return value == null || value.trim().isEmpty ? null : value.trim();
  }

  Future<void> _createRuntime() async {
    if (_accounts.isEmpty) {
      setState(() => _error = 'Add a Google account in Accounts first.');
      return;
    }
    final account = await _chooseAccount();
    if (account == null || !mounted) {
      return;
    }

    setState(() { _creating = true; _error = null; });
    try {
      await _identity.activateAccount(account.id);
      await _identity.authorizeColab(accountId: account.id);
      await _refresh();
      final specs = await _api.listRuntimeSpecs(accountId: account.id);
      if (!mounted) {
        return;
      }
      if (specs.isEmpty) {
        setState(() => _error = 'Google did not return eligible runtime specifications for ${account.email}.');
        return;
      }
      final selected = await _pushChoicePage<ColabRuntimeSpec>(
        title: 'Choose runtime type',
        buildChildren: (routeContext) => specs.map((spec) => ListTile(
          leading: Icon(
            spec.variant == 'VARIANT_GPU'
                ? Icons.memory_rounded
                : spec.variant == 'VARIANT_TPU'
                    ? Icons.developer_board_rounded
                    : Icons.computer_rounded,
          ),
          title: Text(spec.label),
          subtitle: Text(spec.key.toString()),
          onTap: () => Navigator.of(routeContext).pop(spec),
        )).toList(),
      );
      if (!mounted || selected == null) {
        return;
      }

      final confirmed = await Navigator.of(context).push<bool>(
        MaterialPageRoute<bool>(
          builder: (routeContext) => Scaffold(
            appBar: AppBar(title: const Text('Confirm new session')),
            body: SafeArea(
              child: Padding(
                padding: const EdgeInsets.all(20),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      'Create Colab runtime?',
                      style: Theme.of(routeContext).textTheme.titleLarge,
                    ),
                    const SizedBox(height: 12),
                    Text(
                      'Start a ${selected.label} runtime for ${account.email}? '
                      'This may use that account’s Colab compute quota.',
                    ),
                    const Spacer(),
                    OutlinedButton(
                      onPressed: () => Navigator.of(routeContext).pop(false),
                      child: const Text('Cancel'),
                    ),
                    const SizedBox(height: 8),
                    FilledButton(
                      onPressed: () => Navigator.of(routeContext).pop(true),
                      child: const Text('Create runtime'),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      );
      if (confirmed != true) {
        return;
      }

      final sessionName = await _requestSessionName(
        '${selected.variant.replaceFirst('VARIANT_', '')} · ${selected.accelerator}',
      );
      if (!mounted || sessionName == null) {
        return;
      }
      final runtime = await _api.createRuntime(selected, accountId: account.id);
      final preferences = await SharedPreferences.getInstance();
      await preferences.setString('session_name_${runtime.name}', sessionName);
      if (mounted) {
        setState(() => _sessionNames[runtime.name] = sessionName);
      }
      var driveMounted = false;
      try {
        driveMounted = await _mountDrive(account, runtime);
      } catch (_) {
        // Runtime creation remains successful even if Drive authorization is deferred.
      }
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(driveMounted
                ? 'Session created for ${account.email}; Google Drive is mounted.'
                : 'Session created for ${account.email}; Drive mount is pending. Open Drive to retry.'),
          ),
        );
      }
      await _refresh();
    } catch (error) {
      if (mounted) {
        setState(() => _error = error.toString());
      }
    } finally {
      if (mounted) {
        setState(() => _creating = false);
      }
    }
  }

  Future<void> _renameSession(_AccountRuntime item) async {
    final current = _sessionNames[item.runtime.name] ?? item.runtime.id;
    final name = await _requestSessionName(current);
    if (name == null) return;
    final preferences = await SharedPreferences.getInstance();
    await preferences.setString('session_name_${item.runtime.name}', name);
    if (mounted) setState(() => _sessionNames[item.runtime.name] = name);
  }

  Future<void> _stopRuntime(_AccountRuntime item) async {
    final confirmed = await Navigator.of(context).push<bool>(
      MaterialPageRoute<bool>(
        builder: (routeContext) => Scaffold(
          appBar: AppBar(title: const Text('Stop Colab runtime?')),
          body: SafeArea(
            child: Padding(
              padding: const EdgeInsets.all(20),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    'Stop ${_sessionNames[item.runtime.name] ?? item.runtime.id} '
                    'for ${item.account.email}? Unsaved work in that runtime may be lost.',
                  ),
                  const Spacer(),
                  OutlinedButton(
                    onPressed: () => Navigator.of(routeContext).pop(false),
                    child: const Text('Cancel'),
                  ),
                  const SizedBox(height: 8),
                  FilledButton(
                    onPressed: () => Navigator.of(routeContext).pop(true),
                    child: const Text('Stop runtime'),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
    if (confirmed != true) {
        return;
      }
    try {
      await _api.deleteRuntime(item.runtime.name, accountId: item.account.id);
      await _refresh();
    } catch (error) {
      if (mounted) {
        setState(() => _error = error.toString());
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final grouped = <String, List<_AccountRuntime>>{};
    for (final item in _runtimes) {
      grouped.putIfAbsent(item.account.id, () => []).add(item);
    }

    return Scaffold(
      body: SafeArea(
        child: CustomScrollView(
          slivers: [
            SliverPadding(
              padding: const EdgeInsets.fromLTRB(20, 20, 20, 14),
              sliver: SliverList.list(children: [
                Row(children: [
                  Expanded(
                    child: Text('Sessions',
                        style: Theme.of(context).textTheme.headlineMedium?.copyWith(
                              fontWeight: FontWeight.w800,
                            )),
                  ),
                  IconButton(
                    tooltip: 'Refresh all accounts',
                    onPressed: _loading ? null : _refresh,
                    icon: const Icon(Icons.refresh_rounded),
                  ),
                  const SizedBox(width: 4),
                  FilledButton.icon(
                    onPressed: (_loading || _creating) ? null : _createRuntime,
                    icon: _creating
                        ? const SizedBox(width: 18, height: 18,
                            child: CircularProgressIndicator(strokeWidth: 2))
                        : const Icon(Icons.add_rounded),
                    label: const Text('New'),
                  ),
                ]),
                const SizedBox(height: 8),
                const Text('All active Colab sessions grouped by Google account. Choose an account only when creating a new session.'),
                if (_error != null) ...[
                  const SizedBox(height: 12),
                  Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
                ],
                const SizedBox(height: 16),
              ]),
            ),
            if (_loading)
              const SliverFillRemaining(
                hasScrollBody: false,
                child: Center(child: CircularProgressIndicator()),
              )
            else if (_accounts.isEmpty)
              const SliverFillRemaining(
                hasScrollBody: false,
                child: Center(child: Text('Add a Google account to view its sessions.')),
              )
            else if (_runtimes.isEmpty && _accountErrors.isEmpty)
              const SliverFillRemaining(
                hasScrollBody: false,
                child: Center(child: Text('No active Colab sessions across connected accounts.')),
              )
            else
              SliverPadding(
                padding: const EdgeInsets.fromLTRB(20, 0, 20, 24),
                sliver: SliverList(
                  delegate: SliverChildListDelegate([
                    for (final account in _accounts) ...[
                      Padding(
                        padding: const EdgeInsets.only(top: 8, bottom: 8),
                        child: Row(children: [
                          const Icon(Icons.account_circle_outlined),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Text(account.email,
                                style: Theme.of(context).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700)),
                          ),
                          Text('${grouped[account.id]?.length ?? 0} sessions',
                              style: Theme.of(context).textTheme.labelMedium),
                        ]),
                      ),
                      if (_accountErrors.containsKey(account.id))
                        Card(
                          child: ListTile(
                            leading: const Icon(Icons.info_outline_rounded),
                            title: const Text('Account needs authorization'),
                            subtitle: Text(_accountErrors[account.id]!),
                            trailing: TextButton(
                              onPressed: _loading
                                  ? null
                                  : () => _reconnectAccount(account),
                              child: const Text('Reconnect'),
                            ),
                          ),
                        ),
                      for (final item in grouped[account.id] ?? const <_AccountRuntime>[])
                        Card(
                          child: ListTile(
                            leading: const CircleAvatar(child: Icon(Icons.cloud_done_rounded)),
                            title: Text(_sessionNames[item.runtime.name] ?? 'Colab session · ${item.runtime.id}',
                                maxLines: 1, overflow: TextOverflow.ellipsis),
                            isThreeLine: true,
                            subtitle: Text(
                              '${item.runtime.id}\n${item.runtime.variant.replaceFirst('VARIANT_', '')} · ${item.runtime.accelerator} · ${item.runtime.shape.replaceFirst('SHAPE_', '')}',
                            ),
                            trailing: PopupMenuButton<String>(
                              onSelected: (value) {
                                if (value == 'stop') {
                                  _stopRuntime(item);
                                }
                                if (value == 'rename') {
                                  _renameSession(item);
                                }
                                if (value == 'refresh') {
                                  _refresh();
                                }
                              },
                              itemBuilder: (_) => const [
                                PopupMenuItem(value: 'rename', child: Text('Rename session')),
                                PopupMenuItem(value: 'refresh', child: Text('Refresh all')),
                                PopupMenuItem(value: 'stop', child: Text('Stop runtime')),
                              ],
                            ),
                          ),
                        ),
                    ],
                  ]),
                ),
              ),
          ],
        ),
      ),
    );
  }
}
