declare
 -- Run in an isolated APEX admin session with the document chat installed.
 name_ varchar2(64):='QA_EDITOR_'||rawtohex(sys_guid());
 procedure rejected(kind_ varchar2, name_ varchar2, attrs_ varchar2) is
 begin
  inv_data.inv_ai_console.apply_component(json_object(
   'kind' value kind_, 'name' value name_, 'attributes' value attrs_ format json));
  raise_application_error(-20001,'Unexpected component accepted');
 exception when others then if sqlcode<>-20041 then raise; end if;
 end;
begin
 rejected('Profile',name_,json_object('purpose' value 'Agent','model' value 'unsupported'));
 rejected('Profile',name_,json_object('purpose' value 'SQL','model' value 'xai.grok-4.7','credential_name' value 'other'));
 rejected('Tool',name_,json_object('tool_type' value 'RAG','tool_params' value json_object('profile_name' value 'INV_NATIVE_SQL')));
 rejected('Agent',name_,json_object('profile_name' value 'INV_NATIVE_EMBED','role' value 'Test','enable_human_tool' value 'false' format json));
 rejected('Team',rpad('A',129,'X'),'{}');
 rejected('Team',name_,json_object('process' value 'sequential','agents' value json_array(
  json_object('name' value 'INV_DOCUMENT_ANALYST','task' value 'INV_QUERY_DATA_AND_DOCUMENTS'),
  json_object('name' value 'INV_DOCUMENT_ANALYST','task' value 'INV_QUERY_DATA_AND_DOCUMENTS'))));
 rejected('Agent',name_,json_object('profile_name' value 'INV_QUERY_AGENT',
  'role' value rpad('A',3001,'X'),'enable_human_tool' value 'false' format json));
 rejected('Task',name_,json_object('instruction' value 'Sin marcador',
  'tools' value json_array('INV_CHAT_SQL'),'enable_human_tool' value 'false' format json));
 rejected('Task',name_,json_object('instruction' value rpad('{query}',3001,'X'),
  'tools' value json_array('INV_CHAT_SQL'),'enable_human_tool' value 'false' format json));
 rejected('Tool',name_,json_object('function' value 'INV_NATIVE_AGENT.QUERY_DATA',
  'instruction' value rpad('A',3001,'X')));
 rejected('Tool',name_,json_object('function' value 'UNLISTED_ROUTINE','instruction' value 'Test'));
end;
/
