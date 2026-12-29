import '../models/colab_runtime.dart';

typedef RuntimeListRequest = Future<List<ColabRuntime>> Function(String accountId);
typedef RuntimeGetRequest = Future<ColabRuntime> Function(
  String runtimeName,
  String accountId,
);
typedef RuntimeCreateRequest = Future<ColabRuntime> Function(
  ColabRuntimeSpec spec,
  String accountId,
);

enum SessionRecoveryStatus {
  reconnected,
  recreated,
  runtimeMissing,
  failed,
}

class SessionRecoveryResult {
  const SessionRecoveryResult({
    required this.status,
    this.runtime,
    this.message,
    this.error,
  });

  final SessionRecoveryStatus status;
  final ColabRuntime? runtime;
  final String? message;
  final Object? error;

  bool get succeeded =>
      status == SessionRecoveryStatus.reconnected ||
      status == SessionRecoveryStatus.recreated;
}

/// Recovers a Colab runtime connection without storing OAuth or proxy tokens.
///
/// Existing runtimes are always preferred. Creating replacement compute is
/// opt-in and requires a runtime specification selected by the user.
class ColabSessionRecoveryService {
  const ColabSessionRecoveryService({
    required RuntimeListRequest listRuntimes,
    required RuntimeGetRequest getRuntime,
    required RuntimeCreateRequest createRuntime,
  })  : _listRuntimes = listRuntimes,
        _getRuntime = getRuntime,
        _createRuntime = createRuntime;

  final RuntimeListRequest _listRuntimes;
  final RuntimeGetRequest _getRuntime;
  final RuntimeCreateRequest _createRuntime;

  Future<SessionRecoveryResult> recover({
    required String accountId,
    required String runtimeName,
    ColabRuntimeSpec? replacementSpec,
    bool allowCreateReplacement = false,
  }) async {
    try {
      final runtimes = await _listRuntimes(accountId);
      final stillExists = runtimes.any((runtime) => runtime.name == runtimeName);

      if (stillExists) {
        // runtimes.get refreshes short-lived Jupyter proxy connection data.
        final refreshed = await _getRuntime(runtimeName, accountId);
        if (refreshed.connectionUrl == null ||
            refreshed.connectionToken == null) {
          return const SessionRecoveryResult(
            status: SessionRecoveryStatus.failed,
            message: 'Colab found the runtime but did not return connection information.',
          );
        }
        return SessionRecoveryResult(
          status: SessionRecoveryStatus.reconnected,
          runtime: refreshed,
          message: 'Existing Colab runtime connection restored.',
        );
      }

      if (!allowCreateReplacement || replacementSpec == null) {
        return const SessionRecoveryResult(
          status: SessionRecoveryStatus.runtimeMissing,
          message: 'The previous runtime no longer exists. No replacement was created.',
        );
      }

      final replacement = await _createRuntime(replacementSpec, accountId);
      return SessionRecoveryResult(
        status: SessionRecoveryStatus.recreated,
        runtime: replacement,
        message: 'A replacement runtime was created. Previous in-memory files and kernel state are not restored.',
      );
    } catch (error) {
      return SessionRecoveryResult(
        status: SessionRecoveryStatus.failed,
        message: 'Colab session recovery failed.',
        error: error,
      );
    }
  }
}
