create or replace package inv_ai_console authid definer as
 function guide_result(p_check varchar2) return clob;
 function agent_info return clob;
 function test_team(p_request clob) return clob;
 function agent_runs(p_before number) return clob;
 function agent_turn(p_seq number) return clob;
 procedure apply_component(p_request clob);
 function team_access(p_name varchar2) return clob;
 procedure share_team(p_request clob);
 procedure activate_team(p_name varchar2);
 function evidence_info return clob;
 procedure load_local_model;
 procedure configure_rag(p_model varchar2,p_score number,p_limit number,p_consent varchar2,
  p_chars number default null,p_overlap number default null);
 function graph_info(p_ref varchar2) return clob;
 function index_pdf(p_id varchar2) return number;
 function search(p_query varchar2) return clob;
end;
/
create or replace package body inv_ai_console as
 -- Optional services are resolved at runtime so the base schema also installs on Oracle Free.
 function guide_result(p_check varchar2) return clob is
  v_query varchar2(4000);
  v_rows clob;
 begin
  inv_ui.require_permission('ADMIN');
  -- Only reviewed statements are executable. The browser supplies a lookup key.
  case p_check
   when 'profile' then v_query:=q'~select profile_name, status
from user_cloud_ai_profiles
where profile_name = 'INV_QUERY_AGENT'~';
   when 'settings' then v_query:=q'~select model_id, max_question_chars,
       length(instructions) as instruction_chars
from inv_query_setting
where id = 1~';
   when 'access' then v_query:=q'~select source, count(*) as pdf_count
from inv_access_files
group by source~';
   when 'totals' then v_query:=q'~select field_key, currency_code,
         sum(amount) as total
from inv_ai_amounts
group by field_key, currency_code
order by field_key, currency_code~';
   when 'native_profiles' then v_query:=q'~select profile_name, status
from user_cloud_ai_profiles
where profile_name in (
  'INV_NATIVE_SQL', 'INV_NATIVE_RAG', 'INV_NATIVE_EMBED'
)
order by profile_name~';
   when 'activity' then v_query:=q'~select json_value(answer, '$.route') as route,
       count(*) as responses
from inv_query_turn
where json_value(answer, '$.route') in ('sql', 'sql+graph_rag', 'rag')
group by json_value(answer, '$.route')~';
   when 'privileges' then v_query:=q'~select privilege from session_privs
where privilege in
  ('CREATE PROPERTY GRAPH','CREATE MINING MODEL')
union all
select privilege || ' ON ' || table_name
from user_tab_privs_recd
where (owner, table_name) in (
  select table_owner, table_name
  from all_synonyms
  where synonym_name = 'DBMS_CLOUD_AI_AGENT'
) and privilege = 'EXECUTE'~';
   when 'embeddings' then v_query:=q'~select model_name from user_mining_models
where mining_function = 'EMBEDDING'~';
   when 'graph' then v_query:=q'~select count(*) visible_fragments
from graph_table(inv_evidence_graph
  match (d is visible_pdf)
    -[e is contains_fragment]->(f is fragment)
  columns (f.page_no as page_num))~';
   when 'model_storage' then v_query:=q'~select regexp_substr(object_base_url,
         '/b/([^/]+)/o/$', 1, 1, null, 1) as bucket_name,
       source_prefix || 'models/multilingual_e5_small.onnx' as object_name
from inv_settings
where id = 1~';
   when 'registration' then v_query:=q'~select model_name, mining_function
from user_mining_models
where model_name = 'INV_E5_SMALL_0A68DCD'~';
   when 'dimensions' then v_query:=q'~select vector_dimension_count(
  vector_embedding(INV_E5_SMALL_0A68DCD
  using 'query: documento' as data)) as dimensions
from dual~';
   when 'profile_setup' then v_query:=q'~select p.profile_name, p.status,
       dbms_lob.substr(a.attribute_value,256) as embedding_model
from user_cloud_ai_profiles p
left join user_cloud_ai_profile_attributes a
  on a.profile_name = p.profile_name
 and a.attribute_name = 'embedding_model'
where p.profile_name = 'INV_NATIVE_EMBED'~';
   when 'index_setup' then v_query:=q'~select i.index_name, i.status,
       dbms_lob.substr(p.attribute_value,128) as profile_name,
       dbms_lob.substr(d.attribute_value,8) as dimensions
from user_cloud_vector_indexes i
left join user_cloud_vector_index_attributes p
  on p.index_id = i.index_id and p.attribute_name = 'profile_name'
left join user_cloud_vector_index_attributes d
  on d.index_id = i.index_id and d.attribute_name = 'vector_dimension'
where i.index_name = 'INV_NATIVE_RAG_IDX'~';
   when 'index_access' then v_query:=q'~select (select status from user_cloud_pipelines
        where pipeline_name = 'INV_NATIVE_RAG_IDX$VECPIPELINE') as pipeline,
       (select count(*) from user_policies
        where object_name = 'INV_NATIVE_RAG_IDX$VECTAB'
          and policy_name = 'INV_RAG_TURN' and enable = 'YES'
          and pf_owner = 'INV_DATA' and package = 'INV_RAG_SCOPE'
          and function = 'PREDICATE' and policy_type = 'DYNAMIC'
          and sel = 'YES' and del = 'NO' and ins = 'NO'
          and upd = 'NO') as access_policies
from dual~';
   when 'provider' then v_query:=q'~select model_name, min_score, max_hits, passage_chars, overlap_chars
from inv_rag_setting~';
   when 'schedule' then v_query:=q'~select job_name, enabled, state, repeat_interval,
       last_start_date, next_run_date
from user_scheduler_jobs
where job_name = 'INV_INDEX_DOCUMENTS'~';
   when 'queue' then v_query:=q'~select q.attempts, count(*) as pending_pdfs
from inv_index_queue q
join inv_access_files f on f.test_id = q.test_id
where f.source = 'Direct'
group by q.attempts~';
   when 'passages' then v_query:=q'~select count(distinct a.test_id) as visible_pdfs,
       count(s.test_id) as visible_passages,
       count(distinct case when i.direct_mode='segments' and s.test_id is null
                           then a.test_id end) as documents_without_passages
