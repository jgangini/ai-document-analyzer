declare
 v_group number;
 v_grant number;
 v_other number;
 v_doc number;
 v_result number;
 v_batch number;
 v_external number;
 v_version number;
 v_gen number;
 v_limit number;
 v_owner_epoch number;
 v_reader_epoch number;
 v_digest raw(32):=dbms_crypto.hash(utl_raw.cast_to_raw('expected ZIP'),dbms_crypto.hash_sh256);
 v_board number;
 v_thread varchar2(32);
 v_turn varchar2(32);
 v_name varchar2(255);
 v_blob blob;
 v_reply clob;
 v_definition clob;
 procedure expect(ok boolean,msg varchar2) is
 begin
  if ok is null or not ok then raise_application_error(-20101,msg); end if;
 end;
 procedure count_visible(direct_count number,batch_count number) is
  n number;
 begin
  select count(*) into n from inv_v_tests where test_id='acl.direct';
  expect(n=direct_count,'Direct visibility mismatch');
  select count(*) into n from inv_access_files where document_ref='Direct:acl.direct' and generation=1
   and version_id=v_version and test_id='acl.direct' and document_id is null;
  expect(n=direct_count,'Direct reference mismatch');
  select count(*) into n from graph_table(inv_document_graph
   match (d is visible_pdf)-[e is extracted_with]->(t is template_version)
   columns (d.document_ref as ref_id,d.generation as gen,t.version_id as version_id)) g
   where g.ref_id='Direct:acl.direct' and g.gen=1 and g.version_id=v_version;
  expect(n=direct_count,'Graph bypassed direct access');
  select count(*) into n from graph_table(inv_document_graph
   match (d is visible_pdf)-[e is extracted_with]->(t is template_version)
   columns (d.document_ref as ref_id,t.version_id as version_id)) g
   join inv_document d on g.ref_id='Batch:'||to_char(d.document_id,'TM9') and g.version_id=d.version_id
   where d.batch_id=v_batch;
  expect(n=batch_count,'Graph bypassed archive member access');
  select count(*) into n from inv_access_files f join inv_monitoring b on f.batch_id=b.batch_id
   where f.batch_id=v_batch and f.document_ref='Batch:'||to_char(f.document_id,'TM9')
    and f.generation=b.generation and f.etag=b.etag and f.version_id=b.version_id and f.test_id is null;
  expect(n=batch_count,'Batch reference or revision mismatch');
  select count(*) into n from inv_v_documents where batch_id=v_batch;
  expect(n=batch_count,'Batch members visibility mismatch');
  select count(*) into n from inv_v_results where batch_id=v_batch and field_key='qa_amount';
  expect(n=batch_count,'Batch evidence visibility mismatch');
  select count(*) into n from inv_ai_amounts where source='Batch';
  expect(n=batch_count,'Batch monetary scope mismatch');
  select nvl(sum(document_count),0) into n from inv_ai_monitoring where source='Batch';
  expect(n=batch_count,'Batch aggregate leaked document count');
 end;
