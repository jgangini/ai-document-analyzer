create or replace package inv_catalog authid definer as
 function definition_hash(p_definition clob) return varchar2;
 function default_prefix return varchar2;
 function current_id return number;
 function execution_definition(p_definition clob,p_prompt varchar2) return clob;
 procedure save_template(p_definition clob,p_id out number);
 procedure save_template(p_definition clob,p_id out number,p_previous_id number,p_expected_hash varchar2 default null);
 procedure ensure_prefix(p_version_id number);
end;
/
create or replace package body inv_catalog as
 function definition_hash(p_definition clob) return varchar2 is
 begin
  return rawtohex(dbms_crypto.hash(p_definition,dbms_crypto.hash_sh256));
 end;
 function execution_definition(p_definition clob,p_prompt varchar2) return clob is
  v_definition json_object_t:=json_object_t.parse(p_definition);
  fields json_array_t:=v_definition.get_array('fields');
  field json_object_t;
 begin
  -- Publication policy stays in the database, outside the extraction contract.
  if fields is not null then
   for i in reverse 0..fields.get_size-1 loop
    field:=treat(fields.get(i) as json_object_t);
    if field.get_string('field_source')='metadata' then
     fields.remove(i);
     continue;
    end if;
    if field.has('field_source') then field.remove('field_source'); end if;
    if field.has('json_path') then field.remove('json_path'); end if;
    if field.has('json_type') then field.remove('json_type'); end if;
   end loop;
  end if;
  if p_prompt is null then v_definition.put_null('docvlm_prompt');
  else v_definition.put('docvlm_prompt',p_prompt); end if;
  return v_definition.to_clob();
 end;
 function default_prefix return varchar2 is v_prefix inv_route.prefix%type;
 begin
  select min(r.prefix) keep(dense_rank first order by
         case when r.prefix=s.source_prefix||'billing/' then 0 else 1 end)
   into v_prefix from inv_route r cross join inv_settings s
   where s.id=1 and r.prefix<>s.source_prefix and substr(r.prefix,1,length(s.source_prefix))=s.source_prefix;
  return v_prefix;
 end;
 procedure ensure_prefix(p_version_id number) is
  v_base inv_settings.object_base_url%type; v_prefix inv_route.prefix%type; v_url varchar2(4000);
 begin
  select s.object_base_url,r.prefix into v_base,v_prefix from inv_settings s cross join inv_route r
   where s.id=1 and r.version_id=p_version_id and r.prefix<>s.source_prefix
     and substr(r.prefix,1,length(s.source_prefix))=s.source_prefix;
  if v_base is null then raise_application_error(-20022,'The source bucket has not been configured.'); end if;
  v_url:=v_base||replace(utl_url.escape(v_prefix,true,'AL32UTF8'),'%2F','/');
  execute immediate q'~declare r dbms_cloud_types.resp; code number; uri varchar2(4000):=:url; begin
    begin
      r:=dbms_cloud.send_request(credential_name=>'OCI$RESOURCE_PRINCIPAL',uri=>uri,method=>'PUT',
        headers=>'{"Content-Type":"application/x-directory","If-None-Match":"*"}',body=>empty_blob());
      code:=dbms_cloud.get_response_status_code(r);
    exception when others then
      if sqlcode=-20412 then code:=412;
      elsif sqlcode=-20404 then code:=404;
      else raise;
      end if;
    end;
    if code=404 then
      r:=dbms_cloud.send_request(credential_name=>'OCI$RESOURCE_PRINCIPAL',uri=>uri,method=>'HEAD');
      code:=dbms_cloud.get_response_status_code(r);
    end if;
    if code not in (200,201,412) then raise_application_error(-20022,'Could not create the template folder.'); end if;
   end;~' using v_url;
 end;
 function current_id return number is
  v_id number; v_prefix inv_route.prefix%type:=default_prefix();
 begin
  select max(version_id) into v_id from inv_route where prefix=v_prefix;
  return v_id;
 end;
 procedure validate_mapping(field in out json_object_t) is
  path_ varchar2(32767):=field.get_string('json_path');
  kind_ varchar2(32767):=coalesce(field.get_string('json_type'),'any');
  token_ varchar2(512);
  pos_ number:=2;
  depth_ number:=0;
  mode_ varchar2(1);
  procedure invalid is
  begin
   raise_application_error(-20011,'Check the JSON path and expected type of the field.');
  end;
 begin
  if field.has('json_type') and not (field.get('json_type').is_string or field.get('json_type').is_null) then invalid; end if;
  if not field.has('json_path') or field.get('json_path').is_null then
   if kind_<>'any' then invalid; end if;
   return;
  end if;
  if not field.get('json_path').is_string or path_ is null or lengthb(path_) not between 3 and 512
    or substr(path_,1,1)<>'$' or regexp_like(path_,'[[:cntrl:]]')
    or kind_ not in ('any','string','number','boolean') then invalid; end if;
  -- Same canonical member names and zero-based array positions as inv_upload.walk.
  while pos_<=length(path_) loop
   token_:=regexp_substr(substr(path_,pos_),'^(\.[A-Za-z][A-Za-z0-9_]*|\."([^"\\]|\\["\\])+"|\[(\*|0|[1-9][0-9]*)\])',1,1,'c');
   depth_:=depth_+1;
   if token_ is null or depth_>16 or regexp_like(token_,'^\."[A-Za-z][A-Za-z0-9_]*"$','c') then invalid; end if;
   if substr(token_,1,1)='[' then
    if mode_ is null then mode_:=case when token_='[*]' then '*' else 'i' end;
    elsif (mode_='*')<>(token_='[*]') then invalid; end if;
   end if;
   pos_:=pos_+length(token_);
  end loop;
  field.put('json_type',kind_);
 exception when value_error then invalid;
 end;
 procedure save_template(p_definition clob,p_id out number) is
 begin
  save_template(p_definition,p_id,current_id());
 end;
 procedure save_template(p_definition clob,p_id out number,p_previous_id number,p_expected_hash varchar2 default null) is
  obj json_object_t; fields json_array_t; field json_object_t; labels json_array_t;
  nm varchar2(100); ver number; k varchar2(64); typ varchar2(12); fmt varchar2(12);
  v_label varchar2(200); v_required number; v_valid number; v_payload clob; v_existing clob;
  v_root inv_settings.source_prefix%type; v_slug varchar2(100); v_count number;
  v_mode varchar2(32767):='fields';
  v_keys json_object_t:=json_object_t();
  v_extractions number:=0;
 begin
  savepoint save_catalog;
  if p_definition is null or dbms_lob.getlength(p_definition)>250000 then
   raise_application_error(-20011,'Enter a valid JSON template within the size limit.'); end if;
  select case when p_definition is json strict with unique keys then 1 else 0 end into v_valid from dual;
  if v_valid=0 then raise_application_error(-20011,'The template must contain valid JSON with unique properties.'); end if;
  obj:=json_object_t.parse(p_definition); nm:=trim(obj.get_string('name'));
  fields:=treat(obj.get('fields') as json_array_t);
  if obj.has('direct_mode') then
   v_mode:=obj.get_string('direct_mode');
   if not obj.get('direct_mode').is_string or v_mode is null or v_mode not in ('fields','segments') then
    raise_application_error(-20011,'Choose field extraction or document segmentation.'); end if;
  end if;
  if nm is null or fields is null or fields.get_size>100 or (fields.get_size=0 and v_mode='fields') then
   raise_application_error(-20011,'Check the template name and fields.'); end if;
  obj.remove('version');
  obj.put('name',nm);
  for i in 0..fields.get_size-1 loop
   field:=treat(fields.get(i) as json_object_t);
   if field is null then raise_application_error(-20011,'The field definition is invalid.'); end if;
   validate_mapping(field);
   if field.has('field_source') and (not field.get('field_source').is_string
      or field.get_string('field_source') is null or field.get_string('field_source') not in ('extraction','metadata')) then
    raise_application_error(-20011,'Choose Extraction or Metadata as the field source.');
   end if;
   if field.get_string('field_source')='metadata' then
    if field.get_string('json_path') is null or field.get_string('definition') is not null
       or (field.has('labels') and (not field.get('labels').is_array or field.get_array('labels').get_size<>0)) then
     raise_application_error(-20011,'Metadata needs a JSON path and cannot have extraction instructions.');
    end if;
   else
    -- Templates saved before Source may also carry a PDF/JSON comparison.
    if field.has('field_source') and field.get_string('json_path') is not null then
     raise_application_error(-20011,'Choose Metadata to use a JSON path.');
    end if;
    v_extractions:=v_extractions+1;
   end if;
   if field.get_string('applicability')='conditional' then
    field.put('applicability','optional');
   end if;
  end loop;
  if v_mode='fields' and v_extractions=0 then
   raise_application_error(-20011,'Add at least one extraction field.');
  end if;
  v_payload:=obj.to_clob();
  select source_prefix into v_root from inv_settings where id=1 for update;
  select count(*) into v_count from inv_route r join inv_templates t on t.version_id=r.version_id
   where lower(t.name)=lower(nm) and (p_previous_id is null or r.version_id<>p_previous_id);
  if v_count>0 then raise_application_error(-20011,'A template with this name already exists.'); end if;
  if p_previous_id is null then
   v_slug:=trim(both '-' from regexp_replace(lower(nm),'[^a-z0-9]+','-',1,0,'c'));
   if v_slug is null or lengthb(v_root)+lengthb(v_slug)+1>512 then
    raise_application_error(-20004,'Choose a name containing letters A–Z or digits that fits in the source path.');
   end if;
   select count(*) into v_count from inv_route where prefix<>v_root and
    (substr(prefix,1,length(v_root||v_slug||'/'))=v_root||v_slug||'/'
     or substr(v_root||v_slug||'/',1,length(prefix))=prefix);
   if v_count>0 then raise_application_error(-20005,'This source folder already has a template.'); end if;
   -- The legacy unique key also covers deleted templates retained for old results.
   select nvl(max(version_no),0)+1 into ver from inv_templates where name=nm;
   insert into inv_templates(name,version_no,definition) values(nm,ver,v_payload) returning version_id into p_id;
  else
   -- Serialize with PDF submissions and new batches before pinning their input.
   begin
    select t.definition into v_existing from inv_templates t join inv_route r on r.version_id=t.version_id
     where t.version_id=p_previous_id for update of r.version_id,t.definition;
   exception when no_data_found then
    raise_application_error(-20011,'The template has changed. Reload it before saving.');
   end;
   p_id:=p_previous_id;
   if dbms_lob.compare(v_existing,v_payload)=0 then return; end if;
   if p_expected_hash is not null and p_expected_hash<>definition_hash(v_existing) then
    raise_application_error(-20011,'The template has changed. Reload it before saving.');
   end if;
   update inv_processing set template_input=v_existing where version_id=p_id and template_input is null;
   update inv_monitoring set template_input=v_existing where version_id=p_id and template_input is null;
   update inv_read_grant set template_until=systimestamp where version_id=p_id and template_until is null;
   update inv_templates set name=nm,definition=v_payload where version_id=p_id;
   update inv_template_fields set retired=1 where version_id=p_id and retired=0;
  end if;
  for i in 0..fields.get_size-1 loop
   field:=treat(fields.get(i) as json_object_t); k:=field.get_string('key'); typ:=field.get_string('type');
   fmt:=coalesce(field.get_string('format'),typ); labels:=field.get_array('labels');
   if k is null or not regexp_like(k,'^[a-z][a-z0-9_]{0,63}$','c') or typ is null or typ not in ('string','date','currency')
    or not (fmt=typ or (typ='string' and fmt='year')) or v_keys.has(k)
    or field.get_string('applicability') is null or field.get_string('applicability') not in ('required','optional') then
    raise_application_error(-20011,'The field definition is invalid.'); end if;
   if field.has('currency') and (typ<>'currency' or not field.get('currency').is_string
      or field.get_string('currency') is null or not regexp_like(field.get_string('currency'),'^[A-Z]{3}$','c')) then
    raise_application_error(-20011,'Use a three-letter currency code for currency fields.'); end if;
   if field.has('definition') and (not field.get('definition').is_string
      or length(field.get_string('definition'))>1000) then
    raise_application_error(-20011,'Each field description must be text up to 1,000 characters.'); end if;
   v_keys.put(k,true);
   if not field.has('label') or not field.get('label').is_string or trim(field.get_string('label')) is null
      or length(field.get_string('label'))>200 then
    raise_application_error(-20011,'Enter a field label of up to 200 characters.'); end if;
   -- Only extraction fields contribute to expected worker results and review.
   if field.get_string('field_source')='metadata' then continue; end if;
   if labels is null or labels.get_size not between 1 and 25 then
    raise_application_error(-20011,'Enter 1 to 25 matching labels.'); end if;
   for j in 0..labels.get_size-1 loop
    if not labels.get(j).is_string or trim(labels.get_string(j)) is null or length(labels.get_string(j))>100 then
     raise_application_error(-20011,'Each extraction label must contain 1 to 100 characters.'); end if;
   end loop;
   v_label:=field.get_string('label');
   v_required:=case when field.get_string('applicability')='required' then 1 else 0 end;
   update inv_template_fields set label=v_label,data_type=typ,required_flag=v_required,retired=0
    where version_id=p_id and field_key=k;
   if sql%rowcount=0 then
    insert into inv_template_fields(version_id,field_key,label,data_type,required_flag) values(p_id,k,v_label,typ,v_required);
   end if;
  end loop;
  if p_previous_id is null then
   insert into inv_route(prefix,version_id,target_key) values(v_root||v_slug||'/',p_id,'FACTURAS');
  else
   -- ZIP results reference their original field keys, including retries.
   delete from inv_template_fields f where f.version_id=p_id and f.retired=1
    and not exists (select 1 from inv_monitoring b cross apply json_table(b.template_input,'$.fields[*]'
      columns(field_key varchar2(64) path '$.key')) j where b.version_id=p_id and j.field_key=f.field_key)
    and not exists (select 1 from inv_result x where x.version_id=p_id and x.field_key=f.field_key);
  end if;
 exception when others then
  rollback to save_catalog;
  raise;
 end;
