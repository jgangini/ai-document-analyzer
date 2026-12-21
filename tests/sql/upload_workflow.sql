-- Run as INV_DATA in a disposable, seeded test database without an APEX session.
whenever sqlerror exit failure rollback
set serveroutput on
declare
  v_batch number; v_template number; v_target varchar2(64); v_run number; v_count number;
  v_done clob; v_fields clob; v_state varchar2(12); v_return varchar2(1024); v_file blob;
  v_key varchar2(100):='local-qa/'||lower(rawtohex(sys_guid()))||'.zip';
  procedure check_count(n number, expected number, label varchar2) is
  begin
    if n is null or n<>expected then raise_application_error(-20101,label); end if;
  end;
  procedure cleanup is
  begin
    delete from inv_result where run_id in (select r.run_id from inv_run r join inv_document d
      on d.document_id=r.document_id where d.batch_id=v_batch);
    delete from inv_doc_checkpoint where document_id in (select document_id from inv_document where batch_id=v_batch);
    delete from inv_run where document_id in (select document_id from inv_document where batch_id=v_batch);
    delete from inv_document where batch_id=v_batch;
    delete from inv_monitoring where batch_id=v_batch and object_key=v_key;
    commit;
  end;
begin
  check_count(inv_ui.permitted('REVIEW'),0,'A direct session may not act as an APEX operator');
  begin
    inv_upload.submit_zip('source/','test.zip',empty_blob(),v_return);
    raise_application_error(-20102,'Unauthenticated upload unexpectedly accepted');
  exception when others then if sqlcode<>-20003 then raise; end if;
  end;
  begin
    inv_upload.get_batch_zip(1,v_return,v_file);
    raise_application_error(-20113,'A direct session downloaded a batch ZIP');
  exception when no_data_found then null;
  end;
  select min(version_id) into v_template from inv_templates;
  select min(target_key) into v_target from inv_target;
  insert into inv_monitoring(object_key,etag,route_prefix,target_key,version_id)
    values(v_key,'qa','local-qa/',v_target,v_template) returning batch_id into v_batch;
  inv_ingest.index_members(v_batch,1,'["a.pdf","b.pdf"]',v_done);
  commit;
  select expected_docs into v_count from inv_monitoring where batch_id=v_batch;
  check_count(v_count,2,'Archive manifest must publish both PDFs before extraction');
  inv_ingest.start_member(v_batch,1,'a.pdf','qa',v_run);
  select count(*) into v_count from inv_doc_checkpoint c join inv_document d on d.document_id=c.document_id
    where d.batch_id=v_batch and c.finished_at is null;
  check_count(v_count,1,'Starting a PDF must publish its checkpoint');
  inv_ingest.fail_member(v_run,'fixture_error');
  commit;
  inv_ingest.index_members(v_batch,1,'["a.pdf","b.pdf"]',v_done);
  select count(*) into v_count from json_table(v_done,'$[*]' columns(member_name varchar2(100) path '$')) where member_name='a.pdf';
  check_count(v_count,1,'A failed PDF must be terminal on continuation');
  inv_ingest.start_member(v_batch,1,'b.pdf','qa',v_run);
  select json_arrayagg(json_object('key' value field_key,'status' value 'absent') returning clob)
    into v_fields from inv_template_fields where version_id=v_template;
  inv_ingest.save_fields(v_run,v_fields);
  inv_ingest.finish_batch(v_batch,1,2);
  select state into v_state from inv_monitoring where batch_id=v_batch;
  if v_state<>'REVIEW' then raise_application_error(-20103,'The batch must complete with review'); end if;
  select count(*) into v_count from inv_doc_checkpoint c join inv_document d on c.document_id=d.document_id
    where d.batch_id=v_batch and c.finished_at is not null;
  check_count(v_count,2,'Both documents, including the error, must be counted as completed');
  cleanup;
  dbms_output.put_line('PASS: direct-session denial, archive totals, document checkpoints, continuation, terminal errors.');
exception when others then
  rollback; cleanup; raise;
end;
/
declare
  v_test varchar2(32):=lower(rawtohex(sys_guid()));
  v_claim varchar2(32):=lower(rawtohex(sys_guid()));
  v_template number; v_count number; v_file blob; v_name varchar2(255);