from inv_access_files a join inv_index_inputs i on i.test_id=a.test_id
left join inv_search_source s on s.test_id=a.test_id
where a.source='Direct' and a.processed_at is not null~';
   when 'coverage' then v_query:=q'~select count(*) as visible_passages,
       count(v.content_hash) as indexed_passages,
       count(*) - count(v.content_hash) as missing_vectors
from inv_search_source s
left join inv_active_vector v
  on v.test_id = s.test_id and v.page_no = s.page_no
 and v.fragment_no = s.fragment_no
 and v.content_hash = s.content_hash~';
   when 'tools' then v_query:=q'~select t.tool_name, t.status as tool_status,
       json_value(a.attribute_value,'$.profile_name') as profile_name,
       p.status as profile_status
from user_ai_agent_tools t
left join user_ai_agent_tool_attributes a
  on a.tool_id = t.tool_id and a.attribute_name = 'tool_params'
left join user_cloud_ai_profiles p
  on p.profile_name = json_value(a.attribute_value,'$.profile_name')
where t.tool_name in ('INV_DOCUMENT_SQL','INV_NATIVE_RAG_TOOL')
order by t.tool_name~';
   when 'model' then v_query:=q'~select profile_name, purpose, model_id
from inv_chat_profiles
order by profile_name~';
   when 'sql_views' then v_query:=q'~select view_name
from user_views
where view_name in (
  'INV_AI_DOCUMENTS', 'INV_AI_MONITORING', 'INV_AI_PROPERTIES',
  'INV_AI_TEMPLATES', 'INV_AI_AMOUNTS'
)
order by view_name~';
   when 'embedding_profile' then v_query:=q'~select profile_name, status
from user_cloud_ai_profiles
where profile_name = 'INV_NATIVE_EMBED'~';
   when 'vector_index' then v_query:=q'~select index_name, status
from user_cloud_vector_indexes
where index_name = 'INV_NATIVE_RAG_IDX'~';
   when 'trace' then v_query:=q'~select turn_seq, json_value(answer, '$.route') as route,
       json_value(answer, '$.status') as status,
       json_value(answer, '$.elapsedMs' returning number) as elapsed_ms