end;
/


create or replace package inv_ingest authid definer as
 procedure match_upload(p_id number,p_generation number,p_sha256 raw);
 procedure open_batch(p_key varchar2,p_etag varchar2,p_version varchar2,p_id out number,p_generation out number,p_definition out clob);
 procedure resume_batch(p_id number,p_generation number,p_key out varchar2,p_etag out varchar2,p_version out varchar2);
 procedure index_members(p_batch number,p_generation number,p_names clob,p_completed out clob);
 procedure start_member(p_batch number,p_generation number,p_name varchar2,p_engine varchar2,p_run out number);
 procedure save_fields(p_run number,p_values clob);
 procedure fail_member(p_run number,p_code varchar2);
 procedure finish_batch(p_batch number,p_generation number,p_expected number,p_error varchar2 default null);
end;
/
create or replace package body inv_ingest as
 -- Only the worker that read the pinned revision can match the upload receipt.
 procedure match_upload(p_id number,p_generation number,p_sha256 raw) is
  v_owner inv_operator.username%type;
  v_key inv_monitoring.object_key%type;
 begin
  select object_key into v_key from inv_monitoring where batch_id=p_id and generation=p_generation
   and state='RUNNING' and owner_username is null for update;
  delete from inv_batch_upload where object_key=v_key and content_sha256=p_sha256
   and created_at>systimestamp-interval '1' day returning owner_username into v_owner;
  if sql%rowcount=1 then
   update inv_monitoring set owner_username=v_owner where batch_id=p_id;
  end if;
 exception when no_data_found then null;
 end;
 procedure open_batch(p_key varchar2,p_etag varchar2,p_version varchar2,p_id out number,p_generation out number,p_definition out clob) is
  v_prefix inv_route.prefix%type; v_version inv_route.version_id%type; v_target inv_route.target_key%type;
 begin
  begin
   select batch_id into p_id from inv_monitoring where object_key=p_key and ((p_version is not null and source_version=p_version) or (p_version is null and source_version is null and etag=p_etag));
  exception when no_data_found then
   begin
    select r.prefix,r.version_id,r.target_key into v_prefix,v_version,v_target from inv_route r
     where exists (select 1 from inv_current_fields f where f.version_id=r.version_id)
      and r.prefix=(select max(m.prefix) keep (dense_rank last order by length(m.prefix))
       from inv_route m cross join inv_settings s
       where s.id=1 and m.prefix<>s.source_prefix and substr(m.prefix,1,length(s.source_prefix))=s.source_prefix
        and substr(p_key,1,length(m.prefix))=m.prefix)
     for update of r.version_id;
    insert into inv_monitoring(object_key,etag,source_version,route_prefix,version_id,target_key,docvlm_prompt)
     values(p_key,p_etag,p_version,v_prefix,v_version,v_target,
            (select setting_value from inv_extraction_setting where setting_key='vision_prompt'));
   exception
    when no_data_found then p_id:=null; return;
    when dup_val_on_index then null;
   end;
   select batch_id into p_id from inv_monitoring where object_key=p_key and ((p_version is not null and source_version=p_version) or (p_version is null and source_version is null and etag=p_etag));
  end;
  if p_id is not null then
   declare v_state varchar2(12); begin
    select state into v_state from inv_monitoring where batch_id=p_id;
    if v_state<>'RUNNING' then p_id:=null; return; end if;
   end;
  end if;
  select b.generation,inv_catalog.execution_definition(nvl(b.template_input,t.definition),b.docvlm_prompt)
   into p_generation,p_definition from inv_monitoring b
  join inv_templates t on t.version_id=b.version_id where b.batch_id=p_id;
 end;
 procedure resume_batch(p_id number,p_generation number,p_key out varchar2,p_etag out varchar2,p_version out varchar2) is
 begin
  select object_key,etag,source_version into p_key,p_etag,p_version from inv_monitoring
  where batch_id=p_id and generation=p_generation and state='RUNNING';
 end;
 procedure mark_started(p_doc number,p_generation number) is
  pragma autonomous_transaction;
 begin
  merge into inv_doc_checkpoint c using (select document_id from inv_document where document_id=p_doc) s
   on(c.document_id=s.document_id and c.generation=p_generation)
   when not matched then insert(document_id,generation) values(s.document_id,p_generation);
  commit;
 end;
 procedure mark_finished(p_run number) is
 begin
  update inv_doc_checkpoint set finished_at=systimestamp where (document_id,generation) =
   (select document_id,generation from inv_run where run_id=p_run);
 end;
 procedure start_member(p_batch number,p_generation number,p_name varchar2,p_engine varchar2,p_run out number) is
  v_doc number; v_version number; v_existing number;
 begin
  p_run:=null;
  begin
   select version_id into v_version from inv_monitoring where batch_id=p_batch and generation=p_generation and state='RUNNING';
  exception when no_data_found then return;
  end;
  begin
   select document_id into v_doc from inv_document where batch_id=p_batch and member_name=p_name;
  exception when no_data_found then
   begin
    insert into inv_document(batch_id,version_id,member_name) values(p_batch,v_version,p_name) returning document_id into v_doc;
   exception when dup_val_on_index then
    select document_id into v_doc from inv_document where batch_id=p_batch and member_name=p_name;
   end;
  end;
  begin
   insert into inv_run(document_id,version_id,generation,extractor_version) values(v_doc,v_version,p_generation,p_engine) returning run_id into p_run;
   mark_started(v_doc,p_generation);
  exception when dup_val_on_index then p_run:=null;
  end;
 end;
 procedure index_members(p_batch number,p_generation number,p_names clob,p_completed out clob) is
  v_version number;
 begin
  begin
   select version_id into v_version from inv_monitoring where batch_id=p_batch and generation=p_generation and state='RUNNING' for update;
  exception when no_data_found then p_completed:=p_names; return;
  end;
  merge into inv_document d using
   (select member_name from json_table(p_names,'$[*]' error on error columns(member_name varchar2(1024 byte) path '$' error on error))) s
   on(d.batch_id=p_batch and d.member_name=s.member_name)
   when not matched then insert(batch_id,version_id,member_name) values(p_batch,v_version,s.member_name);
  update inv_monitoring set expected_docs=(select count(*) from inv_document where batch_id=p_batch) where batch_id=p_batch;
  select json_arrayagg(d.member_name returning clob) into p_completed from inv_document d join inv_run r on r.document_id=d.document_id
   where d.batch_id=p_batch and r.generation=p_generation;
 end;
 procedure save_fields(p_run number,p_values clob) is
  v_version number; v_expected number; v_batch number;
 begin
  select r.version_id,d.batch_id into v_version,v_batch from inv_run r join inv_document d on d.document_id=r.document_id where r.run_id=p_run;
  select count(*) into v_expected from inv_execution_fields where batch_id=v_batch;
  insert into inv_result(run_id,version_id,field_key,status,original_text,normalized_text,amount,currency_code,page_no,method,evidence)
  select p_run,v_version,j.k,j.s,j.raw_value,j.val,
    case when f.data_type='currency' and j.s='found' then to_number(j.val,'999999999999999999999999999999D99','NLS_NUMERIC_CHARACTERS=''.,''') end,
    j.ccy,j.pg,j.m,j.ev from json_table(p_values,'$[*]' error on error columns
     (k varchar2(64) path '$.key',s varchar2(12) path '$.status',raw_value varchar2(2000 char) path '$.original' null on empty,
      val varchar2(2000 char) path '$.normalized' null on empty,ccy varchar2(3) path '$.currency' null on empty,
      pg number path '$.page' null on empty,m varchar2(8) path '$.method' null on empty,ev varchar2(250 char) path '$.evidence' null on empty)) j
   join inv_execution_fields f on f.field_key=j.k and f.batch_id=v_batch;
  if sql%rowcount<>v_expected then raise_application_error(-20001,'The extraction result is incomplete.'); end if;
  mark_finished(p_run);
 end;
 procedure fail_member(p_run number,p_code varchar2) is
 begin
  update inv_run set error_code=p_code where run_id=p_run;
  mark_finished(p_run);
 end;
 procedure finish_batch(p_batch number,p_generation number,p_expected number,p_error varchar2 default null) is
  v_count number; v_errors number; v_review number;
 begin
  select count(*),count(r.error_code) into v_count,v_errors from inv_run r join inv_document d on d.document_id=r.document_id
   where d.batch_id=p_batch and r.generation=p_generation;
  select count(*) into v_review from inv_result x join inv_run r on r.run_id=x.run_id join inv_document d on d.document_id=r.document_id
   join inv_execution_fields f on f.batch_id=d.batch_id and f.field_key=x.field_key where d.batch_id=p_batch and r.generation=p_generation
   and (x.method='genai' or x.status in ('ambiguous','invalid') or (f.required_flag=1 and x.status='absent'));
  update inv_monitoring set expected_docs=p_expected,error_code=p_error,
   state=case when p_error is not null or p_expected=0 then 'ERROR' when v_count<>p_expected then 'RUNNING'
              when v_errors+v_review>0 then 'REVIEW' else 'DONE' end
   where batch_id=p_batch and generation=p_generation and state='RUNNING';
 end;
