declare
-- Separate object list so a redeploy of the chat profile cannot widen SQL access.
 a json_object_t:=json_object_t();
 n number;
 m inv_query_setting.model_id%type;
begin
 for r in (select lower(attribute_name) k,dbms_lob.substr(attribute_value,1024) val
   from user_cloud_ai_profile_attributes where profile_name='INV_QUERY_AGENT'
   and lower(attribute_name) in ('provider','credential_name','oci_compartment_id','region')) loop
  a.put(r.k,r.val);
 end loop;
 select model_id into m from inv_query_setting where id=1;
 a.put('model',m);
 a.put('comments',true);
 a.put('conversation',false);
 a.put('temperature',0);
 a.put('max_tokens',1200);
 a.put('enforce_object_list',true);
 a.put('object_list',json_array_t.parse('[{"owner":"INV_DATA","name":"INV_AI_DOCUMENTS"},{"owner":"INV_DATA","name":"INV_AI_MONITORING"},{"owner":"INV_DATA","name":"INV_AI_TEMPLATES"},{"owner":"INV_DATA","name":"INV_AI_PROPERTIES"},{"owner":"INV_DATA","name":"INV_AI_AMOUNTS"}]'));
 select count(*) into n from user_cloud_ai_profiles where profile_name='INV_NATIVE_SQL';
 if n=0 then
  dbms_cloud_ai.create_profile('INV_NATIVE_SQL',a.to_clob());
 end if;
 select count(*) into n from user_ai_agent_tools where tool_name='INV_DOCUMENT_SQL';
 if n=0 then
  dbms_cloud_ai_agent.create_tool(tool_name=>'INV_DOCUMENT_SQL',attributes=>json_object(
   'tool_type' value 'SQL','tool_params' value json_object('profile_name' value 'INV_NATIVE_SQL')));
 end if;
end;
/
