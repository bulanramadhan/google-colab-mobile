import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:google_colab_mobile/core/services/jupyter_execution_service.dart';

void main() {
  test('builds a Colab execution request from notebook code cells', () {
    final notebook = {
      'nbformat': 4,
      'nbformat_minor': 5,
      'cells': [
        {
          'cell_type': 'markdown',
          'metadata': {},
          'source': ['# Demo notebook'],
        },
        {
          'cell_type': 'code',
          'execution_count': null,
          'metadata': {},
          'outputs': [],
          'source': ['value = 40\\n', 'print(value + 2)'],
        },
      ],
      'metadata': {},
    };

    final code = JupyterExecutionService.buildNotebookExecutionCode(
      utf8.encode(jsonEncode(notebook)),
    );

    expect(code, contains('get_ipython()'));
    expect(code, contains('run_cell(_source, store_history=False)'));
    expect(code, contains('Notebook cell %s'));
    expect(code, contains(base64Encode(utf8.encode(jsonEncode(notebook)))));
  });

  test('rejects malformed notebook structure', () {
    expect(
      () => JupyterExecutionService.buildNotebookExecutionCode(
        utf8.encode(jsonEncode({'nbformat': 4, 'cells': 'not-a-list'})),
      ),
      throwsFormatException,
    );
  });

  test('rejects invalid code cell source', () {
    final notebook = {
      'cells': [
        {'cell_type': 'code', 'source': 42},
      ],
    };

    expect(
      () => JupyterExecutionService.buildNotebookExecutionCode(
        utf8.encode(jsonEncode(notebook)),
      ),
      throwsFormatException,
    );
  });
}