end;
/
create or replace package inv_ui authid definer as
 function permitted(p_level varchar2) return number;
 procedure require_permission(p_level varchar2);
 procedure save_template(p_definition clob,p_id out number);
 procedure save_template(p_definition clob,p_id out number,p_previous_id number,p_expected_hash varchar2 default null);
 procedure approve(p_result number,p_last_review number,p_value varchar2,p_reason varchar2);
 procedure review_direct(p_test varchar2,p_field varchar2,p_decision varchar2,p_value varchar2,p_reason varchar2);
 procedure delete_template(p_id number);
 procedure retry_batch(p_batch number);
 procedure hide_execution(p_source varchar2,p_id varchar2);
end;
/
create or replace package body inv_ui as
 function permitted(p_level varchar2) return number is v number;
 begin
  select count(*) into v from inv_operator where username=upper(sys_context('APEX$SESSION','APP_USER')) and active='Y'
   and sys_context('APEX$SESSION','APP_ID')='100'
   and (permission='ADMIN' or permission=p_level); return v;
 end;
 procedure require_permission(p_level varchar2) is
 begin
  if permitted(p_level)=0 then raise_application_error(-20003,'You do not have permission to perform this action.'); end if;
 end;
 procedure hide_execution(p_source varchar2,p_id varchar2) is
  v_actor inv_processing.actor%type:=upper(sys_context('APEX$SESSION','APP_USER'));
  v_batch_id inv_monitoring.batch_id%type;
  v_version number;
  v_key inv_monitoring.object_key%type;
  v_lock number;
 begin
  require_permission('ADMIN');
  select id into v_lock from inv_settings where id=1 for update;
  select username into v_actor from inv_access_actor where permission='ADMIN';
  if p_source='Batch' and regexp_like(p_id,'^[0-9]{1,38}$','c') then
   v_batch_id:=to_number(p_id);
   update inv_monitoring set history_hidden_at=systimestamp,history_hidden_by=v_actor
    where batch_id=v_batch_id and owner_username=v_actor and history_hidden_at is null
    returning version_id,object_key into v_version,v_key;
  elsif p_source='Direct' and regexp_like(p_id,'^[0-9a-f]{32}$','c') then
   update inv_processing set history_hidden_at=systimestamp,history_hidden_by=v_actor
    where test_id=p_id and actor=v_actor and history_hidden_at is null
    returning version_id,object_key into v_version,v_key;
  else
   raise_application_error(-20011,'Choose a valid execution.');
  end if;
  if sql%rowcount=0 then raise_application_error(-20011,'This execution is no longer available.'); end if;
  update inv_operator set access_epoch=access_epoch+1 where username<>v_actor and username in (
   select g.username from inv_read_grantees g
    where g.version_id=v_version or substr(v_key,1,length(g.folder))=g.folder
     or (p_source='Direct' and g.test_id=p_id) or g.batch_id=v_batch_id
     or g.document_id in (select document_id from inv_document where batch_id=v_batch_id));
 end;
 procedure save_template(p_definition clob,p_id out number) is
 begin
  save_template(p_definition,p_id,inv_catalog.current_id());
 end;
 procedure save_template(p_definition clob,p_id out number,p_previous_id number,p_expected_hash varchar2 default null) is
 begin
  savepoint save_template_with_prefix;
  require_permission('ADMIN');
  inv_catalog.save_template(p_definition,p_id,p_previous_id,p_expected_hash);
  if p_previous_id is null then inv_catalog.ensure_prefix(p_id); end if;
 exception when others then
  rollback to save_template_with_prefix;
  raise;
 end;
 procedure delete_template(p_id number) is
  v_root inv_settings.source_prefix%type;
  v_used number;
  referenced_version exception;
  pragma exception_init(referenced_version,-2292);
 begin
  require_permission('ADMIN');
  select source_prefix into v_root from inv_settings where id=1 for update;
  delete from inv_route where version_id=p_id and prefix<>v_root and substr(prefix,1,length(v_root))=v_root;
  if sql%rowcount=0 then raise_application_error(-20011,'The template has changed. Reload the list and try again.'); end if;
  update inv_settings set templates_seeded=1 where id=1 and templates_seeded=0;
  select count(*) into v_used from dual where
   exists(select 1 from inv_monitoring where version_id=p_id) or
   exists(select 1 from inv_processing where version_id=p_id) or
   exists(select 1 from inv_route where version_id=p_id);
  if v_used=0 then
   savepoint unused_template;
   begin
    delete from inv_template_fields where version_id=p_id;
    delete from inv_templates where version_id=p_id;
   exception when referenced_version then rollback to unused_template;
   end;
  end if;
 end;
 procedure approve(p_result number,p_last_review number,p_value varchar2,p_reason varchar2) is
  v_doc number; v_key varchar2(64); v_latest number; v_review number;
 begin
  require_permission('REVIEW');
  if trim(p_value) is null or trim(p_reason) is null then raise_application_error(-20006,'Enter both the corrected value and a reason.'); end if;
  select r.document_id,x.field_key into v_doc,v_key from inv_result x join inv_run r on r.run_id=x.run_id where x.result_id=p_result;
  select document_id into v_doc from inv_document where document_id=v_doc and batch_id in (
   select batch_id from inv_access_batches where is_owner=1) for update;
  select max(x.result_id) keep(dense_rank last order by r.generation), nvl(max(a.review_id),0) into v_latest,v_review
   from inv_result x join inv_run r on r.run_id=x.run_id left join inv_review a on a.result_id=x.result_id
   where r.document_id=v_doc and x.field_key=v_key;
  if p_result<>v_latest or v_review<>nvl(p_last_review,0) then raise_application_error(-20007,'This field has changed. Refresh the page before saving.'); end if;
  insert into inv_review(result_id,approved_value,reason,actor) values(p_result,trim(p_value),trim(p_reason),sys_context('APEX$SESSION','APP_USER'));
 end;
 procedure review_direct(p_test varchar2,p_field varchar2,p_decision varchar2,p_value varchar2,p_reason varchar2) is
  v_id inv_processing.test_id%type;
  v_actor inv_processing.actor%type:=upper(sys_context('APEX$SESSION','APP_USER'));
  v_suggestion inv_direct_review.approved_value%type;
  v_value inv_direct_review.approved_value%type;
 begin
  require_permission('REVIEW');
  if p_decision is null or p_decision not in ('APPROVE','CORRECT') or
     (p_decision='CORRECT' and (p_value is null or p_reason is null or
       not regexp_like(p_value,'[^[:space:]]') or not regexp_like(p_reason,'[^[:space:]]') or
       length(trim(p_value))>2000 or length(trim(p_reason))>500)) then
   raise_application_error(-20006,'Enter both the corrected value and a reason.');
  end if;
  select test_id into v_id from inv_processing
   where test_id=p_test and actor=v_actor and state='DONE' and history_hidden_at is null for update;
  select case when j.status='found' and j.method='genai' then coalesce(j.normalized,j.original) end
   into v_suggestion
   from inv_processing p cross apply json_table(p.result_json,'$[*]' columns (
    field_key varchar2(64) path '$.key', status varchar2(12) path '$.status', method varchar2(8) path '$.method',
    normalized varchar2(2000 char) path '$.normalized', original varchar2(2000 char) path '$.original')) j
   join inv_execution_fields f on f.test_id=p.test_id and f.field_key=j.field_key
   where p.test_id=v_id and j.field_key=p_field and (j.method='genai' or j.status in ('ambiguous','invalid'))
     and not exists (select 1 from inv_direct_review a where a.test_id=v_id and a.field_key=p_field);
  if p_decision='APPROVE' then
   if trim(v_suggestion) is null then raise_application_error(-20006,'Correct this field before saving.'); end if;
   v_value:=v_suggestion;
  else
   v_value:=trim(p_value);
  end if;
  insert into inv_direct_review(test_id,field_key,decision,approved_value,reason,actor)
   values(v_id,p_field,p_decision,v_value,case when p_decision='CORRECT' then trim(p_reason) end,v_actor);
 exception
  when no_data_found or dup_val_on_index then
   raise_application_error(-20007,'This field is no longer pending review.');
 end;
 procedure retry_batch(p_batch number) is
  v_url varchar2(2048); v_generation number; v_payload varchar2(500);
 begin
  require_permission('REVIEW');
  select generation into v_generation from inv_monitoring where batch_id=p_batch
   and batch_id in (select batch_id from inv_access_batches where is_owner=1) for update;
  update inv_monitoring set generation=generation+1,state='RUNNING',error_code=null where batch_id=p_batch and state<>'RUNNING';
  v_generation:=v_generation+sql%rowcount;
  select invoke_url into v_url from inv_settings where id=1;
  if v_url is null then raise_application_error(-20008,'The OCI Functions endpoint is missing.'); end if;
  select json_object('batch_id' value p_batch,'generation' value v_generation) into v_payload from dual;
  commit;
  execute immediate q'~declare r dbms_cloud_types.resp; begin
   r:=dbms_cloud.send_request(credential_name=>'OCI$RESOURCE_PRINCIPAL',uri=>:url,method=>'POST',
    headers=>'{"Content-Type":"application/json","Fn-Invoke-Type":"detached"}',body=>utl_raw.cast_to_raw(:payload));
   if dbms_cloud.get_response_status_code(r) not between 200 and 299 then raise_application_error(-20009,'The batch retry could not be scheduled.'); end if;
  end;~' using v_url,v_payload;
 end;
