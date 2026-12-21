create or replace package inv_chat_scope authid definer as
 -- Native RUNSQL cannot read view data before statement validation.
 function readable return number;
 procedure restrict_reads(active boolean) accessible by (package inv_native_agent);
end;
/
create or replace package body inv_chat_scope as
 blocked boolean:=false;
 function readable return number is
 begin return case when blocked then 0 else 1 end; end;
 procedure restrict_reads(active boolean) accessible by (package inv_native_agent) is
 begin blocked:=active; end;
end;
/
create or replace view inv_ai_monitoring as
 select 'Batch' source, b.batch_id execution_number, b.created_at received_at,
        b.template_name, b.version_id template_version_id, b.generation,
        b.state, b.expected_docs document_count
 from inv_v_batches b
 where b.history_hidden_at is null and inv_chat_scope.readable()=1
 union all
 select 'Direct', cast(null as number), d.created_at, d.template_name, d.version_id, 1,
        case when d.state='DONE' and d.needs_review=1 then 'REVIEW' else d.state end, 1
 from inv_v_tests d where d.history_hidden_at is null and inv_chat_scope.readable()=1
/
create or replace view inv_ai_templates as
 select t.version_id template_version_id,t.name template_name,t.version_no,
        json_value(t.definition,'$.fields.size()' returning number) field_count
 from inv_templates t
 where inv_chat_scope.readable()=1
   and exists (select 1 from inv_v_active_templates active where active.version_id=t.version_id)
   and (inv_ui.permitted('ADMIN')=1 or exists (
       select 1 from inv_ai_monitoring m where m.template_name=t.name
   ))
/
create or replace view inv_ai_amounts as
 select m.source, m.received_at, m.template_name, m.template_version_id, m.generation, m.state,
        x.field_key, x.currency_code, x.amount, to_char(d.document_id) invoice_id
 from inv_ai_monitoring m
 join inv_access_files d on d.source='Batch' and d.batch_id=m.execution_number
  and d.version_id=m.template_version_id and d.generation=m.generation
 join inv_run r on r.document_id=d.document_id and r.version_id=d.version_id and r.generation=m.generation
 join inv_result x on x.run_id=r.run_id and x.version_id=r.version_id
 where inv_chat_scope.readable()=1 and m.source='Batch' and x.status='found' and x.amount is not null and x.currency_code is not null
   and x.method<>'genai' and not exists (select 1 from inv_review a where a.result_id=x.result_id)
 union all
 select 'Direct',p.created_at,p.template_name,p.version_id,1,
        case when p.needs_review=1 then 'REVIEW' else 'DONE' end,
        j.field_key,j.currency_code,
        to_number(j.normalized default null on conversion error,'999999999999999999999999999999D99',
                   'NLS_NUMERIC_CHARACTERS=''.,'''),p.test_id
 from inv_v_tests p join inv_processing d on d.test_id=p.test_id
 cross apply json_table(d.result_json,'$[*]' columns (
   field_key varchar2(64) path '$.key', normalized varchar2(2000) path '$.normalized',
   currency_code varchar2(3) path '$.currency', status varchar2(12) path '$.status',
   method varchar2(8) path '$.method')) j
 join inv_execution_fields f on f.test_id=p.test_id and f.field_key=j.field_key
 where inv_chat_scope.readable()=1 and p.state='DONE' and p.history_hidden_at is null and f.data_type='currency'
   and j.status='found' and j.method in ('native','ocr') and regexp_like(j.currency_code,'^[A-Z]{3}$','c')
   and regexp_like(j.normalized,'^-?[0-9]{1,30}(\.[0-9]{1,2})?$','c')
   and not exists (select 1 from inv_direct_review a where a.test_id=p.test_id and a.field_key=j.field_key)
/
comment on table inv_ai_monitoring is 'One visible execution per archive or direct PDF. Counts and status reflect only authorized documents. Hidden history is excluded.'
/
comment on column inv_ai_monitoring.execution_number is 'Internal batch number, null for direct PDFs. Never a source document identifier.'
/
comment on column inv_ai_monitoring.template_version_id is 'Exact template version used. Join INV_AI_TEMPLATES on TEMPLATE_VERSION_ID.'
/
comment on column inv_ai_monitoring.generation is 'Latest batch generation, or 1 for Direct Processing.'
/
comment on table inv_ai_templates is 'One active template version visible to the current user.'
/
comment on table inv_ai_amounts is 'One native or OCR monetary field per authorized document. Batch uses the latest generation. Excludes AI suggestions and reviewed values. Filter by FIELD_KEY and group by CURRENCY_CODE.'
/
create or replace package inv_query authid definer as
 function preferences return varchar2;
 function max_question_chars return number;
 procedure save(p_enabled varchar2,p_instructions varchar2,p_consent varchar2,
                p_max_question_chars varchar2 default null,p_model_id varchar2 default null);
 function ask(p_question varchar2,p_conversation varchar2 default null,p_consent varchar2 default 'N',p_mcp_grant raw default null,p_chat_team_id number default null) return clob;
 function test_prompt(p_question varchar2) return clob;
 function normalize_filters(p_filters varchar2) return varchar2;
 function run_filters(p_filters varchar2) return clob;
