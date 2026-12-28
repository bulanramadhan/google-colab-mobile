import 'dart:convert';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:path/path.dart' as p;

class LocalPythonExecutionResult {
  const LocalPythonExecutionResult({
    required this.success,
    required this.output,
    required this.pythonVersion,
    this.error,
  });

  final bool success;
  final String output;
  final String pythonVersion;
  final String? error;
}

class LocalPythonExecutionService {
  static const MethodChannel _channel = MethodChannel(
    'com.bulanramadhan.googlecolabmanager/local_python',
  );

  Future<LocalPythonExecutionResult> runFile(
    File file, {
    required String projectRoot,
  }) async {
    final extension = p.extension(file.path).toLowerCase();
    if (extension != '.py' && extension != '.ipynb') {
      throw const FormatException(
        'Only Python (.py) and Jupyter Notebook (.ipynb) files are supported.',
      );
    }
    if (!await file.exists()) {
      throw const FileSystemException('The selected project file no longer exists.');
    }

    final response = await _channel.invokeMethod<String>(
      'executeFile',
      {'path': file.absolute.path, 'projectRoot': projectRoot},
    );
    if (response == null || response.isEmpty) {
      throw const FormatException('The local Python runtime returned an empty response.');
    }
    final decoded = jsonDecode(response);
    if (decoded is! Map<String, dynamic>) {
      throw const FormatException('The local Python runtime returned an invalid response.');
    }
    return LocalPythonExecutionResult(
      success: decoded['success'] == true,
      output: decoded['output'] as String? ?? '',
      error: decoded['error'] as String?,
      pythonVersion: decoded['pythonVersion'] as String? ?? 'unknown',
    );
  }
}