end;
/

create or replace package inv_vision_settings authid definer as
 function snapshot return varchar2;
 function extraction_snapshot return clob;
 function preferences return varchar2;
 function inventory return clob;
 function models return sys.odcivarchar2list;
 function catalog return clob;
 procedure save(p_model varchar2,p_confirm_external varchar2,p_prompt varchar2);
end;
/
create or replace package body inv_vision_settings as
 function deployment_region return varchar2 is
  v_region varchar2(24);
 begin
  select regexp_substr(object_base_url,'^https://objectstorage\.([a-z0-9-]+)\.',1,1,null,1)
   into v_region from inv_settings where id=1;
  return v_region;
 exception when no_data_found then return null;
 end;
 function deployment_compartment return varchar2 is
  v_compartment inv_settings.deployment_compartment_id%type;
 begin
  select deployment_compartment_id into v_compartment from inv_settings where id=1;
  return v_compartment;
 exception when no_data_found then return null;
 end;
 function setting(p_key varchar2) return varchar2 is v_value inv_extraction_setting.setting_value%type;
 begin
  select setting_value into v_value from inv_extraction_setting where setting_key=p_key;
  return v_value;
 exception when no_data_found then return null;
 end;
 function stored_preferences return json_object_t is
  v_json clob;
 begin
  select json_object(
    'model' value max(case when setting_key='vision_model' then setting_value end),
    'prompt' value max(case when setting_key='vision_prompt' then setting_value end)
    null on null returning clob) into v_json
  from inv_extraction_setting;
  return json_object_t.parse(v_json);
 end;
 function runtime_preferences return json_object_t is
  v_preferences json_object_t := stored_preferences();
  v_compartment inv_settings.deployment_compartment_id%type:=deployment_compartment();
  v_region varchar2(24):=deployment_region();
 begin
  v_preferences.put('compartment',v_compartment);
  v_preferences.put('region',v_region);
  -- The Function consumes readiness. Only save can authorize a model.
  v_preferences.put('enabled',case when v_preferences.get_string('model') is not null
   and regexp_like(v_region,'^[a-z]{2,3}(-[a-z0-9]+){1,4}-[0-9]$','c')
   and regexp_like(v_compartment,'^ocid1\.(compartment|tenancy)\.oc1\.\.[a-z0-9]+$','c')
   then 'Y' else 'N' end);
  return v_preferences;
 end;
 function snapshot return varchar2 is
  v_preferences json_object_t := runtime_preferences();
 begin
  v_preferences.remove('prompt');
  return v_preferences.to_string();
 end;
 function extraction_snapshot return clob is
  v_preferences json_object_t;
 begin
  if sys_context('USERENV','SESSION_USER') not in ('INV_FN',sys_context('USERENV','CURRENT_USER')) then
   raise_application_error(-20003,'Access denied.');
  end if;
  v_preferences:=runtime_preferences();
  return v_preferences.to_clob();
 end;
 function preferences return varchar2 is
  v_preferences json_object_t;
 begin
  if inv_ui.permitted('ADMIN')<>1 then raise_application_error(-20003,'Access denied.'); end if;
  v_preferences:=stored_preferences();
  return v_preferences.to_string();
 end;
 function inventory return clob is v_inventory clob;
 begin
  if inv_ui.permitted('ADMIN')<>1 then raise_application_error(-20003,'Access denied.'); end if;
  select vision_model_inventory into v_inventory from inv_settings where id=1;
  return v_inventory;
 exception when no_data_found then return null;
 end;
 function models return sys.odcivarchar2list is
  v_url varchar2(4000); v_body clob; v_models sys.odcivarchar2list;
  v_region varchar2(24) := deployment_region();
  v_compartment inv_settings.deployment_compartment_id%type := deployment_compartment();
 begin
  if inv_ui.permitted('ADMIN')<>1 then raise_application_error(-20003,'Access denied.'); end if;
  if v_compartment is null or not regexp_like(v_compartment,'^ocid1\.(compartment|tenancy)\.oc1\.\.[a-z0-9]+$')
     or v_region is null then
   raise_application_error(-20028,'The deployment has no valid OCI model discovery scope.');
  end if;
  v_url:='https://generativeai.'||v_region||'.oci.oraclecloud.com/20231130/modelDiscovery'
   ||'?compartmentId='||v_compartment||'&region='||v_region
   ||'&capability=CHAT&servingMode=ON_DEMAND&modelAccess=HOSTED'
   ||'&isDeprecated=false&isOnDemandRetired=false&limit=100';
  execute immediate q'~declare r dbms_cloud_types.resp; begin
    r:=dbms_cloud.send_request(credential_name=>'OCI$RESOURCE_PRINCIPAL',uri=>:url,method=>'GET');
    if dbms_cloud.get_response_status_code(r)<>200 then
      raise_application_error(-20028,'OCI model discovery is unavailable.');
    end if;
    :payload:=dbms_cloud.get_response_text(r);
   end;~' using in v_url,out v_body;
  select distinct m.model_id bulk collect into v_models
    from json_table(v_body,'$.items[*]' columns(model_id varchar2(255) path '$.modelId',
         model_access varchar2(12) path '$.modelAccess',
         modalities clob format json path '$.modalitySupport',
         availability clob format json path '$.availability')) m
   where m.model_access='HOSTED' and m.model_id not like 'ocid1.%'
     and regexp_like(m.model_id,'^[a-z][a-z0-9_-]*\.[a-zA-Z0-9._-]{1,200}$','c')
     and json_exists(m.modalities,'$[*]?(@.input == "IMAGE" && @.output == "TEXT")')
     and json_exists(m.availability,'$[*]?(@.region == $region && @.servingModes[*] == "ON_DEMAND")'
                     passing v_region as "region")
   order by m.model_id;
  return v_models;
 end;
 function catalog_for(p_discover boolean) return clob is
  v_inventory clob := inventory();
  v_json clob;
  v_result clob;
  v_entry json_element_t;
  v_object json_object_t;
  v_models sys.odcivarchar2list;
 begin
  if v_inventory is not null then
   v_entry:=json_element_t.parse(v_inventory);
   if v_entry.is_object() then
    v_object:=treat(v_entry as json_object_t);
    v_entry:=v_object.get('models');
   end if;
   if v_entry is not null and v_entry.is_array() then v_json:=v_entry.to_clob(); end if;
  end if;
  if v_json is not null then
   select json_arrayagg(json_object('id' value model_id,'access' value model_access)
                        order by model_id returning clob)
     into v_result
     from (select model_id,min(model_access) model_access from
       json_table(v_json,'$[*]' columns(model_id varchar2(255) path '$.id',
                                       model_access varchar2(12) path '$.access'))
       where model_access in ('HOSTED','PROXY') and model_id not like 'ocid1.%'
         and regexp_like(model_id,'^[a-z][a-z0-9_-]*\.[a-zA-Z0-9._-]{1,200}$','c')
       group by model_id having count(distinct model_access)=1);
  elsif p_discover then
   v_models:=models();
   select json_arrayagg(json_object('id' value column_value,'access' value 'HOSTED')
                        order by column_value returning clob)
     into v_result from table(v_models);
  end if;
  return coalesce(v_result,to_clob('[]'));
 end;
 function catalog return clob is
 begin
  return catalog_for(true);
 end;
 procedure check_gemini is
  v_url inv_settings.invoke_url%type; v_response clob; v_status varchar2(30);
 begin
  select invoke_url into v_url from inv_settings where id=1;
  execute immediate q'~declare r dbms_cloud_types.resp; begin
    r:=dbms_cloud.send_request(credential_name=>'OCI$RESOURCE_PRINCIPAL',uri=>:url,method=>'POST',
      headers=>'{"Content-Type":"application/json","Fn-Invoke-Type":"sync"}',
      body=>utl_raw.cast_to_raw('{"operation":"check_gemini_access"}'));
    :payload:=dbms_cloud.get_response_text(r);
   end;~' using in v_url,out v_response;
  v_status:=json_value(v_response,'$.status');
  if v_status='vision_access_denied' then
   raise_application_error(-20030,'The OCI Function needs permission to use Gemini 2.5 Flash in this deployment.');
  end if;
  if nvl(v_status,'unavailable')<>'vision_ready' then
   raise_application_error(-20031,'The OCI Function could not verify access to Gemini 2.5 Flash.');
  end if;
 end;
 procedure save(p_model varchar2,p_confirm_external varchar2,p_prompt varchar2) is
  v_scope inv_settings.id%type;
  v_catalog clob;
  v_access varchar2(12);
  v_prompt varchar2(32767);
  procedure set_value(p_key varchar2,p_value varchar2) is
  begin
   if p_value is null then delete from inv_extraction_setting where setting_key=p_key; return; end if;
   merge into inv_extraction_setting t using (select p_key k,p_value v from dual) s on (t.setting_key=s.k)
    when matched then update set t.setting_value=s.v
    when not matched then insert(setting_key,setting_value) values(s.k,s.v);
  end;
 begin
  if inv_ui.permitted('ADMIN')<>1 then raise_application_error(-20003,'Access denied.'); end if;
  if p_model is null or p_model like 'ocid1.%'
      or not regexp_like(p_model,'^[a-z][a-z0-9_-]*\.[a-zA-Z0-9._-]{1,200}$','c')
      or length(p_model)>255 then
   raise_application_error(-20029,'Choose a valid model.');
  end if;
  v_prompt:=replace(replace(p_prompt,chr(13)||chr(10),chr(10)),chr(13),chr(10));
  if length(v_prompt)>1000 or instr(v_prompt,chr(0))>0
     or regexp_like(replace(replace(v_prompt,chr(9)),chr(10)),'[[:cntrl:]]') then
   raise_application_error(-20029,'Write extraction instructions of 1,000 characters or less, using plain text.');
  end if;
  if not regexp_like(v_prompt,'[^[:space:]]') then v_prompt:=null; end if;
  -- Serialize changes before comparing the previously authorized model.
  select id into v_scope from inv_settings where id=1 for update;
  if nvl(setting('vision_model'),' ')<>p_model then
   v_catalog:=catalog_for(p_model<>'google.gemini-2.5-flash');
   select max(model_access) into v_access
     from json_table(v_catalog,'$[*]' columns(model_id varchar2(255) path '$.id',
                                             model_access varchar2(12) path '$.access'))
    where model_id=p_model;
   if p_model='google.gemini-2.5-flash' and v_access='PROXY' then
    if nvl(p_confirm_external,'N')<>'Y' then
     raise_application_error(-20029,'Confirm that invoice page images may be sent to Google.');
    end if;
    check_gemini();
   elsif nvl(v_access,'-')<>'HOSTED' or p_model='google.gemini-2.5-flash' then
    raise_application_error(-20029,'Choose a supported vision model available in this region.');
   end if;
  end if;
  set_value('vision_model',p_model);
  set_value('vision_prompt',v_prompt);
 end;
