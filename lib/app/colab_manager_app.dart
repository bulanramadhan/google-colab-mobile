import 'package:flutter/material.dart';

import '../features/shell/app_shell.dart';
import '../theme/app_theme.dart';

class ColabManagerApp extends StatelessWidget {
  const ColabManagerApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Google Colab Manager',
      debugShowCheckedModeBanner: false,
      theme: AppTheme.light,
      darkTheme: AppTheme.dark,
      themeMode: ThemeMode.system,
      home: const AppShell(),
    );
  }
}