begin
  select min(version_id) into v_template from inv_templates;
  insert into inv_processing(test_id,actor,version_id,filename,state,claim_id,file_data)
    values(v_test,'LOCAL-QA',v_template,'sample.pdf','RUNNING',v_claim,empty_blob());
  inv_test_worker.save_page(v_test,v_claim,1,100,200,empty_blob(),1,1,'[{"text":"Sample","box":[0.1,0.2,0.5,0.3],"cut":0}]','native');
  inv_test_worker.save_page(v_test,v_claim,2,100,200,empty_blob(),3,1,'[{"text":"Scan","box":[0.1,0.2,0.5,0.3],"cut":0}]');
  select count(*) into v_count from inv_test_page where test_id=v_test and
    ((page_no=1 and text_method='native' and ocr_total=1 and ocr_shown=1)
     or (page_no=2 and text_method is null and ocr_total=3 and ocr_shown=1));
  if v_count<>2 then raise_application_error(-20104,'Native or legacy OCR page metadata missing'); end if;
  inv_test_worker.finish(v_test,v_claim,'[]',null);
  select file_data into v_file from inv_processing where test_id=v_test;
  if v_file is null then raise_application_error(-20110,'Completed PDF original was discarded'); end if;
  begin
    inv_upload.get_test_pdf(v_test,v_name,v_file);
    raise_application_error(-20111,'A direct session downloaded a PDF');
  exception when no_data_found then null;
  end;
  update inv_processing set state='RUNNING' where test_id=v_test;
  inv_test_worker.finish(v_test,v_claim,null,'fixture_error');
  select file_data into v_file from inv_processing where test_id=v_test;
  if v_file is not null then raise_application_error(-20112,'Failed PDF original was retained'); end if;
  rollback;
  dbms_output.put_line('PASS: OCR page metadata and PDF original retention and access.');
exception when others then rollback; raise;
end;
/
declare
  v_root inv_route.prefix%type; v_prefix inv_route.prefix%type; v_other_prefix inv_route.prefix%type;
  v_hash varchar2(64); v_number number; v_count number; v_initial_count number;
  v_old_id number; v_new_id number; v_other_id number; v_duplicate_id number;
  v_batch number; v_existing_batch number; v_after_batch number; v_generation number; v_stored_route inv_route.prefix%type;
  v_old clob; v_current clob; v_definition clob; v_file blob;
  v_test varchar2(32):=lower(rawtohex(sys_guid()));
  v_original_key inv_monitoring.object_key%type;
  v_old_name varchar2(100); v_other_name varchar2(100):='QA Catalog '||v_test;
  v_current_key inv_template_fields.field_key%type; v_legacy_key inv_template_fields.field_key%type; v_legacy_required number;
  doc json_object_t; fields_ json_array_t; field_ json_object_t;