end;
/
create or replace view inv_v_results as
 with last_result as (
  select d.batch_id,d.document_id,d.member_name,r.generation,x.*,
   row_number() over(partition by d.document_id,x.field_key order by r.generation desc) seq
  from inv_document d join inv_run r on r.document_id=d.document_id join inv_result x on x.run_id=r.run_id
 ), last_review as (
  select r.document_id,x.field_key,a.*,row_number() over(partition by r.document_id,x.field_key order by a.review_id desc) seq
  from inv_review a join inv_result x on x.result_id=a.result_id join inv_run r on r.run_id=x.run_id
 )
 select x.batch_id,x.document_id,x.member_name,x.generation,x.result_id,x.field_key,f.label,x.original_text,x.normalized_text,
 x.page_no,x.method,x.evidence,x.amount,x.currency_code,x.status,a.review_id,a.reason,a.actor,a.approved_value,
 coalesce(a.approved_value,x.normalized_text) effective_value,
 case when a.review_id is not null and a.result_id<>x.result_id and decode(a.approved_value,x.normalized_text,1,0)=0 then 'DISCREPANCIA'
      when a.review_id is not null then 'APROBADO' when x.method='genai' or x.status in ('ambiguous','invalid') or (x.status='absent' and f.required_flag=1) then 'REVISAR'
      else 'LEIDO' end review_state,f.required_flag,access_.is_owner
 from last_result x join inv_execution_fields f on f.batch_id=x.batch_id and f.field_key=x.field_key
 join inv_access_documents access_ on access_.document_id=x.document_id
 left join last_review a on a.document_id=x.document_id and a.field_key=x.field_key and a.seq=1
 where x.seq=1