from inv_query_turn
where json_value(answer, '$.route') in ('sql', 'sql+graph_rag', 'rag')
order by turn_seq desc
fetch first 10 rows only~';
   else raise_application_error(-20003,'Unknown check.');
  end case;
  execute immediate 'select json_arrayagg(json_object(q.* returning clob) returning clob)
    from ('||v_query||') q where rownum <= 51' into v_rows;
  return nvl(v_rows,to_clob('[]'));
 end;

 -- The dictionary stores JSON arrays and tool parameters as text. Use attribute
 -- timestamps for concurrency checks: SET_ATTRIBUTES leaves the parent date intact.
 function agent_inventory return clob is
  v_rows clob;
  v_all json_array_t:=json_array_t();
  procedure collect(kind varchar2, entity varchar2, col varchar2) is
   v_group json_array_t;
  begin
   -- All three arguments are package constants, never browser input.
   execute immediate 'select json_arrayagg(json_object(
    ''kind'' value :kind, ''name'' value o.'||col||'_name, ''state'' value o.status,
    ''description'' value o.description,
    ''version'' value o.'||col||'_id||''/''||to_char(greatest(o.last_modified,
       nvl((select max(a.last_modified) from user_ai_'||entity||'_attributes a
        where a.'||col||'_id=o.'||col||'_id),o.last_modified)),''YYYYMMDDHH24MISSFF9''),
    ''attrs'' value (select json_objectagg(lower(a.attribute_name) value
      case when lower(a.attribute_name)=''tool_params'' then
        json_object(''profile_name'' value json_value(a.attribute_value,''$.profile_name'') returning clob)
       else a.attribute_value end returning clob)
      from user_ai_'||entity||'_attributes a where a.'||col||'_id=o.'||col||'_id
       and (lower(a.attribute_name) in (''tool_type'',''tool_params'',''profile_name'',''role'',
        ''enable_human_tool'',''process'',''agents'',''tools'',''input'',''instruction'') or
       (lower(a.attribute_name)=''function'' and upper(dbms_lob.substr(a.attribute_value,256)) in
         (''INV_NATIVE_AGENT.QUERY_DATA'',''INV_NATIVE_AGENT.READ_DOCUMENTS'')))) format json
     returning clob) order by o.'||col||'_name returning clob)
    from user_ai_'||entity||'s o where o.oracle_maintained=''N'''
    into v_rows using kind;
   if v_rows is not null then
    v_group:=json_array_t.parse(v_rows);
    for i in 0..v_group.get_size-1 loop v_all.append(v_group.get(i)); end loop;
   end if;
  end;
 begin
  collect('Team','agent_team','agent_team');
  collect('Agent','agent','agent');
  collect('Task','agent_task','task');
  collect('Tool','agent_tool','tool');
  return v_all.to_clob();
 end;

 function profile_inventory return json_array_t is
  payload clob;
  result_ json_array_t;
  p json_object_t;
 begin
  -- Only names, status, model and actual consumers leave the registry.
  execute immediate q'~
   with bindings as (
    select dbms_lob.substr(attribute_value,128) profile_name,'Agent' kind,agent_name name_
     from user_ai_agent_attributes where attribute_name='profile_name'
    union all
    select json_value(attribute_value,'$.profile_name'),'Tool',tool_name
     from user_ai_agent_tool_attributes where attribute_name='tool_params'
   ), consumers as (
    select * from bindings
    union
    select b.profile_name,'Tool',a.tool_name
     from bindings b join user_ai_agent_tool_attributes a on a.attribute_name='function'
     where b.kind='Tool' and
       ((b.name_='INV_DOCUMENT_SQL' and upper(dbms_lob.substr(a.attribute_value,256)) in
         ('INV_NATIVE_AGENT.QUERY_DATA','INV_NATIVE_AGENT.READ_DOCUMENTS'))
        or (b.name_='INV_NATIVE_RAG_TOOL' and upper(dbms_lob.substr(a.attribute_value,256))='INV_NATIVE_AGENT.READ_DOCUMENTS'))
   )
   select json_arrayagg(json_object('name' value p.profile_name,'state' value p.status,
    'purpose' value a.purpose,'baseName' value a.base_name,'model' value a.model_id,
    'version' value p.profile_id||'/'||to_char(p.last_modified,'YYYYMMDDHH24MISSFF9'),
    'consumers' value (select json_arrayagg(c.kind||' · '||c.name_ order by c.kind,c.name_ returning clob)
     from consumers c where c.profile_name=p.profile_name) format json returning clob)
    order by p.profile_name returning clob)
   from user_cloud_ai_profiles p left join inv_framework_profiles a on a.profile_name=p.profile_name
   where p.oracle_maintained='N'~' into payload;
  if payload is null then return json_array_t(); end if;
  result_:=json_array_t.parse(payload);
  for i in 0..result_.get_size-1 loop
   p:=treat(result_.get(i) as json_object_t);
   -- A new consumer invalidates a previously reviewed impact list.
   p.put('version',rawtohex(dbms_crypto.hash(p.to_clob(),dbms_crypto.hash_sh256)));
  end loop;
  return result_;
 end;

 -- Called only after the administrator and the exclusive configuration lock are checked.
 procedure vector_action(step_ varchar2,version_ varchar2) is
  cfg json_object_t:=json_object_t.parse(evidence_info);
  binding json_object_t:=cfg.get_object('nativeIndex');
  state_ varchar2(32):=binding.get_string('status');
  name_ varchar2(128):=binding.get_string('profile');
  idx_ varchar2(128):=binding.get_string('name');
  access_ json_object_t:=cfg.get_object('accessCheck');
 begin
  if version_ is null or binding.get_string('version') is null or version_<>binding.get_string('version') then
   raise_application_error(-20042,'Vector configuration changed. Refresh before retrying.');
  end if;
  if name_ is null or name_<>'INV_NATIVE_EMBED' or nvl(binding.get_number('managed'),0)<>1 then raise value_error; end if;
  if step_='profile' and state_ is null then
   execute immediate 'begin inv_vector_setup(''profile''); end;';
  elsif step_='index' and state_='ENABLED' and binding.get_string('indexStatus') is null then
   execute immediate 'begin inv_vector_setup(''index''); end;';
  elsif step_='enable' and state_='DISABLED' then
   execute immediate 'begin dbms_cloud_ai.enable_profile(:n); end;' using name_;
  elsif step_='disable' and state_='ENABLED' then
   execute immediate 'begin dbms_cloud_ai.disable_profile(:n); end;' using name_;
  elsif step_='disable_index' and binding.get_string('indexStatus')='ENABLED' then
   execute immediate 'begin dbms_cloud_ai.disable_vector_index(:n); end;' using idx_;
  elsif step_='enable_index' and binding.get_string('indexStatus')='DISABLED'
    and state_='ENABLED' and access_.get_string('PIPELINE')='STOPPED'
    and access_.get_number('ACCESS_POLICIES')=1
    and binding.get_string('model')='database:'||cfg.get_string('localModel')
    and binding.get_string('dimensions')='384' then
   execute immediate 'begin dbms_cloud_ai.enable_vector_index(:n); end;' using idx_;
  else
   raise value_error;
  end if;
 end;

 procedure apply_component(p_request clob) is
  req json_object_t;
  src json_object_t;
  attrs json_object_t:=json_object_t();
  inventory json_array_t;
  existing json_object_t;
  kind varchar2(128);
  obj varchar2(32767);
  descr varchar2(512);
  payload clob;
  tool_type varchar2(10);
  tool_state varchar2(16);
  entry_ varchar2(256);
  replacing boolean:=false;
  old_attrs json_object_t;
  params json_object_t;
  pairs json_array_t;
  pair json_object_t;
  assignments json_array_t:=json_array_t();
  assigned json_object_t:=json_object_t();
  seen json_object_t:=json_object_t();
  agent_name varchar2(128);
  task_name varchar2(128);
  uses_count number;
  dep json_object_t;
  inputs json_array_t;
  procedure check_value(ok boolean) is
  begin
   if ok is null or not ok then raise_application_error(-20041,'Invalid component or dependency.'); end if;
  end;
  function compatible(n varchar2,purpose_ varchar2) return boolean is
   matches number;
  begin
   execute immediate 'select count(*) from inv_chat_profiles where profile_name=:n and purpose=:p'
    into matches using n,purpose_;
   return matches=1;
  end;
  procedure save_profile is
   purpose_ varchar2(32):=src.get_string('purpose');
   model_ varchar2(256):=src.get_string('model');
   allowed json_array_t:=json_object_t.parse(inv_query.preferences()).get_array('models');
   supported boolean:=false;
   base_ varchar2(128);
   list_ json_array_t:=profile_inventory;
   current_ json_object_t;
   definition clob;
  begin
   check_value(regexp_like(obj,'^[A-Z][A-Z0-9_$#]{0,127}$','c'));
   if req.has('action') then
    check_value(req.get_string('action') in ('delete','enable','disable') and src.get_size=0 and req.has('version'));
   else
    check_value(src.get_size=2 and purpose_ is not null);
    for i in 0..allowed.get_size-1 loop
     if model_=allowed.get_string(i) then supported:=true; end if;
    end loop;
    check_value(supported);
   end if;
   for i in 0..list_.get_size-1 loop
    current_:=treat(list_.get(i) as json_object_t);
    if current_.get_string('name')=obj then
     if nvl(req.get_string('version'),'-')<>current_.get_string('version') then
      raise_application_error(-20042,'Profile or consumers changed.');
     end if;
     if req.get_string('action') in ('enable','disable') then
      check_value(current_.get_string('purpose') is not null and current_.get_string('baseName') is not null);
      if req.get_string('action')='enable' then
       check_value(current_.get_string('state')='DISABLED');
       execute immediate 'begin dbms_cloud_ai.enable_profile(:n); end;' using obj;
      else
       check_value(current_.get_string('state')='ENABLED');
       execute immediate 'begin dbms_cloud_ai.disable_profile(:n); end;' using obj;
      end if;
      return;
     end if;
     if req.has('action') then
      -- Recheck the live registry under the editor lock, including indirect tool references.
      if current_.get_string('baseName') is null or current_.get_string('baseName')=obj
        or not current_.get('consumers').is_null then
       raise_application_error(-20046,'Profile is protected or in use.');
      end if;
      execute immediate 'begin dbms_cloud_ai.drop_profile(:n); end;' using obj;
      return;
     end if;
     check_value(current_.get_string('state')='ENABLED' and current_.get_string('purpose')=purpose_);
     execute immediate q'~begin dbms_cloud_ai.set_attribute(profile_name=>:n,attribute_name=>'model',attribute_value=>:m); end;~'
      using obj,model_;
     return;
    end if;
   end loop;
   if req.has('version') then raise_application_error(-20042,'Profile no longer registered.'); end if;
   check_value(purpose_ in ('Agent','SQL','RAG'));
   -- Copy the trusted template in the owner session, preserving JSON types.
   execute immediate 'select base_name from inv_chat_profiles where purpose=:p and profile_name=base_name'
    into base_ using purpose_;
   execute immediate q'~select json_objectagg(attribute_name value attribute_value returning clob)
    from user_cloud_ai_profile_attributes where profile_name=:n~' into definition using base_;
   attrs:=json_object_t.parse(definition);
   attrs.put('model',model_);
   for k in (select column_value key_ from table(sys.odcivarchar2list('comments','constraints','enforce_object_list','conversation'))) loop
    if attrs.has(k.key_) then attrs.put(k.key_,attrs.get_string(k.key_)='true'); end if;
   end loop;
   if attrs.has('object_list') then attrs.put('object_list',json_array_t.parse(attrs.get_string('object_list'))); end if;
   attrs.put('temperature',to_number(attrs.get_string('temperature'),'999D999999','NLS_NUMERIC_CHARACTERS=''.,'''));
   attrs.put('max_tokens',to_number(attrs.get_string('max_tokens')));
   execute immediate 'begin dbms_cloud_ai.create_profile(:n,:a); end;' using obj,attrs.to_clob();
  end;
  function find_object(k varchar2,n varchar2) return json_object_t is
   item json_object_t;
  begin
   check_value(regexp_like(n,'^[A-Z][A-Z0-9_$#]{0,127}$','c'));
   for i in 0..inventory.get_size-1 loop
    item:=treat(inventory.get(i) as json_object_t);
    if item.get_string('kind')=k and item.get_string('name')=n then return item; end if;
   end loop;
   return null;
  end;
  function dependency(k varchar2,n varchar2) return json_object_t is
   item json_object_t:=find_object(k,n);
   a json_object_t;
  begin
   check_value(item is not null and item.get_string('state')='ENABLED');
   a:=item.get_object('attrs');
   if k='Tool' and a.has('function') and not a.has('tool_type') then
    return a;
   elsif k='Tool' then
    check_value(a.get_string('tool_type') in ('SQL','RAG'));
    check_value(compatible(json_object_t.parse(a.get_string('tool_params')).get_string('profile_name'),a.get_string('tool_type')));
   elsif k='Agent' then check_value(compatible(a.get_string('profile_name'),'Agent'));
   end if;
   return a;
  end;
  -- Existing teams must still be able to run left to right after a task edit.
  procedure validate_inputs(names json_array_t) is
   item json_object_t;
   members json_array_t;
   entry json_object_t;
   ready json_object_t;
   visited json_object_t:=json_object_t();
   procedure visit(task_ref varchar2) is
    task_def json_object_t;
    predecessors json_array_t;
   begin
    check_value(task_ref<>obj);
    if visited.has(task_ref) then return; end if;
    visited.put(task_ref,true);
    task_def:=dependency('Task',task_ref);
    if task_def.get_string('input') is not null then
     predecessors:=json_array_t.parse(task_def.get_string('input'));
     for i in 0..predecessors.get_size-1 loop visit(predecessors.get_string(i)); end loop;
    end if;
   end;
  begin
   for i in 0..names.get_size-1 loop visit(names.get_string(i)); end loop;
   for i in 0..inventory.get_size-1 loop
    item:=treat(inventory.get(i) as json_object_t);
    if item.get_string('kind')='Team' and item.get_object('attrs').get_string('process')='sequential' then
     members:=json_array_t.parse(item.get_object('attrs').get_string('agents'));
     ready:=json_object_t();
     for j in 0..members.get_size-1 loop
      entry:=treat(members.get(j) as json_object_t);
      if entry.get_string('task')=obj then
       for k in 0..names.get_size-1 loop check_value(ready.has(names.get_string(k))); end loop;
      end if;
      ready.put(entry.get_string('task'),true);
     end loop;
    end if;
   end loop;
  end;
  procedure reference_list(key_name varchar2,k varchar2) is
   raw_list json_array_t:=src.get_array(key_name);
   names json_array_t:=json_array_t();
   d json_object_t;
   n varchar2(128);
  begin
   check_value(raw_list is not null and (key_name='input' or raw_list.get_size>0));
   for i in 0..raw_list.get_size-1 loop
    n:=raw_list.get_string(i);
    if k='Tool' then d:=dependency(k,n); end if;
    names.append(n);
   end loop;
   if k='Task' and names.get_size>0 then validate_inputs(names); end if;
   attrs.put(key_name,names);
  end;
  -- DROP_TOOL and CREATE_TOOL outlive a caller rollback. Task links use the
  -- name, so leave their lists untouched and compensate on creation failure.
  procedure replace_tool is
   snapshot clob;
   backup json_object_t;
   old_params json_object_t;
   old_instruction varchar2(32767);
   description_ varchar2(32767):=existing.get_string('description');
   old_state varchar2(16):=existing.get_string('state');
   created boolean:=false;
   procedure install(definition clob, desired_state varchar2) is
   begin
    execute immediate 'begin dbms_cloud_ai_agent.create_tool(:n,:a,description=>:d); end;'
     using obj,definition,description_;
    created:=true;
    if desired_state='DISABLED' then
     execute immediate 'begin dbms_cloud_ai_agent.disable_tool(:n); end;' using obj;
    end if;
   end;
  begin
   check_value(obj not in ('INV_DOCUMENT_SQL','INV_NATIVE_RAG_TOOL') and old_state in ('ENABLED','DISABLED'));
   -- The UI inventory intentionally omits unknown parameters. Never drop
   -- anything we cannot reconstruct from the original registry definition.
   execute immediate q'~select json_objectagg(lower(attribute_name) value attribute_value returning clob)
    from user_ai_agent_tool_attributes where tool_name=:n and tool_id=:id~'
    into snapshot using obj,to_number(regexp_substr(existing.get_string('version'),'^[0-9]+'));
   check_value(snapshot is not null);
   backup:=json_object_t.parse(snapshot);
   old_instruction:=backup.get_string('instruction');
   check_value(old_instruction is not null);
   if backup.has('function') then
    check_value(backup.get_size=2 and upper(backup.get_string('function')) in
      ('INV_NATIVE_AGENT.QUERY_DATA','INV_NATIVE_AGENT.READ_DOCUMENTS'));
   else
    check_value(backup.get_size=3 and backup.get_string('tool_type') in ('SQL','RAG') and backup.has('tool_params'));
    old_params:=json_object_t.parse(backup.get_string('tool_params'));
    check_value(old_params.get_size=1 and compatible(old_params.get_string('profile_name'),backup.get_string('tool_type')));
    backup.put('tool_params',old_params);
    -- CREATE_TOOL prepends its own native instruction. Restore the exact
    -- text separately, including any previous customizations.
    backup.remove('instruction');
   end if;
   snapshot:=backup.to_clob();
   execute immediate 'begin dbms_cloud_ai_agent.drop_tool(:n); end;' using obj;
   begin
    install(payload,nvl(tool_state,old_state));
   exception when others then
    begin
     if created then
      execute immediate 'begin dbms_cloud_ai_agent.drop_tool(:n); end;' using obj;
     end if;
     install(snapshot,old_state);
     if old_params is not null then
      backup:=json_object_t();
      backup.put('instruction',old_instruction);
      execute immediate 'begin dbms_cloud_ai_agent.set_attributes(:n,''tool'',:a); end;'
       using obj,backup.to_clob();
     end if;
    exception when others then
     raise_application_error(-20044,'Tool recovery failed. Check the registry before retrying.',true);
    end;
    raise_application_error(-20043,'Replacement failed. The previous tool was restored.',true);
   end;
  end;
 begin
  inv_ui.require_permission('ADMIN');
  check_value(dbms_lob.getlength(p_request) between 1 and 32767);
  req:=json_object_t.parse(p_request);
  kind:=req.get_string('kind');
  obj:=req.get_string('name');
  src:=req.get_object('attributes');
  check_value(kind in ('Tool','Task','Agent','Team','Profile','Vector') and src is not null);
  -- A chat holds a compatible ROW SHARE lock while Oracle resolves objects.
  -- No console edit may change a validated binding during that window.
  lock table inv_query_setting in exclusive mode nowait;
  if kind='Vector' then vector_action(req.get_string('action'),req.get_string('version')); return; end if;
  if kind='Profile' then save_profile; return; end if;
  inventory:=json_array_t.parse(agent_inventory);
  existing:=find_object(kind,obj);
  if req.has('version') then
   if existing is null or nvl(req.get_string('version'),'-')<>existing.get_string('version') then
    raise_application_error(-20042,'Component changed. Refresh and reopen it.');
   end if;
   check_value(kind='Tool' or existing.get_string('state')='ENABLED');
   old_attrs:=existing.get_object('attrs');
   if kind='Team' then check_value(existing.get_object('attrs').get_string('process')='sequential');
   elsif kind='Agent' then check_value(compatible(existing.get_object('attrs').get_string('profile_name'),'Agent')); end if;
  else
   if existing is not null then raise_application_error(-20042,'Name already registered. Refresh the tree.'); end if;
   descr:=req.get_string('description');
  end if;
  if req.has('action') then
   check_value(req.get_string('action')='delete' and kind='Tool' and req.has('version')
     and obj not in ('INV_DOCUMENT_SQL','INV_NATIVE_RAG_TOOL'));
   check_value(old_attrs.has('function') or old_attrs.get_string('tool_type') in ('SQL','RAG'));
   execute immediate q'~select count(*) from user_ai_agent_task_attributes a
     cross apply json_table(a.attribute_value,'$[*]' columns (tool varchar2(128) path '$')) j
     where a.attribute_name='tools' and upper(j.tool)=:n~' into uses_count using obj;
   if uses_count<>0 then raise_application_error(-20045,'Remove task references first.'); end if;
   execute immediate 'begin dbms_cloud_ai_agent.drop_tool(:n); end;' using obj;
   return;
  end if;
  case kind
   when 'Tool' then
    tool_type:=src.get_string('tool_type');
    entry_:=src.get_string('function');
    tool_state:=req.get_string('state');
    check_value(tool_state is null or tool_state in ('ENABLED','DISABLED'));
    if existing is not null then
     if old_attrs.has('function') then
      check_value(not old_attrs.has('tool_type'));
      replacing:=entry_ is null;
     else
      check_value(old_attrs.get_string('tool_type') in ('SQL','RAG') and
       compatible(json_object_t.parse(old_attrs.get_string('tool_params')).get_string('profile_name'),old_attrs.get_string('tool_type')));
      replacing:=entry_ is not null or old_attrs.get_string('tool_type')<>tool_type;
     end if;
    end if;
    if entry_ is not null then
     check_value(tool_type is null and entry_ in ('INV_NATIVE_AGENT.QUERY_DATA','INV_NATIVE_AGENT.READ_DOCUMENTS')
       and trim(src.get_string('instruction')) is not null and length2(src.get_string('instruction'))<=3000);
     attrs.put('function',entry_);
     attrs.put('instruction',src.get_string('instruction'));
    else
     check_value(tool_type in ('SQL','RAG') and src.has('tool_params') and
      compatible(src.get_object('tool_params').get_string('profile_name'),tool_type));
     params:=json_object_t();
     params.put('profile_name',src.get_object('tool_params').get_string('profile_name'));
     attrs.put('tool_type',tool_type);
     if existing is null or replacing then
      attrs.put('tool_params',params);
     else
      attrs.put('tool_params',params.to_string());
     end if;
    end if;
   when 'Agent' then
    check_value(compatible(src.get_string('profile_name'),'Agent') and trim(src.get_string('role')) is not null
      and length2(src.get_string('role'))<=3000);
    attrs.put('profile_name',src.get_string('profile_name'));
    attrs.put('role',src.get_string('role'));
   when 'Task' then
    check_value(instr(src.get_string('instruction'),'{query}')>0 and length2(src.get_string('instruction'))<=3000);
    attrs.put('instruction',src.get_string('instruction'));
    reference_list('tools','Tool');
    -- Omitting input in SET_ATTRIBUTES preserves the old links.
    if src.has('input') then reference_list('input','Task');
    elsif existing is not null then attrs.put('input',json_array_t()); end if;
   when 'Team' then
    pairs:=src.get_array('agents');
    check_value(src.get_string('process')='sequential' and pairs.get_size>0);
    for i in 0..pairs.get_size-1 loop
     pair:=treat(pairs.get(i) as json_object_t);
     agent_name:=pair.get_string('name');
     task_name:=pair.get_string('task');
     check_value(not assigned.has(agent_name||':'||task_name));
     assigned.put(agent_name||':'||task_name,true);
     dep:=dependency('Agent',agent_name);
     dep:=dependency('Task',task_name);
     if dep.get_string('input') is not null then
      inputs:=json_array_t.parse(dep.get_string('input'));
      for j in 0..inputs.get_size-1 loop check_value(seen.has(inputs.get_string(j))); end loop;
     end if;
     seen.put(task_name,true);
     pair:=json_object_t();
     pair.put('name',agent_name);
     pair.put('task',task_name);
     assignments.append(pair);
    end loop;
    attrs.put('process','sequential');
    attrs.put('agents',assignments);
  end case;
  if kind in ('Agent','Task') then
   check_value(src.get_boolean('enable_human_tool') is not null);
   attrs.put('enable_human_tool',src.get_boolean('enable_human_tool'));
  end if;
  payload:=attrs.to_clob();
  if replacing then
   replace_tool;
   return;
  elsif existing is not null then
   execute immediate 'begin dbms_cloud_ai_agent.set_attributes(:n,:k,:a); end;'
    using obj,lower(kind),payload;
  else
   case kind
    when 'Tool' then execute immediate 'begin dbms_cloud_ai_agent.create_tool(:n,:a,description=>:d); end;' using obj,payload,descr;
    when 'Task' then execute immediate 'begin dbms_cloud_ai_agent.create_task(:n,:a,description=>:d); end;' using obj,payload,descr;
    when 'Agent' then execute immediate 'begin dbms_cloud_ai_agent.create_agent(:n,:a,description=>:d); end;' using obj,payload,descr;
    when 'Team' then execute immediate 'begin dbms_cloud_ai_agent.create_team(:n,:a,description=>:d); end;' using obj,payload,descr;
   end case;
  end if;
  if tool_state='DISABLED' and (existing is null or existing.get_string('state')<>'DISABLED') then
   execute immediate 'begin dbms_cloud_ai_agent.disable_tool(:n); end;' using obj;
  elsif tool_state='ENABLED' and existing is not null and existing.get_string('state')<>'ENABLED' then
   execute immediate 'begin dbms_cloud_ai_agent.enable_tool(:n); end;' using obj;
  end if;
 end;

 -- Optional Select AI catalog. Never infer an MCP grant from the active chat team.
 function team_access(p_name varchar2) return clob is
  v_team number;
  v_ready varchar2(1);
  v_state clob;
 begin
  inv_ui.require_permission('ADMIN');
  execute immediate 'select t.agent_team_id,
    case when exists (select 1 from inv_chat_teams a where a.agent_team_name=t.agent_team_name)
     then ''Y'' else ''N'' end from user_ai_agent_teams t
    where t.agent_team_name=:team and t.oracle_maintained=''N'''
   into v_team,v_ready using p_name;
  select json_object('teamId' value v_team,'eligible' value v_ready,
    'groupId' value (select to_char(nvl(group_id,0)) from inv_mcp_team_group where agent_team_id=v_team),
    'groups' value coalesce((select json_arrayagg(json_object('id' value to_char(group_id),'name' value group_name)
      order by upper(group_name),group_id returning clob) from inv_group_catalog),to_clob('[]')) format json returning clob)
   into v_state from dual;
  select json_mergepatch(v_state,json_object('version' value rawtohex(dbms_crypto.hash(v_state,dbms_crypto.hash_sh256))) returning clob)
    into v_state from dual;
  return v_state;
 exception when no_data_found then
  raise_application_error(-20041,'Team not found.');
 end;

 procedure share_team(p_request clob) is
  v_team number;
  v_state json_object_t;
  v_req json_object_t;
  v_group number;
  v_lock number;
 begin
  inv_ui.require_permission('ADMIN');
  select id into v_lock from inv_settings where id=1 for update;
  v_req:=json_object_t.parse(p_request);
  v_state:=json_object_t.parse(team_access(v_req.get_string('team')));
  if nvl(v_req.get_string('version'),'-')<>v_state.get_string('version') then
   raise_application_error(-20042,'Sharing changed. Reopen this team.');
  end if;
  v_team:=v_state.get_number('teamId');
  if not v_req.has('groupId') or v_req.has('users') then
   raise_application_error(-20041,'Choose a group or stop sharing.');
  end if;
  if v_req.get('groupId').is_null then
   delete from inv_mcp_team_group where agent_team_id=v_team;
   return;
  end if;
  if v_state.get_string('eligible')<>'Y' or not v_req.get('groupId').is_string
    or not regexp_like(nvl(v_req.get_string('groupId'),'-'),'^(0|[1-9][0-9]{0,37})$','c') then
   raise_application_error(-20041,'Team or group unavailable.');
  end if;
  v_group:=to_number(v_req.get_string('groupId'));
  select group_id into v_group from inv_group_catalog where group_id=v_group;
  merge into inv_mcp_team_group g using dual on (g.agent_team_id=v_team)
  when matched then update set g.group_id=nullif(v_group,0),
   g.administrators=case when v_group=0 then 'Y' else 'N' end,g.grant_id=sys_guid()
   where nvl(g.group_id,0)<>v_group
  when not matched then insert (agent_team_id,group_id,administrators)
   values(v_team,nullif(v_group,0),case when v_group=0 then 'Y' else 'N' end);
 exception when no_data_found then
  raise_application_error(-20041,'Group unavailable.');
 end;

 procedure activate_team(p_name varchar2) is
  n number;
 begin
  inv_ui.require_permission('ADMIN');
  execute immediate 'select count(*) from inv_chat_teams where agent_team_name=:n' into n using p_name;
  if n<>1 then raise_application_error(-20041,'Invalid chat team.'); end if;
  update inv_query_setting set agent_team_name=p_name,updated_at=systimestamp where id=1;
  if sql%rowcount<>1 then raise_application_error(-20041,'Missing chat configuration.'); end if;
 end;

 -- Keep the activity list metadata-only. Match the history scope again on every detail request.
 function agent_turn(p_seq number) return clob is
  v_detail clob;
 begin
  inv_ui.require_permission('ADMIN');
  select json_object('question' value t.question,'result' value t.answer format json returning clob)
    into v_detail
    from inv_native_turns t join inv_query_thread h on h.thread_id=t.thread_id
    join inv_access_actor a on a.username=h.owner_username and a.permission=h.permission and a.access_epoch=h.access_epoch
   where t.turn_seq=p_seq
     and json_value(t.answer,'$.route') in ('sql','sql+graph_rag','rag','team');
  return v_detail;
 exception when no_data_found then return to_clob('{}');
 end;

 function agent_runs(p_before number) return clob is
  v_rows clob;
 begin
  inv_ui.require_permission('ADMIN');
  -- One extra turn tells the panel whether another page is available.
  select json_arrayagg(json_object(
    'TURN_SEQ' value to_char(turn_seq,'TM9'), 'ROUTE' value route,
    'STATUS' value status, 'ELAPSED_MS' value elapsed_ms,
    'CAN_VIEW' value case when exists (
      select 1 from inv_native_turns t join inv_query_thread h on h.thread_id=t.thread_id
        join inv_access_actor a on a.username=h.owner_username and a.permission=h.permission and a.access_epoch=h.access_epoch
       where t.turn_seq=r.turn_seq
    ) then 'Y' else 'N' end)
    order by turn_seq desc returning clob)
  into v_rows
  from (
   select turn_seq, json_value(answer,'$.route') route, json_value(answer,'$.status') status,
          json_value(answer,'$.elapsedMs' returning number) elapsed_ms
   from inv_query_turn
   where (p_before is null or turn_seq < p_before)
     and json_value(answer,'$.route') in ('sql','sql+graph_rag','rag','team')
   order by turn_seq desc
   fetch first 51 rows only
  ) r;
  return nvl(v_rows,to_clob('[]'));
 end;

 function test_team(p_request clob) return clob is
  req json_object_t;
  team_ varchar2(128);
  question_ varchar2(32767);
  consent_ varchar2(1);
  reply clob;
 begin
  inv_ui.require_permission('ADMIN');
  req:=json_object_t.parse(p_request);
  team_:=req.get_string('team');
  question_:=req.get_string('question');
  consent_:=req.get_string('consent');
  if team_ is null or trim(question_) is null or consent_ is null or consent_ not in ('Y','N') then
   raise_application_error(-20057,'Choose a team and enter a question.');
  end if;
  -- Same access, consent and registry checks as chat, without a saved thread.
  execute immediate 'begin :reply:=inv_native_agent.ask(:q,null,:consent,:team); end;'
    using out reply,in question_,in consent_,in team_;
  return reply;
 end;

 function agent_info return clob is
  v_teams clob;
  profiles clob;
  v_result clob;
  v_inventory clob;
  v_tools clob;
  v_runs clob;
 begin
  inv_ui.require_permission('ADMIN');
  execute immediate 'select json_arrayagg(agent_team_name order by agent_team_name returning clob) from inv_chat_teams' into v_teams;
  profiles:=profile_inventory().to_clob();
  v_inventory:=agent_inventory;
  v_tools:=guide_result('tools');
  v_runs:=agent_runs(null);
  select json_object('enabled' value enabled, 'model' value model_id,
    'maxQuestionChars' value max_question_chars,'activeTeam' value agent_team_name,'eligibleTeams' value v_teams format json,
    'inventory' value v_inventory format json, 'profiles' value profiles format json,
    'models' value json_query(inv_query.preferences(),'$.models') format json,
    'functions' value json_array('INV_NATIVE_AGENT.QUERY_DATA','INV_NATIVE_AGENT.READ_DOCUMENTS'),
    'components' value v_tools format json, 'runs' value v_runs format json
    returning clob) into v_result
  from inv_query_setting where id=1;
  return v_result;
 end;

 procedure configure_rag(p_model varchar2,p_score number,p_limit number,p_consent varchar2,
  p_chars number default null,p_overlap number default null) is
 begin
  inv_ui.require_permission('ADMIN');
  execute immediate 'begin inv_document_evidence.configure(:model,:score, :hits,:consent,:chars,:overlap); end;'
    using p_model,p_score,p_limit,p_consent,p_chars,p_overlap;
 end;

 procedure load_local_model is
 begin
  inv_ui.require_permission('ADMIN');
  -- Fixed installer, independent of the browser and optional on Oracle Free.
  execute immediate q'~declare
  model_blob blob;
  uri varchar2(4000);
  existing number;
begin
  if sys_context('USERENV','CURRENT_USER') <> 'INV_DATA' then
    raise_application_error(-20001, 'Use INV_DATA');
  end if;
  select count(*) into existing
  from user_mining_models
  where model_name = 'INV_E5_SMALL_0A68DCD';
  if existing > 0 then return; end if;

  select object_base_url || source_prefix ||
         'models/multilingual_e5_small.onnx'
  into uri from inv_settings where id = 1;

  model_blob := dbms_cloud.get_object(
    credential_name => 'OCI$RESOURCE_PRINCIPAL',
    object_uri => uri);
  if model_blob is null or
     dbms_lob.getlength(model_blob) <> 123021105 or
     dbms_crypto.hash(model_blob,
       dbms_crypto.hash_sh256) <> hextoraw(
       '3edf789dad194922c6131dce3b4435d95' ||
       '41dfa4abfaea5f6a6a6f1d6dbf2bbf2') then
    raise_application_error(-20002, 'Invalid ONNX');
  end if;
  dbms_vector.load_onnx_model(
    model_name => 'INV_E5_SMALL_0A68DCD',
    model_data => model_blob);
end;~';
 end;

 function evidence_info return clob is
  v_result clob;
  data_ json_object_t;
 begin
  inv_ui.require_permission('ADMIN');
  execute immediate q'~
   select json_object('model' value model_name,'score' value min_score,'limit' value max_hits,
    'passageChars' value passage_chars,'overlapChars' value overlap_chars,
    'localModel' value (select model_name from user_mining_models
      where mining_function='EMBEDDING' and model_name='INV_E5_SMALL_0A68DCD'),
    'cloudModel' value 'cohere.embed-v4.0',
    'expectedModel' value 'INV_E5_SMALL_0A68DCD',
    'stageReady' value (select count(distinct privilege) from user_tab_privs_recd
      where table_name='INV_RAG_STAGE' and type='DIRECTORY' and privilege in ('READ','WRITE')),
    'nativeIndex' value (
      select json_object('name' value x.idx,'indexStatus' value i.status,
        'profile' value coalesce(dbms_lob.substr(a.attribute_value,128),x.prof),
        'status' value p.status,'model' value dbms_lob.substr(m.attribute_value,256),
        'managed' value case when i.index_id is null or dbms_lob.substr(a.attribute_value,128)=x.prof then 1 else 0 end,
        'dimensions' value dbms_lob.substr(d.attribute_value,8),
        'version' value p.profile_id||'/'||p.status||'/'||to_char(p.last_modified,'YYYYMMDDHH24MISSFF9')||
          '/'||i.index_id||'/'||i.status||'/'||to_char(i.last_modified,'YYYYMMDDHH24MISSFF9'))
      from (select 'INV_NATIVE_RAG_IDX' idx,'INV_NATIVE_EMBED' prof from dual) x
      left join user_cloud_vector_indexes i on i.index_name=x.idx
      left join user_cloud_vector_index_attributes a on a.index_id=i.index_id and a.attribute_name='profile_name'
      left join user_cloud_vector_index_attributes d on d.index_id=i.index_id and d.attribute_name='vector_dimension'
      left join user_cloud_ai_profiles p on p.profile_name=coalesce(dbms_lob.substr(a.attribute_value,128),x.prof)
      left join user_cloud_ai_profile_attributes m on m.profile_name=p.profile_name and m.attribute_name='embedding_model') format json,
    'pending' value (select count(*) from inv_index_queue where attempts<3),
    'failed' value (select count(*) from inv_index_queue where attempts>=3)
    returning clob) from inv_rag_setting where id=1~' into v_result;
  data_:=json_object_t.parse(v_result);
  data_.put('accessCheck',json_array_t.parse(guide_result('index_access')).get(0));
  if data_.get_string('localModel') is not null then
   begin
    data_.put('inference',json_array_t.parse(guide_result('dimensions')).get(0));
   exception when others then
    -- A broken local model must not prevent inspection or use of the cloud settings.
    data_.put_null('inference');
   end;
  end if;
  return data_.to_clob();
 end;

 function graph_info(p_ref varchar2) return clob is
  v_result clob;
 begin
  inv_ui.require_permission('REVIEW');
  if p_ref is null then
   select documents into v_result from inv_visible_graph;
  else
   execute immediate q'~
    select json_arrayagg(json_object('page' value page_no,'method' value method,'count' value n)
     order by page_no,method returning clob)
    from (select g.page_no,g.method,count(*) n from graph_table(inv_evidence_graph
     match (d is visible_pdf)-[e is contains_fragment]->(f is fragment)
     columns (d.document_ref as ref_id,f.page_no as page_no,f.method as method)) g
     where g.ref_id=:ref group by g.page_no,g.method order by g.page_no fetch first 100 rows only)~'
    into v_result using p_ref;
  end if;
  return coalesce(v_result,to_clob('[]'));
 end;

 function index_pdf(p_id varchar2) return number is
  v_changed number;
 begin
  inv_ui.require_permission('ADMIN');
  execute immediate 'begin inv_document_evidence.index_pdf(:id,:n); end;' using p_id,out v_changed;
  return v_changed;
 end;

 function search(p_query varchar2) return clob is
  v_result clob;
 begin
  inv_ui.require_permission('ADMIN');
  execute immediate 'begin :r:=inv_document_evidence.search(:q); end;' using out v_result,p_query;
  return v_result;
 end;
end;
/
