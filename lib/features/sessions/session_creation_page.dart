import 'package:flutter/material.dart';

import '../../core/models/colab_runtime.dart';
import '../../core/models/connected_account.dart';

class SessionCreationRequest {
  const SessionCreationRequest({
    required this.account,
    required this.spec,
    required this.sessionName,
  });

  final ConnectedAccount account;
  final ColabRuntimeSpec spec;
  final String sessionName;
}

typedef SessionSpecLoader = Future<List<ColabRuntimeSpec>> Function(
  ConnectedAccount account,
);

class SessionCreationPage extends StatefulWidget {
  const SessionCreationPage({
    super.key,
    required this.accounts,
    required this.loadSpecs,
  });

  final List<ConnectedAccount> accounts;
  final SessionSpecLoader loadSpecs;

  @override
  State<SessionCreationPage> createState() => _SessionCreationPageState();
}

class _SessionCreationPageState extends State<SessionCreationPage> {
  final TextEditingController _nameController = TextEditingController();
  ConnectedAccount? _account;
  ColabRuntimeSpec? _spec;
  List<ColabRuntimeSpec> _specs = const [];
  bool _loadingSpecs = false;
  String? _error;

  @override
  void dispose() {
    _nameController.dispose();
    super.dispose();
  }

  Future<void> _selectAccount(ConnectedAccount account) async {
    setState(() {
      _account = account;
      _spec = null;
      _specs = const [];
      _loadingSpecs = true;
      _error = null;
    });
    try {
      final specs = await widget.loadSpecs(account);
      if (!mounted) return;
      setState(() {
        _specs = specs;
        _loadingSpecs = false;
        if (specs.isEmpty) {
          _error = 'Google did not return eligible runtime specifications for ${account.email}.';
        }
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _loadingSpecs = false;
        _error = error.toString();
      });
    }
  }

  void _selectSpec(ColabRuntimeSpec spec) {
    setState(() {
      _spec = spec;
      _nameController.text =
          '${spec.variant.replaceFirst('VARIANT_', '')} · ${spec.accelerator}';
      _error = null;
    });
  }

  void _submit() {
    final account = _account;
    final spec = _spec;
    final name = _nameController.text.trim();
    if (account == null || spec == null || name.isEmpty) {
      setState(() => _error = 'Choose an account and runtime, then enter a session name.');
      return;
    }
    Navigator.of(context).pop(SessionCreationRequest(
      account: account,
      spec: spec,
      sessionName: name,
    ));
  }

  @override
  Widget build(BuildContext context) {
    final account = _account;
    final spec = _spec;
    final title = account == null
        ? 'Create session with'
        : spec == null
            ? 'Choose runtime type'
            : 'Confirm new session';

    return Scaffold(
      appBar: AppBar(
        title: Text(title),
        leading: IconButton(
          tooltip: 'Cancel',
          icon: const Icon(Icons.close_rounded),
          onPressed: () => Navigator.of(context).pop(),
        ),
      ),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.fromLTRB(20, 12, 20, 24),
          children: [
            if (account == null) ...[
              Text('Choose the Google account for this Colab runtime.',
                  style: Theme.of(context).textTheme.bodyLarge),
              const SizedBox(height: 12),
              for (final item in widget.accounts)
                Card(
                  child: ListTile(
                    leading: const CircleAvatar(
                      child: Icon(Icons.account_circle_outlined),
                    ),
                    title: Text(item.displayName),
                    subtitle: Text(item.email),
                    trailing: const Icon(Icons.chevron_right_rounded),
                    onTap: _loadingSpecs ? null : () => _selectAccount(item),
                  ),
                ),
            ] else if (_loadingSpecs) ...[
              const SizedBox(height: 48),
              const Center(child: CircularProgressIndicator()),
              const SizedBox(height: 16),
              const Center(child: Text('Checking available Colab runtimes…')),
            ] else if (spec == null) ...[
              Text('Account: ${account.email}',
                  style: Theme.of(context).textTheme.bodyMedium),
              const SizedBox(height: 12),
              for (final item in _specs)
                Card(
                  child: ListTile(
                    leading: Icon(
                      item.variant == 'VARIANT_GPU'
                          ? Icons.memory_rounded
                          : item.variant == 'VARIANT_TPU'
                              ? Icons.developer_board_rounded
                              : Icons.computer_rounded,
                    ),
                    title: Text(item.label),
                    subtitle: Text(item.key.toString()),
                    trailing: const Icon(Icons.chevron_right_rounded),
                    onTap: () => _selectSpec(item),
                  ),
                ),
              TextButton.icon(
                onPressed: () => setState(() {
                  _account = null;
                  _specs = const [];
                  _error = null;
                }),
                icon: const Icon(Icons.arrow_back_rounded),
                label: const Text('Choose another account'),
              ),
            ] else ...[
              Text('Start a ${spec.label} runtime for ${account.email}? '
                  'This may use that account’s Colab compute quota.'),
              const SizedBox(height: 20),
              TextField(
                controller: _nameController,
                autofocus: true,
                textCapitalization: TextCapitalization.words,
                decoration: const InputDecoration(
                  labelText: 'Session name',
                  hintText: 'e.g. Video Processing',
                  border: OutlineInputBorder(),
                ),
                onChanged: (_) => setState(() {}),
                onSubmitted: (_) => _submit(),
              ),
              const SizedBox(height: 12),
              OutlinedButton(
                onPressed: () => setState(() => _spec = null),
                child: const Text('Change runtime type'),
              ),
              const SizedBox(height: 8),
              FilledButton.icon(
                onPressed: _nameController.text.trim().isEmpty ? null : _submit,
                icon: const Icon(Icons.cloud_upload_outlined),
                label: const Text('Create runtime'),
              ),
            ],
            if (_error != null) ...[
              const SizedBox(height: 12),
              Text(
                _error!,
                style: TextStyle(color: Theme.of(context).colorScheme.error),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
