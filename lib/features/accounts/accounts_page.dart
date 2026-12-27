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
    setState(() { _connecting = true; _error = null; });
    try {
      final user = await _identity.signIn();
      // Request the Colab API scope while this action is directly user initiated.
      await _identity.authorizeColab();
      await _repository.saveAccount(
        id: user.id,
        email: user.email,
        displayName: user.displayName ?? user.email,
      );
      await _repository.setDefault(user.id);
      await _load();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Google account connected: ${user.email}')),
        );
      }
    } catch (error) {
      if (mounted) setState(() => _error = error.toString());
    } finally {
      if (mounted) setState(() => _connecting = false);
    }
  }


  Future<void> _switchAccount(ConnectedAccount target) async {
    setState(() { _connecting = true; _error = null; });
    try {
      await _identity.signOut();
      final user = await _identity.signIn();
      await _identity.authorizeColab();
      await _repository.saveAccount(
        id: user.id,
        email: user.email,
        displayName: user.displayName ?? user.email,
      );
      await _repository.setDefault(user.id);
      await _load();
      if (mounted) {
        final message = user.email == target.email
            ? 'Active account: ${user.email}'
            : 'Google selected ${user.email}, not ${target.email}. Active account updated to the selected Google identity.';
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(message)));
      }
    } catch (error) {
      if (mounted) setState(() => _error = error.toString());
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
      if (_identity.currentUser?.id == account.id) {
        await _identity.signOut();
      }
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
                    child: Text('Accounts',
                        style: Theme.of(context).textTheme.headlineMedium?.copyWith(
                              fontWeight: FontWeight.w800,
                            )),
                  ),
                  FilledButton.icon(
                    onPressed: _connecting ? null : _connectGoogle,
                    icon: _connecting
                        ? const SizedBox(width: 18, height: 18,
                            child: CircularProgressIndicator(strokeWidth: 2))
                        : const Icon(Icons.add_rounded),
                    label: const Text('Connect'),
                  ),
                ]),
                const SizedBox(height: 8),
                const Text(
                  'Connect a Google identity and grant the Colab API permission. Credentials are managed by the Google Sign-In SDK.',
                ),
                if (_error != null) ...[
                  const SizedBox(height: 12),
                  Text(_error!, style: TextStyle(
                    color: Theme.of(context).colorScheme.error,
                  )),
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
                          child: Icon(active ? Icons.verified_user_rounded : Icons.person_rounded),
                        ),
                        title: Text(account.displayName),
                        subtitle: Text(account.email),
                        trailing: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            if (active)
                              const Chip(label: Text('Active'))
                            else
                              IconButton(
                                tooltip: 'Switch to account',
                                onPressed: _connecting ? null : () => _switchAccount(account),
                                icon: const Icon(Icons.swap_horiz_rounded),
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
