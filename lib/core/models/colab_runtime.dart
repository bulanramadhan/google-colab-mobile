class ColabRuntime {
  const ColabRuntime({
    required this.name,
    required this.runtimeSpec,
    this.version,
    this.connectionUrl,
    this.connectionToken,
    this.expiresAt,
  });

  final String name;
  final Map<String, dynamic> runtimeSpec;
  final String? version;
  final String? connectionUrl;
  final String? connectionToken;
  final DateTime? expiresAt;

  String get id => name.split('/').last;
  String get accelerator => runtimeSpec['accelerator'] as String? ?? 'Unknown';
  String get variant => runtimeSpec['variant'] as String? ?? 'Unknown';
  String get shape => runtimeSpec['shape'] as String? ?? 'Unknown';

  factory ColabRuntime.fromJson(Map<String, dynamic> json) {
    final connection = json['connectionInfo'] as Map<String, dynamic>?;
    return ColabRuntime(
      name: json['name'] as String,
      runtimeSpec: (json['runtimeSpec'] as Map<String, dynamic>?) ?? const {},
      version: json['version'] as String?,
      connectionUrl: connection?['url'] as String?,
      connectionToken: connection?['token'] as String?,
      expiresAt: DateTime.tryParse(connection?['expireTime'] as String? ?? ''),
    );
  }
}

class ColabRuntimeSpec {
  const ColabRuntimeSpec({
    required this.key,
    required this.eligible,
  });

  final Map<String, dynamic> key;
  final bool eligible;

  String get variant => key['variant'] as String? ?? 'VARIANT_UNSPECIFIED';
  String get accelerator => key['accelerator'] as String? ?? 'NONE';
  String get shape => key['shape'] as String? ?? 'SHAPE_STANDARD';

  String get label {
    final kind = variant.replaceFirst('VARIANT_', '');
    final memory = shape == 'SHAPE_HIGHMEM' ? 'High memory' : 'Standard';
    return '$kind · $accelerator · $memory';
  }

  factory ColabRuntimeSpec.fromJson(Map<String, dynamic> json) =>
      ColabRuntimeSpec(
        key: (json['key'] as Map<String, dynamic>?) ?? const {},
        eligible: json['eligible'] as bool? ?? false,
      );
}
