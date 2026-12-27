import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

import '../models/colab_file_entry.dart';
import '../models/colab_runtime.dart';
import 'colab_api_client.dart';

class ColabFilesService {
  ColabFilesService({
    required ColabApiClient colabApi,
    http.Client? httpClient,
  })  : _colabApi = colabApi,
        _http = httpClient ?? http.Client();

  final ColabApiClient _colabApi;
  final http.Client _http;

  String _safePath(String path) {
    final segments = path.split('/').where((part) => part.isNotEmpty).toList();
    if (segments.any((part) => part == '.' || part == '..')) {
      throw ArgumentError('Invalid remote file path.');
    }
    return segments.join('/');
  }

  Uri _uri(String baseUrl, String path, {Map<String, String>? query}) {
    final base = Uri.parse(baseUrl);
    final segments = [
      ...base.pathSegments.where((part) => part.isNotEmpty),
      'api',
      'contents',
      ..._safePath(path).split('/'),
    ];
    return base.replace(pathSegments: segments, queryParameters: query);
  }

  Future<({ColabRuntime runtime, String token})> _connection(
    ColabRuntime runtime,
  ) async {
    final fresh = await _colabApi.getRuntime(runtime.name);
    final token = fresh.connectionToken;
    if (fresh.connectionUrl == null || token == null || token.isEmpty) {
      throw const ColabApiException('Colab runtime connection information is unavailable.');
    }
    return (runtime: fresh, token: token);
  }

  Map<String, String> _headers(String token, {bool json = false}) => {
        'X-Colab-Runtime-Proxy-Token': token,
        'X-Colab-Client-Agent': 'google-colab-mobile',
        'Accept': 'application/json',
        if (json) 'Content-Type': 'application/json',
      };

  Future<List<ColabFileEntry>> listDirectory(
    ColabRuntime runtime,
    String path,
  ) async {
    final connection = await _connection(runtime);
    final response = await _http.get(
      _uri(connection.runtime.connectionUrl!, path, query: {'content': '1'}),
      headers: _headers(connection.token),
    );
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ColabApiException(
        response.statusCode == 404
            ? 'Folder not found. Mount Google Drive first.'
            : 'Could not list remote files (HTTP ${response.statusCode}).',
        statusCode: response.statusCode,
      );
    }
    final data = jsonDecode(response.body) as Map<String, dynamic>;
    final items = data['content'] as List<dynamic>? ?? const [];
    return items
        .whereType<Map<String, dynamic>>()
        .map(ColabFileEntry.fromJson)
        .toList(growable: false);
  }

  Future<void> uploadFile(
    ColabRuntime runtime,
    String remotePath,
    Uint8List bytes,
  ) async {
    if (bytes.length > 40 * 1024 * 1024) {
      throw const ColabApiException('Files larger than 40 MB are not supported by this upload flow yet.');
    }
    final connection = await _connection(runtime);
    final normalizedPath = _safePath(remotePath);
    final response = await _http.put(
      _uri(connection.runtime.connectionUrl!, normalizedPath),
      headers: _headers(connection.token, json: true),
      body: jsonEncode({
        'name': normalizedPath.split('/').last,
        'path': normalizedPath,
        'type': 'file',
        'format': 'base64',
        'content': base64Encode(bytes),
      }),
    );
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ColabApiException(
        'Could not upload file (HTTP ${response.statusCode}).',
        statusCode: response.statusCode,
      );
    }
  }

  Future<void> createDirectory(ColabRuntime runtime, String remotePath) async {
    final connection = await _connection(runtime);
    final normalizedPath = _safePath(remotePath);
    final response = await _http.put(
      _uri(connection.runtime.connectionUrl!, normalizedPath),
      headers: _headers(connection.token, json: true),
      body: jsonEncode({
        'name': normalizedPath.split('/').last,
        'path': normalizedPath,
        'type': 'directory',
      }),
    );
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ColabApiException(
        'Could not create remote folder (HTTP ${response.statusCode}).',
        statusCode: response.statusCode,
      );
    }
  }

  Future<Uint8List> downloadFile(
    ColabRuntime runtime,
    String remotePath,
  ) async {
    final connection = await _connection(runtime);
    final response = await _http.get(
      _uri(connection.runtime.connectionUrl!, remotePath, query: {'content': '1'}),
      headers: _headers(connection.token),
    );
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ColabApiException(
        'Could not download file (HTTP ${response.statusCode}).',
        statusCode: response.statusCode,
      );
    }
    final data = jsonDecode(response.body) as Map<String, dynamic>;
    final content = data['content'];
    if (content is! String) {
      throw const ColabApiException('Colab returned an unsupported file format.');
    }
    if (data['format'] == 'base64') return base64Decode(content);
    return Uint8List.fromList(utf8.encode(content));
  }

  Future<void> deleteFile(ColabRuntime runtime, String remotePath) async {
    final connection = await _connection(runtime);
    final response = await _http.delete(
      _uri(connection.runtime.connectionUrl!, remotePath),
      headers: _headers(connection.token),
    );
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ColabApiException(
        'Could not delete remote file (HTTP ${response.statusCode}).',
        statusCode: response.statusCode,
      );
    }
  }

  void close() => _http.close();
}
