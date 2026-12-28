import 'dart:io';

import 'package:flutter/material.dart';

import '../../core/models/connected_account.dart';
import '../../core/repositories/account_repository.dart';
import '../../core/services/colab_api_client.dart';
import '../../core/services/google_identity_service.dart';
import '../../core/services/jupyter_execution_service.dart';

class AccountsPage extends StatefulWidget {
  const AccountsPage({super.key});

  @override
  State<AccountsPage> createState() => _AccountsPageState();
}

class _AccountsPageState extends State<AccountsPage> {
  final AccountRepository _repository = AccountRepository();
  final GoogleIdentityService _identity = GoogleIdentityService.instance;
  List<ConnectedAccount> _accounts = const [];
  final Map<String, int> _sessionCounts = {};
  final Map<String, String> _accountErrors = {};
  late final ColabApiClient _api;
  bool _loading = true;
  bool _connecting = false;
  String? _error;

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
    _load();
  }

  @override
  void dispose() {
    _api.close();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      await _identity.initialize();
      final accounts = await _repository.listAccounts();
      final sessionCounts = <String, int>{};
      final accountErrors = <String, String>{};
      for (final account in accounts) {
        try {
          final runtimes = await _api.listRuntimes(accountId: account.id);
          sessionCounts[account.id] = runtimes.length;
        } catch (error) {
          accountErrors[account.id] = error.toString();
        }
      }
      if (mounted) {
        setState(() {
          _accounts = accounts;
          _sessionCounts
            ..clear()
            ..addAll(sessionCounts);
          _accountErrors
            ..clear()
            ..addAll(accountErrors);
          _loading = false;
          _error = null;
        });
      }
    } catch (error) {
      if (mounted) {
        setState(() {
          _error = error.toString();
          _loading = false;
        });
      }
    }
  }

  Future<String?> _requestDriveInput(String prompt) async {
    final controller = TextEditingController();
    final value = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Google Drive authorization'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SelectableText(prompt),
            const SizedBox(height: 12),
            TextField(
              controller: controller,
              autofocus: true,
              decoration: const InputDecoration(
                hintText: 'Paste authorization code if requested',
              ),
              onSubmitted: (value) => Navigator.pop(context, value),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, controller.text),
            child: const Text('Submit'),
          ),
        ],
      ),
    );
    controller.dispose();
    return value;
  }

  Future<int> _mountExistingDrives(String accountId) async {
    final api = ColabApiClient(
      accessTokenProvider: () => _identity.accessTokenForColab(
        accountId: accountId,
        activateIfNeeded: false,
      ),
      accountAccessTokenProvider: (id) => _identity.accessTokenForColab(
        accountId: id,
        activateIfNeeded: false,
      ),
      invalidTokenHandler: (token, id) =>
          _identity.invalidateColabAccessToken(token, accountId: id),
    );
    final execution = JupyterExecutionService(colabApi: api);
    Directory? temp;
    var mountedCount = 0;
    try {
      final runtimes = await api.listRuntimes(accountId: accountId);
      if (runtimes.isEmpty) {
        return 0;
      }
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
      for (final runtime in runtimes) {
        try {
          final result = await execution.runFile(
            runtime: runtime,
            localPath: script.path,
            onOutput: (_) {},
            onInputRequest: _requestDriveInput,
          );
          if (result.success) {
            mountedCount++;
          }
        } catch (_) {
          // Keep connecting the account even if one runtime cannot be mounted.
        }
      }
      return mountedCount;
    } finally {
      if (temp != null) {
        try {
          await temp.delete(recursive: true);
        } catch (_) {}
      }
      execution.close();
      api.close();
    }
  }

  Future<void> _connectGoogle() async {
    setState(() {
      _connecting = true;
      _error = null;
    });
    try {
      final user = await _identity.signIn();
      await _repository.saveAccount(
        id: user.id,
        email: user.email,
        displayName: user.displayName ?? user.email,
      );

      await _identity.authorizeColab(accountId: user.id);
      final mountedCount = await _mountExistingDrives(user.id);
      await _load();

      if (mounted) {
        final message = mountedCount > 0
            ? 'Connected ${user.email}. Drive checked/mounted on $mountedCount existing runtime(s).'
            : 'Connected ${user.email}. No existing runtime was found; Drive will be mounted when a runtime is created.';
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(message), duration: const Duration(seconds: 6)),
        );
      }
    } catch (error) {
      if (mounted) {
        setState(() => _error = 'Could not connect Google account: $error');
      }
    } finally {
      if (mounted) {
        setState(() => _connecting = false);
      }
    }
  }

  Future<void> _remove(ConnectedAccount account) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Remove account?'),
        content: Text(
          'Remove ${account.email} from this app? Existing Colab runtimes are not stopped.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Remove'),
          ),
        ],
      ),
    );
    if (confirmed == true) {
      await _repository.removeAccount(account.id);
      _identity.forgetAccount(account.id);
      await _load();
    }
  }

  Widget _accountStatus(ConnectedAccount account) {
    final connected = (_sessionCounts[account.id] ?? 0) > 0;
    final unableToCheck = _accountErrors.containsKey(account.id);
    final color = connected
        ? Colors.green
        : unableToCheck
            ? Theme.of(context).colorScheme.error
            : Theme.of(context).colorScheme.onSurfaceVariant;
    return Chip(
      visualDensity: VisualDensity.compact,
      materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
      avatar: Icon(
        connected ? Icons.check_circle : Icons.link_off,
        size: 16,
        color: color,
      ),
      label: Text(
        connected
            ? 'Connected'
            : unableToCheck
                ? 'Unable to check'
                : 'Not connected',
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: CustomScrollView(
          slivers: [
            SliverPadding(
              padding: const EdgeInsets.fromLTRB(20, 20, 20, 14),
              sliver: SliverList.list(children: [
                Row(children: [
                  Expanded(
                    child: Text(
                      'Accounts',
                      style: Theme.of(context).textTheme.headlineMedium?.copyWith(
                            fontWeight: FontWeight.w800,
                          ),
                    ),
                  ),
                  FilledButton.icon(
                    onPressed: _connecting ? null : _connectGoogle,
                    icon: _connecting
                        ? const SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.add_rounded),
                    label: const Text('Add account'),
                  ),
                ]),
                const SizedBox(height: 8),
                const Text(
                  'Akun tetap tersimpan di sini. Status Connected hanya jika akun memiliki sesi Colab aktif.',
                ),
                if (_error != null) ...[
                  const SizedBox(height: 12),
                  Text(
                    _error!,
                    style: TextStyle(color: Theme.of(context).colorScheme.error),
                  ),
                ],
                const SizedBox(height: 18),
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
                child: Center(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(Icons.account_circle_outlined, size: 58),
                      SizedBox(height: 12),
                      Text('No Google accounts connected'),
                      SizedBox(height: 6),
                      Text('Tap Add account to connect Google and Colab.'),
                    ],
                  ),
                ),
              )
            else
              SliverPadding(
                padding: const EdgeInsets.symmetric(horizontal: 20),
                sliver: SliverList.separated(
                  itemCount: _accounts.length,
                  separatorBuilder: (_, __) => const SizedBox(height: 10),
                  itemBuilder: (context, index) {
                    final account = _accounts[index];
                    return Card(
                      child: Padding(
                        padding: const EdgeInsets.fromLTRB(16, 14, 8, 14),
                        child: Row(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            const Padding(
                              padding: EdgeInsets.only(top: 2, right: 12),
                              child: CircleAvatar(
                                child: Icon(Icons.account_circle_rounded),
                              ),
                            ),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    account.displayName,
                                    maxLines: 2,
                                    overflow: TextOverflow.ellipsis,
                                    style: Theme.of(context).textTheme.titleMedium,
                                  ),
                                  const SizedBox(height: 3),
                                  Text(
                                    account.email,
                                    maxLines: 2,
                                    overflow: TextOverflow.ellipsis,
                                    style: Theme.of(context).textTheme.bodyMedium,
                                  ),
                                  if (_accountErrors.containsKey(account.id)) ...[
                                    const SizedBox(height: 3),
                                    Text(
                                      'Could not check sessions',
                                      style: Theme.of(context).textTheme.bodySmall?.copyWith(
                                            color: Theme.of(context).colorScheme.error,
                                          ),
                                    ),
                                  ],
                                  const SizedBox(height: 8),
                                  _accountStatus(account),
                                ],
                              ),
                            ),
                            IconButton(
                              tooltip: 'Remove account',
                              onPressed: _connecting ? null : () => _remove(account),
                              icon: const Icon(Icons.delete_outline_rounded),
                            ),
                          ],
                        ),
                      ),
                    );
                  },
                ),
              ),
          ],
        ),
      ),
    );
  }
}
