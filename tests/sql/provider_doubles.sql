-- Only installed in the disposable proof schema. Select AI and embeddings
-- are unavailable in Oracle Free. Use the real SQL validator and graph.
create view user_cloud_ai_profiles as
 select 'INV_QUERY_AGENT' profile_name,'ENABLED' status from dual
 union all select 'INV_NATIVE_SQL','ENABLED' from dual
/
create view user_cloud_ai_profile_attributes as
 select 'INV_NATIVE_SQL' profile_name,'model' attribute_name,to_clob('xai.grok-4.7') attribute_value from dual
/
create package dbms_cloud_ai as
 function create_conversation(attrs clob) return varchar2;
 procedure drop_conversation(id varchar2);
 procedure set_attribute(profile_name varchar2,attribute_name varchar2,attribute_value varchar2);
 fixture_answer varchar2(4000);
 function fixture return varchar2;
 staged number:=0;
 fixture_sql varchar2(4000);
 observed_prompt clob;
 observed_attributes clob;
 observed_sql_prompt clob;
 chat_calls number:=0;
 sql_calls number:=0;
 rag_calls number:=0;
 delete_thread_id varchar2(32);
 function generate(prompt clob,profile_name varchar2,action varchar2,attributes clob default null) return clob;
end;
/
create package body dbms_cloud_ai as
 function fixture return varchar2 is begin return fixture_answer; end;
 function create_conversation(attrs clob) return varchar2 is begin return 'TEMP'; end;
 procedure drop_conversation(id varchar2) is begin null; end;
 procedure set_attribute(profile_name varchar2,attribute_name varchar2,attribute_value varchar2) is
 begin
  if attribute_name<>'model' or profile_name not in ('INV_QUERY_AGENT','INV_NATIVE_SQL','INV_NATIVE_RAG') then
   raise_application_error(-20101,'Unexpected model attribute');
  end if;
  observed_attributes:=json_object('model' value attribute_value);
 end;
 function generate(prompt clob,profile_name varchar2,action varchar2,attributes clob default null) return clob is
 begin
  if profile_name='INV_QUERY_AGENT' and action='chat' then
   observed_prompt:=prompt;
   observed_attributes:=attributes;
   chat_calls:=chat_calls+1;
   if delete_thread_id is not null then
    inv_query_history.delete_thread(delete_thread_id);
    delete_thread_id:=null;
   end if;
   return to_clob(fixture_answer);
  elsif profile_name='INV_NATIVE_SQL' and action='showsql' then
   observed_sql_prompt:=prompt;
   sql_calls:=sql_calls+1;
   return to_clob(fixture_sql);
  end if;
  raise_application_error(-20101,'Unexpected provider contract');
 end;
end;
/
create view user_ai_agent_teams as
 select 178 agent_team_id,'EDITOR_TEAM' agent_team_name,'N' oracle_maintained from dual
 union all select 179,'UNAVAILABLE_TEAM','N' from dual
/
create view inv_chat_teams as
 select 'EDITOR_TEAM' agent_team_name,
 case when json_exists(dbms_cloud_ai.fixture(),'$.native') then to_clob('[
 {"seq":1,"agent":"A","task":"T","kind":"SQL","tool":"BILLING"},
 {"seq":1,"agent":"A","task":"T","kind":"SQL","tool":"TOTALS"},
 {"seq":1,"agent":"A","task":"T","kind":"RAG","tool":"PAGES"},
 {"seq":2,"agent":"A","task":"LAST","kind":"SQL","tool":"TOTALS"}]') end native_plan,
 case when json_exists(dbms_cloud_ai.fixture(),'$.last') then 2 else 1 end task_count from dual
/
create view user_ai_agent_team_history as
 select 'NATIVE_TURN' team_exec_id,'EDITOR_TEAM' team_name,'SUCCEEDED' state from dual
/
create view user_ai_agent_tool_history as
 select 'NATIVE_TURN' team_exec_id,
  case when json_exists(dbms_cloud_ai.fixture(),'$.last') then 1 else 0 end task_order,'A' agent_name,
  case when json_exists(dbms_cloud_ai.fixture(),'$.last') then 'LAST' else 'T' end task_name,
  case when i=2 then 'BILLING' else json_value(dbms_cloud_ai.fixture(),'$.native') end tool_name,
  json_object('QUERY' value json_value(dbms_cloud_ai.fixture(),'$.sql'),'ACTION' value coalesce(json_value(dbms_cloud_ai.fixture(),'$.action'),'RUNSQL')) input,
  json_object('result' value coalesce(json_value(dbms_cloud_ai.fixture(),'$.answer'),'Unverified native text')) output,i start_date,i invocation_id
 from (select 1 i from dual union all select 2 from dual where json_exists(dbms_cloud_ai.fixture(),'$.twice'))
/
create package inv_rag_scope as
 opened boolean:=false;
 procedure prepare(p_pages clob);
 procedure finish;