begin
  select source_prefix into v_root from inv_settings where id=1;
  v_prefix:=inv_catalog.default_prefix();
  v_original_key:=v_prefix||v_test||'-before.zip';
  v_old_id:=inv_catalog.current_id();
  select count(*) into v_initial_count from inv_templates;
  select name,version_no,inv_catalog.definition_hash(definition) into v_old_name,v_number,v_hash
    from inv_templates where version_id=v_old_id;
  inv_ingest.open_batch(v_original_key,'qa',null,v_batch,v_generation,v_old);
  if v_batch is null or json_value(v_old,'$.name')<>v_old_name then
    raise_application_error(-20105,'A new batch must use the template assigned to its route');
  end if;
  select route_prefix into v_stored_route from inv_monitoring where batch_id=v_batch;
  if v_stored_route<>v_prefix then
    raise_application_error(-20105,'The batch must record its template prefix');
  end if;
  insert into inv_processing(test_id,actor,version_id,filename,file_data)
    values(v_test,'LOCAL-QA',v_old_id,'sample.pdf',empty_blob());

  doc:=json_object_t.parse(v_old);
  doc.put('version',99);
  fields_:=treat(doc.get('fields') as json_array_t);
  field_:=treat(fields_.get(0) as json_object_t);
  field_.put('label','QA verified template change');
  inv_catalog.save_template(doc.to_clob(),v_new_id,v_old_id,v_hash);
  inv_catalog.save_template(doc.to_clob(),v_duplicate_id,v_new_id);
  select count(*) into v_count from inv_templates where name=v_old_name and version_no=v_number and version_id=v_new_id;
  if v_count<>1 or v_new_id<>v_old_id or v_new_id<>inv_catalog.current_id() or v_new_id<>v_duplicate_id then
    raise_application_error(-20106,'An edit must preserve the template ID, number and route');
  end if;
  begin
    inv_catalog.save_template(v_old,v_duplicate_id,v_old_id,v_hash);
    raise_application_error(-20106,'A stale edit unexpectedly overwrote the template');
  exception when others then if sqlcode<>-20011 then raise; end if;
  end;

  doc.put('name',v_other_name);
  v_legacy_key:=field_.get_string('key');
  field_.put('applicability','conditional');
  inv_catalog.save_template(doc.to_clob(),v_other_id,null);
  select t.definition,f.required_flag into v_definition,v_legacy_required
   from inv_templates t join inv_template_fields f on f.version_id=t.version_id
   where t.version_id=v_other_id and f.field_key=v_legacy_key;
  if nvl(json_value(v_definition,'$.fields[0].applicability'),'missing')<>'optional' or v_legacy_required<>0 then
    raise_application_error(-20106,'A legacy conditional field must be saved as optional');
  end if;
  v_other_prefix:=v_root||'qa-catalog-'||v_test||'/';
  inv_ingest.open_batch(v_other_prefix||'sample.zip','qa',null,v_existing_batch,v_generation,v_current);
  select version_id,route_prefix into v_duplicate_id,v_stored_route from inv_monitoring where batch_id=v_existing_batch;
  if v_duplicate_id<>v_other_id or v_stored_route<>v_other_prefix or v_new_id<>inv_catalog.current_id() then
    raise_application_error(-20106,'A second named route must select its own version and preserve the default');
  end if;

  doc.put('name','QA Catalog!'||v_test);
  begin
    inv_catalog.save_template(doc.to_clob(),v_duplicate_id,null);
    raise_application_error(-20106,'A conflicting source path unexpectedly accepted a second template');
  exception when others then if sqlcode<>-20005 then raise; end if;
  end;

  inv_ingest.open_batch(v_prefix||v_test||'-after.zip','qa',null,v_existing_batch,v_generation,v_current);
  v_after_batch:=v_existing_batch;
  if v_existing_batch is null or json_value(v_current,'$.fields[0].label')<>'QA verified template change'
     or json_value(v_current,'$.version') is not null then
    raise_application_error(-20107,'New batches use the updated route template without a public version');
  end if;
  inv_ingest.open_batch(v_root||v_test||'-unmapped.zip','qa',null,v_existing_batch,v_generation,v_current);
  if v_existing_batch is not null then
    raise_application_error(-20107,'New root files must have a template prefix');
  end if;
  inv_ingest.open_batch(v_root||v_test||'/unmapped.zip','qa',null,v_existing_batch,v_generation,v_current);
  if v_existing_batch is not null then
    raise_application_error(-20107,'An unknown folder must not use the default template');
  end if;

  inv_ingest.open_batch(v_original_key,'qa',null,v_existing_batch,v_generation,v_definition);
  if v_existing_batch<>v_batch or dbms_lob.compare(v_definition,v_old)<>0 then
    raise_application_error(-20108,'A running batch must keep its original template');
  end if;
  inv_test_worker.claim(v_test,lower(rawtohex(sys_guid())),v_file,v_definition);
  if v_definition is null or dbms_lob.compare(v_definition,v_old)<>0 then
    raise_application_error(-20109,'A queued PDF test must keep its original template');
  end if;
  -- A second edit replaces all current fields without changing either prior execution.
  doc:=json_object_t.parse('{"fields":[{"key":"qa_replacement","label":"Replacement","type":"string","labels":["QA"],"applicability":"optional"}]}');
  doc.put('name','QA Rename '||v_test);
  select inv_catalog.definition_hash(definition) into v_hash from inv_templates where version_id=v_old_id;
  inv_catalog.save_template(doc.to_clob(),v_new_id,v_old_id,v_hash);
  select count(*) into v_count from inv_templates;
  if v_count<>v_initial_count+1 or v_new_id<>v_old_id or inv_catalog.default_prefix()<>v_prefix then
    raise_application_error(-20110,'Only the explicitly added template may grow the catalog');
  end if;
  select count(*),min(field_key) into v_count,v_current_key from inv_current_fields where version_id=v_old_id;
  if v_count<>1 or v_current_key<>'qa_replacement' then raise_application_error(-20110,'Incorrect active fields'); end if;
  select count(*) into v_count from inv_execution_fields where field_key=v_legacy_key and
    (test_id=v_test or batch_id=v_batch or (batch_id=v_after_batch and label='QA verified template change'));
  if v_count<>3 then raise_application_error(-20110,'Original PDF and ZIP fields were lost'); end if;
  rollback;
  dbms_output.put_line('PASS: template prefixes, rejection of unmapped objects, collisions and preserved execution inputs.');
exception when others then rollback; raise;
end;
/