end;
/
create or replace package body inv_query as
 c_default_model constant inv_query_setting.model_id%type:='xai.grok-4.7';
 c_alternate_model constant inv_query_setting.model_id%type:='xai.grok-4.3';
 c_profile constant varchar2(30):='INV_QUERY_AGENT';
 c_default_max_chars constant number:=500;

 c_field_sql constant varchar2(12000):=q'~with parameters as (
   select cast(:invoice as varchar2(255 char)) invoice_filter,
          cast(:term as varchar2(120 char)) search_term,
          cast(:field as varchar2(512 char)) field_filter,
          cast(:metadata as number) metadata_only,
          cast(:template as varchar2(100 char)) template_filter,
          cast(:source as varchar2(6 char)) source_filter,
          cast(:currency as varchar2(3 char)) currency_filter,
          cast(:top_invoice as number) top_invoice,
          cast(:start_at as timestamp with time zone) start_at,
          cast(:related_json as varchar2(4000)) related_json,
          cast(:invoice_fields_json as varchar2(1000)) invoice_fields_json,
          cast(:selected_fields_json as varchar2(1000)) selected_fields_json
   from dual
  ), invoice_keys as (
   select field_key from parameters q cross apply json_table(q.invoice_fields_json,'$[*]' columns(field_key varchar2(64) path '$'))
  ), selected_keys as (
   select field_key from parameters q cross apply json_table(q.selected_fields_json,'$[*]' columns(field_key varchar2(512) path '$'))
  ), field_values as (
   select c.source,to_char(x.document_id,'TM9') invoice_id,t.name template_name,x.member_name file_name,
          x.field_key,x.label,x.original_text,x.normalized_text,x.method,c.processed_at,0 field_ordinal,
          x.page_no,null comparison,null json_location,null json_text,null json_kind,null expected_kind,null mapped_path
   from inv_access_files c join inv_templates t on t.version_id=c.version_id
   join inv_v_results x on c.document_id=x.document_id and c.generation=x.generation
   cross join parameters q
   where c.source='Batch' and (q.source_filter is null or q.source_filter='Batch')
     and (q.start_at is null or c.received_at>=q.start_at)
     and (q.template_filter is null or t.name collate binary_ai=q.template_filter)
     and x.status='found'
   union all
   select 'Direct',p.test_id,t.name,p.filename,x.field_key,x.label,
          x.original_text,x.normalized_text,x.method,p.processed_at,0,x.page_no,null,null,null,null,null,null
   from inv_access_files p join inv_templates t on t.version_id=p.version_id
   join inv_v_test_fields x on x.test_id=p.test_id
   cross join parameters q
   where p.source='Direct' and p.processed_at is not null and x.status='found'
     and (q.source_filter is null or q.source_filter='Direct') and (q.start_at is null or p.received_at>=q.start_at)
     and (q.template_filter is null or t.name collate binary_ai=q.template_filter)
   union all
   select 'Direct',m.test_id,t.name,m.filename,m.field_path,'JSON '||m.location_path,
          coalesce(m.field_value,case m.value_type when 'null' then 'null' else '""' end),
          null,'json',m.processed_at,m.ordinal,null,null,m.location_path,null,null,null,null
   from inv_ai_metadata m join inv_templates t on t.version_id=m.version_id
   cross join parameters q
   where q.metadata_only=1 and (q.source_filter is null or q.source_filter='Direct')
     and (q.start_at is null or m.received_at>=q.start_at)
     and (q.template_filter is null or t.name collate binary_ai=q.template_filter)
   union all
   select 'Direct',p.test_id,t.name,p.filename,c.field_key,f.label,c.pdf_value,null,c.method,p.processed_at,
          row_number() over(partition by c.test_id,c.field_key order by c.location_path),
          c.page_no,c.comparison,c.location_path,c.json_value_text,c.value_type,c.expected_type,m.json_path
   from inv_metadata_comparison c join inv_access_files p on p.test_id=c.test_id and p.source='Direct'
   join inv_templates t on t.version_id=p.version_id
   join inv_execution_fields f on f.test_id=p.test_id and f.field_key=c.field_key
   join inv_direct_mapping m on m.test_id=p.test_id and m.field_key=c.field_key
   cross join parameters q
   where (q.metadata_only=2 or (q.metadata_only=3 and c.comparison<>'match'))
     and (q.start_at is null or p.received_at>=q.start_at)
     and (q.template_filter is null or t.name collate binary_ai=q.template_filter)
  ), identifiable as (
   select f.*,
          max(case when comparison is null and method in ('native','ocr') and (
              k.field_key is not null or (q.invoice_fields_json is null and regexp_like(
                regexp_replace(translate(lower(label),'áéíóú','aeiou'),'[^[:alnum:]]+',' '),
                '(^| )(numero|number|nro|no|num|folio|id|identificador) (de (la )?)?(factura|invoice)( |$)|(^| )(factura|invoice) (numero|number|nro|no|num|folio|id)( |$)'))
              ) then trim(coalesce(normalized_text,original_text)) end)
           over(partition by source,invoice_id) invoice_number
   from field_values f cross join parameters q
   left join (select distinct field_key from invoice_keys) k on k.field_key=f.field_key
  ), candidates as (
   select i.* from identifiable i cross join parameters q
   where (comparison is not null or original_text is not null or q.top_invoice=1) and
     ((q.metadata_only in (2,3) and comparison is not null) or
      (q.metadata_only=0 and method in ('native','ocr')) or
      (q.metadata_only=1 and (method='json' or
       (method in ('native','ocr') and q.invoice_filter is not null and
        exists(select 1 from selected_keys sk where sk.field_key=i.field_key)))))
     and (q.invoice_filter is null or invoice_number collate binary_ai=q.invoice_filter
          or file_name collate binary_ai=q.invoice_filter
          or regexp_replace(file_name,'\.pdf$','',1,0,'i') collate binary_ai=q.invoice_filter)
  ), ranked as (
   select i.*,a.currency_code,a.amount,
          dense_rank() over(partition by a.currency_code order by a.amount desc nulls last) amount_rank,
          case when q.top_invoice=1 then row_number() over(partition by a.currency_code
            order by a.amount desc,i.source,i.invoice_number,i.file_name,i.processed_at desc nulls last,
              i.invoice_id,i.field_key) end currency_position,
          case when q.search_term is null or instr(original_text collate binary_ai,q.search_term)>0 then 0
     when exists (select 1 from json_table(q.related_json,'$[*]' columns(term varchar2(120 char) path '$')) related
                  where instr(original_text collate binary_ai,related.term)>0) then 1 end match_rank
   from candidates i cross join parameters q
   left join inv_ai_amounts a on q.top_invoice=1
     and a.source=i.source and a.invoice_id=i.invoice_id and a.field_key=i.field_key
     and (q.currency_filter is null or a.currency_code=q.currency_filter)
   where (q.top_invoice=0 or (a.amount is not null and regexp_like(a.currency_code,'^[A-Z]{3}$','c')))
     and ((q.field_filter is null and q.selected_fields_json is null)
       or (i.method='json' and i.field_key=q.field_filter)
       or (i.comparison is not null and (i.mapped_path=q.field_filter or i.field_key=q.field_filter))
       or i.json_location=q.field_filter
       or (i.method<>'json' and (i.label collate binary_ai=q.field_filter or i.field_key collate binary_ai=q.field_filter))
       or exists (select 1 from selected_keys s where s.field_key=i.field_key or s.field_key=i.mapped_path or s.field_key=i.json_location))
  )
  select r.*,
         case when q.search_term is null then null when match_rank=0 then 'literal' else 'related' end match_type
  from ranked r cross join parameters q
  where match_rank is not null and (q.top_invoice=0 or amount_rank=1)
  order by currency_position,currency_code,match_rank,source,invoice_number,file_name,processed_at desc nulls last,invoice_id,field_key,field_ordinal
  fetch first 51 rows only~';

 function profile_ready return number is
  v_ready number;
 begin
  execute immediate 'select count(*) from user_cloud_ai_profiles where profile_name=:name and status=''ENABLED'''
   into v_ready using c_profile;
  return v_ready;
 exception when others then
  return 0;
 end;

 function preferences return varchar2 is
  v_preferences varchar2(16000);
  v_ready number;
 begin
  inv_ui.require_permission('ADMIN');
  v_ready:=profile_ready();
  select json_object('model' value nvl(s.model_id,c_default_model),
    'models' value json_array(c_default_model,c_alternate_model),
    'enabled' value nvl(s.enabled,'N'),
    'instructions' value s.instructions,'ready' value v_ready,
    'maxQuestionChars' value nvl(s.max_question_chars,c_default_max_chars) returning varchar2(16000))
  into v_preferences from dual left join inv_query_setting s on s.id=1;
  return v_preferences;
 end;

 procedure save(p_enabled varchar2,p_instructions varchar2,p_consent varchar2,
                p_max_question_chars varchar2 default null,p_model_id varchar2 default null) is
  v_max_question_chars number;
 begin
  inv_ui.require_permission('ADMIN');
  if p_enabled is null or p_enabled not in ('N','Y') or length(p_instructions)>2000 then
   raise_application_error(-20048,'Enter up to 2,000 characters and choose a valid activation state.');
  end if;
  if p_enabled='Y' and (nvl(p_consent,'N')<>'Y' or profile_ready()<>1) then
   raise_application_error(-20048,'The Select AI profile and confirmation are required before enabling the agent.');
  end if;
  if p_model_id not in (c_default_model,c_alternate_model) then
   raise_application_error(-20048,'Choose a supported AI Assistant model.');
  end if;
  if p_max_question_chars is not null then
   if regexp_like(p_max_question_chars,'^[0-9]{1,4}$','c') then
    v_max_question_chars:=to_number(p_max_question_chars);
   end if;
   if v_max_question_chars is null or v_max_question_chars not between 1 and 1000 then
    raise_application_error(-20048,'Enter a whole number between 1 and 1,000 for the maximum question length.');
   end if;
  end if;
  -- The diagnostic override is independent of registered agent and tool models.
  merge into inv_query_setting target
   using (select 1 id,p_enabled enabled,p_instructions instructions,
                 v_max_question_chars max_question_chars,p_model_id model_id from dual) incoming on (target.id=incoming.id)
   when matched then update set target.enabled=incoming.enabled,target.instructions=incoming.instructions,
    target.max_question_chars=coalesce(incoming.max_question_chars,target.max_question_chars),
    target.model_id=coalesce(incoming.model_id,target.model_id),target.updated_at=systimestamp
   when not matched then insert(id,enabled,instructions,max_question_chars,model_id)
    values(incoming.id,incoming.enabled,incoming.instructions,
           coalesce(incoming.max_question_chars,c_default_max_chars),coalesce(incoming.model_id,c_default_model));
 end;

 procedure require_session is
 begin
  inv_ui.require_permission('REVIEW');
  if sys_context('APEX$SESSION','APP_SESSION') is null then
   raise_application_error(-20003,'An application session is required.');
  end if;
 end;

 function max_question_chars return number is
  v_limit number;
 begin
  require_session;
  select nvl(s.max_question_chars,c_default_max_chars) into v_limit
  from dual left join inv_query_setting s on s.id=1;
  return v_limit;
 end;

 function normalize_filters(p_filters varchar2) return varchar2 is
  v_object json_object_t;
  v_metric varchar2(100);
  v_dimension varchar2(100);
  v_source varchar2(100);
  v_state varchar2(100);
  v_days number;
  v_field varchar2(100);
  v_template varchar2(100);
  v_currency varchar2(3);
 begin
  if p_filters is null or length(p_filters)>1000 then return null; end if;
  v_object:=json_object_t.parse(p_filters);
  v_object.on_error(1);
  v_metric:=v_object.get_string('metric');
  v_dimension:='none';
  if v_object.has('dimension') then v_dimension:=nvl(v_object.get_string('dimension'),'none'); end if;
  if v_object.has('source') then v_source:=v_object.get_string('source'); end if;
  if v_object.has('state') then v_state:=v_object.get_string('state'); end if;
  if v_object.has('days') then v_days:=v_object.get_number('days'); end if;
  if v_object.has('field') then v_field:=v_object.get_string('field'); end if;
  if v_object.has('template') then v_template:=trim(v_object.get_string('template')); end if;
  if v_object.has('currency') then v_currency:=upper(v_object.get_string('currency')); end if;
  if v_metric is null or v_metric not in ('executions','documents','templates','amounts') or
     v_dimension not in ('none','source','state','template','month') or
     v_source not in ('Batch','Direct') or v_state not in ('QUEUED','RUNNING','DONE','REVIEW','ERROR') or
     (v_days is not null and (v_days<>trunc(v_days) or v_days not between 1 and 3660)) or
     regexp_like(v_template,'[[:cntrl:]]') or
     (v_metric='templates' and (v_source is not null or v_state is not null or v_days is not null or v_dimension<>'none')) or
     (v_metric='amounts' and (v_field is null or not regexp_like(v_field,'^[a-z][a-z0-9_]{0,63}$','c') or
           v_dimension<>'none' or not regexp_like(v_currency,'^[A-Z]{3}$','c'))) or
     (v_metric<>'amounts' and (v_field is not null or v_currency is not null)) then
   return null;
  end if;
  return json_object('metric' value v_metric,'dimension' value v_dimension,'source' value v_source,
   'state' value v_state,'days' value v_days,'field' value v_field,
   'template' value v_template,'currency' value v_currency returning varchar2(500));
 exception when others then
  return null;
 end;

 function execute_filters(p_filters varchar2) return clob is
  v_object json_object_t:=json_object_t.parse(p_filters);
  v_metric varchar2(100);
  v_dimension varchar2(100);
  v_source varchar2(100);
  v_state varchar2(100);
  v_days number;
  v_field varchar2(100);
  v_template varchar2(100);
  v_currency varchar2(3);
  v_start timestamp with time zone;
  v_sql varchar2(2000);
  v_scope varchar2(1000);
  v_rows clob;
  v_reply clob;
 begin
  v_metric:=v_object.get_string('metric');
  v_dimension:=nvl(v_object.get_string('dimension'),'none');
  v_source:=v_object.get_string('source');
  v_state:=v_object.get_string('state');
  v_days:=v_object.get_number('days');
  v_field:=v_object.get_string('field');
  v_template:=v_object.get_string('template');
  v_currency:=v_object.get_string('currency');
  if v_days is not null then v_start:=systimestamp-numtodsinterval(v_days,'DAY'); end if;

  -- The browser receives the same predefined SELECT used inside the JSON wrapper. All filters are binds.
  if v_metric='templates' then
   v_sql:=q'~select template_name, version_no, field_count, template_version_id
