import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:google_colab_mobile/core/models/colab_runtime.dart';
import 'package:google_colab_mobile/core/services/colab_api_client.dart';
import 'package:google_colab_mobile/core/services/colab_files_service.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  test('lists files through the runtime Contents API using a fresh proxy token', () async {
    final api = ColabApiClient(
      accessTokenProvider: () async => 'oauth-token',
      httpClient: MockClient((request) async {
        expect(request.url.path, '/v1beta/runtimes/runtime-1');
        return http.Response(jsonEncode({
          'name': 'runtimes/runtime-1',
          'runtimeSpec': {'variant': 'VARIANT_CPU'},
          'connectionInfo': {
            'url': 'https://runtime.example',
            'token': 'short-lived-proxy-token',
            'expireTime': '2027-01-01T00:00:00Z',
          },
        }), 200);
      }),
    );

    final files = ColabFilesService(
      colabApi: api,
      httpClient: MockClient((request) async {
        expect(request.method, 'GET');
        expect(request.url.path, '/api/contents/content/drive/MyDrive');
        expect(request.headers['X-Colab-Runtime-Proxy-Token'], 'short-lived-proxy-token');
        return http.Response(jsonEncode({
          'type': 'directory',
          'content': [
            {
              'name': 'data.csv',
              'path': 'content/drive/MyDrive/data.csv',
              'type': 'file',
              'size': 128,
            },
          ],
        }), 200);
      }),
    );

    final entries = await files.listDirectory(
      const ColabRuntime(
        name: 'runtimes/runtime-1',
        runtimeSpec: {},
      ),
      'content/drive/MyDrive',
    );

    expect(entries, hasLength(1));
    expect(entries.single.name, 'data.csv');
    expect(entries.single.size, 128);
    files.close();
    api.close();
  });

  test('rejects parent-directory traversal in remote paths', () async {
    final api = ColabApiClient(
      accessTokenProvider: () async => 'oauth-token',
      httpClient: MockClient((request) async => http.Response(jsonEncode({
        'name': 'runtimes/runtime-1',
        'connectionInfo': {
          'url': 'https://runtime.example',
          'token': 'proxy-token',
        },
      }), 200)),
    );
    final files = ColabFilesService(
      colabApi: api,
      httpClient: MockClient((_) async => http.Response('{}', 200)),
    );

    await expectLater(
      files.listDirectory(
        const ColabRuntime(name: 'runtimes/runtime-1', runtimeSpec: {}),
        'content/drive/../etc',
      ),
      throwsArgumentError,
    );
    files.close();
    api.close();
  });
}