end;
/
create package body inv_rag_scope as
 procedure prepare(p_pages clob) is
 begin
  if dbms_lob.instr(p_pages,'Private clause')>0 then raise_application_error(-20101,'Unauthorized vector'); end if;
  if p_pages is not null then
   if dbms_lob.instr(p_pages,'Verified synthetic clause')=0 or not json_exists(p_pages,'$[0].document') then
    raise_application_error(-20101,'Missing document scope');
   end if;
   dbms_cloud_ai.staged:=dbms_cloud_ai.staged+1;
   opened:=true;
  end if;
 end;
 procedure finish is begin opened:=false; end;
end;
/
create package dbms_cloud_ai_agent as
 function run_team(team_name varchar2,user_prompt clob,params clob,team_exec_id out varchar2) return clob;
 function sql_tool(tool_name varchar2,prompt clob,action varchar2) return clob;
end;
/
create package body dbms_cloud_ai_agent as
 function run_team(team_name varchar2,user_prompt clob,params clob,team_exec_id out varchar2) return clob is
  a json_object_t:=json_object_t.parse(dbms_cloud_ai.fixture_answer);
  feedback varchar2(1000);
 begin
  if team_name<>'EDITOR_TEAM' or json_value(params,'$.conversation_id')<>'TEMP' then
   raise_application_error(-20101,'Unexpected native team');
  end if;
  team_exec_id:='NATIVE_TURN';
  dbms_cloud_ai.observed_prompt:=user_prompt;
  dbms_cloud_ai.chat_calls:=dbms_cloud_ai.chat_calls+1;
  if dbms_cloud_ai.delete_thread_id is not null then
   inv_query_history.delete_thread(dbms_cloud_ai.delete_thread_id);
   dbms_cloud_ai.delete_thread_id:=null;
  end if;
  if a.get_string('native')='PAGES' and a.has('answer') and not inv_rag_scope.opened then
   raise_application_error(-20101,'Native RAG ran before authorization');
  end if;
  if a.has('native') then
   if inv_chat_scope.readable()<>0 then raise_application_error(-20101,'Native execution had unchecked view access'); end if;
   execute immediate 'select count(*) from inv_ai_documents' into feedback;
   if feedback<>'0' then raise_application_error(-20101,'Unchecked RUNSQL saw a document'); end if;
  elsif a.has('rag') then
   execute immediate 'begin :r:=inv_native_agent.read_documents(:f,:q,:s,:c,:d); end;'
    using out feedback,a.get_string('sql'),a.get_string('rag'),a.get_string('search'),
     case when a.get_boolean('whole') then 'whole' else 'focused' end,
     case when a.get_boolean('multiple') then 'multiple' else 'single' end;
  elsif a.has('sql') then
   execute immediate 'begin :r:=inv_native_agent.query_data(:q,:t,:p); end;'
    using out feedback,a.get_string('sql'),a.get_string('title'),a.get_string('presentation');
  end if;
  return to_clob('Untrusted completion, never render as a verified result');
 end;
 function sql_tool(tool_name varchar2,prompt clob,action varchar2) return clob is
 begin
  if tool_name not in ('INV_DOCUMENT_SQL','BILLING','TOTALS') or action<>'showsql' then
   raise_application_error(-20101,'Unexpected SQL tool');
  end if;
  return dbms_cloud_ai.generate(prompt,'INV_NATIVE_SQL',action);
 end;
end;
/
create package inv_document_evidence as
 function search(p_query varchar2,p_file varchar2 default null,p_single number default 0) return clob;
end;
/
create package body inv_document_evidence as
 function search(p_query varchar2,p_file varchar2 default null,p_single number default 0) return clob is
  matches clob;
 begin
  select coalesce(json_arrayagg(json_object('document' value f.document_ref,'version' value f.version_id,
    'generation' value f.generation,'page' value s.page_no,'endPage' value s.page_no) returning clob),to_clob('[]'))
  into matches from inv_evidence_source s join inv_access_files f on f.document_ref=s.document_ref
  where (p_file is null or f.filename=p_file) and instr(lower(s.text_value),lower(p_query))>0;
  return matches;
 end;
end;
/
create function inv_rag_generate(p_prompt clob,p_pages clob) return clob is
begin
 dbms_cloud_ai.rag_calls:=dbms_cloud_ai.rag_calls+1;
 if dbms_lob.instr(p_pages,'Verified synthetic clause')=0 or dbms_lob.instr(p_pages,'Private clause')>0 then
  raise_application_error(-20101,'Unauthorized or missing graph content');
 end if;
 return to_clob(coalesce(json_value(dbms_cloud_ai.fixture(),'$.reader'),'Evidencia sintética')||chr(10)||'Sources:'||chr(10)||
   '  - source-1.txt ("INV_RAG_STAGE":source-1.txt)');
end;
/
