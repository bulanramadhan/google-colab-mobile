import 'package:flutter/material.dart';

import '../../core/repositories/account_repository.dart';
import '../../core/repositories/project_repository.dart';
import '../../core/services/colab_api_client.dart';
import '../../core/services/google_identity_service.dart';
import '../../widgets/metric_card.dart';
import '../../widgets/section_heading.dart';
import '../../widgets/status_pill.dart';

class DashboardPage extends StatefulWidget {
  const DashboardPage({super.key, required this.onNavigate});
  final ValueChanged<int> onNavigate;

  @override
  State<DashboardPage> createState() => _DashboardPageState();
}

class _DashboardPageState extends State<DashboardPage> {
  final _identity = GoogleIdentityService.instance;
  final _accounts = AccountRepository();
  final _projects = ProjectRepository();
  late final ColabApiClient _api;
  int _accountCount = 0;
  int _sessionCount = 0;
  int _projectCount = 0;
  bool _connected = false;
  bool _checkFailed = false;
  bool _loading = true;
  String? _connectionMessage;

  @override
  void initState() {
    super.initState();
    _api = ColabApiClient(
      accessTokenProvider: _identity.accessTokenForColab,
      accountAccessTokenProvider: (accountId) => _identity.accessTokenForColab(
        accountId: accountId,
        activateIfNeeded: false,
      ),
      invalidTokenHandler: (token, accountId) =>
          _identity.invalidateColabAccessToken(token, accountId: accountId),
    );
    _refresh();
  }

  @override
  void dispose() {
    _api.close();
    super.dispose();
  }

