class ColabFileEntry {
  const ColabFileEntry({
    required this.name,
    required this.path,
    required this.type,
    this.size,
    this.lastModified,
  });

  final String name;
  final String path;
  final String type;
  final int? size;
  final DateTime? lastModified;

  bool get isDirectory => type == 'directory';

  factory ColabFileEntry.fromJson(Map<String, dynamic> json) =>
      ColabFileEntry(
        name: json['name'] as String? ?? '',
        path: json['path'] as String? ?? '',
        type: json['type'] as String? ?? 'file',
        size: json['size'] as int?,
        lastModified: DateTime.tryParse(json['last_modified'] as String? ?? ''),
      );
}