/
create or replace view inv_v_active_templates as
 select t.name,t.definition,t.version_id,r.prefix,
  (select count(*) from inv_current_fields f where f.version_id=t.version_id) field_count,
  case when t.version_id=inv_catalog.current_id() then 1 else 0 end is_default
 from inv_templates t join inv_route r on r.version_id=t.version_id cross join inv_settings s
 where s.id=1 and r.prefix<>s.source_prefix and substr(r.prefix,1,length(s.source_prefix))=s.source_prefix
/
create or replace view inv_v_templates as
 select name,definition,version_id,prefix,json_value(definition,'$.fields.size()' returning number) field_count,
  inv_catalog.definition_hash(definition) content_hash
 from inv_v_active_templates where inv_ui.permitted('ADMIN')=1
/
create or replace view inv_v_documents as
 select d.batch_id,d.document_id,d.member_name,b.generation,r.error_code,coalesce(c.started_at,r.created_at) created_at,
 case when r.error_code is not null then 'ERROR'
      when exists(select 1 from inv_v_results x where x.document_id=d.document_id and x.generation=b.generation
            and x.review_state in ('REVISAR','DISCREPANCIA')) then 'REVIEW'
      when r.run_id is not null then 'DONE'
      when c.started_at is not null then 'RUNNING' else 'PENDING' end state,c.finished_at,
 t.name template_name,access_.is_owner,
 (select count(*) from inv_result x where x.run_id=r.run_id and x.status='found') detected_fields,
 (select count(*) from inv_execution_fields f where f.batch_id=d.batch_id) expected_fields
 from inv_document d join inv_monitoring b on b.batch_id=d.batch_id
 join inv_access_documents access_ on access_.document_id=d.document_id
 join inv_templates t on t.version_id=d.version_id
 left join inv_run r on r.document_id=d.document_id and r.generation=b.generation
 left join inv_doc_checkpoint c on c.document_id=d.document_id and c.generation=b.generation
