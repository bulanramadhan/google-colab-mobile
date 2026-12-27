class ConnectedAccount {
  const ConnectedAccount({required this.id, required this.email, required this.displayName, required this.createdAt, this.isDefault = false});
  final String id, email, displayName;
  final DateTime createdAt;
  final bool isDefault;
  Map<String, Object?> toMap() => {'id':id,'email':email,'display_name':displayName,'created_at':createdAt.toIso8601String(),'is_default':isDefault?1:0};
  factory ConnectedAccount.fromMap(Map<String,Object?> m) => ConnectedAccount(id:m['id']! as String,email:m['email']! as String,displayName:m['display_name']! as String,createdAt:DateTime.parse(m['created_at']! as String),isDefault:(m['is_default'] as int? ?? 0)==1);
}
