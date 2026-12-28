import 'package:flutter/material.dart';

import '../../core/models/connected_account.dart';
import '../../core/repositories/account_repository.dart';
import '../../core/services/google_identity_service.dart';

class AccountsPage extends StatefulWidget {
  const AccountsPage({super.key});

  @override
  State<AccountsPage> createState() => _AccountsPageState();
}

class _AccountsPageState extends State<AccountsPage> {
  final AccountRepository _repository = AccountRepository();
  final GoogleIdentityService _identity = GoogleIdentityService.instance;
  List<ConnectedAccount> _accounts = const [];
  bool _loading = true;
  bool _connecting = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      await _identity.initialize();
      final accounts = await _repository.listAccounts();
      if (mounted) {
        setState(() {
          _accounts = accounts;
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

  Future<void> _connectGoogle() async {
    setState(() {
      _connecting = true;
      _error = null;
    });

    try {
      // Persist the selected Google identity first. Colab consent is a
      // separate permission step and must not prevent adding the account.
      final user = await _identity.signIn();
      await _repository.saveAccount(
        id: user.id,
        email: user.email,
        displayName: user.displayName ?? user.email,
      );
      await _repository.setDefault(user.id);
      await _load();

      String? authorizationWarning;
      try {
        await _identity.authorizeColab();
      } catch (error) {
        authorizationWarning = error.toString();
      }

      if (mounted) {
        final message = authorizationWarning == null
            ? 'Google account connected and Colab authorized: ${user.email}'
            : 'Account added: ${user.email}. Colab permission was not granted yet. You can retry authorization when using Colab. ($authorizationWarning)';
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(message),
            duration: const Duration(seconds: 7),
          ),
        );
      }
    } catch (error) {
      if (mounted) {
        setState(() => _error = 'Google sign-in failed: $error');
      }
    } finally {
      if (mounted) setState(() => _connecting = false);
    }
  }

  Future<void> _switchAccount(ConnectedAccount target) async {
    setState(() {
      _connecting = true;
      _error = null;
    });
    try {
      final user = await _identity.activateAccount(target.id);
      await _repository.saveAccount(
        id: user.id,
        email: user.email,
        displayName: user.displayName ?? user.email,
      );
      await _repository.setDefault(user.id);
      await _load();

      String? authorizationWarning;
      try {
        await _identity.authorizeColab();
      } catch (error) {
        authorizationWarning = error.toString();
      }

      if (mounted) {
        final identityMessage = user.email == target.email
            ? 'Active account: ${user.email}'
            : 'Google selected ${user.email}, not ${target.email}. Active account updated to the selected Google identity.';
        final permissionMessage = authorizationWarning == null
            ? ''
            : ' Colab permission is still pending: $authorizationWarning';
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('$identityMessage$permissionMessage')),
        );
      }
    } catch (error) {
      if (mounted) setState(() => _error = 'Google sign-in failed: $error');
    } finally {
      if (mounted) setState(() => _connecting = false);
    }
  }

  Future<void> _remove(ConnectedAccount account) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Remove account?'),
        content: Text('Remove ${account.email} from this app?'),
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
                      style: Theme.of(context)
                          .textTheme
                          .headlineMedium
                          ?.copyWith(fontWeight: FontWeight.w800),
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
                    label: const Text('Connect'),
                  ),
                ]),
                const SizedBox(height: 8),
                const Text(
                  'Saved accounts remain listed. Switching accounts will not sign out other Google accounts.',
                ),
                if (_error != null) ...[
                  const SizedBox(height: 12),
                  Text(
                    _error!,
                    style: TextStyle(
                      color: Theme.of(context).colorScheme.error,
                    ),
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
                      Text('Tap Connect to sign in and authorize Colab.'),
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
                    final active = _identity.currentUser?.id == account.id;
                    return Card(
                      child: ListTile(
                        leading: CircleAvatar(
                          child: Icon(
                            active
                                ? Icons.verified_user_rounded
                                : Icons.person_rounded,
                          ),
                        ),
                        title: Text(account.displayName),
                        subtitle: Text(account.email),
                        trailing: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            if (active)
                              const Chip(label: Text('Selected'))
                            else ...[
                              const Chip(label: Text('Saved')),
                              IconButton(
                                tooltip: 'Use this account',
                                onPressed: _connecting
                                    ? null
                                    : () => _switchAccount(account),
                                icon: const Icon(Icons.swap_horiz_rounded),
                              ),
                            ],
                            IconButton(
                              tooltip: 'Remove account',
                              onPressed:
                                  _connecting ? null : () => _remove(account),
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