/
create or replace view inv_v_batches as
 with partial_batches as (
 select a.batch_id,count(*) visible_docs,
        count(case when a.state in ('DONE','REVIEW','ERROR') then 1 end) processed,
        count(a.error_code) errors,max(case when a.state='REVIEW' then 1 else 0 end) needs_review
 from inv_v_documents a
 where not exists (select 1 from inv_access_batches z where z.batch_id=a.batch_id)
 group by a.batch_id),
 samples as (
 select d.batch_id,r.generation,count(*) processed_docs,count(r.error_code) error_docs,
        max(c.finished_at)-min(c.started_at) elapsed
 from inv_document d join inv_run r on r.document_id=d.document_id
 left join inv_doc_checkpoint c on c.document_id=d.document_id and c.generation=r.generation
 group by d.batch_id,r.generation),
 progress as (
 select s.*,extract(day from elapsed)*86400+extract(hour from elapsed)*3600+
   extract(minute from elapsed)*60+extract(second from elapsed) elapsed_seconds from samples s)
 select b.batch_id,b.object_key,b.target_key,b.generation,b.expected_docs,b.state,b.error_code,b.created_at,
 nvl(p.processed_docs,0) processed_docs,nvl(p.error_docs,0) error_docs,
 greatest(0,b.expected_docs-nvl(p.processed_docs,0)) remaining_docs,
 case when b.state<>'RUNNING' then 0 when p.elapsed_seconds>0 and p.processed_docs>0 then
 ceil(p.elapsed_seconds*greatest(0,b.expected_docs-p.processed_docs)/p.processed_docs) end eta_seconds,
 t.name template_name,b.history_hidden_at,b.version_id,1 can_download,z.is_owner
 from inv_monitoring b join inv_templates t on t.version_id=b.version_id
 join inv_access_batches z on z.batch_id=b.batch_id
 left join progress p on p.batch_id=b.batch_id and p.generation=b.generation
 union all
 select b.batch_id,'Shared documents',null,b.generation,p.visible_docs,
 case when p.processed<p.visible_docs then 'RUNNING' when p.errors>0 then 'ERROR'
      when p.needs_review=1 then 'REVIEW' else 'DONE' end,null,b.created_at,
 p.processed,p.errors,p.visible_docs-p.processed,null,t.name,b.history_hidden_at,b.version_id,0,0
 from partial_batches p join inv_monitoring b on b.batch_id=p.batch_id join inv_templates t on t.version_id=b.version_id
/
