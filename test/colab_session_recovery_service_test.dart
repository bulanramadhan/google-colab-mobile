import 'package:flutter_test/flutter_test.dart';
import 'package:google_colab_mobile/core/models/colab_runtime.dart';
import 'package:google_colab_mobile/core/services/colab_session_recovery_service.dart';

void main() {
  const runtime = ColabRuntime(
    name: 'users/me/runtimes/runtime-1',
    runtimeSpec: {},
    connectionUrl: 'https://colab.example',
    connectionToken: 'test-only-token',
  );
  const replacementSpec = ColabRuntimeSpec(key: {'variant': 'VARIANT_CPU'}, eligible: true);

  test('refreshes connection information for an existing runtime', () async {
    final service = ColabSessionRecoveryService(
      listRuntimes: (_) async => [runtime],
      getRuntime: (_, __) async => runtime,
      createRuntime: (_, __) async => throw StateError('must not create'),
    );

    final result = await service.recover(
      accountId: 'account-1',
      runtimeName: runtime.name,
    );

    expect(result.status, SessionRecoveryStatus.reconnected);
    expect(result.runtime, same(runtime));
    expect(result.succeeded, isTrue);
  });

  test('does not create replacement compute unless explicitly allowed', () async {
    var createCalls = 0;
    final service = ColabSessionRecoveryService(
      listRuntimes: (_) async => const [],
      getRuntime: (_, __) async => throw StateError('must not get'),
      createRuntime: (_, __) async {
        createCalls++;
        return runtime;
      },
    );

    final result = await service.recover(
      accountId: 'account-1',
      runtimeName: runtime.name,
      replacementSpec: replacementSpec,
    );

    expect(result.status, SessionRecoveryStatus.runtimeMissing);
    expect(createCalls, 0);
  });

  test('creates a replacement only with explicit opt-in and a spec', () async {
    var createCalls = 0;
    final service = ColabSessionRecoveryService(
      listRuntimes: (_) async => const [],
      getRuntime: (_, __) async => throw StateError('must not get'),
      createRuntime: (_, __) async {
        createCalls++;
        return runtime;
      },
    );

    final result = await service.recover(
      accountId: 'account-1',
      runtimeName: 'users/me/runtimes/old-runtime',
      replacementSpec: replacementSpec,
      allowCreateReplacement: true,
    );

    expect(result.status, SessionRecoveryStatus.recreated);
    expect(createCalls, 1);
    expect(result.runtime, same(runtime));
  });

  test('returns a failed result instead of leaking an async exception', () async {
    final service = ColabSessionRecoveryService(
      listRuntimes: (_) async => throw StateError('network unavailable'),
      getRuntime: (_, __) async => runtime,
      createRuntime: (_, __) async => runtime,
    );

    final result = await service.recover(
      accountId: 'account-1',
      runtimeName: runtime.name,
    );

    expect(result.status, SessionRecoveryStatus.failed);
    expect(result.succeeded, isFalse);
    expect(result.error, isA<StateError>());
  });
}