  Future<void> _refresh() async {
    if (mounted) setState(() => _loading = true);
    try {
      // Restore the Google SDK identity first, then check every saved account
      // independently. A persisted account profile is not itself proof of
      // connectivity, and the currently selected account must not hide other
      // restored Colab access.
      await _identity.initialize();
      final accounts = await _accounts.listAccounts();
      final projects = await _projects.listProjects();
      var sessions = 0;
      var connected = false;
      String? connectionMessage;

      for (final account in accounts) {
        try {
          final token = await _identity.accessTokenForColab(
            accountId: account.id,
            activateIfNeeded: false,
          );
          if (token == null) {
            connectionMessage ??=
                'Google authorization for ${account.email} needs attention. Its Colab sessions could not be checked.';
            continue;
          }
          final runtimes = await _api.listRuntimes(accountId: account.id);
          sessions += runtimes.length;
          connected = sessions > 0;
        } catch (error) {
          connectionMessage ??= error.toString();
        }
      }

      final checkFailed = !connected && connectionMessage != null && accounts.isNotEmpty;
      if (!connected && connectionMessage == null) {
        connectionMessage = accounts.isEmpty
            ? 'Add a Google account to connect to Colab.'
            : 'No active Colab sessions were found across the saved accounts.';
      } else if (connected) {
        connectionMessage =
            'Connected to the official Colab API. Runtime data is live.';
      }
      if (mounted) {
        setState(() {
          _accountCount = accounts.length;
          _sessionCount = sessions;
          _projectCount = projects.length;
          _connected = connected;
          _checkFailed = checkFailed;
          _connectionMessage = connectionMessage;
          _loading = false;
        });
      }
    } catch (error) {
      if (mounted) {
        setState(() {
          _connected = false;
          _checkFailed = true;
          _connectionMessage = error.toString();
          _loading = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return RefreshIndicator(
      onRefresh: _refresh,
      child: CustomScrollView(
        physics: const AlwaysScrollableScrollPhysics(),
        slivers: [
          SliverPadding(
            padding: const EdgeInsets.fromLTRB(20, 18, 20, 28),
            sliver: SliverList.list(
              children: [
                Row(
                  children: [
                    Container(
                      width: 46,
                      height: 46,
                      decoration: BoxDecoration(
                        color: colors.primaryContainer,
                        borderRadius: BorderRadius.circular(15),
                      ),
                      child: Icon(Icons.cloud_queue_rounded,
                          color: colors.onPrimaryContainer),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text('Google Colab Manager',
                              style: Theme.of(context).textTheme.titleLarge?.copyWith(
                                    fontWeight: FontWeight.w800,
                                  )),
                          Text('Your cloud workspace',
                              style: Theme.of(context).textTheme.bodySmall?.copyWith(
                                    color: colors.onSurfaceVariant,
                                  )),
                        ],
                      ),
                    ),
                    IconButton(
                      tooltip: 'Refresh dashboard',
                      onPressed: _loading ? null : _refresh,
                      icon: const Icon(Icons.refresh_rounded),
                    ),
                  ],
                ),
                const SizedBox(height: 28),
                Text('Your workspace',
                    style: Theme.of(context).textTheme.headlineMedium?.copyWith(
                          fontWeight: FontWeight.w800,
                          letterSpacing: -1,
                        )),
                const SizedBox(height: 6),
                Text(
                  'Manage accounts, runtimes, projects, and files from one place.',
                  style: Theme.of(context).textTheme.bodyLarge?.copyWith(
                        color: colors.onSurfaceVariant,
                      ),
                ),
                const SizedBox(height: 22),
                _ConnectionCard(
                  connected: _connected,
                  checkFailed: _checkFailed,
                  loading: _loading,
                  message: _connectionMessage ??
                      'Checking Google account and Colab API access...',
                ),
                const SizedBox(height: 28),
                const SectionHeading(title: 'Workspace overview'),
                const SizedBox(height: 12),
                GridView.count(
                  crossAxisCount: MediaQuery.sizeOf(context).width >= 520 ? 4 : 2,
                  shrinkWrap: true,
                  physics: const NeverScrollableScrollPhysics(),
                  mainAxisSpacing: 12,
                  crossAxisSpacing: 12,
                  childAspectRatio: 1.45,
                  children: [
                    MetricCard(label: 'Accounts', value: _loading ? '—' : '$_accountCount', icon: Icons.people_alt_rounded),
                    MetricCard(label: 'Sessions', value: _loading ? '—' : '$_sessionCount', icon: Icons.dns_rounded),
                    MetricCard(label: 'Projects', value: _loading ? '—' : '$_projectCount', icon: Icons.folder_special_rounded),
                    const MetricCard(label: 'Drive', value: '—', icon: Icons.cloud_done_rounded),
                  ],
                ),
                const SizedBox(height: 28),
                const SectionHeading(title: 'Quick actions'),
                const SizedBox(height: 12),
                _QuickAction(
                  icon: Icons.person_add_alt_1_rounded,
                  title: 'Connect Google account',
                  subtitle: 'Add or switch your Google identity',
                  onTap: () => widget.onNavigate(1),
                ),
                const SizedBox(height: 10),
                _QuickAction(
                  icon: Icons.add_to_queue_rounded,
                  title: 'Manage sessions',
                  subtitle: 'Create or stop a Colab runtime',
                  onTap: () => widget.onNavigate(2),
                ),
                const SizedBox(height: 10),
                _QuickAction(
                  icon: Icons.terminal_rounded,
                  title: 'Open projects',
                  subtitle: 'Browse files and edit source code',
                  onTap: () => widget.onNavigate(3),
                ),
                const SizedBox(height: 22),
                Text(
                  'Pull down to refresh live account and runtime information.',
                  textAlign: TextAlign.center,
                  style: Theme.of(context).textTheme.bodySmall?.copyWith(
                        color: colors.onSurfaceVariant,
                      ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _ConnectionCard extends StatelessWidget {
  const _ConnectionCard({
    required this.connected,
    required this.checkFailed,
    required this.loading,
    required this.message,
  });

  final bool connected;
  final bool checkFailed;
  final bool loading;
  final String message;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [colors.primaryContainer, colors.secondaryContainer],
        ),
        borderRadius: BorderRadius.circular(24),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.link_rounded, color: colors.onPrimaryContainer),
              const SizedBox(width: 8),
              Text('COLAB CONNECTION',
                  style: Theme.of(context).textTheme.labelLarge?.copyWith(
                        color: colors.onPrimaryContainer,
                        fontWeight: FontWeight.w800,
                        letterSpacing: 1,
                      )),
              const Spacer(),
              if (loading)
                const SizedBox(
                  width: 18,
                  height: 18,
                  child: CircularProgressIndicator(strokeWidth: 2),
                )
              else
                StatusPill(
                  label: connected ? 'Connected' : checkFailed ? 'Unable to check' : 'Not connected',
                  pending: !connected,
                ),
            ],
          ),
          const SizedBox(height: 16),
          Text(
            connected ? 'Workspace connected' : checkFailed ? 'Workspace status unavailable' : 'No active Colab session',
            style: Theme.of(context).textTheme.titleLarge?.copyWith(
                  color: colors.onPrimaryContainer,
                  fontWeight: FontWeight.w800,
                ),
          ),
          const SizedBox(height: 6),
          Text(
            message,
            style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                  color: colors.onPrimaryContainer.withValues(alpha: .85),
                ),
          ),
        ],
      ),
    );
  }
}

class _QuickAction extends StatelessWidget {
  const _QuickAction({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.onTap,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Material(
      color: colors.surfaceContainerLow,
      borderRadius: BorderRadius.circular(18),
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(18),
        child: Container(
          padding: const EdgeInsets.all(15),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(18),
            border: Border.all(color: colors.outlineVariant.withValues(alpha: .45)),
          ),
          child: Row(
            children: [
              Container(
                width: 42,
                height: 42,
                decoration: BoxDecoration(
                  color: colors.secondaryContainer,
                  borderRadius: BorderRadius.circular(13),
                ),
                child: Icon(icon, color: colors.onSecondaryContainer),
              ),
              const SizedBox(width: 13),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(title, style: const TextStyle(fontWeight: FontWeight.w700)),
                    const SizedBox(height: 3),
                    Text(subtitle,
                        style: Theme.of(context).textTheme.bodySmall?.copyWith(
                              color: colors.onSurfaceVariant,
                            )),
                  ],
                ),
              ),
              Icon(Icons.chevron_right_rounded, color: colors.onSurfaceVariant),
            ],
          ),
        ),
      ),
    );
  }
}
