-- Session-scoped topology only. Never send OCR text, vectors or storage keys to the viewer.
create or replace view inv_visible_graph as
 with pages as (
  select p.test_id,p.page_no,p.method,
   json_arrayagg(f.fragment_no order by f.fragment_no absent on null returning clob) fragments
  from inv_v_test_pages p left join inv_v_test_fragments f
   on f.test_id=p.test_id and f.page_no=p.page_no and f.text_value is not null and nvl(f.text_truncated,0)=0
  group by p.test_id,p.page_no,p.method
 ), documents as (
  select test_id,json_arrayagg(json_object('page' value page_no,'method' value method,
    'fragments' value fragments format json returning clob) order by page_no returning clob) pages
  from pages group by test_id
 )
 select coalesce(json_arrayagg(json_object('id' value a.document_ref,'name' value a.filename,
    'version' value a.version_id,'template' value t.name,'pages' value d.pages format json returning clob)
    order by a.version_id,a.document_ref returning clob),to_clob('[]')) documents
 from inv_access_files a join inv_templates t on t.version_id=a.version_id
 left join documents d on d.test_id=a.test_id
/
create or replace view inv_native_turns as
 select turn_seq,turn_id,thread_id,question,answer
 from inv_query_turn
 where json_value(answer,'$.status')='unclear'
    or (json_value(answer,'$.status')='sources' and
        (json_value(answer,'$.metric')='sql' or
         (json_value(answer,'$.metric')='evidence' and json_exists(answer,'$.claims[0]'))))
/
create or replace package inv_query_history authid definer as
 function ask(p_question varchar2,p_thread_id varchar2 default null,p_consent varchar2 default 'N',p_mcp_grant raw default null) return clob;
 function restore(p_thread_id varchar2 default null) return clob;
 function create_thread(p_title varchar2,p_team varchar2 default null) return varchar2;
 procedure delete_thread(p_thread_id varchar2);
 function dashboard_answer(p_turn_id varchar2) return clob;
