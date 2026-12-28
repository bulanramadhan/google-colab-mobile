import 'package:flutter/material.dart';

import '../accounts/accounts_page.dart';
import '../dashboard/dashboard_page.dart';
import '../files/files_page.dart';
import '../sessions/sessions_page.dart';
import '../settings/settings_page.dart';
import '../projects/projects_page.dart';

class AppShell extends StatefulWidget {
  const AppShell({
    super.key,
    required this.themeMode,
    required this.onThemeChanged,
  });

  final ThemeMode themeMode;
  final ValueChanged<ThemeMode> onThemeChanged;

  @override
  State<AppShell> createState() => _AppShellState();
}

class _AppShellState extends State<AppShell> {
  int _index = 0;

  static const _destinations = [
    _Destination('Home', Icons.space_dashboard_rounded),
    _Destination('Accounts', Icons.account_circle_rounded),
    _Destination('Sessions', Icons.dns_rounded),
    _Destination('Projects', Icons.folder_special_rounded),
    _Destination('Files', Icons.folder_rounded),
    _Destination('Settings', Icons.settings_rounded),
  ];

  Widget _page() {
    switch (_index) {
      case 0:
        return DashboardPage(onNavigate: (index) => setState(() => _index = index),);
      case 1:
        return const AccountsPage();
      case 2:
        return const SessionsPage();
      case 3:
        return const ProjectsPage();
      case 4:
        return const FilesPage();
      default:
        return SettingsPage(
          themeMode: widget.themeMode,
          onThemeChanged: widget.onThemeChanged,
        );
    }
  }

  @override
  Widget build(BuildContext context) {
    final wide = MediaQuery.sizeOf(context).width >= 700;
    final destinations = _destinations
        .map((item) => NavigationDestination(
              icon: Icon(item.icon),
              label: item.label,
            ))
        .toList();

    return Scaffold(
      body: SafeArea(
        child: Row(
          children: [
            if (wide)
              NavigationRail(
                selectedIndex: _index,
                onDestinationSelected: (value) => setState(() => _index = value),
                labelType: NavigationRailLabelType.all,
                destinations: _destinations
                    .map((item) => NavigationRailDestination(
                          icon: Icon(item.icon),
                          label: Text(item.label),
                        ))
                    .toList(),
              ),
            if (wide) const VerticalDivider(width: 1),
            Expanded(child: _page()),
          ],
        ),
      ),
      bottomNavigationBar: wide
          ? null
          : NavigationBar(
              selectedIndex: _index,
              onDestinationSelected: (value) => setState(() => _index = value),
              destinations: destinations,
            ),
    );
  }
}

class _Destination {
  const _Destination(this.label, this.icon);
  final String label;
  final IconData icon;
}
