import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:uuid/uuid.dart';

import '../models/colab_runtime.dart';

typedef ColabAccessTokenProvider = Future<String?> Function();
typedef ColabAccountAccessTokenProvider = Future<String?> Function(String accountId);

class ColabApiException implements Exception {
  const ColabApiException(this.message, {this.statusCode});
  final String message;
  final int? statusCode;
  @override
  String toString() => message;
}

/// Client for Google's documented Colab v1beta REST API.
///
/// The caller supplies an access-token provider so OAuth lifecycle and
/// account selection remain outside this transport layer.
class ColabApiClient {
  ColabApiClient({
    required ColabAccessTokenProvider accessTokenProvider,
    ColabAccountAccessTokenProvider? accountAccessTokenProvider,
    http.Client? httpClient,
  })  : _accessTokenProvider = accessTokenProvider,
        _accountAccessTokenProvider = accountAccessTokenProvider,
        _http = httpClient ?? http.Client();

  static final Uri _base = Uri.https('colaboratory.googleapis.com', '/v1beta');
  static const _scope = 'https://www.googleapis.com/auth/colaboratory';
  static const _timeout = Duration(seconds: 30);

  final ColabAccessTokenProvider _accessTokenProvider;
  final ColabAccountAccessTokenProvider? _accountAccessTokenProvider;
  final http.Client _http;

  Future<Map<String, dynamic>> _request(
    String method,
    String path, {
    Map<String, String>? query,
    Map<String, dynamic>? body,
    String? accountId,
  }) async {
    final token = accountId != null && _accountAccessTokenProvider != null
        ? await _accountAccessTokenProvider(accountId)
        : await _accessTokenProvider();
    if (token == null || token.isEmpty) {
      throw const ColabApiException('Connect a Google account with Colab access first.');
    }

    final uri = _base.replace(
      path: '${_base.path}/$path'.replaceAll('//', '/'),
      queryParameters: query,
    );

    final headers = <String, String>{
      'Authorization': 'Bearer $token',
      'Accept': 'application/json',
      if (body != null) 'Content-Type': 'application/json',
    };

    late http.Response response;
    try {
      final request = http.Request(method, uri)..headers.addAll(headers);
      if (body != null) request.body = jsonEncode(body);
      final streamed = await _http.send(request).timeout(_timeout);
      response = await http.Response.fromStream(streamed).timeout(_timeout);
    } on TimeoutException {
      throw const ColabApiException('Colab API request timed out. Please retry.');
    } on http.ClientException catch (error) {
      throw ColabApiException('Network error: ${error.message}');
    }

    if (response.statusCode < 200 || response.statusCode >= 300) {
      var message = 'Colab API request failed.';
      try {
        final decoded = jsonDecode(response.body) as Map<String, dynamic>;
        final error = decoded['error'] as Map<String, dynamic>?;
        message = error?['message'] as String? ?? message;
        if (response.statusCode == 401) {
          message = 'Google authorization expired. Reconnect your account.';
        } else if (response.statusCode == 403) {
          message = 'This Google account is not authorized for the Colab API.';
        }
      } catch (_) {
        // Keep the generic message; never expose request headers or tokens.
      }
      throw ColabApiException(message, statusCode: response.statusCode);
    }

    if (response.body.isEmpty) return <String, dynamic>{};
    return jsonDecode(response.body) as Map<String, dynamic>;
  }

  Future<List<ColabRuntime>> listRuntimes({String? accountId}) async {
    final data = await _request('GET', 'runtimes', accountId: accountId);
    final items = data['runtimes'] as List<dynamic>? ?? const [];
    return items
        .whereType<Map<String, dynamic>>()
        .map(ColabRuntime.fromJson)
        .toList(growable: false);
  }

  Future<List<ColabRuntimeSpec>> listRuntimeSpecs({String? accountId}) async {
    final data = await _request('GET', 'runtimespecs', accountId: accountId);
    final items = data['runtimeSpecs'] as List<dynamic>? ?? const [];
    return items
        .whereType<Map<String, dynamic>>()
        .map(ColabRuntimeSpec.fromJson)
        .where((spec) => spec.eligible)
        .toList(growable: false);
  }

  Future<ColabRuntime> getRuntime(String runtimeName, {String? accountId}) async {
    final safeName = runtimeName.split('/').map(Uri.encodeComponent).join('/');
    final data = await _request('GET', safeName, accountId: accountId);
    return ColabRuntime.fromJson(data);
  }

  Future<ColabRuntime> createRuntime(ColabRuntimeSpec spec, {String? accountId}) async {
    final requestId = const Uuid().v4();
    final operation = await _request(
      'POST',
      'runtimes',
      query: {'requestId': requestId},
      body: {'runtimeSpec': spec.key},
      accountId: accountId,
    );
    final operationName = operation['name'] as String?;
    if (operationName == null || operationName.isEmpty) {
      throw const ColabApiException('Colab did not return a runtime operation ID.');
    }

    final deadline = DateTime.now().add(const Duration(minutes: 6));
    while (DateTime.now().isBefore(deadline)) {
      await Future<void>.delayed(const Duration(seconds: 2));
      final state = await _request(
        'GET',
        Uri(path: operationName).pathSegments.map(Uri.encodeComponent).join('/'),
        accountId: accountId,
      );

      if (state['done'] == true) {
        final error = state['error'] as Map<String, dynamic>?;
        if (error != null) {
          throw ColabApiException(
            error['message'] as String? ?? 'Colab could not create the runtime.',
          );
        }
        final result = state['response'] as Map<String, dynamic>?;
        if (result == null || result['name'] == null) {
          throw const ColabApiException('Runtime creation completed without a runtime response.');
        }
        return ColabRuntime.fromJson(result);
      }
    }

    throw const ColabApiException(
      'Runtime creation is taking longer than expected. Refresh the session list to check its status.',
    );
  }

  Future<void> deleteRuntime(String runtimeName, {String? accountId}) async {
    final safeName = runtimeName.split('/').map(Uri.encodeComponent).join('/');
    await _request('DELETE', safeName, accountId: accountId);
  }

  void close() => _http.close();

  static const requiredScope = _scope;
}