begin
 sys.proof_session.use_session('LOCAL_A','111');
 insert into inv_operator(username,permission) values('READER','REVIEW');
 insert into inv_operator(username,permission) values('STRANGER','ADMIN');
 select batch_id,version_id into v_batch,v_version from inv_monitoring where object_key='source/qa/second.zip';
 select min(document_id) into v_doc from inv_document where batch_id=v_batch;
 select result_id into v_result from inv_v_results where document_id=v_doc and field_key='qa_amount';
 insert into inv_processing(test_id,actor,version_id,filename,file_data,state,result_json)
 values('acl.direct','LOCAL_A',v_version,'demo.pdf',empty_blob(),'DONE',
  '[{"key":"qa_amount","status":"found","method":"genai","original":"private evidence"}]');
 insert into inv_test_page(test_id,page_no,width_px,height_px,picture) values('acl.direct',1,10,10,empty_blob());
 insert into inv_processing(test_id,actor,version_id,filename,object_key,state)
 values('acl.route','LOCAL_A',v_version,'inside.pdf','source/qa/one/inside.pdf','DONE');
 insert into inv_processing(test_id,actor,version_id,filename,object_key,state)
 values('acl.neighbor','LOCAL_A',v_version,'outside.pdf','source/qa2/outside.pdf','DONE');
 inv_users.create_group('Support',v_group);
 inv_users.set_membership(v_group,'READER','Y');
 v_owner_epoch:=inv_access.current_epoch;
 expect(json_exists(inv_users.groups_json('READER'),'$[*]?(@.name == "Support" && @.member == "Y")'),'Group membership not available to admin');
 v_reply:=inv_access.pdf_sharing('acl.direct',null,'choices');
 expect(json_exists(v_reply,'$[*]?(@.kind == "user" && @.name == "READER")')
   and json_exists(v_reply,'$[*]?(@.kind == "group" && @.name == "Support")')
   and not json_exists(v_reply,'$[*]?(@.name == "LOCAL_A")'),'Reader selector should exclude the owner');
 savepoint before_system_share;
 expect(json_exists(v_reply,'$[*]?(@.kind == "group" && @.name == "Administrators")'),'Missing system group');
 v_reply:=inv_access.pdf_sharing('acl.direct',null,'add','group','Administrators');
 v_grant:=json_value(v_reply,'$[0].id' returning number);
 expect(json_value(v_reply,'$[0].name')='Administrators' and json_value(v_reply,'$[0].kind')='Group','System grant not listed');
 v_reply:=inv_access.pdf_sharing('acl.direct',null,'choices');
 expect(not json_exists(v_reply,'$[*]?(@.name == "Administrators")'),'Duplicate system group choice');
 begin
  v_reply:=inv_access.pdf_sharing('acl.direct',null,'add','group','Administrators');
  raise_application_error(-20101,'Duplicate administrator grant accepted');
 exception when others then if sqlcode<>-20061 then raise; end if; end;
 begin
  inv_access.share_read(v_limit,p_group_id=>0,p_batch_id=>v_batch);
  raise_application_error(-20101,'System grant allowed for entire archive');
 exception when others then if sqlcode<>-20060 then raise; end if; end;
 v_reply:=inv_access.pdf_sharing(null,v_doc,'add','group','Administrators');
 v_other:=json_value(v_reply,'$[0].id' returning number);
 sys.proof_session.use_session('STRANGER','112');
 count_visible(1,1);
 select count(*) into v_limit from inv_v_tests where test_id='acl.direct' and is_owner=0;
 expect(v_limit=1,'Group reader became owner');
 sys.proof_session.use_session('READER','113');
 count_visible(0,0);
 sys.proof_session.use_session('LOCAL_A','111');
 inv_users.save_user('STRANGER','REVIEW','Y',null,null,'[]');
 sys.proof_session.use_session('STRANGER','112');
 count_visible(0,0);
 sys.proof_session.use_session('LOCAL_A','111');
 inv_users.save_user('STRANGER','ADMIN','Y',null,null,'[]');
 sys.proof_session.use_session('STRANGER','112');
 count_visible(1,1);
 v_reader_epoch:=inv_access.current_epoch;
 sys.proof_session.use_session('LOCAL_A','111');
 v_reply:=inv_access.pdf_sharing('acl.direct',null,'remove',p_grant_id=>v_grant);
 v_reply:=inv_access.pdf_sharing('acl.direct',null,'choices');
 expect(json_exists(v_reply,'$[*]?(@.name == "Administrators")'),'System group unavailable after withdrawal');
 sys.proof_session.use_session('STRANGER','112');
 count_visible(0,1);
 expect(inv_access.current_epoch>v_reader_epoch,'Withdrawal did not invalidate administrator history');
 sys.proof_session.use_session('LOCAL_A','111');
 v_reply:=inv_access.pdf_sharing(null,v_doc,'remove',p_grant_id=>v_other);
 sys.proof_session.use_session('STRANGER','112');
 count_visible(0,0);
 sys.proof_session.use_session('LOCAL_A','111');
 rollback to before_system_share;
 v_reply:=inv_access.pdf_sharing('acl.direct',null,'add','group','support');
 v_grant:=json_value(v_reply,'$[0].id' returning number);
 expect(json_value(v_reply,'$[0].name')='Support','Owner cannot list direct group grant');
 v_reply:=inv_access.pdf_sharing('acl.direct',null,'choices');
 expect(not json_exists(v_reply,'$[*]?(@.name == "Support")'),'Already granted group was selectable');
 v_reply:=inv_access.pdf_sharing(null,v_doc,'add','user','reader');
 v_other:=json_value(v_reply,'$[0].id' returning number);
 expect(json_value(v_reply,'$[0].name')='READER','Owner cannot list member grant');
 inv_access.share_read(v_limit,p_username=>'READER',p_test_id=>'acl.direct');
 v_reply:=inv_access.effective_access('reader');
 expect(json_value(v_reply,'$.documents')='2' and json_value(v_reply,'$.archives')='0'
   and json_value(v_reply,'$.paths[0].count')='2' and json_value(v_reply,'$.paths[1].group')='Support',
   'Effective rights double counted or lost grant paths');
 inv_access.withdraw(v_limit);
 savepoint before_disable;
 inv_users.set_active('READER','N');
 v_reply:=inv_access.effective_access('READER');
 expect(json_value(v_reply,'$.active')='N' and json_value(v_reply,'$.documents')='0'
   and json_value(v_reply,'$.archives')='0' and not json_exists(v_reply,'$.paths[0]'),
   'Inactive account retained effective rights');
 rollback to before_disable;
 begin
  v_reply:=inv_access.pdf_sharing(null,v_doc,'remove',p_grant_id=>v_grant);
  raise_application_error(-20101,'Wrong PDF permission removed');
 exception when others then if sqlcode<>-20060 then raise; end if; end;
 sys.proof_session.use_session('STRANGER','112');
 count_visible(0,0);
 begin
  inv_access.share_read(v_limit,p_username=>'STRANGER',p_document_id=>v_doc);
  raise_application_error(-20101,'Administrator implicitly shared another owner document');
 exception when others then if sqlcode<>-20060 then raise; end if; end;
 sys.proof_session.use_session('READER','113');
 begin
  v_reply:=inv_access.effective_access('LOCAL_A');
  raise_application_error(-20101,'Non-admin viewed effective rights');
 exception when others then if sqlcode<>-20003 then raise; end if; end;
 count_visible(1,1);
 begin
  v_reply:=inv_access.pdf_sharing(null,v_doc,'list');
  raise_application_error(-20101,'Reader enumerated document grants');
 exception when others then if sqlcode<>-20060 then raise; end if; end;
 begin
  v_reply:=inv_access.pdf_sharing(null,v_doc,'choices');
  raise_application_error(-20101,'Reader enumerated sharing candidates');
 exception when others then if sqlcode<>-20060 then raise; end if; end;
 select count(*) into v_limit from inv_v_batches where batch_id=v_batch and can_download=0
  and expected_docs=1 and processed_docs=1 and is_owner=0 and object_key not like 'source/%';
 expect(v_limit=1,'Partial archive exposed its key or totals');
 select count(*) into v_limit from inv_v_test_fields where test_id='acl.direct' and can_approve=0 and is_owner=0;
 expect(v_limit=1,'Shared direct field enabled review');
 inv_upload.get_test_pdf('acl.direct',v_name,v_blob);
 expect(v_name='demo.pdf','Shared original unavailable');
 v_blob:=inv_upload.test_page_content('acl.direct',1);
 expect(v_blob is not null,'Shared preview unavailable');
 begin
  inv_ui.approve(v_result,0,'wrong','read only');
  raise_application_error(-20101,'Reader changed a batch result');
 exception when no_data_found then null; end;
 begin
  inv_ui.retry_batch(v_batch);
  raise_application_error(-20101,'Reader requested a retry');
 exception when no_data_found then null; end;
 begin
  inv_access.share_read(v_limit,p_group_id=>v_group,p_test_id=>'acl.direct');
  raise_application_error(-20101,'Reader delegated access');
 exception when others then if sqlcode<>-20060 then raise; end if; end;
 begin
  inv_access.assign_batch(v_batch,'READER');
  raise_application_error(-20101,'Reader assigned a batch');
 exception when others then if sqlcode<>-20003 then raise; end if; end;
 update inv_settings set object_base_url='https://fixture.invalid/' where id=1;
 begin
  inv_upload.get_batch_zip(v_batch,v_name,v_blob);
  raise_application_error(-20101,'Reader of a single PDF got the archive');
 exception when no_data_found then null; end;
 dbms_cloud_ai.fixture_answer:='{"sql":"Count batch documents"}';
 dbms_cloud_ai.fixture_sql:=q'~select count(*) as total from inv_ai_documents where source='Batch'~';
 v_reply:=inv_query_history.ask('Cuantos documentos hay en los lotes');
 v_thread:=json_value(v_reply,'$.conversationId');
 expect(json_value(v_reply,'$.rows[0].TOTAL' returning number)=1,'Assistant returned another member');
 -- An existing dashboard answer remains governed by its thread's access epoch.
 v_turn:=rawtohex(sys_guid());
 v_reply:=inv_query.run_filters('{"metric":"documents","source":"Batch"}');
 insert into inv_query_turn(turn_id,thread_id,question,answer) values(v_turn,v_thread,'Shared count',v_reply);
 v_reply:=inv_query_history.restore(v_thread);
 select count(*) into v_limit from json_table(v_reply,'$.documents[*]' columns(ref varchar2(255) path '$.id'));
 expect(v_limit=2,'Chat graph must include exactly the direct grant and the shared batch member');
 select count(*) into v_limit from json_table(v_reply,'$.documents[*]' columns(ref varchar2(255) path '$.id'))
  where ref='Batch:'||to_char(v_doc,'TM9');
 expect(v_limit=1,'Incorrect batch graph matches');
 v_board:=json_value(inv_dashboards.create_dashboard('Access QA'),'$.id' returning number);
 v_reply:=inv_dashboards.pin_tile(v_board,'Shared count','total',inv_query_history.dashboard_answer(v_turn),'REVIEW');
 expect(json_exists(inv_dashboards.read_dashboard(v_board),'$.tiles[0].result.rows[0]'),'Missing initial tile');
 sys.proof_session.use_session('LOCAL_A','111');
 inv_users.set_membership(v_group,'READER','N');
 expect(json_value(inv_access.effective_access('READER'),'$.documents')='1','Revoked group still counted');
 expect(inv_access.current_epoch=v_owner_epoch,'Changed unrelated owner history');
 sys.proof_session.use_session('READER','113');
 count_visible(0,1);
 v_reply:=inv_query_history.restore(v_thread);
 select count(*),max(ref) into v_limit,v_name from json_table(v_reply,'$.documents[*]' columns(ref varchar2(255) path '$.id'));
 expect(v_limit=1 and v_name='Batch:'||to_char(v_doc,'TM9'),'Chat graph kept the revoked group document');
 begin
  inv_upload.get_test_pdf('acl.direct',v_name,v_blob);
  raise_application_error(-20101,'Revoked original was readable');
 exception when no_data_found then null; end;
 begin
  v_blob:=inv_upload.test_page_content('acl.direct',1);
  raise_application_error(-20101,'Revoked preview was readable');
 exception when no_data_found then null; end;
 expect(not json_exists(inv_query_history.restore(v_thread),'$.turns[0]'),'Stale history was returned');
 expect(not json_exists(inv_dashboards.read_dashboard(v_board),'$.tiles[0].result.rows[0]'),'Stale snapshot was returned');
 expect(json_value(inv_query_history.ask('Y ahora',v_thread),'$.status')='stale','Old conversation survived revision');
 begin
  v_reply:=inv_query_history.dashboard_answer(v_turn);
  raise_application_error(-20101,'Stale answer was reusable');
 exception when no_data_found then null; end;
 sys.proof_session.use_session('LOCAL_A','111');
 inv_access.withdraw(v_other);
 inv_users.set_membership(v_group,'READER','Y');
 sys.proof_session.use_session('READER','114');
 count_visible(1,0);
 expect(not json_exists(inv_query_history.restore(v_thread),'$.turns[0]'),'Old thread revived');
 select count(*) into v_limit from user_procedures where object_name='INV_QUERY_HISTORY' and procedure_name='IMPORT_THREAD';
 expect(v_limit=0,'A transcript import could bypass revoked access');
 sys.proof_session.use_session('LOCAL_A','111');
 v_reply:=inv_access.pdf_sharing('acl.direct',null,'remove',p_grant_id=>v_grant);
 expect(dbms_lob.getlength(v_reply)=2,'Grant not removed by owner');
 inv_access.share_read(v_other,p_username=>'READER',p_folder=>'source/qa/');
 v_reply:=inv_access.effective_access('READER');
 expect(json_value(v_reply,'$.paths[0].scope')='Folder' and json_value(v_reply,'$.archives' returning number)>=1,
   'Folder did not include archive access');
 sys.proof_session.use_session('READER','114');
 select count(*) into v_limit from inv_v_tests where test_id like 'acl.%';
 expect(v_limit=1,'Folder matched sibling or missing path');
 count_visible(0,2);
 sys.proof_session.use_session('LOCAL_A','111');
 inv_access.withdraw(v_other);
 inv_access.share_read(v_other,p_group_id=>v_group,p_version_id=>v_version);
 select json_object('groups' value inv_users.groups_json('READER') format json,
   'access' value inv_access.effective_access('READER') format json returning clob) into v_reply from dual;
 expect(json_exists(v_reply,'$.groups[*]?(@.name == "Support" && @.member == "Y")')
   and json_value(v_reply,'$.access.paths[0].scope')='Template version'
   and json_value(v_reply,'$.access.paths[0].group')='Support','Invalid Groups response');
 sys.proof_session.use_session('READER','114');
 count_visible(1,2);
 savepoint before_hide;
 v_reply:=inv_query_history.ask('Cuantos documentos hay en los lotes');
 v_thread:=json_value(v_reply,'$.conversationId');
 expect(json_value(v_reply,'$.rows[0].TOTAL' returning number)=2,'Expected both shared batch members');
 v_board:=json_value(inv_dashboards.create_dashboard('Before hide'),'$.id' returning number);
 v_reply:=inv_dashboards.pin_tile(v_board,'Before hide','total',inv_query.run_filters('{"metric":"documents","source":"Batch"}'),'REVIEW');
 expect(json_exists(inv_dashboards.read_dashboard(v_board),'$.tiles[0].result.rows[0]'),'Missing original tile');
 sys.proof_session.use_session('LOCAL_A','111');
 inv_ui.hide_execution('Batch',to_char(v_batch));
 sys.proof_session.use_session('READER','114');
 count_visible(1,0);
 expect(not json_exists(inv_query_history.restore(v_thread),'$.turns[0]'),'Hidden batch history returned');
 expect(not json_exists(inv_dashboards.read_dashboard(v_board),'$.tiles[0].result.rows[0]'),'Hidden batch snapshot returned');
 v_reader_epoch:=inv_access.current_epoch;
 sys.proof_session.use_session('LOCAL_A','111');
 insert into inv_processing(test_id,actor,version_id,filename,state)
 values(rpad('a',32,'a'),'LOCAL_A',v_version,'hide.pdf','DONE');
 inv_ui.hide_execution('Direct',rpad('a',32,'a'));
 expect(inv_access.current_epoch=v_owner_epoch,'Hide invalidated the owner');
 sys.proof_session.use_session('READER','114');
 expect(inv_access.current_epoch=v_reader_epoch+1,'Hidden direct PDF did not invalidate version readers');
 rollback to before_hide;
 sys.proof_session.use_session('LOCAL_A','111');
 inv_access.withdraw(v_other);
 sys.proof_session.use_session('READER','114');
 count_visible(0,0);
 insert into inv_batch_upload(object_key,content_sha256,owner_username) values('source/qa/reserved.zip',v_digest,'READER');
 inv_ingest.open_batch('source/qa/reserved.zip','e2',null,v_external,v_gen,v_definition);
 inv_ingest.match_upload(v_external,v_gen,hextoraw('AA'));
 select count(*) into v_limit from inv_v_batches where batch_id=v_external;
 expect(v_limit=0,'Out of order ZIP event inherited a different owner');
 sys.proof_session.use_session('LOCAL_A','111');
 begin
  inv_access.assign_batch(v_external,'READER');
  raise_application_error(-20101,'Admin replaced an outstanding upload receipt');
 exception when others then if sqlcode<>-20060 then raise; end if; end;
 sys.proof_session.use_session('READER','114');
 inv_ingest.open_batch('source/qa/reserved.zip','e1',null,v_external,v_gen,v_definition);
 inv_ingest.match_upload(v_external,v_gen,v_digest);
 select count(*) into v_limit from inv_access_batches where batch_id=v_external and is_owner=1;
 expect(v_limit=1,'Registered upload lost its owner');
 inv_ingest.open_batch('source/qa/reserved.zip','e2',null,v_external,v_gen,v_definition);
 inv_ingest.match_upload(v_external,v_gen,v_digest);
 select count(*) into v_limit from inv_v_batches where batch_id=v_external;
 expect(v_limit=0,'Owner carried over to another revision');
 sys.proof_session.use_session('LOCAL_A','111');
 v_reply:=inv_access.unassigned_batches();
 expect(json_value(v_reply,'$[0].batchId' returning number)=v_external,'Unassigned batch missing');
 inv_access.assign_batch(v_external,'READER');
 select count(*) into v_limit from inv_monitoring where batch_id=v_external and owner_username='READER'
  and owner_assigned_by='LOCAL_A' and owner_assigned_at is not null;
 expect(v_limit=1,'Missing manual ownership audit');
 begin
  inv_access.assign_batch(v_external,'STRANGER');
  raise_application_error(-20101,'Reassigned an owned batch');
 exception when others then if sqlcode<>-20060 then raise; end if; end;
 sys.proof_session.use_session('READER','114');
 select count(*) into v_limit from inv_access_batches where batch_id=v_external and is_owner=1;
 expect(v_limit=1,'Explicitly assigned batch not visible to its owner');
 begin
  v_reply:=inv_access.unassigned_batches();
  raise_application_error(-20101,'Reader enumerated unassigned batches');
 exception when others then if sqlcode<>-20003 then raise; end if; end;
 sys.proof_session.use_session('READER',null);
 count_visible(0,0);
 rollback;
 dbms_output.put_line('PASS: ACL Direct/Batch, groups, single member, folders, versions, read-only, cache revocation, upload ownership');
end;
/