from inv_ai_templates
where (:template is null or template_name collate binary_ai = :template)
order by template_name, version_no desc, template_version_id
fetch first 51 rows only~';
   execute immediate q'~select json_arrayagg(json_object('group' value template_name, 'value' value field_count,
    'version' value version_no,'templateId' value template_version_id) order by template_name,version_no returning clob) from (~' || v_sql || ')'
    into v_rows using v_template,v_template;
  elsif v_metric='amounts' then
   v_scope:=q'~from inv_ai_amounts a
where a.field_key = :field and (:start_at is null or a.received_at >= :start_at)
  and (:state is null or a.state = :state)
  and (:source is null or a.source = :source)
  and (:template is null or a.template_name collate binary_ai = :template)
  and (:currency is null or a.currency_code = :currency) and a.amount is not null
~';
   v_sql:='select a.currency_code, sum(a.amount) total '||v_scope||q'~group by a.currency_code
order by a.currency_code
fetch first 51 rows only~';
   execute immediate q'~select json_arrayagg(json_object('group' value currency_code,
    'value' value to_char(total,'TM9','NLS_NUMERIC_CHARACTERS=''.,''')) order by currency_code returning clob) from (~'
    || v_sql || ')' into v_rows using v_field,v_start,v_start,v_state,v_state,
      v_source,v_source,v_template,v_template,v_currency,v_currency;
  else
   v_scope:=q'~  where (:source is null or m.source = :source) and (:state is null or m.state = :state)
    and (:start_at is null or m.received_at >= :start_at)
    and (:template is null or m.template_name collate binary_ai = :template)
~';
   v_sql:='select '||case when v_dimension='none' and v_template is null then '''Total'' bucket' else 'bucket' end||
    q'~, case :metric when 'executions' then count(*) else nvl(sum(document_count),0) end total
from (
  select case :dimension when 'source' then m.source when 'state' then m.state
    when 'template' then m.template_name when 'month' then to_char(sys_extract_utc(m.received_at),'YYYY-MM')
    else 'Total' end bucket, m.document_count
  from inv_ai_monitoring m
~'||v_scope||q'~)
~'||case when v_dimension<>'none' or v_template is not null then 'group by bucket' end||q'~
order by bucket
fetch first 51 rows only~';
   execute immediate q'~select json_arrayagg(json_object('group' value bucket, 'value' value total)
    order by bucket returning clob) from (~' || v_sql || ')'
    into v_rows using v_metric,v_dimension,v_source,v_source,v_state,v_state,v_start,v_start,v_template,v_template;
  end if;

  select json_object('status' value 'ok','filters' value p_filters format json,
   'rows' value coalesce(v_rows,to_clob('[]')) format json,
   'sql' value v_sql returning clob) into v_reply from dual;
  return v_reply;
 end;

 function search_fields(p_search json_object_t) return clob is
  v_invoice varchar2(32767);
  v_term varchar2(32767);
  v_field varchar2(32767);
  v_template varchar2(32767);
  v_source varchar2(32767);
  v_currency varchar2(32767);
  v_top_invoice number;
  v_is_json number:=case when p_search.get_string('metric')='metadata' then 1 else 0 end;
  v_compare varchar2(32767):=p_search.get_string('comparison');
  v_days number;
  v_start timestamp with time zone;
  v_terms json_array_t:=json_array_t();
  v_related json_element_t;
  v_candidates json_array_t;
  v_candidate varchar2(32767);
  v_terms_json varchar2(4000);
  v_invoice_fields json_array_t;
  v_selected_fields json_array_t;
  v_invoice_fields_json varchar2(1000);
  v_selected_fields_json varchar2(1000);
  v_reply clob;
 begin
  v_invoice:=trim(p_search.get_string('invoice'));
  v_term:=trim(p_search.get_string('term'));
  v_field:=trim(p_search.get_string('field'));
  v_template:=trim(p_search.get_string('template'));
  v_source:=p_search.get_string('source');
  v_currency:=upper(trim(p_search.get_string('currency')));
  v_top_invoice:=case when p_search.get_string('metric')='top_invoice' then 1 else 0 end;
  v_days:=p_search.get_number('days');
  v_invoice_fields:=p_search.get_array('invoice_fields');
  v_selected_fields:=p_search.get_array('fields');
  if v_compare is not null then
   if v_is_json=0 or v_compare not in ('all','differences') or v_term is not null then
    return to_clob('{"status":"unclear"}');
   end if;
   v_is_json:=case v_compare when 'all' then 2 else 3 end;
  end if;
  if (v_is_json>0 and (v_currency is not null or v_source='Batch' or
         (v_compare is null and v_invoice is null and v_term is null and v_field is null and
           (v_selected_fields is null or v_selected_fields.get_size=0)))) or
     (v_is_json=0 and v_top_invoice=0 and (v_currency is not null or
       (v_invoice is null and v_term is null and (v_template is null or v_field is null or v_selected_fields is not null)))) or
     (v_top_invoice=1 and (v_invoice is not null or v_term is not null or
       (v_field is null and (v_selected_fields is null or v_selected_fields.get_size()=0)) or
       not regexp_like(v_currency,'^[A-Z]{3}$','c'))) or
     length(v_invoice)>255 or not regexp_like(v_invoice,'[[:alnum:]]') or
     length(v_term)>120 or not regexp_like(v_term,'[[:alnum:]]') or
     lengthb(v_field)>512 or (v_is_json=0 and length(v_field)>100) or length(v_template)>100 or v_source not in ('Batch','Direct') or
     (v_invoice_fields is not null and v_invoice_fields.get_size()>8) or
     (v_selected_fields is not null and v_selected_fields.get_size()>8) or
     (v_days is not null and (v_days<>trunc(v_days) or v_days not between 1 and 3660)) then
   return to_clob('{"status":"unclear"}');
  end if;
  if v_days is not null then v_start:=systimestamp-numtodsinterval(v_days,'DAY'); end if;
  if p_search.has('related') then
   v_related:=p_search.get('related');
   if v_related.is_array() then
    v_candidates:=treat(v_related as json_array_t);
    for i in 0..least(v_candidates.get_size(),4)-1 loop
     if v_candidates.get(i).is_string() then
      v_candidate:=trim(v_candidates.get_string(i));
      if length(v_candidate) between 3 and 120 and regexp_like(v_candidate,'[[:alnum:]]') then
       v_terms.append(v_candidate);
      end if;
     end if;
    end loop;
   elsif not v_related.is_null() then
    return to_clob('{"status":"unclear"}');
   end if;
  end if;
  v_terms_json:=v_terms.to_string();
  if v_invoice_fields is not null then v_invoice_fields_json:=v_invoice_fields.to_string(); end if;
  if v_selected_fields is not null then v_selected_fields_json:=v_selected_fields.to_string(); end if;

  execute immediate q'~select json_object('status' value 'field_matches',
         'rows' value coalesce(json_arrayagg(json_object(
             'document' value source||':'||invoice_id,'invoiceNumber' value invoice_number,'filename' value file_name,'template' value template_name,
             'source' value source,'processedAt' value processed_at,'field' value label,'text' value original_text,
             'currency' value currency_code,'amount' value to_char(amount,'TM9','NLS_NUMERIC_CHARACTERS=''.,'''),
             'match' value match_type,'origin' value method,'page' value page_no,
             'comparison' value comparison,'jsonPath' value json_location,'jsonValue' value json_text,
             'valueType' value json_kind,'expectedType' value expected_kind returning clob)
             order by currency_position,currency_code,match_rank,source,invoice_number,file_name,processed_at desc nulls last,invoice_id,field_key,field_ordinal
             returning clob), to_clob('[]'))
             format json returning clob)
   from (~' || c_field_sql || ')'
   into v_reply using v_invoice,v_term,v_field,v_is_json,v_template,v_source,v_currency,v_top_invoice,
                      v_start,v_terms_json,v_invoice_fields_json,v_selected_fields_json;
  return v_reply;
 exception when value_error then
  return to_clob('{"status":"unclear"}');
 end;

 function run_filters(p_filters varchar2) return clob is
  v_filters inv_dashboard_tile.filters%type;
 begin
  require_session;
  if json_value(p_filters,'$.metric') in ('field_search','metadata','top_invoice') then
   return search_fields(json_object_t.parse(p_filters));
  end if;
  v_filters:=normalize_filters(p_filters);
  if v_filters is null then return to_clob('{"status":"unclear"}'); end if;
  return execute_filters(v_filters);
 end;

 function question_settings(p_question varchar2) return inv_query_setting%rowtype is
  v_setting inv_query_setting%rowtype;
 begin
  if p_question is null or not regexp_like(p_question,'[^[:space:]]') then
   raise_application_error(-20048,'Enter a question.');
  end if;
  select * into v_setting from inv_query_setting where id=1;
  -- HTML maxlength counts UTF-16 code units, including both halves of a surrogate pair.
  if length2(p_question)>v_setting.max_question_chars then
   raise_application_error(-20057,'The question exceeds the maximum length of '||v_setting.max_question_chars||' characters.');
  end if;
  return v_setting;
 exception when no_data_found then
  v_setting.enabled:='N';
  return v_setting;
 end;

 function generate_chat(p_prompt clob,p_model varchar2) return clob is
  v_attributes clob;
  v_generated clob;
 begin
  select json_object('model' value p_model returning clob) into v_attributes from dual;
  execute immediate q'~begin :result := dbms_cloud_ai.generate(
    prompt=>:prompt,profile_name=>:profile,action=>'chat',attributes=>:attributes); end;~'
   using out v_generated,in p_prompt,in c_profile,in v_attributes;
  return v_generated;
 end;

 function test_prompt(p_question varchar2) return clob is
  v_setting inv_query_setting%rowtype;
 begin
  inv_ui.require_permission('ADMIN');
  v_setting:=question_settings(p_question);
  if v_setting.enabled<>'Y' or profile_ready()<>1 then
   raise_application_error(-20048,'Enable Select AI and check the profile before running a prompt.');
  end if;
  return generate_chat(to_clob(p_question),v_setting.model_id);
 end;

 function ask(p_question varchar2,p_conversation varchar2 default null,p_consent varchar2 default 'N',p_mcp_grant raw default null,p_chat_team_id number default null) return clob is
  v_setting inv_query_setting%rowtype;
  v_reply clob;
 begin
  require_session;
  if p_conversation is not null and not regexp_like(p_conversation,'^[0-9A-F]{32}$','c') then
   raise_application_error(-20048,'Invalid conversation identifier.');
  end if;
  v_setting:=question_settings(p_question);
  if v_setting.enabled<>'Y' then
   return to_clob('{"status":"unavailable"}');
  end if;
  -- The base application can be installed before the Select AI modules.
  execute immediate 'begin :reply:=inv_native_agent.ask(:q,:thread,:consent,null,:grant_id,:chat_team); end;'
    using out v_reply,in p_question,in p_conversation,in p_consent,in p_mcp_grant,in p_chat_team_id;
  return v_reply;
 exception when others then
  if sqlcode in (-6550,-4063,-6508) then return to_clob('{"status":"unavailable"}'); end if;
  raise;
 end;
