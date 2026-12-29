import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

class SettingsPage extends StatefulWidget {
  const SettingsPage({
    super.key,
    required this.themeMode,
    required this.onThemeChanged,
  });

  final ThemeMode themeMode;
  final ValueChanged<ThemeMode> onThemeChanged;

  @override
  State<SettingsPage> createState() => _SettingsPageState();
}

class _SettingsPageState extends State<SettingsPage> {
  static const _autoMountKey = 'auto_mount_drive';
  static const _autoRecoverKey = 'auto_recover_colab_session';
  bool _autoMountDrive = true;
  bool _autoRecoverSession = true;

  @override
  void initState() {
    super.initState();
    _loadPreferences();
  }

  Future<void> _loadPreferences() async {
    final preferences = await SharedPreferences.getInstance();
    if (mounted) {
      setState(() {
        _autoMountDrive = preferences.getBool(_autoMountKey) ?? true;
        _autoRecoverSession = preferences.getBool(_autoRecoverKey) ?? true;
      });
    }
  }

  Future<void> _setAutoMount(bool value) async {
    setState(() => _autoMountDrive = value);
    final preferences = await SharedPreferences.getInstance();
    await preferences.setBool(_autoMountKey, value);
  }

  Future<void> _setAutoRecover(bool value) async {
    setState(() => _autoRecoverSession = value);
    final preferences = await SharedPreferences.getInstance();
    await preferences.setBool(_autoRecoverKey, value);
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(22),
      children: [
        Text('Settings',
            style: Theme.of(context).textTheme.headlineMedium?.copyWith(
                  fontWeight: FontWeight.w800,
                )),
        const SizedBox(height: 8),
        const Text('Personalize the app and control runtime behavior.'),
        const SizedBox(height: 26),
        Text('Appearance',
            style: Theme.of(context).textTheme.titleMedium?.copyWith(
                  fontWeight: FontWeight.w700,
                )),
        const SizedBox(height: 8),
        Card(
          child: Column(
            children: [
              RadioListTile<ThemeMode>(
                value: ThemeMode.system,
                groupValue: widget.themeMode,
                onChanged: (value) {
                  if (value != null) widget.onThemeChanged(value);
                },
                title: const Text('Follow system'),
                subtitle: const Text('Automatically use your device theme'),
              ),
              RadioListTile<ThemeMode>(
                value: ThemeMode.light,
                groupValue: widget.themeMode,
                onChanged: (value) {
                  if (value != null) widget.onThemeChanged(value);
                },
                title: const Text('Light'),
              ),
              RadioListTile<ThemeMode>(
                value: ThemeMode.dark,
                groupValue: widget.themeMode,
                onChanged: (value) {
                  if (value != null) widget.onThemeChanged(value);
                },
                title: const Text('Dark'),
              ),
            ],
          ),
        ),
        const SizedBox(height: 22),
        Text('Runtime behavior',
            style: Theme.of(context).textTheme.titleMedium?.copyWith(
                  fontWeight: FontWeight.w700,
                )),
        const SizedBox(height: 8),
        Card(
          child: Column(
            children: [
              SwitchListTile(
                value: _autoMountDrive,
                onChanged: _setAutoMount,
                secondary: const Icon(Icons.cloud_sync_rounded),
                title: const Text('Auto-mount Google Drive'),
                subtitle: const Text(
                  'Check Drive before each task and mount it only when it is not already connected.',
                ),
              ),
              const Divider(height: 1),
              SwitchListTile(
                value: _autoRecoverSession,
                onChanged: _setAutoRecover,
                secondary: const Icon(Icons.restart_alt_rounded),
                title: const Text('Auto-recover Colab connection'),
                subtitle: const Text(
                  'When a remote connection fails, check whether the same runtime still exists and refresh its connection. Does not automatically rerun code or create replacement compute.',
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 22),
        Text('Security',
            style: Theme.of(context).textTheme.titleMedium?.copyWith(
                  fontWeight: FontWeight.w700,
                )),
        const SizedBox(height: 8),
        const Card(
          child: ListTile(
            leading: Icon(Icons.lock_outline_rounded),
            title: Text('Credential storage'),
            subtitle: Text(
              'Google Sign-In SDK manages OAuth credentials. The app stores account metadata only; access tokens are not written to SQLite or logs.',
            ),
          ),
        ),
        const Card(
          child: ListTile(
            leading: Icon(Icons.info_outline_rounded),
            title: Text('Integration status'),
            subtitle: Text(
              'Colab runtime and Jupyter features are implemented; real-account and device verification are still pending.',
            ),
          ),
        ),
      ],
    );
  }
}