end;
/
create or replace package body inv_query_history as
 procedure session_scope(p_owner out varchar2,p_permission out varchar2) is
 begin
  inv_ui.require_permission('REVIEW');
  if sys_context('APEX$SESSION','APP_SESSION') is null then
   raise_application_error(-20003,'A signed-in application session is required.');
  end if;
  p_owner:=upper(sys_context('APEX$SESSION','APP_USER'));
  select permission into p_permission from inv_operator where username=p_owner and active='Y';
 end;

 function create_thread(p_title varchar2,p_team varchar2 default null) return varchar2 is
  v_owner inv_query_thread.owner_username%type;
  v_permission inv_query_thread.permission%type;
  v_id inv_query_thread.thread_id%type:=rawtohex(sys_guid());
  v_title varchar2(32767):=trim(p_title);
  v_team_id number;
  v_team_name inv_query_thread.agent_team_name%type;
 begin
  session_scope(v_owner,v_permission);
  if v_title is null or length(v_title)>20 or regexp_like(v_title,'[[:cntrl:]]') then
   raise_application_error(-20048,'Enter a conversation name between 1 and 20 characters.');
  end if;
  execute immediate 'select agent_team_id,agent_team_name from inv_chat_choices
    where agent_team_name=:team or (:requested is null and is_default=''Y'')'
   into v_team_id,v_team_name using p_team,p_team;
  insert into inv_query_thread(thread_id,owner_username,permission,title,access_epoch,agent_team_id,agent_team_name)
  values(v_id,v_owner,v_permission,v_title,inv_access.current_epoch(),v_team_id,v_team_name);
  return v_id;
 end;

 function ask(p_question varchar2,p_thread_id varchar2 default null,p_consent varchar2 default 'N',p_mcp_grant raw default null) return clob is
  v_owner inv_query_thread.owner_username%type;
  v_permission inv_query_thread.permission%type;
  v_current_owner inv_query_thread.owner_username%type;
  v_current_permission inv_query_thread.permission%type;
  v_id inv_query_thread.thread_id%type;
  v_turn inv_query_turn.turn_id%type:=rawtohex(sys_guid());
  v_answer clob;
  v_status varchar2(20);
  v_team_id number;
 begin
  session_scope(v_owner,v_permission);
  if p_thread_id is not null and not regexp_like(p_thread_id,'^[0-9A-F]{32}$','c') then
   return to_clob('{"status":"stale"}');
  end if;
  select max(thread_id) keep (dense_rank last order by updated_at,thread_id) into v_id
   from inv_query_thread where owner_username=v_owner and permission=v_permission
     and access_epoch=inv_access.current_epoch()
     and (p_thread_id is null or thread_id=p_thread_id);
  if v_id is null then
   if p_thread_id is not null then return to_clob('{"status":"stale"}'); end if;
   v_id:=create_thread(coalesce(substr(trim(regexp_replace(p_question,'[[:space:][:cntrl:]]+',' ')),1,20),
                                 'Nueva conversación'));
  end if;

  select agent_team_id into v_team_id from inv_query_thread where thread_id=v_id;
  if v_team_id is null then return to_clob('{"status":"team_unavailable"}'); end if;
  v_answer:=inv_query.ask(p_question,v_id,p_consent,p_mcp_grant,v_team_id);
  v_status:=json_value(v_answer,'$.status');
  session_scope(v_current_owner,v_current_permission);
  if v_current_owner<>v_owner or v_current_permission<>v_permission then
   return to_clob('{"status":"stale"}');
  end if;
  if v_status is null or v_status not in ('unclear','sources') then return v_answer; end if;
  update inv_query_thread set updated_at=systimestamp
   where thread_id=v_id and owner_username=v_owner and permission=v_permission and access_epoch=inv_access.current_epoch();
  if sql%rowcount=0 then return to_clob('{"status":"stale"}'); end if;
  select json_mergepatch(v_answer,json_object('conversationId' value v_id,'turnId' value v_turn) returning clob)
   into v_answer from dual;
  insert into inv_query_turn(turn_id,thread_id,question,answer) values(v_turn,v_id,p_question,v_answer);
  return v_answer;
 end;

 function restore(p_thread_id varchar2 default null) return clob is
  v_owner inv_query_thread.owner_username%type;
  v_permission inv_query_thread.permission%type;
  v_max number;
  v_reply clob;
  v_choices clob;
 begin
  session_scope(v_owner,v_permission);
  v_max:=inv_query.max_question_chars();
  -- The base installation can be used before the optional agent catalog is installed.
  begin
   execute immediate 'select json_arrayagg(json_object(''id'' value to_char(agent_team_id),''name'' value agent_team_name,
    ''isDefault'' value is_default) order by is_default desc,agent_team_name returning clob) from inv_chat_choices'
    into v_choices;
  exception when others then
   if sqlcode not in (-942,-4063) then raise; end if;
  end;
  with visible as (
   select thread_id,title,updated_at,agent_team_id,agent_team_name from inv_query_thread
    where owner_username=v_owner and permission=v_permission and access_epoch=inv_access.current_epoch()
  ), selected as (
   select thread_id,agent_team_id,agent_team_name from visible
    order by case when thread_id=p_thread_id then 0 else 1 end,updated_at desc,thread_id desc
    fetch first 1 row only
  ), latest_turns as (
   select t.turn_seq,t.question,json_mergepatch(t.answer,json_object('turnId' value t.turn_id) returning clob) answer
   from inv_native_turns t join selected s on s.thread_id=t.thread_id
    order by t.turn_seq desc fetch first 20 rows only
  )
  select json_object('conversationId' value (select thread_id from selected),
   'teamId' value (select to_char(agent_team_id) from selected),
   'team' value (select agent_team_name from selected),
   'maxQuestionChars' value v_max,'teams' value coalesce(v_choices,to_clob('[]')) format json,
   'documents' value (select documents from inv_visible_graph) format json,
   'conversations' value coalesce((select json_arrayagg(json_object('id' value thread_id,'title' value title)
      order by updated_at desc,thread_id desc returning clob) from visible),to_clob('[]')) format json,
   'turns' value coalesce((select json_arrayagg(json_object('question' value question,'result' value answer format json
      returning clob) order by turn_seq returning clob) from latest_turns),to_clob('[]')) format json returning clob)
   into v_reply from dual;
  return v_reply;
 end;

 procedure delete_thread(p_thread_id varchar2) is
  v_owner inv_query_thread.owner_username%type;
  v_permission inv_query_thread.permission%type;
  v_id inv_query_thread.thread_id%type;
 begin
  session_scope(v_owner,v_permission);
  select thread_id into v_id from inv_query_thread
   where thread_id=p_thread_id and owner_username=v_owner and permission=v_permission;
  delete from inv_query_thread where thread_id=v_id and owner_username=v_owner and permission=v_permission;
  if sql%rowcount=0 then raise no_data_found; end if;
 end;

 function dashboard_answer(p_turn_id varchar2) return clob is
  v_owner inv_query_thread.owner_username%type;
  v_permission inv_query_thread.permission%type;
  v_answer clob;
 begin
  session_scope(v_owner,v_permission);
  -- Hold the permission revision until the APEX action has finished pinning the result.
  select permission into v_permission from inv_operator where username=v_owner and active='Y' for update;
  -- Native rows are immutable snapshots. Never turn generated SQL into a refresh filter.
  select case when json_value(t.answer,'$.status')='sources' then
    json_object('status' value 'ok','filters' value json_object('metric' value 'sql_snapshot'),
      'rows' value json_query(t.answer,'$.rows' returning clob) format json,
      'sql' value json_value(t.answer,'$.sql' returning varchar2(2000)) returning clob)
   when json_value(t.answer,'$.status')='field_matches'
   then json_mergepatch(t.answer,'{"sql":null}' returning clob) else json_mergepatch(t.answer,'{"graphDocuments":null}' returning clob) end
  into v_answer from inv_query_turn t join inv_query_thread h on h.thread_id=t.thread_id
   where t.turn_id=p_turn_id and h.owner_username=v_owner and h.permission=v_permission
     and h.access_epoch=inv_access.current_epoch()
     and (json_value(t.answer,'$.status')='ok' or
       (json_value(t.answer,'$.status')='sources' and json_value(t.answer,'$.metric')='sql'
        and json_value(t.answer,'$.rows.size()' returning number) between 1 and 50
        and json_value(t.answer,'$.sql' returning varchar2(2000)) is not null) or
       (json_value(t.answer,'$.status')='field_matches' and json_exists(t.answer,'$.rows[0]')));
  return v_answer;
 end;
end;
/