end;
/
create or replace package inv_dashboards authid definer as
 function list_dashboards return clob;
 function read_dashboard(p_id number) return clob;
 function create_dashboard(p_name varchar2) return clob;
 procedure rename_dashboard(p_id number,p_name varchar2);
 procedure delete_dashboard(p_id number);
 function pin_tile(p_dashboard_id number,p_title varchar2,p_presentation varchar2,p_result clob,
                   p_result_permission varchar2) return clob;
 procedure rename_tile(p_dashboard_id number,p_tile_id number,p_title varchar2);
 procedure refresh_tile(p_dashboard_id number,p_tile_id number);
 procedure layout_tile(p_dashboard_id number,p_tile_id number,p_before_tile_id number,p_column_span number,p_row_span number,
                       p_grid_column number default null,p_grid_row number default null);
 procedure remove_tile(p_dashboard_id number,p_tile_id number);
end;
/
create or replace package body inv_dashboards as
 function actor(p_lock boolean default false) return varchar2 is
  v_actor inv_operator.username%type:=upper(sys_context('APEX$SESSION','APP_USER'));
 begin
  inv_ui.require_permission('REVIEW');
  if sys_context('APEX$SESSION','APP_SESSION') is null then
   raise_application_error(-20003,'An application session is required.');
  end if;
  if p_lock then
   -- Serialize dashboard writes for this owner and hold the registered role through the mutation.
   select username into v_actor from inv_operator where username=v_actor and active='Y' for update;
  end if;
  return v_actor;
 exception when no_data_found then
  raise_application_error(-20003,'You do not have permission to perform this action.');
 end;

 procedure require_dashboard(p_id number,p_actor varchar2) is
  v_id inv_dashboard.dashboard_id%type;
 begin
  select dashboard_id into v_id from inv_dashboard where dashboard_id=p_id and owner_username=p_actor;
 exception when no_data_found then
  raise_application_error(-20051,'Dashboard not found.');
 end;

 procedure snapshot_data(p_result clob,p_rows out clob,p_query_sql out varchar2) is
  v_status varchar2(20);
  v_rows_type varchar2(10);
  v_row_count number;
 begin
  if p_result is null or dbms_lob.getlength(p_result)>65536 then
   raise_application_error(-20052,'Select a completed assistant result.');
  end if;
  select json_value(p_result,'$.status' returning varchar2(20)),
         json_value(p_result,'$.rows.type()' returning varchar2(10)),
         json_value(p_result,'$.rows.size()' returning number),
         json_query(p_result,'$.rows' returning clob),
         json_value(p_result,'$.sql' returning varchar2(2000))
    into v_status,v_rows_type,v_row_count,p_rows,p_query_sql from dual;
  if nvl(v_status,'missing') not in ('ok','field_matches') or nvl(v_rows_type,'missing')<>'array' or
     nvl(v_row_count,52)>51 or p_rows is null or (v_status='ok' and p_query_sql is null) then
   raise_application_error(-20052,'Select a completed assistant result.');
  end if;
 end;

 function list_dashboards return clob is
  v_actor inv_operator.username%type:=actor();
  v_result clob;
 begin
  select json_object('dashboards' value coalesce(json_arrayagg(
   json_object('id' value dashboard_id,'name' value name) order by upper(name),dashboard_id returning clob),
   to_clob('[]')) format json returning clob) into v_result
  from inv_dashboard where owner_username=v_actor;
  return v_result;
 end;

 function read_dashboard(p_id number) return clob is
  v_actor inv_operator.username%type:=actor();
  v_result clob;
 begin
  select json_object('id' value d.dashboard_id,'name' value d.name,'tiles' value coalesce((
   select json_arrayagg(json_object('id' value t.tile_id,'title' value t.title,'presentation' value t.presentation,
       'columnSpan' value t.column_span,'rowSpan' value t.row_span,'gridColumn' value t.grid_column,'gridRow' value t.grid_row,
       'refreshedAt' value s.refreshed_at,
       'result' value case when s.tile_id is not null then json_object('status' value case
        when json_value(t.filters,'$.metric') in ('field_search','metadata','top_invoice','field_snapshot') then 'field_matches'
        else 'ok' end,
        'filters' value t.filters format json,'rows' value s.result_rows format json,
        'sql' value s.query_sql returning clob) end format json returning clob)
        order by t.display_order nulls last,t.tile_id returning clob)
   from inv_dashboard_tile t left join inv_dashboard_tile_snapshot s on s.tile_id=t.tile_id
     and s.access_epoch=o.access_epoch
     and (s.permission='REVIEW' or o.permission='ADMIN')
   where t.dashboard_id=d.dashboard_id and (t.captured_permission='REVIEW' or o.permission='ADMIN')
  ),to_clob('[]')) format json returning clob) into v_result
  from inv_dashboard d join inv_operator o on o.username=d.owner_username and o.active='Y'
  where d.dashboard_id=p_id and d.owner_username=v_actor;
  return v_result;
 exception when no_data_found then
  raise_application_error(-20051,'Dashboard not found.');
 end;

 function dashboard_name(p_name varchar2) return varchar2 is
  v_name varchar2(32767):=trim(p_name);
 begin
  if v_name is null or length(v_name)>100 or regexp_like(v_name,'[[:cntrl:]]') then
   raise_application_error(-20052,'Enter a dashboard name between 1 and 100 characters.');
  end if;
  return v_name;
 end;

 function create_dashboard(p_name varchar2) return clob is
  v_actor inv_operator.username%type:=actor(true);
  v_name inv_dashboard.name%type:=dashboard_name(p_name);
  v_id inv_dashboard.dashboard_id%type;
  v_count number;
  v_result clob;
 begin
  select count(*) into v_count from inv_dashboard where owner_username=v_actor;
  if v_count>=50 then raise_application_error(-20053,'You can save up to 50 dashboards.'); end if;
  insert into inv_dashboard(owner_username,name) values(v_actor,v_name) returning dashboard_id into v_id;
  select json_object('id' value v_id,'name' value v_name returning clob) into v_result from dual;
  return v_result;
 exception when dup_val_on_index then
  raise_application_error(-20054,'A dashboard with this name already exists.');
 end;

 procedure rename_dashboard(p_id number,p_name varchar2) is
  v_actor inv_operator.username%type:=actor(true);
  v_name inv_dashboard.name%type;
 begin
  require_dashboard(p_id,v_actor);
  v_name:=dashboard_name(p_name);
  update inv_dashboard set name=v_name,updated_at=systimestamp where dashboard_id=p_id and owner_username=v_actor;
 exception when dup_val_on_index then
  raise_application_error(-20054,'A dashboard with this name already exists.');
 end;

 procedure delete_dashboard(p_id number) is
  v_actor inv_operator.username%type:=actor(true);
  v_admin_tiles number;
 begin
  require_dashboard(p_id,v_actor);
  if inv_ui.permitted('ADMIN')=0 then
   select count(*) into v_admin_tiles from inv_dashboard_tile
    where dashboard_id=p_id and captured_permission='ADMIN';
   if v_admin_tiles>0 then
    raise_application_error(-20056,'Administrator permission is required to delete this dashboard.');
   end if;
  end if;
  delete from inv_dashboard where dashboard_id=p_id and owner_username=v_actor;
 end;

 function pin_tile(p_dashboard_id number,p_title varchar2,p_presentation varchar2,p_result clob,
                   p_result_permission varchar2) return clob is
  v_actor inv_operator.username%type:=actor(true);
  v_title varchar2(32767):=trim(p_title);
  v_permission inv_operator.permission%type;
  v_id inv_dashboard_tile.tile_id%type;
  v_count number;
  v_filters inv_dashboard_tile.filters%type;
  v_rows inv_dashboard_tile_snapshot.result_rows%type;
  v_query_sql inv_dashboard_tile_snapshot.query_sql%type;
  v_result clob;
 begin
  require_dashboard(p_dashboard_id,v_actor);
  select permission into v_permission from inv_operator where username=v_actor;
  if p_result_permission is null or p_result_permission<>v_permission then
   raise_application_error(-20003,'You do not have permission to save this result.');
  end if;
  if v_title is null or length(v_title)>100 or regexp_like(v_title,'[[:cntrl:]]') or
     p_presentation is null or p_presentation not in ('bar','pie','table','total') then
   raise_application_error(-20052,'Enter a tile title up to 100 characters and choose a supported display.');
  end if;
  snapshot_data(p_result,v_rows,v_query_sql);
  select json_query(p_result,'$.filters' returning varchar2(500)) into v_filters from dual;
  if json_value(p_result,'$.status')='field_matches' then
   if p_presentation<>'table' or not json_exists(v_rows,'$[0]') then
    raise_application_error(-20052,'Select a completed table with results.');
   end if;
   if nvl(json_value(v_filters,'$.metric'),'missing') not in ('field_search','metadata','top_invoice') then
    v_filters:='{"metric":"field_snapshot"}';
   end if;
  elsif json_value(v_filters,'$.metric')='sql_snapshot' then
   if not json_exists(v_rows,'$[0]') or json_exists(v_rows,'$[50]') then
    raise_application_error(-20052,'Choose a result with 1 to 50 rows.');
   end if;
   v_filters:='{"metric":"sql_snapshot"}';
  else
   v_filters:=inv_query.normalize_filters(v_filters);
  end if;
  if v_filters is null then
   raise_application_error(-20052,'Select a completed assistant result.');
  end if;
  select count(*) into v_count from inv_dashboard_tile where dashboard_id=p_dashboard_id;
  if v_count>=20 then raise_application_error(-20053,'You can save up to 20 tiles per dashboard.'); end if;
  insert into inv_dashboard_tile(dashboard_id,title,presentation,captured_permission,filters)
   values(p_dashboard_id,v_title,p_presentation,p_result_permission,v_filters) returning tile_id into v_id;
  insert into inv_dashboard_tile_snapshot(tile_id,permission,result_rows,query_sql,access_epoch)
   values(v_id,p_result_permission,v_rows,v_query_sql,inv_access.current_epoch());
  update inv_dashboard set updated_at=systimestamp where dashboard_id=p_dashboard_id;
  select json_object('id' value v_id returning clob) into v_result from dual;
  return v_result;
 end;

 procedure rename_tile(p_dashboard_id number,p_tile_id number,p_title varchar2) is
  v_actor inv_operator.username%type:=actor(true);
  v_title varchar2(32767):=trim(p_title);
 begin
  require_dashboard(p_dashboard_id,v_actor);
  if v_title is null or length(v_title)>100 or regexp_like(v_title,'[[:cntrl:]]') then
   raise_application_error(-20052,'Enter a visualization title between 1 and 100 characters.');
  end if;
  update inv_dashboard_tile set title=v_title where dashboard_id=p_dashboard_id and tile_id=p_tile_id
   and (captured_permission='REVIEW' or inv_ui.permitted('ADMIN')=1);
  if sql%rowcount=0 then
   raise_application_error(-20055,'Visualization not found.');
  end if;
  update inv_dashboard set updated_at=systimestamp where dashboard_id=p_dashboard_id;
 end;

 procedure refresh_tile(p_dashboard_id number,p_tile_id number) is
  v_actor inv_operator.username%type:=actor(true);
  v_permission inv_operator.permission%type;
  v_filters inv_dashboard_tile.filters%type;
  v_rows inv_dashboard_tile_snapshot.result_rows%type;
  v_query_sql inv_dashboard_tile_snapshot.query_sql%type;
 begin
  require_dashboard(p_dashboard_id,v_actor);
  select permission into v_permission from inv_operator where username=v_actor;
  select filters into v_filters from inv_dashboard_tile where dashboard_id=p_dashboard_id and tile_id=p_tile_id
   and (captured_permission='REVIEW' or v_permission='ADMIN');
  if json_value(v_filters,'$.metric') in ('field_snapshot','sql_snapshot') then return; end if;
  snapshot_data(inv_query.run_filters(v_filters),v_rows,v_query_sql);
  merge into inv_dashboard_tile_snapshot s using dual on (s.tile_id=p_tile_id)
   when matched then update set s.permission=v_permission,s.result_rows=v_rows,s.query_sql=v_query_sql,s.access_epoch=inv_access.current_epoch(),
                                s.refreshed_at=systimestamp
   when not matched then insert(tile_id,permission,result_rows,query_sql,access_epoch)
    values(p_tile_id,v_permission,v_rows,v_query_sql,inv_access.current_epoch());
  update inv_dashboard set updated_at=systimestamp where dashboard_id=p_dashboard_id;
 exception when no_data_found then
  raise_application_error(-20055,'Visualization not found.');
 end;

 procedure layout_tile(p_dashboard_id number,p_tile_id number,p_before_tile_id number,p_column_span number,p_row_span number,
                       p_grid_column number default null,p_grid_row number default null) is
  v_actor inv_operator.username%type:=actor(true);
  v_admin number:=inv_ui.permitted('ADMIN');
  v_count number;
 begin
  require_dashboard(p_dashboard_id,v_actor);
  if p_before_tile_id=p_tile_id or nvl(p_column_span,0) not in (1,2) or nvl(p_row_span,0) not in (1,2) or
     (p_grid_column is null and p_grid_row is not null) or (p_grid_column is not null and p_grid_row is null) or
     p_grid_column not between 1 and 3 or p_grid_column<>trunc(p_grid_column) or
     p_grid_row not between 1 and 40 or p_grid_row<>trunc(p_grid_row) then
   raise_application_error(-20052,'Choose a valid position and size for the visualization.');
  end if;
  select count(*) into v_count from inv_dashboard_tile
   where dashboard_id=p_dashboard_id and tile_id in (p_tile_id,p_before_tile_id)
    and (captured_permission='REVIEW' or v_admin=1);
  if v_count<>case when p_before_tile_id is null then 1 else 2 end then
   raise_application_error(-20055,'Visualization not found.');
  end if;

  merge into inv_dashboard_tile target
  using (
   with previous_layout as (
    select tile_id,row_number() over(order by display_order nulls last,tile_id) previous_position
    from inv_dashboard_tile where dashboard_id=p_dashboard_id
   ), destination as (
    select coalesce(max(case when tile_id=p_before_tile_id then previous_position end),count(*)+1) before_position
    from previous_layout
   )
   select tile_id,row_number() over(order by case when tile_id=p_tile_id then before_position-.5
                                                else previous_position end) new_position
   from previous_layout cross join destination
  ) sorted on (target.tile_id=sorted.tile_id)
  when matched then update set target.display_order=sorted.new_position,
   target.column_span=case when target.tile_id=p_tile_id then p_column_span else target.column_span end,
   target.row_span=case when target.tile_id=p_tile_id then p_row_span else target.row_span end,
   target.grid_column=case when target.tile_id=p_tile_id then p_grid_column else target.grid_column end,
   target.grid_row=case when target.tile_id=p_tile_id then p_grid_row else target.grid_row end;
  update inv_dashboard set updated_at=systimestamp where dashboard_id=p_dashboard_id;
 end;

 procedure remove_tile(p_dashboard_id number,p_tile_id number) is
  v_actor inv_operator.username%type:=actor(true);
 begin
  require_dashboard(p_dashboard_id,v_actor);
  delete from inv_dashboard_tile where dashboard_id=p_dashboard_id and tile_id=p_tile_id
   and (captured_permission='REVIEW' or inv_ui.permitted('ADMIN')=1);
  if sql%rowcount=0 then
   raise_application_error(-20055,'Visualization not found.');
  end if;
  update inv_dashboard set updated_at=systimestamp where dashboard_id=p_dashboard_id;
 end;
end;
/
