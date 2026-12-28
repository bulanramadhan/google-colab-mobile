import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:path/path.dart' as p;
import 'package:uuid/uuid.dart';
import 'package:web_socket_channel/io.dart';

import '../models/colab_runtime.dart';
import 'colab_api_client.dart';

class RemoteExecutionResult {
  const RemoteExecutionResult({
    required this.success,
    required this.output,
    this.exitStatus,
  });

  final bool success;
  final String output;
  final String? exitStatus;
}

/// Executes a local Python script or Jupyter notebook inside a Colab kernel.
class JupyterExecutionService {
  JupyterExecutionService({
    required ColabApiClient colabApi,
    http.Client? httpClient,
  })  : _colabApi = colabApi,
        _http = httpClient ?? http.Client();

  final ColabApiClient _colabApi;
  final http.Client _http;

  Future<RemoteExecutionResult> runFile({
    required ColabRuntime runtime,
    required String localPath,
    String? accountId,
    required void Function(String chunk) onOutput,
    Future<String?> Function(String prompt)? onInputRequest,
    void Function(Future<void> Function() cancel)? onCancelReady,
  }) async {
    final file = File(localPath);
    if (!await file.exists()) {
      throw FileSystemException('The selected script no longer exists.', localPath);
    }
    final extension = p.extension(localPath).toLowerCase();
    if (extension != '.py' && extension != '.ipynb') {
      throw ArgumentError('Only Python (.py) and Jupyter Notebook (.ipynb) files are supported.');
    }

    // Refresh connectionInfo before connecting; proxy credentials are short-lived.
    final freshRuntime = await _colabApi.getRuntime(runtime.name, accountId: accountId);
    final baseUrl = freshRuntime.connectionUrl;
    final proxyToken = freshRuntime.connectionToken;
    if (baseUrl == null || proxyToken == null) {
      throw const ColabApiException('Colab did not provide runtime connection information.');
    }

    final scriptBytes = await file.readAsBytes();
    final encoded = base64Encode(scriptBytes);
    final scriptName = jsonEncode(p.basename(localPath));
    final code = extension == '.py'
        ? "import base64 as _b\n_src = _b.b64decode('$encoded').decode('utf-8-sig')\nexec(compile(_src, $scriptName, 'exec'), {'__name__': '__main__', '__file__': $scriptName})"
        : buildNotebookExecutionCode(scriptBytes);

    final headers = {
      'X-Colab-Runtime-Proxy-Token': proxyToken,
      'X-Colab-Client-Agent': 'google-colab-mobile',
      'Content-Type': 'application/json',
    };
    final server = Uri.parse(baseUrl);
    String? kernelId;
    IOWebSocketChannel? channel;
    StreamSubscription<dynamic>? subscription;

    try {
      final kernelUri = server.replace(
        path: '${server.path}/api/kernels'.replaceAll('//', '/'),
      );
      final kernelResponse = await _http.post(
        kernelUri,
        headers: headers,
        body: jsonEncode({'name': 'python3'}),
      ).timeout(const Duration(seconds: 30));

      if (kernelResponse.statusCode < 200 || kernelResponse.statusCode >= 300) {
        throw ColabApiException(
          'Could not start a Jupyter kernel (HTTP ${kernelResponse.statusCode}).',
          statusCode: kernelResponse.statusCode,
        );
      }
      kernelId = (jsonDecode(kernelResponse.body) as Map<String, dynamic>)['id'] as String?;

      if (kernelId == null || kernelId.isEmpty) {
        throw const ColabApiException('Jupyter did not return a kernel ID.');
      }

      final sessionId = const Uuid().v4();
      final wsUri = server.replace(
        scheme: server.scheme == 'https' ? 'wss' : 'ws',
        path: '${server.path}/api/kernels/$kernelId/channels'.replaceAll('//', '/'),
        queryParameters: {
          'session_id': sessionId,
          'colab-runtime-proxy-token': proxyToken,
          'colab-client-agent': 'web',
        },
      );

      channel = IOWebSocketChannel.connect(
        wsUri,
        headers: {
          'X-Colab-Runtime-Proxy-Token': proxyToken,
          'X-Colab-Client-Agent': 'google-colab-mobile',
        },
        pingInterval: const Duration(seconds: 25),
      );
      await channel.ready.timeout(const Duration(seconds: 30));

      final interruptUri = server.replace(
        path: '${server.path}/api/kernels/$kernelId/interrupt'.replaceAll('//', '/'),
      );
      final messageId = const Uuid().v4();
      final completion = Completer<bool>();
      final output = StringBuffer();
      bool? replySuccess;
      var idleReceived = false;

      subscription = channel.stream.listen(
        (event) {
          try {
            final raw = event is String ? event : utf8.decode(event as List<int>);
            final message = jsonDecode(raw) as Map<String, dynamic>;
            final parent = message['parent_header'] as Map<String, dynamic>? ?? {};
            if (parent['msg_id'] != messageId) return;

            final header = message['header'] as Map<String, dynamic>? ?? {};
            final type = header['msg_type'] as String? ?? '';
            final body = message['content'] as Map<String, dynamic>? ?? {};
            if (type == 'stream') {
              final text = body['text'] as String? ?? '';
              output.write(text);
              onOutput(text);
            } else if (type == 'execute_result' || type == 'display_data') {
              final data = body['data'] as Map<String, dynamic>? ?? {};
              final text = data['text/plain'] as String? ?? '';
              if (text.isNotEmpty) {
                output.writeln(text);
                onOutput('$text\n');
              }
            } else if (type == 'input_request') {
              final prompt = body['prompt'] as String? ?? 'Input required';
              final requestHeader =
                  Map<String, dynamic>.from(message['header'] as Map? ?? const {});
              // Keep asynchronous dialog/socket failures inside this task. An
              // unhandled async exception can trigger Flutter's red error screen.
              unawaited(() async {
                String value = '';
                try {
                  value = await onInputRequest?.call(prompt) ?? '';
                } catch (error) {
                  if (completion.isCompleted) return;
                  final detail = 'Input dialog failed: $error';
                  output.writeln(detail);
                  onOutput('$detail\n');
                }

                try {
                  final activeChannel = channel;
                  if (activeChannel == null) return;
                  activeChannel.sink.add(jsonEncode({
                    'header': {
                      'msg_id': const Uuid().v4(),
                      'username': 'google-colab-mobile',
                      'session': sessionId,
                      'date': DateTime.now().toUtc().toIso8601String(),
                      'msg_type': 'input_reply',
                      'version': '5.3',
                    },
                    'parent_header': requestHeader,
                    'metadata': {},
                    'content': {'value': value},
                    'channel': 'stdin',
                  }));
                } catch (error) {
                  if (!completion.isCompleted) {
                    final detail = 'Could not send input to Colab: $error';
                    output.writeln(detail);
                    onOutput('$detail\n');
                  }
                }
              }());
            } else if (type == 'error') {
              final trace = (body['traceback'] as List<dynamic>? ?? []).join('\n');
              output.writeln(trace);
              onOutput('$trace\n');
            } else if (type == 'status' && body['execution_state'] == 'idle') {
              idleReceived = true;
              if (replySuccess != null && !completion.isCompleted) {
                completion.complete(replySuccess!);
              }
            } else if (type == 'execute_reply') {
              replySuccess = body['status'] == 'ok';
              if (idleReceived && !completion.isCompleted) {
                completion.complete(replySuccess!);
              }
            }
          } catch (_) {
            // Ignore unrelated or malformed websocket frames.
          }
        },
        onError: (Object error) {
          if (!completion.isCompleted) completion.completeError(error);
        },
        onDone: () {
          if (!completion.isCompleted) {
            completion.completeError(
              const ColabApiException('Jupyter connection closed before execution completed.'),
            );
          }
        },
      );

      channel.sink.add(jsonEncode({
        'header': {
          'msg_id': messageId,
          'username': 'google-colab-mobile',
          'session': sessionId,
          'date': DateTime.now().toUtc().toIso8601String(),
          'msg_type': 'execute_request',
          'version': '5.3',
        },
        'parent_header': {},
        'metadata': {},
        'content': {
          'code': code,
          'silent': false,
          'store_history': true,
          'user_expressions': {},
          'allow_stdin': true,
          'stop_on_error': true,
        },
        'channel': 'shell',
      }));

      onCancelReady?.call(() async {
        final response = await _http.post(
          interruptUri,
          headers: {
            'X-Colab-Runtime-Proxy-Token': proxyToken,
            'X-Colab-Client-Agent': 'google-colab-mobile',
          },
        ).timeout(const Duration(seconds: 10));
        if (response.statusCode < 200 || response.statusCode >= 300) {
          throw ColabApiException(
            'Could not interrupt the remote kernel (HTTP ${response.statusCode}).',
            statusCode: response.statusCode,
          );
        }
      });

      final success = await completion.future.timeout(
        const Duration(minutes: 30),
        onTimeout: () => throw const ColabApiException('Remote task timed out after 30 minutes.'),
      );
      return RemoteExecutionResult(
        success: success,
        output: output.toString(),
        exitStatus: success ? 'ok' : 'error',
      );
    } on TimeoutException {
      throw const ColabApiException('Timed out while connecting to the Colab runtime.');
    } finally {
      await subscription?.cancel();
      await channel?.sink.close();
      if (kernelId != null) {
        final kernelUri = server.replace(
          path: '${server.path}/api/kernels/$kernelId'.replaceAll('//', '/'),
        );
        try {
          await _http.delete(
            kernelUri,
            headers: {
              'X-Colab-Runtime-Proxy-Token': proxyToken,
              'X-Colab-Client-Agent': 'google-colab-mobile',
            },
          ).timeout(const Duration(seconds: 10));
        } catch (_) {
          // Kernel cleanup is best-effort; never mask the execution result.
        }
      }
    }
  }

