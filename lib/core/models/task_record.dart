enum TaskState { queued, running, succeeded, failed, cancelled, interrupted }
class TaskRecord {
  const TaskRecord({required this.id,required this.title,required this.scriptPath,required this.scriptType,required this.state,required this.createdAt,this.sessionId,this.logText=''});
  final String id,title,scriptPath,scriptType;
  final TaskState state;
  final DateTime createdAt;
  final String? sessionId;
  final String logText;
  Map<String,Object?> toMap()=>{'id':id,'title':title,'script_path':scriptPath,'script_type':scriptType,'state':state.name,'created_at':createdAt.toIso8601String(),'session_id':sessionId,'log_text':logText};
  factory TaskRecord.fromMap(Map<String,Object?> m)=>TaskRecord(id:m['id']! as String,title:m['title']! as String,scriptPath:m['script_path']! as String,scriptType:m['script_type']! as String,state:TaskState.values.firstWhere((v)=>v.name==m['state'],orElse:()=>TaskState.failed),createdAt:DateTime.parse(m['created_at']! as String),sessionId:m['session_id'] as String?,logText:m['log_text'] as String? ?? '');
}
