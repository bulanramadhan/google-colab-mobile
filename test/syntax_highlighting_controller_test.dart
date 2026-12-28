import 'package:flutter_test/flutter_test.dart';
import 'package:google_colab_mobile/features/projects/syntax_highlighting_controller.dart';

void main() {
  test('detects common source languages from file extensions', () {
    final controller = SyntaxHighlightingController();
    addTearDown(controller.dispose);

    controller.fileName = 'main.dart';
    expect(controller.language, 'dart');
    controller.fileName = 'worker.py';
    expect(controller.language, 'python');
    controller.fileName = 'app.tsx';
    expect(controller.language, 'typescript');
    controller.fileName = 'config.yaml';
    expect(controller.language, 'yaml');
    controller.fileName = 'README.md';
    expect(controller.language, 'markdown');
    controller.fileName = 'lib.rs';
    expect(controller.language, 'rust');
    controller.fileName = 'main.cpp';
    expect(controller.language, 'cpp');
    controller.fileName = 'go.mod';
    expect(controller.language, 'go');
    controller.fileName = 'Dockerfile';
    expect(controller.language, 'bash');
    controller.fileName = '.env';
    expect(controller.language, 'bash');
  });

  test('falls back to plain text for unknown file extensions', () {
    final controller = SyntaxHighlightingController();
    addTearDown(controller.dispose);

    controller.fileName = 'data.unknown';
    expect(controller.language, 'plain text');
  });
}
