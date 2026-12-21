create or replace package inv_upload authid definer as
 procedure submit_zip(p_prefix varchar2,p_filename varchar2,p_file blob,p_object_key out varchar2);
 procedure test_pdf(p_filename varchar2,p_file blob,p_test_id out varchar2,p_prefix varchar2 default null,
                    p_metadata_name varchar2 default null,p_metadata blob default null);
 procedure get_test_pdf(p_test_id varchar2,p_filename out varchar2,p_file out blob);
 procedure get_batch_zip(p_batch_id number,p_filename out varchar2,p_file out blob);
 function test_page_content(p_test_id varchar2,p_page_no number) return blob;
end;
/
create or replace package body inv_upload as
 function object_url(p_base varchar2,p_key varchar2,p_version varchar2 default null) return varchar2 is
  v_url varchar2(4000);
 begin
  v_url:=p_base||replace(utl_url.escape(p_key,true,'AL32UTF8'),'%2F','/');
  if p_version is not null then
   v_url:=v_url||'?versionId='||utl_url.escape(p_version,true,'AL32UTF8');
  end if;
  return v_url;
 end;

 procedure read_original(p_url varchar2,p_etag varchar2,p_limit number,p_file out blob) is
  v_headers varchar2(4000);
 begin
  if p_etag is null then raise no_data_found; end if;
  v_headers:=json_object('If-Match' value p_etag,'Range' value ('bytes=0-'||to_char(p_limit,'FM999999999')));
  execute immediate q'~declare
   r dbms_cloud_types.resp; h json_object_t; code number; actual_size number; total_size number; file_ blob;
  begin
   r:=dbms_cloud.send_request(credential_name=>'OCI$RESOURCE_PRINCIPAL',uri=>:url,method=>'GET',headers=>:headers);
   code:=dbms_cloud.get_response_status_code(r);
   if code not in (200,206) then raise no_data_found; end if;
   file_:=dbms_cloud.get_response_raw(r);
   actual_size:=dbms_lob.getlength(file_);
   if code=206 then
    h:=dbms_cloud.get_response_headers(r);
    total_size:=to_number(regexp_substr(h.get_string('content-range'),'[0-9]+$') default null on conversion error);
   else total_size:=actual_size;
   end if;
   if total_size is null or actual_size is null or actual_size<>total_size or actual_size not between 1 and :size_limit then
    raise no_data_found;
   end if;
   :contents:=file_;
  end;~' using in p_url,in v_headers,in p_limit,out p_file;
 exception
  when others then
   if sqlcode in (-20403,-20404,-20412,-20416) then raise no_data_found; end if;
   raise;
 end;

 procedure get_batch_zip(p_batch_id number,p_filename out varchar2,p_file out blob) is
  v_base inv_settings.object_base_url%type; v_key inv_monitoring.object_key%type;
  v_etag inv_monitoring.etag%type; v_version inv_monitoring.source_version%type;
 begin
  if inv_ui.permitted('REVIEW')<>1 then raise no_data_found; end if;
  select s.object_base_url,b.object_key,b.etag,b.source_version into v_base,v_key,v_etag,v_version
   from inv_monitoring b cross join inv_settings s
   where b.batch_id=p_batch_id and s.id=1 and s.object_base_url is not null
     and exists (select 1 from inv_access_batches a where a.batch_id=b.batch_id)
     and substr(b.object_key,1,length(s.source_prefix))=s.source_prefix
     and lower(substr(b.object_key,-4))='.zip';
  p_filename:=regexp_substr(v_key,'[^/]+$');
  read_original(object_url(v_base,v_key,v_version),v_etag,48*1024*1024,p_file);
 end;

 procedure get_test_pdf(p_test_id varchar2,p_filename out varchar2,p_file out blob) is
  v_key inv_processing.object_key%type; v_etag inv_processing.object_etag%type;
  v_version inv_processing.object_version%type; v_base inv_settings.object_base_url%type;
 begin
  select p.filename,p.file_data,p.object_key,p.object_etag,p.object_version,s.object_base_url
   into p_filename,p_file,v_key,v_etag,v_version,v_base
   from inv_processing p cross join inv_settings s
   where p.test_id=p_test_id and p.state='DONE' and s.id=1
     and exists (select 1 from inv_access_direct a where a.test_id=p.test_id)
     and ((p.object_key is null and p.created_at>systimestamp-interval '1' day)
       or (s.object_base_url is not null and substr(p.object_key,1,length(s.source_prefix))=s.source_prefix));
  if v_key is not null then
   read_original(object_url(v_base,v_key,v_version),v_etag,64*1024*1024,p_file);
  end if;
 end;

 function test_page_content(p_test_id varchar2,p_page_no number) return blob is
  v_image blob;
 begin
  if inv_ui.permitted('REVIEW')<>1 then raise_application_error(-20003,'You do not have permission to perform this action.'); end if;
  select g.picture into v_image from inv_test_page g join inv_processing t on t.test_id=g.test_id
   where g.test_id=p_test_id and g.page_no=p_page_no and t.state='DONE'
   and (t.object_key is not null or t.created_at>systimestamp-interval '1' day)
   and exists (select 1 from inv_access_direct a where a.test_id=t.test_id);
  return v_image;
 end;
 procedure check_file(p_file blob,p_filename varchar2,p_extension varchar2,p_limit number,p_magic varchar2) is
 begin
  if inv_ui.permitted('REVIEW')<>1 then raise_application_error(-20003,'You do not have permission to perform this action.'); end if;
  if p_filename is null or length(p_filename)>255 or instr(p_filename,'/')>0 or instr(p_filename,chr(92))>0
     or regexp_like(p_filename,'[[:cntrl:]]') or lower(substr(p_filename,-length(p_extension)))<>p_extension
     or p_file is null or dbms_lob.getlength(p_file) not between 1 and p_limit
     or rawtohex(dbms_lob.substr(p_file,length(p_magic)/2,1))<>p_magic then
   raise_application_error(-20021,'Check the file name, format, and size, then upload it again.');
  end if;
 end;
 function upload_key(p_prefix varchar2,p_id varchar2,p_filename varchar2) return varchar2 is
  v_folder varchar2(120);
  v_key varchar2(4000);
 begin
  v_folder:=substr(trim(both '-' from regexp_replace(p_filename,'[^A-Za-z0-9._-]+','-')),1,80);
  if v_folder is null then v_folder:='document'; end if;
  v_key:=p_prefix||v_folder||'/'||p_id||'/original/'||p_filename;
  if lengthb(v_key)>1024 then raise_application_error(-20021,'The object key is too long. Use a shorter file name.'); end if;
  return v_key;
 end;
 procedure put_original(p_base varchar2,p_key varchar2,p_file blob) is
  v_url varchar2(4000):=object_url(p_base,p_key);
 begin
  execute immediate q'~begin dbms_cloud.put_object(credential_name=>'OCI$RESOURCE_PRINCIPAL',object_uri=>:url,contents=>:contents); end;~'
    using v_url,p_file;
 end;
 procedure submit_zip(p_prefix varchar2,p_filename varchar2,p_file blob,p_object_key out varchar2) is
  v_url varchar2(4000); v_prefix varchar2(512);
  v_hash raw(32);
 begin
  check_file(p_file,p_filename,'.zip',48*1024*1024,'504B0304');
  begin
   select s.object_base_url,r.prefix into v_url,v_prefix from inv_settings s join inv_route r on r.prefix=p_prefix
    where s.id=1 and r.prefix<>s.source_prefix and substr(r.prefix,1,length(s.source_prefix))=s.source_prefix
     and exists (select 1 from inv_current_fields f where f.version_id=r.version_id);
  exception when no_data_found then raise_application_error(-20011,'Choose a template with fields for ZIP processing.');
  end;
  if v_url is null then raise_application_error(-20022,'The source bucket has not been configured.'); end if;
  p_object_key:=upload_key(v_prefix,lower(rawtohex(sys_guid())),p_filename);
  -- Register before PUT because the storage event may arrive before the browser response.
  v_hash:=dbms_crypto.hash(p_file,dbms_crypto.hash_sh256);
  insert into inv_batch_upload(object_key,content_sha256,owner_username)
   select p_object_key,v_hash,username from inv_access_actor;
  if sql%rowcount<>1 then raise_application_error(-20003,'Invalid application session.'); end if;
  delete from inv_batch_upload where created_at<=systimestamp-interval '1' day;
  commit;
  put_original(v_url,p_object_key,p_file);
 end;
 procedure validate_metadata(p_name varchar2,p_file blob,p_payload out clob,p_leaves out clob) is
  v_dest integer:=1; v_src integer:=1; v_context integer:=0; v_warning integer;
  v_valid number;
  v_root json_element_t;
  v_rows json_array_t:=json_array_t();
  procedure walk(node_ json_element_t,path_ varchar2,key_ varchar2,depth_ number) is
   obj_ json_object_t; arr_ json_array_t; keys_ json_key_list; step_ varchar2(32767);
   item_ json_object_t; val_ varchar2(32767); kind_ varchar2(12);
  begin
   if depth_>16 or lengthb(path_)>512 or lengthb(key_)>512 then raise value_error; end if;
   if node_.is_object then
    obj_:=treat(node_ as json_object_t);
    keys_:=obj_.get_keys;
    for i in 1..keys_.count loop
     if keys_(i) is null or regexp_like(keys_(i),'[[:cntrl:]]') then raise value_error; end if;
     step_:=case when regexp_like(keys_(i),'^[A-Za-z][A-Za-z0-9_]*$','c') then '.'||keys_(i)
            else '."'||replace(replace(keys_(i),'\','\\'),'"','\"')||'"' end;
     walk(obj_.get(keys_(i)),path_||step_,key_||step_,depth_+1);
    end loop;
   elsif node_.is_array then
    arr_:=treat(node_ as json_array_t);
    for i in 0..arr_.get_size-1 loop
     walk(arr_.get(i),path_||'['||to_char(i,'TM9')||']',key_||'[*]',depth_+1);
    end loop;
   else
    if v_rows.get_size>=1024 then raise value_error; end if;
    kind_:=case when node_.is_string then 'string' when node_.is_number then 'number'
                when node_.is_boolean then 'boolean' else 'null' end;
    item_:=json_object_t();
    item_.put('path',path_); item_.put('key',key_); item_.put('type',kind_);
    item_.put('value',node_);
    if node_.is_string and dbms_lob.getlength(item_.get_clob('value'))>2000 then raise value_error; end if;
    val_:=item_.get_string('value');
    if lengthb(val_)>2000 then raise value_error; end if;
    v_rows.append(item_);
   end if;
  end;
 begin
  if p_name is null or length(p_name)>255 or lower(substr(p_name,-5))<>'.json'
     or regexp_like(p_name,'[[:cntrl:]/\\]') or p_file is null
     or dbms_lob.getlength(p_file) not between 1 and 262144 then raise value_error; end if;
  dbms_lob.createtemporary(p_payload,true,dbms_lob.call);
  dbms_lob.converttoclob(p_payload,p_file,dbms_lob.lobmaxsize,v_dest,v_src,nls_charset_id('AL32UTF8'),v_context,v_warning);
  if v_warning<>0 then raise value_error; end if;
  select case when p_payload is json strict with unique keys then 1 else 0 end into v_valid from dual;
  if v_valid<>1 then raise value_error; end if;
  v_root:=json_element_t.parse(p_payload);
  if v_root.is_scalar then raise value_error; end if;
  walk(v_root,'$','$',0);
  p_leaves:=v_rows.to_clob;
 exception when others then
  raise_application_error(-20026,'Invalid JSON metadata. Check UTF-8, unique keys, structure and size.');
 end;
 procedure test_pdf(p_filename varchar2,p_file blob,p_test_id out varchar2,p_prefix varchar2 default null,
                    p_metadata_name varchar2 default null,p_metadata blob default null) is
  v_payload clob; v_leaves clob; v_metadata_key inv_direct_metadata.object_key%type;
  v_failure varchar2(32):='upload_unconfirmed';
  v_url inv_settings.object_base_url%type; v_prefix inv_settings.source_prefix%type;
  v_key inv_processing.object_key%type; v_count number; v_actor inv_operator.username%type; v_catalog number;
 begin
  check_file(p_file,p_filename,'.pdf',64*1024*1024,'255044462D');
  if p_metadata_name is not null or p_metadata is not null then
   validate_metadata(p_metadata_name,p_metadata,v_payload,v_leaves);
  end if;
  begin
   select s.object_base_url,r.prefix,r.version_id into v_url,v_prefix,v_catalog
    from inv_settings s join inv_route r on r.prefix=p_prefix
    where s.id=1 and r.prefix<>s.source_prefix and substr(r.prefix,1,length(s.source_prefix))=s.source_prefix
    for update of r.version_id;
  exception when no_data_found then raise_application_error(-20011,'Select a source folder with an active template.');
  end;
  if v_url is null then raise_application_error(-20022,'The source bucket has not been configured.'); end if;
  if dbms_lob.getlength(p_file)>12*1024*1024 then
   select count(*) into v_count from inv_templates where version_id=v_catalog
    and json_value(definition,'$.direct_mode')='segments';
   if v_count=0 then raise_application_error(-20021,'Extract PDFs cannot exceed 12 MiB.'); end if;
  end if;
  select username into v_actor from inv_operator where username=upper(sys_context('APEX$SESSION','APP_USER')) for update;
  select count(*) into v_count from inv_processing where actor=v_actor
   and state in ('QUEUED','RUNNING') and updated_at>systimestamp-interval '10' minute;
  if v_count>=5 then raise_application_error(-20023,'You have five active PDF tests. Wait for one to finish before starting another.'); end if;
  p_test_id:=lower(rawtohex(sys_guid()));
  v_key:=upload_key(v_prefix,p_test_id,p_filename);
  if v_payload is not null then
   if instr(v_key,'/',-1)+lengthb('metadata.json')>1024 then raise_application_error(-20026,'Object path too long.'); end if;
   v_metadata_key:=substr(v_key,1,instr(v_key,'/',-1))||'metadata.json';
  end if;
  savepoint direct_files;
  insert into inv_processing(test_id,actor,version_id,filename,object_key,docvlm_prompt)
   values(p_test_id,v_actor,v_catalog,p_filename,v_key,
          (select setting_value from inv_extraction_setting where setting_key='vision_prompt'));
  if v_metadata_key is not null then
   begin
    insert into inv_direct_metadata(test_id,filename,object_key,content_sha256,payload,leaves)
     values(p_test_id,p_metadata_name,v_metadata_key,dbms_crypto.hash(p_metadata,dbms_crypto.hash_sh256),
            json(v_payload),json(v_leaves));
   exception when others then rollback to direct_files; raise;
   end;
  end if;
  -- The Object Storage event may arrive before PUT returns to APEX.
  commit;
  begin
   if v_metadata_key is not null then
    v_failure:='metadata_unconfirmed';
    put_original(v_url,v_metadata_key,p_metadata);
    v_failure:='upload_unconfirmed';
   end if;
   put_original(v_url,v_key,p_file);
  exception when others then
   update inv_processing set state='ERROR',stage='ERROR',error_code=v_failure,updated_at=systimestamp
    where test_id=p_test_id and state='QUEUED';
   commit;
  end;
 end;
end;
/
create or replace package inv_test_worker authid definer as
 procedure claim(p_id varchar2,p_claim varchar2,p_file out blob,p_template out clob);
 procedure claim_object(p_id varchar2,p_claim varchar2,p_key varchar2,p_etag varchar2,p_version varchar2,p_template out clob);
 procedure start_document(p_id varchar2,p_claim varchar2,p_pages number,p_done out number,p_cache out clob);
 procedure checkpoint(p_id varchar2,p_claim varchar2,p_cache clob);
 procedure pause_document(p_id varchar2,p_claim varchar2);
 procedure stage(p_id varchar2,p_claim varchar2,p_stage varchar2);
 procedure save_page(p_id varchar2,p_claim varchar2,p_page number,p_width number,p_height number,p_image blob,p_total number,p_shown number,p_lines clob,p_method varchar2 default null,p_corrected number default 0,p_pending number default 0);
 procedure finish(p_id varchar2,p_claim varchar2,p_result clob,p_error varchar2);
end;
/
create or replace package body inv_test_worker as
 procedure claim(p_id varchar2,p_claim varchar2,p_file out blob,p_template out clob) is
 begin
  update inv_processing set state='RUNNING',stage='READ_PDF',claim_id=p_claim,updated_at=systimestamp
   where test_id=p_id and object_key is null and created_at>systimestamp-interval '1' day
    and (state='QUEUED' or (state='RUNNING' and updated_at<systimestamp-interval '5' minute));
  if sql%rowcount=1 then
   select p.file_data,inv_catalog.execution_definition(nvl(p.template_input,t.definition),p.docvlm_prompt)
    into p_file,p_template from inv_processing p join inv_templates t on t.version_id=p.version_id
    where p.test_id=p_id;
  end if;
 end;
 procedure claim_object(p_id varchar2,p_claim varchar2,p_key varchar2,p_etag varchar2,p_version varchar2,p_template out clob) is
 begin
  if p_etag is null then return; end if;
  update inv_processing set state='RUNNING',stage='READ_PDF',claim_id=p_claim,updated_at=systimestamp,
   object_etag=p_etag,object_version=p_version,error_code=null
   where test_id=p_id and object_key=p_key
    and (object_etag is null or (object_etag=p_etag and decode(object_version,p_version,1,0)=1))
    and (state='QUEUED' or (state='ERROR' and error_code='upload_unconfirmed')
      or (state='RUNNING' and updated_at<systimestamp-interval '5' minute));
  if sql%rowcount=1 then
   select inv_catalog.execution_definition(nvl(p.template_input,t.definition),p.docvlm_prompt)
    into p_template from inv_processing p join inv_templates t on t.version_id=p.version_id
    where p.test_id=p_id;
  end if;
 end;
 procedure start_document(p_id varchar2,p_claim varchar2,p_pages number,p_done out number,p_cache out clob) is
 begin
  update inv_processing set pages_total=p_pages,stage='SEGMENT_TEXT',updated_at=systimestamp
   where test_id=p_id and state='RUNNING' and claim_id=p_claim and p_pages>0
    and (pages_total is null or pages_total=p_pages) returning review_cache into p_cache;
  if sql%rowcount<>1 then raise_application_error(-20025,'Invalid document claim or page count.'); end if;
  select count(*) into p_done from inv_test_page where test_id=p_id;
 end;
 procedure checkpoint(p_id varchar2,p_claim varchar2,p_cache clob) is
 begin
  update inv_processing set review_cache=p_cache,stage='OCR',updated_at=systimestamp
   where test_id=p_id and state='RUNNING' and claim_id=p_claim and pages_total is not null;
  if sql%rowcount<>1 then raise_application_error(-20025,'Stale OCR checkpoint.'); end if;
 end;
 procedure pause_document(p_id varchar2,p_claim varchar2) is
 begin
  update inv_processing set state='QUEUED',claim_id=null,updated_at=systimestamp
   where test_id=p_id and state='RUNNING' and claim_id=p_claim and pages_total is not null;
  if sql%rowcount<>1 then raise_application_error(-20025,'Stale continuation.'); end if;
 end;
 procedure stage(p_id varchar2,p_claim varchar2,p_stage varchar2) is
 begin
  if p_stage not in ('OCR','EXTRACT_FIELDS','LOCATE_EVIDENCE','SEGMENT_TEXT') then raise_application_error(-20025,'The PDF test stage is invalid.'); end if;
  update inv_processing set stage=p_stage,updated_at=systimestamp where test_id=p_id and claim_id=p_claim and state='RUNNING';
 end;
 procedure finish(p_id varchar2,p_claim varchar2,p_result clob,p_error varchar2) is
  v_error varchar2(80):=p_error;
  v_text number;
 begin
  if v_error is null then
   select count(*) into v_text from inv_processing p
    where p.test_id=p_id and p.pages_total is not null
     and not exists (select 1 from inv_test_page g where g.test_id=p_id and g.ocr_shown>0);
   if v_text=1 then v_error:='no_document_text'; end if;
  end if;
  update inv_processing set state=case when v_error is null then 'DONE' else 'ERROR' end,
   stage=case when v_error is null then 'DONE' else 'ERROR' end,error_code=v_error,
   result_json=case when v_error is null then p_result end,review_cache=null,updated_at=systimestamp
   where test_id=p_id and claim_id=p_claim and state='RUNNING'
    and (p_error is not null or pages_total is null or
         pages_total=(select count(*) from inv_test_page where test_id=p_id));
  if sql%rowcount<>1 then raise_application_error(-20025,'Incomplete document or stale claim.'); end if;
  if v_error is not null then
   update inv_processing set file_data=null where test_id=p_id;
  end if;
 end;
 procedure save_page(p_id varchar2,p_claim varchar2,p_page number,p_width number,p_height number,p_image blob,p_total number,p_shown number,p_lines clob,p_method varchar2 default null,p_corrected number default 0,p_pending number default 0) is
  v_id varchar2(32);
 begin
  if dbms_lob.getlength(p_image)>262144 then raise_application_error(-20026,'The page preview exceeds the size limit.'); end if;
  update inv_processing set updated_at=systimestamp,review_cache=null
   where test_id=p_id and state='RUNNING' and claim_id=p_claim
    and (pages_total is null or (p_page<=pages_total and p_total=p_shown and
      p_page=(select nvl(max(page_no),0)+1 from inv_test_page where test_id=p_id)))
    returning test_id into v_id;
  if sql%rowcount<>1 then raise_application_error(-20025,'Invalid page checkpoint.'); end if;
  insert into inv_test_page(test_id,page_no,width_px,height_px,picture,ocr_total,ocr_shown,ocr_lines,text_method,corrected_lines,pending_lines)
   values(v_id,p_page,p_width,p_height,p_image,p_total,p_shown,p_lines,p_method,p_corrected,p_pending);
 end;
end;
/
create or replace view inv_v_upload_routes as
 select r.prefix,t.name,r.target_key
 from inv_route r join inv_v_active_templates t on t.version_id=r.version_id
 where r.prefix=t.prefix and t.field_count>0 and inv_ui.permitted('REVIEW')=1
/
create or replace view inv_v_test_templates as
 select name,prefix,is_default,coalesce(json_value(definition,'$.direct_mode'),'fields') direct_mode
 from inv_v_active_templates where inv_ui.permitted('REVIEW')=1
/
create or replace view inv_v_tests as
 select p.test_id,p.version_id,p.filename,
 case when state in ('QUEUED','RUNNING') and updated_at<systimestamp-interval '10' minute then 'ERROR' else state end state,
 case when state in ('QUEUED','RUNNING') and updated_at<systimestamp-interval '10' minute then 'ERROR' else stage end stage,
 p.created_at,p.updated_at,
 case when state in ('QUEUED','RUNNING') and updated_at<systimestamp-interval '10' minute then 'worker_timeout' else error_code end error_code,
 t.name template_name,
 case when state='DONE' and (p.object_etag is not null
       or (p.file_data is not null and p.created_at>systimestamp-interval '1' day)) then 1 else 0 end has_original,
 p.object_key,
 case when progress.pending_lines>0 or exists (select 1 from json_table(p.result_json,'$[*]' columns (
       field_key varchar2(64) path '$.key', method varchar2(8) path '$.method', status varchar2(12) path '$.status')) j
       join inv_execution_fields f on f.test_id=p.test_id and f.field_key=j.field_key
       where (j.method='genai' or j.status in ('ambiguous','invalid'))
         and not exists (select 1 from inv_direct_review a where a.test_id=p.test_id and a.field_key=j.field_key))
      then 1 else 0 end needs_review,
 p.history_hidden_at,a.is_owner,nvl(progress.pages_done,0) pages_done,p.pages_total,
 nvl(progress.corrected_lines,0) corrected_lines,nvl(progress.pending_lines,0) pending_lines
 from inv_processing p join inv_templates t on t.version_id=p.version_id
 join inv_access_direct a on a.test_id=p.test_id
 left join (
  select g.test_id,count(*) pages_done,sum(g.corrected_lines) corrected_lines,sum(g.pending_lines) pending_lines
  from inv_test_page g group by g.test_id
 ) progress on progress.test_id=p.test_id
/
create or replace view inv_v_test_pages as
 with pages as (
  select g.test_id,g.page_no,g.width_px,g.height_px,
   coalesce(g.text_method,case when g.ocr_total is null then 'native' else 'ocr' end) method,
   nvl(g.ocr_total,0) fragment_total,g.ocr_shown fragment_shown,
   case when g.ocr_total>g.ocr_shown then 1 else 0 end fragment_truncated
  from inv_test_page g join inv_v_tests v on v.test_id=g.test_id where v.state='DONE'
 )
 select test_id,page_no,width_px,height_px,method,case when method='ocr' then fragment_total else 0 end ocr_total,
  case when method='ocr' then fragment_shown else 0 end ocr_shown,
  case when method='ocr' then fragment_truncated else 0 end ocr_truncated,fragment_total,fragment_shown,fragment_truncated
 from pages
/
create or replace view inv_v_test_fragments as
 select g.test_id,g.page_no,j.fragment_no,j.text_value,j.evidence_box,j.text_truncated,v.method
 from inv_v_test_pages v join inv_test_page g on g.test_id=v.test_id and g.page_no=v.page_no
 cross apply json_table(g.ocr_lines,'$[*]' columns(fragment_no for ordinality,text_value varchar2(500 char) path '$.text',
 evidence_box varchar2(128) format json path '$.box',text_truncated number path '$.cut')) j
/
create or replace view inv_v_test_fields as
 select p.test_id,j.field_key,f.label,j.status,j.original_text,j.normalized_text,j.page_no,j.method,j.evidence,
 j.evidence_box,j.anchor_text,coalesce(a.approved_value,j.normalized_text,j.original_text) effective_value,
 case when a.test_id is not null then 'APROBADO'
      when j.method='genai' or j.status in ('ambiguous','invalid') then 'REVISAR'
      when j.status='found' then 'LEIDO' when j.status='absent' then 'ABSENT' else j.status end review_state,
 case when v.is_owner=1 and a.test_id is null and j.status='found' and j.method='genai'
           and trim(coalesce(j.normalized_text,j.original_text)) is not null then 1 else 0 end can_approve,f.required_flag,v.is_owner
 from inv_v_tests v join inv_processing p on p.test_id=v.test_id
 cross apply json_table(p.result_json,'$[*]' columns (
   field_key varchar2(64) path '$.key',status varchar2(12) path '$.status',original_text varchar2(2000 char) path '$.original',
   normalized_text varchar2(2000 char) path '$.normalized',page_no number path '$.page',method varchar2(8) path '$.method',
   evidence varchar2(250 char) path '$.evidence', evidence_box varchar2(128) format json path '$.box',
   anchor_text varchar2(250 char) path '$.anchor_text')) j
 join inv_execution_fields f on f.test_id=p.test_id and f.field_key=j.field_key
 left join inv_direct_review a on a.test_id=p.test_id and a.field_key=j.field_key
/
create or replace view inv_metadata_comparison as
 with mapped as (
  select d.test_id,m.field_key,coalesce(j.location_path,m.json_path) location_path,
         j.field_value json_value_text,j.value_type,m.json_type expected_type,
         p.original_text pdf_value,p.page_no,p.method,f.data_type,
         case when j.value_type<>'null' then trim(regexp_replace(j.field_value,'[[:space:]]+',' ')) end json_text,
         trim(regexp_replace(coalesce(p.normalized_text,p.original_text),'[[:space:]]+',' ')) pdf_text
  from inv_v_tests d join inv_direct_metadata a on a.test_id=d.test_id
  join inv_direct_mapping m on m.test_id=d.test_id
  join inv_execution_fields f on f.test_id=m.test_id and f.field_key=m.field_key
  left join inv_ai_metadata j on j.test_id=d.test_id
   and m.json_path=case when m.json_path=j.location_path then j.location_path else j.field_path end
  left join inv_v_test_fields p on p.test_id=d.test_id and p.field_key=m.field_key
   and p.status='found' and p.method in ('native','ocr')
  where d.state='DONE' and d.history_hidden_at is null
 ), comparable as (
  select mapped.*,
   case when data_type='currency' then
    case when regexp_like(json_text,'^-?[0-9]{1,30}(\.[0-9]{1,2})?$','c') then json_text
         when value_type='string' and regexp_like(json_text,'^-?([0-9]{1,3}(\.[0-9]{3}){1,9}|[0-9]{1,30}),[0-9]{1,2}$','c')
         then replace(replace(json_text,'.'),',','.') end
   end json_amount
  from mapped
 )
 select test_id,field_key,location_path,json_value_text,value_type,expected_type,pdf_value,page_no,method,
  case when json_text is null then case when pdf_text is null then 'missing_both' else 'missing_json' end
       when expected_type<>'any' and value_type<>expected_type then 'type_mismatch'
       when pdf_text is null then 'missing_pdf'
       when upper(json_text)=upper(pdf_text) then 'match'
       when data_type='date' and regexp_like(json_text,'^[0-9]{1,2}(/|-)[0-9]{1,2}\1[0-9]{4}$','c')
        and to_date(replace(json_text,'/','-') default null on conversion error,'FXFMDD-MM-YYYY')
          = to_date(pdf_text default null on conversion error,'FXYYYY-MM-DD') then 'match'
       when data_type='currency' and regexp_like(pdf_text,'^-?[0-9]{1,30}(\.[0-9]{1,2})?$','c')
        and to_number(json_amount default null on conversion error,'999999999999999999999999999999D99','NLS_NUMERIC_CHARACTERS=''.,''')
          = to_number(pdf_text default null on conversion error,'999999999999999999999999999999D99','NLS_NUMERIC_CHARACTERS=''.,''') then 'match'
       else 'different' end comparison
 from comparable
/
comment on table inv_metadata_comparison is 'Visible completed direct PDFs with JSON. Each mapped scalar compares against the original native or OCR extraction. Blank and null values count as missing.'
/