  static String buildNotebookExecutionCode(List<int> notebookBytes) {
    final decoded = jsonDecode(utf8.decode(notebookBytes, allowMalformed: false));
    if (decoded is! Map<String, dynamic> || decoded['cells'] is! List) {
      throw const FormatException('Invalid Jupyter Notebook: missing cells array.');
    }
    final cells = decoded['cells'] as List<dynamic>;
    for (var index = 0; index < cells.length; index++) {
      final cell = cells[index];
      if (cell is! Map<String, dynamic> || cell['cell_type'] != 'code') continue;
      final source = cell['source'];
      if (source is String) continue;
      if (source is List && source.every((line) => line is String)) continue;
      throw FormatException('Invalid source in notebook cell ${index + 1}.');
    }

    final encoded = base64Encode(notebookBytes);
    return r'''
import base64 as _b, json as _json
_nb = _json.loads(_b.b64decode('__NOTEBOOK_BASE64__').decode('utf-8-sig'))
_ip = get_ipython()
for _index, _cell in enumerate(_nb['cells'], start=1):
    if _cell.get('cell_type') != 'code':
        continue
    _source = _cell.get('source', '')
    if isinstance(_source, list):
        _source = ''.join(_source)
    if not _source.strip():
        continue
    print('\n[Notebook cell %s]' % _index)
    _result = _ip.run_cell(_source, store_history=False)
    if _result.error_before_exec is not None:
        raise _result.error_before_exec
    if _result.error_in_exec is not None:
        raise _result.error_in_exec
'''.replaceFirst('__NOTEBOOK_BASE64__', encoded);
  }

  void close() => _http.close();
}
