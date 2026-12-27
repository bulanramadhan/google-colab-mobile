import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../features/shell/app_shell.dart';
import '../theme/app_theme.dart';

class ColabManagerApp extends StatefulWidget {
  const ColabManagerApp({super.key});

  @override
  State<ColabManagerApp> createState() => _ColabManagerAppState();
}

class _ColabManagerAppState extends State<ColabManagerApp> {
  static const _themePreferenceKey = 'theme_mode';
  ThemeMode _themeMode = ThemeMode.system;

  @override
  void initState() {
    super.initState();
    _loadThemePreference();
  }

  Future<void> _loadThemePreference() async {
    final preferences = await SharedPreferences.getInstance();
    final stored = preferences.getString(_themePreferenceKey);
    final mode = ThemeMode.values.where((value) => value.name == stored);
    if (!mounted || mode.isEmpty) return;
    setState(() => _themeMode = mode.first);
  }

  Future<void> _setThemeMode(ThemeMode mode) async {
    setState(() => _themeMode = mode);
    final preferences = await SharedPreferences.getInstance();
    await preferences.setString(_themePreferenceKey, mode.name);
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Google Colab Manager',
      debugShowCheckedModeBanner: false,
      theme: AppTheme.light,
      darkTheme: AppTheme.dark,
      themeMode: _themeMode,
      home: AppShell(
        themeMode: _themeMode,
        onThemeChanged: _setThemeMode,
      ),
    );
  }
}
