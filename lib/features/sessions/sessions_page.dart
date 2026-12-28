import 'package:flutter/material.dart';

import '../../core/models/colab_runtime.dart';
import '../../core/models/connected_account.dart';
import '../../core/repositories/account_repository.dart';
import '../../core/services/colab_api_client.dart';
import '../../core/services/google_identity_service.dart';

class SessionsPage extends StatefulWidget {
  const SessionsPage({super.key});

  @override
  State<SessionsPage> createState() => _SessionsPageState();
}

class _SessionsPageState extends State<SessionsPage> {
  final GoogleIdentityService _identity = GoogleIdentityService.instance;
  final AccountRepository _accountsRepository = AccountRepository();
  List<ConnectedAccount> _accounts = const [];
  String? _selectedAccountId;
  late final ColabApiClient _api;
  List<ColabRuntime> _runtimes = const [];
  bool _loading = true;
  bool _creating = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _api = ColabApiClient(accessTokenProvider: _identity.accessTokenForColab);
    _refresh();
  }

  @override
  void dispose() {
    _api.close();
    super.dispose();
  }

  Future<void> _refresh() async {
    setState(() { _loading = true; _error = null; });
    try {
      await _identity.initialize();
      _accounts = await _accountsRepository.listAccounts();
      _selectedAccountId ??= _identity.currentUser?.id ??
          (_accounts.where((account) => account.isDefault).isEmpty
              ? null
              : _accounts.firstWhere((account) => account.isDefault).id);
      // Never launch an account chooser merely by opening Sessions.
      // Explicit activation happens from the account picker or New action.
      final token = await _identity.accessTokenForColab();
      if (token == null) {
        throw const ColabApiException(
          'Connect a Google account and grant Colab permission in Accounts first.',
        );
      }
      final runtimes = await _api.listRuntimes();
      if (mounted) {
        setState(() {
          _runtimes = runtimes;
          _loading = false;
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

  Future<void> _createRuntime() async {
    try {
      if (_selectedAccountId != null) {
        await _identity.activateAccount(_selectedAccountId!);
      }
      final specs = await _api.listRuntimeSpecs();
      if (!mounted) return;
      if (specs.isEmpty) {
        setState(() => _error = 'Google did not return any eligible runtime specifications for this account.');
        return;
      }
      final selected = await showModalBottomSheet<ColabRuntimeSpec>(
        context: context,
        showDragHandle: true,
        builder: (context) => SafeArea(
          child: ListView(
            shrinkWrap: true,
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
            children: [
              Padding(
                padding: const EdgeInsets.all(8),
                child: Text('Choose runtime type',
                    style: Theme.of(context).textTheme.titleLarge),
              ),
              ...specs.map((spec) => ListTile(
                leading: Icon(
                  spec.variant == 'VARIANT_GPU'
                      ? Icons.memory_rounded
                      : spec.variant == 'VARIANT_TPU'
                          ? Icons.developer_board_rounded
                          : Icons.computer_rounded,
                ),
                title: Text(spec.label),
                subtitle: Text(spec.key.toString()),
                onTap: () => Navigator.pop(context, spec),
              )),
            ],
          ),
        ),
      );
      if (!mounted || selected == null) return;

      final confirmed = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Create Colab runtime?'),
          content: Text(
            'Start a ${selected.label} runtime? Colab availability and compute-unit limits depend on your account.',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: const Text('Create runtime'),
            ),
          ],
        ),
      );
      if (confirmed != true) return;

      setState(() { _creating = true; _error = null; });
      final runtime = await _api.createRuntime(selected);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Runtime created: ${runtime.id}')),
        );
      }
      await _refresh();
    } catch (error) {
      if (mounted) setState(() => _error = error.toString());
    } finally {
      if (mounted) setState(() => _creating = false);
    }
  }

  Future<void> _stopRuntime(ColabRuntime runtime) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Stop Colab runtime?'),
        content: Text(
          'This will release the runtime ${runtime.id}. Any unsaved work in the runtime may be lost.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Stop runtime'),
          ),
        ],
      ),
    );
    if (confirmed != true) return;
    try {
      await _api.deleteRuntime(runtime.name);
      await _refresh();
    } catch (error) {
      if (mounted) setState(() => _error = error.toString());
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
                    child: Text('Sessions',
                        style: Theme.of(context).textTheme.headlineMedium?.copyWith(
                              fontWeight: FontWeight.w800,
                            )),
                  ),
                  IconButton(
                    tooltip: 'Refresh sessions',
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
                const Text('Live Colab runtimes. Select the saved Google account to use.'),
                if (_accounts.isNotEmpty) ...[
                  const SizedBox(height: 12),
                  DropdownButtonFormField<String>(
                    value: _selectedAccountId,
                    decoration: const InputDecoration(
                      labelText: 'Google account for this session',
                      border: OutlineInputBorder(),
                    ),
                    items: _accounts.map((account) => DropdownMenuItem(
                      value: account.id,
                      child: Text(account.email, overflow: TextOverflow.ellipsis),
                    )).toList(),
                    onChanged: _creating ? null : (accountId) async {
                      if (accountId == null) return;
                      setState(() {
                        _selectedAccountId = accountId;
                        _loading = true;
                        _error = null;
                      });
                      try {
                        await _identity.activateAccount(accountId);
                        await _accountsRepository.setDefault(accountId);
                        await _refresh();
                      } catch (error) {
                        if (mounted) {
                          setState(() {
                            _error = error.toString();
                            _loading = false;
                          });
                        }
                      }
                    },
                  ),
                  const SizedBox(height: 8),
                  Align(
                    alignment: Alignment.centerLeft,
                    child: OutlinedButton.icon(
                      onPressed: (_creating || _selectedAccountId == null)
                          ? null
                          : () async {
                              setState(() { _loading = true; _error = null; });
                              try {
                                await _identity.activateAccount(_selectedAccountId!);
                                await _accountsRepository.setDefault(_selectedAccountId!);
                                await _refresh();
                              } catch (error) {
                                if (mounted) {
                                  setState(() {
                                    _error = error.toString();
                                    _loading = false;
                                  });
                                }
                              }
                            },
                      icon: const Icon(Icons.person_pin_circle_outlined),
                      label: const Text('Use selected account'),
                    ),
                  ),
                ],
                if (_error != null) ...[
                  const SizedBox(height: 12),
                  Container(
                    padding: const EdgeInsets.all(14),
                    decoration: BoxDecoration(
                      color: Theme.of(context).colorScheme.errorContainer,
                      borderRadius: BorderRadius.circular(16),
                    ),
                    child: Text(_error!,
                        style: TextStyle(
                          color: Theme.of(context).colorScheme.onErrorContainer,
                        )),
                  ),
                ],
                const SizedBox(height: 16),
              ]),
            ),
            if (_loading)
              const SliverFillRemaining(
                hasScrollBody: false,
                child: Center(child: CircularProgressIndicator()),
              )
            else if (_error != null && _runtimes.isEmpty)
              SliverFillRemaining(
                hasScrollBody: false,
                child: Center(
                  child: Padding(
                    padding: const EdgeInsets.all(28),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        const Icon(Icons.cloud_off_rounded, size: 52),
                        const SizedBox(height: 12),
                        const Text('Unable to load sessions'),
                        const SizedBox(height: 12),
                        OutlinedButton.icon(
                          onPressed: _refresh,
                          icon: const Icon(Icons.refresh_rounded),
                          label: const Text('Try again'),
                        ),
                      ],
                    ),
                  ),
                ),
              )
            else if (_runtimes.isEmpty)
              const SliverFillRemaining(
                hasScrollBody: false,
                child: Center(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(Icons.cloud_queue_rounded, size: 56),
                      SizedBox(height: 12),
                      Text('No active Colab runtimes'),
                      SizedBox(height: 6),
                      Text('Create a runtime to get started.'),
                    ],
                  ),
                ),
              )
            else
              SliverPadding(
                padding: const EdgeInsets.fromLTRB(20, 0, 20, 24),
                sliver: SliverList.separated(
                  itemCount: _runtimes.length,
                  separatorBuilder: (_, __) => const SizedBox(height: 10),
                  itemBuilder: (context, index) {
                    final runtime = _runtimes[index];
                    return Card(
                      child: ListTile(
                        leading: const CircleAvatar(
                          child: Icon(Icons.cloud_done_rounded),
                        ),
                        title: Text(runtime.id,
                            maxLines: 1, overflow: TextOverflow.ellipsis),
                        subtitle: Text(
                          '${runtime.variant.replaceFirst('VARIANT_', '')} · ${runtime.accelerator} · ${runtime.shape.replaceFirst('SHAPE_', '')}',
                        ),
                        trailing: PopupMenuButton<String>(
                          onSelected: (value) {
                            if (value == 'stop') _stopRuntime(runtime);
                            if (value == 'refresh') _refresh();
                          },
                          itemBuilder: (_) => const [
                            PopupMenuItem(value: 'refresh', child: Text('Refresh')),
                            PopupMenuItem(value: 'stop', child: Text('Stop runtime')),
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
