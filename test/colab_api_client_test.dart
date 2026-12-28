import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:google_colab_mobile/core/models/colab_runtime.dart';
import 'package:google_colab_mobile/core/services/colab_api_client.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  test('lists runtimes using the authenticated official endpoint', () async {
    var requestedUri = Uri();
    var authorization = '';
    final client = ColabApiClient(
      accessTokenProvider: () async => 'unit-test-token',
      httpClient: MockClient((request) async {
        requestedUri = request.url;
        authorization = request.headers['Authorization'] ?? '';
        return http.Response(jsonEncode({
          'runtimes': [
            {
              'name': 'runtimes/runtime-123',
              'runtimeSpec': {
                'variant': 'VARIANT_GPU',
                'accelerator': 'T4',
                'shape': 'SHAPE_STANDARD',
              },
            },
          ],
        }), 200);
      }),
    );

    final runtimes = await client.listRuntimes();

    expect(requestedUri.host, 'colaboratory.googleapis.com');
    expect(requestedUri.path, '/v1beta/runtimes');
    expect(authorization, 'Bearer unit-test-token');
    expect(runtimes, hasLength(1));
    expect(runtimes.single.id, 'runtime-123');
    expect(runtimes.single.accelerator, 'T4');
    client.close();
  });

  test('creates a runtime and polls the long-running operation', () async {
    var calls = 0;
    final client = ColabApiClient(
      accessTokenProvider: () async => 'unit-test-token',
      httpClient: MockClient((request) async {
        calls++;
        if (request.method == 'POST') {
          expect(request.url.path, '/v1beta/runtimes');
          expect(request.url.queryParameters['requestId'], isNotEmpty);
          expect(jsonDecode(request.body), {
            'runtimeSpec': {
              'variant': 'VARIANT_CPU',
              'accelerator': 'NONE',
              'shape': 'SHAPE_STANDARD',
            },
          });
          return http.Response(jsonEncode({'name': 'operations/op-123'}), 200);
        }
        expect(request.method, 'GET');
        expect(request.url.path, '/v1beta/operations/op-123');
        return http.Response(jsonEncode({
          'done': true,
          'response': {
            'name': 'runtimes/runtime-created',
            'runtimeSpec': {
              'variant': 'VARIANT_CPU',
              'accelerator': 'NONE',
              'shape': 'SHAPE_STANDARD',
            },
          },
        }), 200);
      }),
    );

    final runtime = await client.createRuntime(const ColabRuntimeSpec(
      key: {
        'variant': 'VARIANT_CPU',
        'accelerator': 'NONE',
        'shape': 'SHAPE_STANDARD',
      },
      eligible: true,
    ));

    expect(calls, 2);
    expect(runtime.id, 'runtime-created');
    client.close();
  });


  test('clears a rejected Google token and retries once with a fresh token', () async {
    var tokenReads = 0;
    var invalidatedToken = '';
    var invalidatedAccount = '';
    var requests = 0;
    final client = ColabApiClient(
      accessTokenProvider: () async => 'default-token',
      accountAccessTokenProvider: (accountId) async {
        tokenReads++;
        return tokenReads == 1 ? 'expired-token' : 'fresh-token';
      },
      invalidTokenHandler: (token, accountId) async {
        invalidatedToken = token;
        invalidatedAccount = accountId ?? '';
      },
      httpClient: MockClient((request) async {
        requests++;
        if (requests == 1) {
          expect(request.headers['Authorization'], 'Bearer expired-token');
          return http.Response(
            jsonEncode({'error': {'message': 'Invalid Credentials'}}),
            401,
          );
        }
        expect(request.headers['Authorization'], 'Bearer fresh-token');
        return http.Response(jsonEncode({'runtimes': []}), 200);
      }),
    );

    final runtimes = await client.listRuntimes(accountId: 'saved-account');

    expect(runtimes, isEmpty);
    expect(requests, 2);
    expect(tokenReads, 2);
    expect(invalidatedToken, 'expired-token');
    expect(invalidatedAccount, 'saved-account');
    client.close();
  });

  test('maps forbidden responses to a useful authorization error', () async {
    final client = ColabApiClient(
      accessTokenProvider: () async => 'unit-test-token',
      httpClient: MockClient((_) async => http.Response(
        jsonEncode({'error': {'message': 'permission denied'}}),
        403,
      )),
    );

    await expectLater(
      client.listRuntimes(),
      throwsA(isA<ColabApiException>().having(
        (error) => error.message,
        'message',
        contains('not authorized'),
      )),
    );
    client.close();
  });

  test('routes runtime listing through the requested Google account token', () async {
    var authorization = '';
    final client = ColabApiClient(
      accessTokenProvider: () async => 'default-account-token',
      accountAccessTokenProvider: (accountId) async => 'token-for-$accountId',
      httpClient: MockClient((request) async {
        authorization = request.headers['Authorization'] ?? '';
        return http.Response(jsonEncode({'runtimes': []}), 200);
      }),
    );

    await client.listRuntimes(accountId: 'account-two');

    expect(authorization, 'Bearer token-for-account-two');
    client.close();
  });

}
