class ProjectRecord {
  const ProjectRecord({
    required this.id,
    required this.name,
    required this.rootPath,
    required this.createdAt,
    required this.updatedAt,
    this.description = '',
    this.sourceRepository,
    this.sourceBranch,
  });

  final String id;
  final String name;
  final String rootPath;
  final String description;
  final String? sourceRepository;
  final String? sourceBranch;
  final DateTime createdAt;
  final DateTime updatedAt;

  Map<String, Object?> toMap() => {
        'id': id,
        'name': name,
        'root_path': rootPath,
        'description': description,
        'source_repository': sourceRepository,
        'source_branch': sourceBranch,
        'created_at': createdAt.toIso8601String(),
        'updated_at': updatedAt.toIso8601String(),
      };

  factory ProjectRecord.fromMap(Map<String, Object?> map) => ProjectRecord(
        id: map['id']! as String,
        name: map['name']! as String,
        rootPath: map['root_path']! as String,
        description: map['description'] as String? ?? '',
        sourceRepository: map['source_repository'] as String?,
        sourceBranch: map['source_branch'] as String?,
        createdAt: DateTime.parse(map['created_at']! as String),
        updatedAt: DateTime.parse(map['updated_at']! as String),
      );

  ProjectRecord copyWith({
    String? name,
    String? description,
    String? sourceRepository,
    String? sourceBranch,
    DateTime? updatedAt,
  }) => ProjectRecord(
        id: id,
        name: name ?? this.name,
        rootPath: rootPath,
        description: description ?? this.description,
        sourceRepository: sourceRepository ?? this.sourceRepository,
        sourceBranch: sourceBranch ?? this.sourceBranch,
        createdAt: createdAt,
        updatedAt: updatedAt ?? DateTime.now(),
      );
}
