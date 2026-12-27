import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';
class ThemePreference extends ChangeNotifier {
  static const _key='theme_mode'; ThemeMode _mode=ThemeMode.system; ThemeMode get mode=>_mode;
  Future<void> load() async {final p=await SharedPreferences.getInstance();_mode=ThemeMode.values.firstWhere((m)=>m.name==p.getString(_key),orElse:()=>ThemeMode.system);notifyListeners();}
  Future<void> setMode(ThemeMode mode) async {_mode=mode;final p=await SharedPreferences.getInstance();await p.setString(_key,mode.name);notifyListeners();}
}
