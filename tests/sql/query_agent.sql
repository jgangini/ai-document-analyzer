-- Run only in a disposable Oracle instance with the local proof_session context.
declare
 v_ver number;
 v_changed_version number;
 v_private_version number;
 v_result clob;
 v_count number;
 v_chat_calls number;
 v_batch number;
 v_grant_id number;
 v_doc number;
 v_run number;
 v_generation number;
 v_definition clob;
 v_pdf blob;
 v_statement varchar2(2000);
 v_total number;
 v_dashboard number;
 v_tile number;
 v_catalog_tile number;
 v_admin_dashboard number;
 v_admin_tile number;
 v_amount_answer clob;
 v_catalog_answer clob;
 v_admin_answer clob;
 v_original_filters inv_dashboard_tile.filters%type;
 v_saved_at varchar2(100);
 v_prompt varchar2(1000):=unistr('Prioriza la descripci\00F3n')||chr(10)||'Conserva la evidencia';
 procedure check_number(actual number,expected number,label varchar2) is
 begin
  if actual is null or actual<>expected then raise_application_error(-20101,label); end if;
 end;
 procedure check_text(actual varchar2,expected varchar2,label varchar2) is
 begin
  if actual is null or actual<>expected then raise_application_error(-20101,label); end if;
 end;
begin
 insert into inv_settings(id,source_prefix) values(1,'source/');
 insert into inv_operator(username,permission) values('LOCAL_A','ADMIN');
 insert into inv_operator(username,permission) values('LOCAL_B','REVIEW');
 insert into inv_templates(name,version_no,definition) values('Synthetic template',1,
   '{"fields":[{"key":"qa_amount","definition":"Configured amount meaning","labels":["Printed amount label"]}]}')
 returning version_id into v_ver;
 insert into inv_template_fields values(v_ver,'qa_amount','Synthetic amount','currency',1);
 insert into inv_target values('QA','Synthetic target');
 insert into inv_route values('source/qa/',v_ver,'QA');
 insert into inv_processing(test_id,actor,version_id,filename,state)
 values('synthetic.one','LOCAL_B',v_ver,'private-fixture-a.pdf','DONE');
 insert into inv_processing(test_id,actor,version_id,filename,state)
 values('synthetic.two','LOCAL_A',v_ver,'private-fixture-b.pdf','DONE');
 insert into inv_processing(test_id,actor,version_id,filename,state,result_json)
 values('synthetic.review','LOCAL_B',v_ver,'fixture-review.pdf','DONE',
        '[{"key":"qa_amount","method":"genai","status":"found"}]');
 insert into inv_processing(test_id,actor,version_id,filename,state,updated_at)
 values('synthetic.timeout','LOCAL_B',v_ver,'fixture-timeout.pdf','RUNNING',systimestamp-interval '12' minute);
 commit;
 begin
  v_result:=inv_query.ask('How many?');
  raise_application_error(-20101,'Query without a registered session was permitted');
 exception when others then if sqlcode<>-20003 then raise; end if;
 end;
 sys.proof_session.use_session('LOCAL_A','41');
 update inv_settings set vision_model_inventory='{"models":[
    {"id":"fixture.vision","access":"HOSTED"},
    {"id":"fixture.replacement","access":"HOSTED"},
    {"id":"google.gemini-2.5-flash","access":"PROXY"},
    {"id":"fixture.external","access":"PROXY"}]}' where id=1;
 for rejected in (select 'google.gemini-2.5-flash' model_id from dual
                  union all select 'fixture.external' from dual
                  union all select 'fixture.unknown' from dual
                  union all select null from dual) loop
  begin
   inv_vision_settings.save(rejected.model_id,null,'Do not store');
   raise_application_error(-20101,'Unconfirmed or unsupported model accepted');
  exception when others then if sqlcode<>-20029 then raise; end if;
  end;
 end loop;
 select count(*) into v_count from inv_extraction_setting;
 check_number(v_count,0,'A rejected vision choice modified settings');
 update inv_settings set object_base_url='https://objectstorage.us-ashburn-1.oraclecloud.com/',
  deployment_compartment_id='ocid1.compartment.oc1..fixture' where id=1;
 v_result:=inv_vision_settings.extraction_snapshot();
 check_text(json_value(v_result,'$.enabled'),'N','Vision ran without an authorized model');
 inv_vision_settings.save('fixture.vision',null,v_prompt);
 v_result:=inv_vision_settings.extraction_snapshot();
 check_text(json_value(v_result,'$.enabled'),'Y','Function did not receive a ready model');
 check_text(json_value(v_result,'$.prompt'),v_prompt,'Function did not receive the extraction prompt');
 v_result:=inv_vision_settings.snapshot();
 if json_exists(v_result,'$.prompt') then raise_application_error(-20101,'The access probe received prompt text'); end if;
 update inv_settings set object_base_url=null,deployment_compartment_id=null where id=1;
 v_result:=inv_vision_settings.extraction_snapshot();
 check_text(json_value(v_result,'$.enabled'),'N','Vision ran without deployment scope');
 commit;
 sys.proof_session.use_session('LOCAL_A','145');
 v_result:=inv_vision_settings.preferences();
 if json_exists(v_result,'$.enabled') then raise_application_error(-20101,'Runtime status exposed as an editable preference'); end if;
 check_text(json_value(v_result,'$.model'),'fixture.vision','The model was lost on session change');
 check_text(json_value(v_result,'$.prompt'),v_prompt,'The saved prompt lost accents or lines');
 inv_ingest.open_batch('source/qa/first.zip','fixture',null,v_batch,v_generation,v_definition);
 inv_access.assign_batch(v_batch,'LOCAL_A');
 inv_access.share_read(v_grant_id,p_username=>'LOCAL_B',p_batch_id=>v_batch);
 check_text(json_value(v_definition,'$.docvlm_prompt'),v_prompt,'Queued archive did not capture the configured prompt');
 inv_vision_settings.save('fixture.vision',null,'Prompt for new executions');
 inv_ingest.open_batch('source/qa/first.zip','fixture',null,v_batch,v_generation,v_definition);
 check_text(json_value(v_definition,'$.docvlm_prompt'),v_prompt,'A continued archive picked up a newer prompt');
 inv_ingest.open_batch('source/qa/second.zip','fixture',null,v_batch,v_generation,v_definition);
 inv_access.assign_batch(v_batch,'LOCAL_A');
 inv_access.share_read(v_grant_id,p_username=>'LOCAL_B',p_batch_id=>v_batch);
 check_text(json_value(v_definition,'$.docvlm_prompt'),'Prompt for new executions','A new archive picked up the old prompt');
 update inv_monitoring set state='DONE',expected_docs=2 where batch_id=v_batch;
 for i in 1..2 loop
  insert into inv_document(batch_id,version_id,member_name) values(v_batch,v_ver,'synthetic'||i||'.pdf')
   returning document_id into v_doc;
  insert into inv_run(document_id,version_id,generation,extractor_version)
   values(v_doc,v_ver,1,'fixture') returning run_id into v_run;
  insert into inv_result(run_id,version_id,field_key,status,amount,currency_code,method)
   values(v_run,v_ver,'qa_amount','found',i*100,case i when 1 then 'COP' else 'USD' end,'native');
 end loop;
 savepoint field_applicability;
 insert into inv_templates(name,version_no,definition) values('Synthetic template',2,'{}')
  returning version_id into v_changed_version;
 insert into inv_template_fields values(v_changed_version,'qa_amount','Synthetic amount','currency',0);
 update inv_route set version_id=v_changed_version where prefix='source/qa/';
 select count(*) into v_count from inv_v_results where batch_id=v_batch and field_key='qa_amount' and required_flag=1;
 check_number(v_count,2,'Batch fields did not retain the applicability of the pinned version');
 select count(*) into v_count from inv_v_test_fields where test_id='synthetic.review';
 check_number(v_count,0,'Direct applicability is visible only to the execution owner');
 sys.proof_session.use_session('LOCAL_B','42');
 select required_flag into v_count from inv_v_test_fields where test_id='synthetic.review' and field_key='qa_amount';
 check_number(v_count,1,'Direct fields did not retain the applicability of the pinned version');
 sys.proof_session.use_session('LOCAL_A','145');
 rollback to field_applicability;
 insert into inv_processing(test_id,actor,version_id,filename,file_data,docvlm_prompt)
 values('synthetic.pinned','LOCAL_A',v_ver,'fixture.pdf',empty_blob(),v_prompt);
 inv_test_worker.claim('synthetic.pinned','fixture',v_pdf,v_definition);
 check_text(json_value(v_definition,'$.docvlm_prompt'),v_prompt,'A claimed PDF did not use its registered prompt');
 begin
  inv_vision_settings.save('fixture.replacement',null,rpad('X',1001,'X'));
  raise_application_error(-20101,'The oversized extraction prompt was accepted');
 exception when others then if sqlcode<>-20029 then raise; end if;
 end;
 v_result:=inv_vision_settings.preferences();
 check_text(json_value(v_result,'$.model'),'fixture.vision','Invalid prompt left a partially saved model');
 inv_vision_settings.save('fixture.vision',null,null);
 v_result:=inv_vision_settings.preferences();
 if json_value(v_result,'$.prompt') is not null then
  raise_application_error(-20101,'Clearing the prompt did not persist');
 end if;
 begin
  inv_query.save('Y','Prefer operational counts','N');
  raise_application_error(-20101,'Provider without confirmation was permitted');
 exception when others then if sqlcode<>-20048 then raise; end if;
 end;
 v_result:=inv_query.preferences();
 check_number(json_value(v_result,'$.maxQuestionChars' returning number),500,'An unconfigured assistant defaults to 500 characters');
 begin
  v_result:=inv_query.test_prompt('Disabled');
  raise_application_error(-20101,'Prompt test ran without consent');
 exception when others then if sqlcode<>-20048 then raise; end if;
 end;
 v_result:=inv_query.ask('Show executions');
 check_text(json_value(v_result,'$.status'),'unavailable','The inactive assistant ran a query');
 select count(*) into v_count from dual where json_exists(v_result,'$.sql');
 check_number(v_count,0,'The inactive assistant disclosed a query');
 inv_query.save('Y','Prefer operational counts','Y','40');
 v_result:=inv_query.ask('No team configured');
 check_text(json_value(v_result,'$.status'),'unavailable','Missing team used another route');
 begin
  inv_ai_console.activate_team('MISSING_TEAM');
  raise_application_error(-20101,'Unregistered team activated');
 exception when others then if sqlcode<>-20041 then raise; end if;
 end;
 v_result:=inv_ai_console.test_team('{"team":"MISSING_TEAM","question":"check","consent":"N"}');
 check_text(json_value(v_result,'$.status'),'unavailable','Invalid test team fell back to another team');
 dbms_cloud_ai.fixture_answer:='{}';
 v_result:=inv_ai_console.test_team('{"team":"EDITOR_TEAM","question":"check","consent":"N"}');
 check_text(json_value(v_result,'$.team'),'EDITOR_TEAM','Did not run selected team');
 select count(*) into v_count from inv_query_setting where agent_team_name is not null;
 check_number(v_count,0,'Testing changed global team');
 dbms_cloud_ai.observed_prompt:=null;
 dbms_cloud_ai.fixture_answer:=null;
 dbms_cloud_ai.chat_calls:=0;
 inv_ai_console.activate_team('EDITOR_TEAM');
 inv_query.save('Y','Prefer operational counts','Y');
 for invalid in (select '0' limit_text from dual union all select '1001' from dual
                 union all select '2.5' from dual union all select 'letters' from dual) loop
  begin
   inv_query.save('N','Do not persist invalid configuration','N',invalid.limit_text);
   raise_application_error(-20101,'An invalid maximum question length was accepted');
  exception when others then if sqlcode<>-20048 then raise; end if;
  end;
 end loop;
 v_result:=inv_query.preferences();
 check_number(json_value(v_result,'$.maxQuestionChars' returning number),40,'Saving other preferences reset the question length');
 check_text(json_value(v_result,'$.instructions'),'Prefer operational counts','An invalid maximum changed other preferences');
 commit;
 sys.proof_session.use_session('LOCAL_B','42');
 begin
  inv_vision_settings.save('fixture.vision',null,'Unauthorized instructions');
  raise_application_error(-20101,'Reviewer changed extraction settings');
 exception when others then if sqlcode<>-20003 then raise; end if;
 end;
 begin
  inv_query.save('N',null,'N','500');
  raise_application_error(-20101,'Reviewer may not change configuration');
 exception when others then if sqlcode<>-20003 then raise; end if;
 end;
 dbms_cloud_ai.fixture_answer:='{"sql":"Count completed Direct executions"}';
 dbms_cloud_ai.fixture_sql:=q'~select count(*) as total from inv_ai_monitoring where source='Direct' and state='DONE'~';
 begin
  v_result:=inv_ai_console.test_team('{"team":"EDITOR_TEAM","question":"check","consent":"N"}');
  raise_application_error(-20101,'Reviewer tested a team');
 exception when others then if sqlcode<>-20003 then raise; end if;
 end;
 begin
  v_result:=inv_query.test_prompt('Not an admin');
  raise_application_error(-20101,'Reviewer could run prompt test');
 exception when others then if sqlcode<>-20003 then raise; end if;
 end;
 begin
  v_result:=inv_ai_console.agent_runs(null);
  raise_application_error(-20101,'Reviewer could read application-wide activity');
 exception when others then if sqlcode<>-20003 then raise; end if;
 end;
 begin
  inv_ai_console.activate_team('EDITOR_TEAM');
  raise_application_error(-20101,'Reviewer selected the chat team');
 exception when others then if sqlcode<>-20003 then raise; end if;
 end;
 begin
  inv_ai_console.apply_component('{}');
  raise_application_error(-20101,'Reviewer could submit a component');
 exception when others then if sqlcode<>-20003 then raise; end if;
 end;
 begin
  inv_ai_console.load_local_model;
  raise_application_error(-20101,'Reviewer could install a model');
 exception when others then if sqlcode<>-20003 then raise; end if;
 end;
 sys.proof_session.use_session('LOCAL_A','41');
 begin
  v_result:=inv_query.test_prompt(' '||chr(10));
  raise_application_error(-20101,'Blank prompt accepted');
 exception when others then if sqlcode<>-20048 then raise; end if;
 end;
 begin
  v_result:=inv_query.test_prompt(rpad('X',39,'X')||unistr('\D83D\DE00'));
  raise_application_error(-20101,'Oversized prompt accepted');
 exception when others then if sqlcode<>-20057 then raise; end if;
 end;
 if dbms_cloud_ai.observed_prompt is not null then
  raise_application_error(-20101,'Invalid prompt reached provider');
 end if;
 v_result:=inv_query.test_prompt(rpad('X',38,'X')||unistr('\D83D\DE00'));
 check_text(dbms_cloud_ai.observed_prompt,rpad('X',38,'X')||unistr('\D83D\DE00'),'Prompt test changed user text');
 check_text(v_result,dbms_cloud_ai.fixture_answer,'Prompt test lost provider answer');
 select count(*) into v_count from inv_query_thread where owner_username='LOCAL_A';
 check_number(v_count,0,'Prompt test changed chat memory');
 sys.proof_session.use_session('LOCAL_B','127');
 check_number(inv_query.max_question_chars(),40,'A reviewer could not read the configured limit');
 dbms_cloud_ai.observed_prompt:=null;
 begin
  v_result:=inv_query.ask(rpad('X',39,'X')||unistr('\D83D\DE00'));
  raise_application_error(-20101,'Question above the configured UTF-16 limit was accepted');
 exception when others then if sqlcode<>-20057 then raise; end if;
 end;
 if dbms_cloud_ai.observed_prompt is not null then
  raise_application_error(-20101,'The provider received an oversized question');
 end if;
 v_result:=inv_query.ask(rpad('X',38,'X')||unistr('\D83D\DE00'));
 check_text(json_value(v_result,'$.status'),'sources','Question at the configured UTF-16 limit was rejected');
 sys.proof_session.use_session('LOCAL_A','41');
 dbms_cloud_ai.observed_attributes:=null;
 inv_query.save('Y','Prefer operational counts','Y','500','xai.grok-4.3');
 if dbms_cloud_ai.observed_attributes is not null then
  raise_application_error(-20101,'Diagnostic model changed a registered profile');
 end if;
 v_result:=inv_query.test_prompt('Test the saved diagnostic model');
 check_text(json_value(dbms_cloud_ai.observed_attributes,'$.model'),'xai.grok-4.3','Diagnostic override was lost');
 sys.proof_session.use_session('LOCAL_B','42');
 v_result:=inv_query.ask('¿Cuántos PDF directos se completaron?');
 check_text(json_value(v_result,'$.status'),'sources','Expected an authorized result');
 check_text(json_value(v_result,'$.metric'),'sql','Expected native Select AI SQL');
 check_text(json_value(v_result,'$.route'),'sql','Wrong agent route');
 check_text(json_value(v_result,'$.team'),'EDITOR_TEAM','Chat bypassed the editor team');
 check_text(json_value(v_result,'$.executionId'),'NATIVE_TURN','Chat skipped RUN_TEAM');
 check_text(json_value(dbms_cloud_ai.observed_attributes,'$.model'),'xai.grok-4.3','Chat changed the isolated diagnostic model');
 check_number(json_value(v_result,'$.rows[0].TOTAL' returning number),1,'Another user direct PDF became visible');
 v_statement:=json_value(v_result,'$.sql');
 if v_statement is null or instr(v_statement,'INV_AI_MONITORING')=0 or
    regexp_like(v_statement,'LOCAL_B|private-fixture-','c') or
    dbms_lob.instr(dbms_cloud_ai.observed_sql_prompt,'Count completed Direct executions')=0 then
  raise_application_error(-20101,'Expected a validated SQL statement from the selected task');
 end if;
 execute immediate v_statement into v_total;
 v_result:=inv_query.run_filters('{"metric":"documents","state":"QUEUED","source":"Direct"}');
 check_number(json_value(v_result,'$.rows[0].value' returning number),0,'Unmatched document count must be zero');
 v_result:=inv_query.run_filters('{"metric":"documents","template":"NoSuchTemplate","dimension":"source"}');
 if json_exists(v_result,'$.rows[0]') then raise_application_error(-20101,'Grouped query fabricated a source'); end if;
 check_number(v_total,1,'The returned SQL did not respect the current operator scope');
 select count(*) into v_count from inv_ai_monitoring where state in ('REVIEW','ERROR') and source='Direct';
 check_number(v_count,2,'Direct history differs between Monitoring and Query Agent');
 if dbms_lob.instr(dbms_cloud_ai.observed_prompt,'private-fixture-')>0 then
  raise_application_error(-20101,'A private filename was sent to the provider');
 end if;
 dbms_cloud_ai.fixture_answer:='{"native":"TOTALS","sql":"Count completed Direct executions"}';
 v_result:=inv_query.ask('Count authorized PDFs');
 check_text(json_value(v_result,'$.tool'),'TOTALS','Wrong native SQL binding');
 check_number(json_value(v_result,'$.rows[0].TOTAL' returning number),1,'Native SQL bypassed document ownership');
 v_count:=dbms_cloud_ai.sql_calls;
 dbms_cloud_ai.fixture_answer:='{"native":"UNASSIGNED","sql":"Count executions"}';
 v_result:=inv_query.ask('Use another slot');
 check_text(json_value(v_result,'$.status'),'unclear','Unassigned tool accepted from history');
 check_number(inv_chat_scope.readable(),1,'Turn did not restore scoped view access');
 dbms_cloud_ai.fixture_answer:='{"native":"TOTALS","last":true,"action":"SHOWSQL","sql":"Count PDFs","answer":"select count(*) as total from inv_ai_documents"}';
 v_result:=inv_query.ask('Count authorized PDFs');
 check_text(json_value(v_result,'$.tool'),'TOTALS','Verified result of the final native task was lost');
 check_number(dbms_cloud_ai.sql_calls,v_count,'SHOWSQL was needlessly generated again');
 check_number(dbms_cloud_ai.sql_calls,v_count,'Unauthorized slot ran SQL');
 dbms_cloud_ai.fixture_answer:='{"native":"TOTALS","twice":true,"sql":"Count completed Direct executions"}';
 v_result:=inv_query.ask('Count authorized PDFs');
 check_number(dbms_cloud_ai.sql_calls,v_count+2,'Valid second tool call was discarded');
 check_text(json_value(v_result,'$.status'),'unclear','Unverified completion selected among multiple results');
 dbms_cloud_ai.fixture_answer:='{"metric":"documents","source":"Direct"}';
 v_count:=dbms_cloud_ai.sql_calls;
 v_result:=inv_query.ask('Unsupported plan');
 check_text(json_value(v_result,'$.status'),'unclear','A filter plan bypassed the native agent');
 check_number(dbms_cloud_ai.sql_calls,v_count,'A filter plan reached the SQL tool');
 dbms_cloud_ai.fixture_answer:='{"sql":"Count executions"}';
 dbms_cloud_ai.fixture_sql:='select username from inv_operator';
 v_count:=dbms_cloud_ai.chat_calls;
 v_result:=inv_query.ask('Read restricted data');
 check_text(json_value(v_result,'$.status'),'unavailable','Unsupported SQL ran');
 check_number(dbms_cloud_ai.chat_calls,v_count+1,'Rejected SQL triggered another team invocation');
 select count(*) into v_count from dual where json_exists(v_result,'$.sql') or json_exists(v_result,'$.rows');
 check_number(v_count,0,'An unsupported result disclosed a query or rows');
 dbms_cloud_ai.fixture_answer:='{"sql":"Count completed PDFs"}';
 dbms_cloud_ai.fixture_sql:=q'~select count(*) as total from inv_ai_documents where source='Direct' and state='DONE'~';
 v_result:=inv_query.ask('Count completed PDFs');
 check_number(json_value(v_result,'$.rows[0].TOTAL' returning number),1,'Unexpected count before listing');
 dbms_cloud_ai.fixture_answer:='{"sql":"List completed PDFs"}';
 dbms_cloud_ai.fixture_sql:=q'~select filename from inv_ai_documents where source='Direct' and state='DONE'~';
 v_result:=inv_query.ask('List completed PDFs');
 select count(*) into v_count from json_table(v_result,'$.rows[*]' columns(pos for ordinality));
 check_number(v_count,1,'Listing broadened the count scope');
 check_text(json_value(v_result,'$.rows[0].FILENAME'),'private-fixture-a.pdf','Wrong file or owner');
 dbms_cloud_ai.fixture_answer:='{"sql":"Sum by currency"}';
 dbms_cloud_ai.fixture_sql:=q'~select currency_code,sum(amount) as total from inv_ai_amounts where field_key='qa_amount' group by currency_code order by currency_code~';
 v_result:=inv_query.ask('Sum by currency');
 check_number(json_value(v_result,'$.rows[0].TOTAL' returning number),100,'Unexpected COP amount');
 check_number(json_value(v_result,'$.rows[1].TOTAL' returning number),200,'Unexpected USD amount');
 -- Saved dashboard refresh executes validated filters independently of the agent.
 v_result:=inv_query.run_filters('{"metric":"amounts","source":"Batch","state":"DONE","days":7,"field":"qa_amount"}');
 v_amount_answer:=v_result;
 check_text(json_value(v_result,'$.rows[0].group'),'COP','Expected a separate COP total');
 check_text(json_value(v_result,'$.rows[0].value'),'100','COP sum differed');
 check_text(json_value(v_result,'$.rows[1].group'),'USD','Expected a separate USD total');
 check_text(json_value(v_result,'$.rows[1].value'),'200','USD sum differed');
 v_statement:=json_value(v_result,'$.sql');
 if v_statement is null or instr(v_statement,'from inv_ai_amounts')=0 or
    instr(v_statement,'a.field_key = :field')=0 or instr(v_statement,'qa_amount')>0 then
  raise_application_error(-20101,'The amounts SELECT must retain the parameterized field and currency grouping');
 end if;
 v_result:=inv_query.run_filters('{"metric":"amounts","field":"qa_amount","source":"Batch","currency":"USD","template":"Synthetic template"}');
 check_text(json_value(v_result,'$.rows[0].group'),'USD','The currency filter was lost');
 select count(*) into v_count from json_table(v_result,'$.rows[*]' columns (seq for ordinality));
 check_number(v_count,1,'Currency filter returned a different denomination');
 v_result:=inv_query.run_filters('{"metric":"executions","template":"No such template"}');
 select count(*) into v_count from json_table(v_result,'$.rows[*]' columns (seq for ordinality));
 check_number(v_count,0,'A named template filter returned other executions');
 v_result:=inv_query.run_filters('{"metric":"templates"}');
 v_catalog_answer:=v_result;
 savepoint search_fixtures;
 insert into inv_templates(name,version_no,definition) values('Synthetic template',2,'{}') returning version_id into v_changed_version;
 update inv_route set version_id=v_changed_version where prefix='source/qa/';
 insert into inv_templates(name,version_no,definition) values('Private template',1,
   '{"fields":[{"key":"private_field","definition":"Unowned catalog description"}]}')
 returning version_id into v_private_version;
 insert into inv_template_fields values(v_private_version,'private_field','Private field','string',0);
 insert into inv_processing(test_id,actor,version_id,filename,state)
 values('private.catalog','LOCAL_A',v_private_version,'private-catalog.pdf','DONE');
 select count(*) into v_count from inv_ai_templates where template_name='Synthetic template' and version_no=2;
 check_number(v_count,1,'The assistant catalog should include the active version');
 dbms_cloud_ai.fixture_answer:='{"sql":"Count PDFs by template"}';
 dbms_cloud_ai.fixture_sql:='select template_name,count(*) as total from inv_ai_documents group by template_name';
 v_result:=inv_query.ask('How many PDFs by template?');
 check_text(json_value(v_result,'$.rows[0].TEMPLATE_NAME'),'Synthetic template','Missing authorized document type');
 check_number(dbms_lob.instr(dbms_cloud_ai.observed_prompt,'business_rules'),0,'Duplicate global instructions');
 check_number(sign(dbms_lob.instr(dbms_cloud_ai.observed_prompt,'Synthetic template')),1,'Missing visible template');
 check_number(dbms_lob.instr(dbms_cloud_ai.observed_prompt,'Private template'),0,'A private template leaked into the prompt');
 select count(*) into v_count from inv_ai_templates where version_no=1;
 check_number(v_count,0,'The assistant catalog exposed an old template version');
 v_chat_calls:=dbms_cloud_ai.chat_calls;
 insert into inv_template_fields values(v_ver,'numero_factura','Invoice number','string',1);
 insert into inv_template_fields values(v_ver,'service','Description of services','string',0);
 insert into inv_template_fields values(v_ver,'client_reference','Client reference','string',0);
 insert into inv_template_fields values(v_changed_version,'client_reference','Client reference','string',0);
 insert into inv_template_fields values(v_changed_version,'service','Procedure summary','string',0);
 insert into inv_result(run_id,version_id,field_key,status,original_text,normalized_text,method)
 values(v_run,v_ver,'numero_factura','found','INV-BATCH-2','INV-BATCH-2','native');
 insert into inv_result(run_id,version_id,field_key,status,original_text,method)
 values(v_run,v_ver,'service','found',unistr('Terapia f\00EDsica integral; Otro detalle'),'ocr');
 insert into inv_result(run_id,version_id,field_key,status,original_text,method)
 values(v_run,v_ver,'client_reference','found','REF-[XYZ]','native');
 insert into inv_doc_checkpoint(document_id,generation,finished_at)
 values(v_doc,1,to_timestamp_tz('2026-01-02 03:04:05 +00:00','YYYY-MM-DD HH24:MI:SS TZH:TZM'));
 update inv_processing set result_json='[
 {"key":"numero_factura","method":"native","status":"found","original":"INV-DIRECT-1"},
 {"key":"service","method":"native","status":"found","original":"Session de physiotherapie"},
 {"key":"client_reference","method":"genai","status":"found","original":"Invented reference"}]'
 where test_id='synthetic.one';
 update inv_processing set result_json='[{"key":"service","method":"native","status":"found","original":"Terapia fisica integral"}]'
 where test_id='synthetic.two';
 insert into inv_processing(test_id,actor,version_id,filename,state,result_json,history_hidden_at)
 values('synthetic.hidden','LOCAL_B',v_ver,'hidden.pdf','DONE',
        '[{"key":"service","method":"native","status":"found","original":"Terapia fisica integral"}]',systimestamp);
 v_result:=inv_query.run_filters('{"metric":"field_search","term":"terapia fisica integral","related":["physiotherapie"],"field":"service","invoice_fields":["numero_factura"]}');
 check_text(json_value(v_result,'$.status'),'field_matches','The authorized field search did not run');
 select count(*) into v_count from json_table(v_result,'$.rows[*]' columns (seq for ordinality));
 check_number(v_count,2,'Search returned a hidden or differently owned record');
 check_text(json_value(v_result,'$.rows[0].invoiceNumber'),'INV-BATCH-2','Batch invoice number missing');
 check_text(json_value(v_result,'$.rows[0].text'),unistr('Terapia f\00EDsica integral; Otro detalle'),'The original OCR text changed');
 check_text(json_value(v_result,'$.rows[0].match'),'literal','The literal result should rank first');
 check_text(substr(json_value(v_result,'$.rows[0].processedAt'),1,19),'2026-01-02T03:04:05',
            'Expected the batch document completion time');
 check_text(json_value(v_result,'$.rows[1].invoiceNumber'),'INV-DIRECT-1','Direct invoice number missing');
 check_text(json_value(v_result,'$.rows[1].match'),'related','An expanded term was not labeled related');
 check_number(dbms_lob.instr(dbms_cloud_ai.observed_prompt,'Session de physiotherapie'),0,'Stored field text was sent to the model');
 check_number(dbms_lob.instr(dbms_cloud_ai.observed_prompt,'Unowned catalog description'),0,
              'An unowned Direct template entered the model context');
 v_result:=inv_query.run_filters('{"source":"Batch","metric":"field_search","term":"terapia fisica integral","related":["physiotherapie"],"field":"service","invoice_fields":["numero_factura"]}');
 select count(*) into v_count from json_table(v_result,'$.rows[*]' columns (seq for ordinality));
 check_number(v_count,1,'Text-search follow-up lost the original term or source restriction');
 check_number(dbms_lob.instr(lower(dbms_cloud_ai.observed_prompt),'terapia fisica integral'),0,
              'The stored search term was sent back to the provider');
 v_result:=inv_query.run_filters('{"metric":"field_search","term":"ref-[xyz]"}');
 check_text(json_value(v_result,'$.rows[0].field'),'Client reference','Search did not span all template fields');
 check_text(json_value(v_result,'$.rows[0].text'),'REF-[XYZ]','Punctuation or casing changed the extracted text');
 check_text(json_value(v_result,'$.rows[0].invoiceNumber'),'INV-BATCH-2','The template label did not identify the invoice number');
 update inv_template_fields set label='Importe total' where version_id=v_ver and field_key='qa_amount';
 update inv_result set original_text='USD 200' where run_id=v_run and field_key='qa_amount';
 insert into inv_template_fields values(v_changed_version,'invoice_number','Invoice number','string',1);
 insert into inv_template_fields values(v_changed_version,'amount_due','Monto total','currency',1);
 insert into inv_processing(test_id,actor,version_id,filename,state,updated_at,result_json)
 select id,actor,v_changed_version,'other-format.pdf','DONE',
        to_timestamp_tz('2026-01-03 05:06:07 +00:00','YYYY-MM-DD HH24:MI:SS TZH:TZM'),
        '[{"key":"invoice_number","method":"native","status":"found","original":"INV-BATCH-2"},
          {"key":"amount_due","method":"ocr","status":"found","original":"USD 210","normalized":"210.00","currency":"USD"}]'
 from (select 'lookup.owned' id,'LOCAL_B' actor from dual
       union all select 'lookup.unowned','LOCAL_A' from dual);
 v_result:=inv_query.run_filters('{"metric":"field_search","template":"Synthetic template","field":"amount_due"}');
 check_text(json_value(v_result,'$.status'),'field_matches','Scoped listing was rejected');
 check_text(json_value(v_result,'$.rows[0].text'),'USD 210','Unexpected field in scoped listing');
 select count(*) into v_count from json_table(v_result,'$.rows[*]' columns (seq for ordinality));
 check_number(v_count,1,'Scoped listing leaked an unowned file or an unrelated field');
 check_text(json_value(inv_query.run_filters('{"metric":"field_search","template":"Synthetic template"}'),'$.status'),'unclear','Unbounded template scan accepted');
 check_text(json_value(inv_query.run_filters('{"metric":"field_search","field":"amount_due"}'),'$.status'),'unclear','Unscoped scan accepted');
 v_result:=inv_query.run_filters('{"metric":"amounts","field":"amount_due","source":"Direct","currency":"USD"}');
 check_text(json_value(v_result,'$.rows[0].value'),'210','Direct summation included another owner or lost currency');
 savepoint ranking_fixtures;
 insert into inv_processing(test_id,actor,version_id,filename,state,created_at,history_hidden_at,result_json)
 select 'ranking.'||fixture,owner_name,v_changed_version,'ranking-'||fixture||'.pdf','DONE',
        systimestamp-numtodsinterval(age_days,'DAY'),
        case when fixture='hidden' then systimestamp end,
        json_array(
          json_object('key' value 'invoice_number','method' value 'native','status' value 'found',
            'original' value 'RANK-'||upper(fixture)),
          json_object('key' value 'amount_due','method' value extraction_method,'status' value 'found',
            'original' value 'USD '||amount_text,'normalized' value amount_text,'currency' value 'USD'))
 from (
  select 'a' fixture,'LOCAL_B' owner_name,0 age_days,'ocr' extraction_method,'9007199254740992.30' amount_text from dual
  union all select 'b','LOCAL_B',0,'native','9007199254740992.30' from dual
  union all select 'lower','LOCAL_B',0,'native','9007199254740992.29' from dual
  union all select 'old','LOCAL_B',30,'native','9999999999999999.99' from dual
  union all select 'other','LOCAL_A',0,'native','9999999999999999.99' from dual
  union all select 'hidden','LOCAL_B',0,'native','9999999999999999.99' from dual
  union all select 'suggested','LOCAL_B',0,'genai','9999999999999999.99' from dual
 );
 v_result:=inv_query.run_filters('{"metric":"top_invoice","fields":["qa_amount","amount_due"],"days":7}');
 check_text(json_value(v_result,'$.status'),'field_matches','Ranking did not use the invoice result format');
 select count(*) into v_count from json_table(v_result,'$.rows[*]' columns (seq for ordinality));
 check_number(v_count,3,'Ranking did not return exactly the maximum of each currency with ties');
 check_text(json_value(v_result,'$.rows[0].currency'),'COP','A smaller currency was eliminated by cross-currency ordering');
 check_text(json_value(v_result,'$.rows[0].amount'),'100','Wrong COP maximum');
 check_text(json_value(v_result,'$.rows[1].currency'),'USD','Missing USD maximum');
 check_text(json_value(v_result,'$.rows[1].invoiceNumber'),'RANK-A','Ranking ignored ownership, date, or eligibility');
 check_text(json_value(v_result,'$.rows[1].text'),'USD 9007199254740992.30','Original maximum text changed');
 check_text(json_value(v_result,'$.rows[1].amount'),'9007199254740992.3','Maximum lost decimal precision');
 check_text(json_value(v_result,'$.rows[2].invoiceNumber'),'RANK-B','Tied invoices were omitted or not ordered deterministically');
 check_number(dbms_lob.instr(dbms_cloud_ai.observed_prompt,'9007199254740992'),0,'Ranked amounts were sent to the provider');
 declare
  v_board number;
  v_card number;
  v_board_result clob;
  v_saved clob;
  v_turn varchar2(32):=rawtohex(sys_guid());
  v_thread varchar2(32);
 begin
  v_thread:=inv_query_history.create_thread('Ranking proof');
  select json_mergepatch(v_result,'{"filters":{"metric":"top_invoice","fields":["qa_amount","amount_due"],"days":7},"sql":"saved statement"}' returning clob)
    into v_saved from dual;
  insert into inv_query_turn(turn_id,thread_id,question,answer) values(v_turn,v_thread,'Ranking',v_saved);
  v_saved:=inv_query_history.dashboard_answer(v_turn);
  if json_exists(v_saved,'$.sql') then
   raise_application_error(-20101,'The table snapshot received chat-only SQL');
  end if;
  v_board:=json_value(inv_dashboards.create_dashboard('Ranking proof'),'$.id' returning number);
  v_card:=json_value(inv_dashboards.pin_tile(v_board,'Highest total','table',v_saved,'REVIEW'),'$.id' returning number);
  v_board_result:=inv_dashboards.read_dashboard(v_board);
  check_text(json_value(v_board_result,'$.tiles[0].result.rows[1].invoiceNumber'),'RANK-A',
             'The dashboard did not save the ranking table');
  update inv_processing set history_hidden_at=systimestamp where test_id='ranking.a';
  inv_dashboards.refresh_tile(v_board,v_card);
  v_board_result:=inv_dashboards.read_dashboard(v_board);
  check_text(json_value(v_board_result,'$.tiles[0].result.rows[1].invoiceNumber'),'RANK-B',
             'Refreshing did not recalculate the ranking from visible records');
 end;
 v_result:=inv_query.run_filters('{"metric":"top_invoice","field":"qa_amount","source":"Batch","currency":"USD","template":"Synthetic template","days":7}');
 select count(*) into v_count from json_table(v_result,'$.rows[*]' columns (seq for ordinality));
 check_number(v_count,1,'Ranking ignored the currency or source filter');
 check_text(json_value(v_result,'$.rows[0].invoiceNumber'),'INV-BATCH-2','Wrong batch maximum');
 check_text(json_value(v_result,'$.rows[0].filename'),'synthetic2.pdf','Batch maximum lost its PDF');
 check_text(substr(json_value(v_result,'$.rows[0].processedAt'),1,19),'2026-01-02T03:04:05','Batch maximum lost its date');
 v_result:=inv_query.run_filters('{"metric":"top_invoice","field":"amount_due","template":"Unknown template"}');
 select count(*) into v_count from json_table(v_result,'$.rows[*]' columns (seq for ordinality));
 check_number(v_count,0,'Ranking returned data for another template');
 rollback to ranking_fixtures;
 v_result:=inv_query.run_filters('{"metric":"field_search","invoice":"INV-BATCH-2","field":"qa_amount"}');
 check_text(json_value(v_result,'$.status'),'field_matches','An explicit invoice received an aggregate instead of a lookup');
 check_text(json_value(v_result,'$.rows[0].text'),'USD 200','Invoice field missing');
 v_result:=inv_query.run_filters('{"metric":"field_search","invoice":"MISSING-123","field":"qa_amount"}');
 select count(*) into v_count from json_table(v_result,'$.rows[*]' columns (seq for ordinality));
 check_number(v_count,0,'An unknown document reference returned unrelated aggregate values');
 v_result:=inv_query.run_filters('{"metric":"field_search","invoice":"INV-BATCH-2","invoice_fields":["numero_factura","invoice_number"],"fields":["qa_amount","amount_due"]}');
 select count(*) into v_count from json_table(v_result,'$.rows[*]' columns (seq for ordinality));
 check_number(v_count,2,'Expected the original total for both visible template versions only');
 check_text(json_value(v_result,'$.rows[0].text'),'USD 200','The batch total was not resolved from its template');
 check_text(json_value(v_result,'$.rows[1].text'),'USD 210','The direct total was not resolved from its template');
 check_text(substr(json_value(v_result,'$.rows[1].processedAt'),1,19),'2026-01-03T05:06:07',
            'Expected the direct processing completion time');
 check_number(dbms_lob.instr(dbms_cloud_ai.observed_prompt,'USD 210'),0,'Invoice values were sent to the model');
 v_result:=inv_query.run_filters('{"metric":"field_search","invoice":"INV-BATCH-2","field":"service"}');
 select count(*) into v_count from json_table(v_result,'$.rows[*]' columns (seq for ordinality));
 check_number(v_count,1,'The previous amount fields leaked into the services follow-up');
 check_text(json_value(v_result,'$.rows[0].invoiceNumber'),'INV-BATCH-2','Follow-up lost the invoice number');
 check_text(json_value(v_result,'$.rows[0].field'),'Description of services','Follow-up kept the previous field instead of services');
 check_number(dbms_lob.instr(dbms_cloud_ai.observed_prompt,'INV-BATCH-2'),0,'The stored invoice number was sent to the model');
 v_result:=inv_query.run_filters('{"metric":"field_search","invoice":"other-format.pdf","field":"amount_due"}');
 check_text(json_value(v_result,'$.rows[0].text'),'USD 210','Lookup by filename and field key failed');
 v_result:=inv_query.run_filters('{"metric":"field_search","invoice":"OTHER","field":"total"}');
 select count(*) into v_count from json_table(v_result,'$.rows[*]' columns (seq for ordinality));
 check_number(v_count,0,'An unknown invoice matched other records');
 v_result:=inv_query.run_filters('{"metric":"field_search","term":"Invented reference","source":"Direct"}');
 select count(*) into v_count from json_table(v_result,'$.rows[*]' columns (seq for ordinality));
 check_number(v_count,0,'VLM suggestions are not original text');
 update inv_monitoring set generation=generation+1 where batch_id=v_batch;
 v_result:=inv_query.run_filters('{"metric":"field_search","term":"REF-[XYZ]"}');
 select count(*) into v_count from json_table(v_result,'$.rows[*]' columns (seq for ordinality));
 check_number(v_count,0,'Search returned a prior batch generation');
 check_number(dbms_cloud_ai.chat_calls,v_chat_calls,'A dashboard filter reached the planner');
 rollback to search_fixtures;
 v_result:=v_catalog_answer;
 check_text(json_value(v_result,'$.status'),'ok','Template dashboard query failed');
 check_number(json_value(v_result,'$.rows[0].value' returning number),1,'Template field count changed');
 v_statement:=json_value(v_result,'$.sql');
 if v_statement is null or instr(v_statement,'from inv_ai_templates')=0 or
    json_value(v_result,'$.presentation') is not null then
  raise_application_error(-20101,'Expected the template SELECT and default display');
 end if;
 v_result:=inv_dashboards.create_dashboard('  Finance  ');
 v_dashboard:=json_value(v_result,'$.id' returning number);
 check_text(json_value(v_result,'$.name'),'Finance','Dashboard name was not trimmed');
 begin
  v_result:=inv_dashboards.create_dashboard('finance');
  raise_application_error(-20101,'The owner could create a duplicate dashboard');
 exception when others then if sqlcode<>-20054 then raise; end if;
 end;
 v_result:=inv_dashboards.pin_tile(v_dashboard,'Amounts','table',v_amount_answer,'REVIEW');
 v_tile:=json_value(v_result,'$.id' returning number);
 v_result:=inv_dashboards.pin_tile(v_dashboard,'Catalog','table',v_catalog_answer,'REVIEW');
 v_catalog_tile:=json_value(v_result,'$.id' returning number);
 -- A tile created before this upgrade has no snapshot until its first manual refresh.
 delete from inv_dashboard_tile_snapshot where tile_id=v_catalog_tile;
 v_result:=inv_dashboards.read_dashboard(v_dashboard);
 v_saved_at:=json_value(v_result,'$.tiles[0].refreshedAt');
 check_text(json_value(v_result,'$.tiles[0].result.rows[0].value'),'100','Pinning did not retain the original result');
 check_text(json_value(v_result,'$.tiles[0].result.sql'),json_value(v_amount_answer,'$.sql'),'View SQL changed when pinned');
 check_number(json_value(v_result,'$.tiles[0].columnSpan' returning number),1,'Tile default width changed');
 check_number(json_value(v_result,'$.tiles[0].rowSpan' returning number),1,'Tile default height changed');
 begin
  select json_mergepatch(v_amount_answer,'{"filters":{"metric":"unknown"}}' returning clob) into v_result from dual;
  v_result:=inv_dashboards.pin_tile(v_dashboard,'Invalid','table',v_result,'REVIEW');
  raise_application_error(-20101,'Invalid filters could be pinned');
 exception when others then if sqlcode<>-20052 then raise; end if;
 end;
 begin
  select json_mergepatch(v_amount_answer,'{"rows":{}}' returning clob) into v_result from dual;
  v_result:=inv_dashboards.pin_tile(v_dashboard,'Invalid','table',v_result,'REVIEW');
  raise_application_error(-20101,'Malformed result rows could be pinned');
 exception when others then if sqlcode<>-20052 then raise; end if;
 end;

 sys.proof_session.use_session('LOCAL_A','41');
 v_result:=inv_dashboards.list_dashboards();
 select count(*) into v_count from dual where json_exists(v_result,'$.dashboards[0]');
 check_number(v_count,0,'Another owner dashboard was listed to the administrator');
 begin
  v_result:=inv_dashboards.read_dashboard(v_dashboard);
  raise_application_error(-20101,'Another owner dashboard became readable');
 exception when others then if sqlcode<>-20051 then raise; end if;
 end;
 begin
  v_result:=inv_dashboards.pin_tile(v_dashboard,'Foreign tile','table',v_amount_answer,'REVIEW');
  raise_application_error(-20101,'The administrator pinned to another owner dashboard');
 exception when others then if sqlcode<>-20051 then raise; end if;
 end;
 begin
  inv_dashboards.remove_tile(v_dashboard,v_tile);
  raise_application_error(-20101,'The administrator removed a tile from another owner dashboard');
 exception when others then if sqlcode<>-20051 then raise; end if;
 end;
 begin
  inv_dashboards.refresh_tile(v_dashboard,v_tile);
  raise_application_error(-20101,'The administrator refreshed a tile from another owner dashboard');
 exception when others then if sqlcode<>-20051 then raise; end if;
 end;
 begin
  inv_dashboards.layout_tile(v_dashboard,v_tile,null,2,2);
  raise_application_error(-20101,'The administrator moved a tile from another owner dashboard');
 exception when others then if sqlcode<>-20051 then raise; end if;
 end;
 begin
  inv_dashboards.rename_dashboard(v_dashboard,'Foreign dashboard');
  raise_application_error(-20101,'The administrator renamed another owner dashboard');
 exception when others then if sqlcode<>-20051 then raise; end if;
 end;
 begin
  inv_dashboards.delete_dashboard(v_dashboard);
  raise_application_error(-20101,'The administrator deleted another owner dashboard');
 exception when others then if sqlcode<>-20051 then raise; end if;
 end;
 begin
  inv_dashboards.rename_tile(v_dashboard,v_tile,'Foreign visualization');
  raise_application_error(-20101,'The administrator renamed a visualization from another owner dashboard');
 exception when others then if sqlcode<>-20051 then raise; end if;
 end;
 v_result:=inv_dashboards.create_dashboard('Finance');
 v_admin_dashboard:=json_value(v_result,'$.id' returning number);
 v_admin_answer:=inv_query.run_filters('{"metric":"templates"}');
 v_result:=inv_dashboards.pin_tile(v_admin_dashboard,'Admin template catalog','table',v_admin_answer,'ADMIN');
 v_admin_tile:=json_value(v_result,'$.id' returning number);
 v_result:=inv_dashboards.read_dashboard(v_admin_dashboard);
 check_number(json_value(v_result,'$.tiles[0].id' returning number),v_admin_tile,'Admin tile was not readable');
 update inv_operator set permission='REVIEW' where username='LOCAL_A';
 v_result:=inv_dashboards.read_dashboard(v_admin_dashboard);
 select count(*) into v_count from dual where json_exists(v_result,'$.tiles[0]');
 check_number(v_count,0,'Downgraded owner could read an admin tile');
 begin
  v_result:=inv_dashboards.pin_tile(v_admin_dashboard,'Old admin answer','table',v_admin_answer,'ADMIN');
  raise_application_error(-20101,'Downgraded owner pinned an admin answer');
 exception when others then if sqlcode<>-20003 then raise; end if;
 end;
 begin
  inv_dashboards.refresh_tile(v_admin_dashboard,v_admin_tile);
  raise_application_error(-20101,'Downgraded owner refreshed an administrator tile');
 exception when others then if sqlcode<>-20055 then raise; end if;
 end;
 begin
  inv_dashboards.layout_tile(v_admin_dashboard,v_admin_tile,null,2,2);
  raise_application_error(-20101,'Downgraded owner moved an administrator tile');
 exception when others then if sqlcode<>-20055 then raise; end if;
 end;
 begin
  inv_dashboards.remove_tile(v_admin_dashboard,v_admin_tile);
  raise_application_error(-20101,'Downgraded owner could remove an administrator tile');
 exception when others then if sqlcode<>-20055 then raise; end if;
 end;
 begin
  inv_dashboards.rename_tile(v_admin_dashboard,v_admin_tile,'Hidden visualization');
  raise_application_error(-20101,'Downgraded owner renamed an administrator tile');
 exception when others then if sqlcode<>-20055 then raise; end if;
 end;
 begin
  inv_dashboards.delete_dashboard(v_admin_dashboard);
  raise_application_error(-20101,'Downgraded owner deleted a board containing an administrator tile');
 exception when others then if sqlcode<>-20056 then raise; end if;
 end;
 update inv_operator set permission='ADMIN' where username='LOCAL_A';
 v_result:=inv_dashboards.read_dashboard(v_admin_dashboard);
 check_number(json_value(v_result,'$.tiles[0].id' returning number),v_admin_tile,'Downgraded owner removed a hidden tile');
 inv_query.save('N',null,'N');
 dbms_cloud_ai.observed_prompt:=null;
 update inv_result set amount=12345678901234567890.123456789 where currency_code='COP' and field_key='qa_amount';

 sys.proof_session.use_session('LOCAL_B','144');
 v_result:=inv_dashboards.create_dashboard('Stakeholders');
 begin
  inv_dashboards.rename_dashboard(v_dashboard,'stakeholders');
  raise_application_error(-20101,'Renaming allowed a duplicate name under the same owner');
 exception when others then if sqlcode<>-20054 then raise; end if;
 end;
 begin
  inv_dashboards.rename_dashboard(v_dashboard,rpad('a',101,'a'));
  raise_application_error(-20101,'Renaming allowed more than one hundred characters');
 exception when others then if sqlcode<>-20052 then raise; end if;
 end;
 inv_dashboards.rename_dashboard(v_dashboard,'  Finance operations  ');
 begin
  inv_dashboards.rename_tile(v_dashboard,v_tile,'  ');
  raise_application_error(-20101,'A visualization could be renamed to a blank title');
 exception when others then if sqlcode<>-20052 then raise; end if;
 end;
 begin
  inv_dashboards.rename_tile(v_dashboard,v_tile,rpad('a',101,'a'));
  raise_application_error(-20101,'A visualization title longer than 100 characters could be saved');
 exception when others then if sqlcode<>-20052 then raise; end if;
 end;
 inv_dashboards.rename_tile(v_dashboard,v_tile,'  Amounts by currency  ');
 v_result:=inv_dashboards.list_dashboards();
 check_number(json_value(v_result,'$.dashboards[0].id' returning number),v_dashboard,'Dashboard did not follow its owner across sessions');
 check_text(json_value(v_result,'$.dashboards[0].name'),'Finance operations','The renamed dashboard did not appear in the list');
 v_result:=inv_dashboards.read_dashboard(v_dashboard);
 check_text(json_value(v_result,'$.name'),'Finance operations','The renamed dashboard did not preserve its identifier');
 check_text(json_value(v_result,'$.tiles[0].title'),'Amounts by currency','The renamed visualization title was not saved and trimmed');
 check_text(json_value(v_result,'$.tiles[0].presentation'),'table','Tile presentation was not saved');
 check_text(json_value(v_result,'$.tiles[0].result.rows[0].value'),'100','Reading unexpectedly recalculated the amount');
 check_text(json_value(v_result,'$.tiles[0].refreshedAt'),v_saved_at,'Reading changed the snapshot timestamp');
 select count(*) into v_count from dual where json_exists(v_result,'$.tiles[1].result.rows');
 check_number(v_count,0,'Reading calculated the snapshot for a pre-upgrade tile');
 begin
  inv_dashboards.layout_tile(v_dashboard,v_catalog_tile,v_admin_tile,2,2);
  raise_application_error(-20101,'A foreign tile could be used as a layout anchor');
 exception when others then if sqlcode<>-20055 then raise; end if;
 end;
 begin
  inv_dashboards.layout_tile(v_dashboard,v_catalog_tile,v_catalog_tile,2,2);
  raise_application_error(-20101,'A visualization could be placed before itself');
 exception when others then if sqlcode<>-20052 then raise; end if;
 end;
 begin
  inv_dashboards.layout_tile(v_dashboard,v_catalog_tile,v_tile,1.5,2);
  raise_application_error(-20101,'An invalid width could be saved');
 exception when others then if sqlcode<>-20052 then raise; end if;
 end;
 begin
  inv_dashboards.layout_tile(v_dashboard,v_catalog_tile,v_tile,2,2,2,null);
  raise_application_error(-20101,'A partial grid position could be saved');
 exception when others then if sqlcode<>-20052 then raise; end if;
 end;
 begin
  inv_dashboards.layout_tile(v_dashboard,v_catalog_tile,v_tile,2,2,4,2);
  raise_application_error(-20101,'A grid position outside the dashboard could be saved');
 exception when others then if sqlcode<>-20052 then raise; end if;
 end;
 begin
  inv_dashboards.layout_tile(v_dashboard,v_catalog_tile,v_tile,2,2,2,1.5);
  raise_application_error(-20101,'A fractional grid position could be saved');
 exception when others then if sqlcode<>-20052 then raise; end if;
 end;
 begin
  update inv_dashboard_tile set grid_column=null,grid_row=2 where tile_id=v_catalog_tile;
  raise_application_error(-20101,'The grid constraint allowed partial coordinates');
 exception when others then if sqlcode<>-2290 then raise; end if;
 end;
 inv_dashboards.layout_tile(v_dashboard,v_catalog_tile,v_tile,2,2,2,2);
 v_result:=inv_dashboards.read_dashboard(v_dashboard);
 check_number(json_value(v_result,'$.tiles[0].id' returning number),v_catalog_tile,'Moving a visualization did not preserve order');
 check_number(json_value(v_result,'$.tiles[0].columnSpan' returning number),2,'Tile width was not persisted');
 check_number(json_value(v_result,'$.tiles[0].rowSpan' returning number),2,'Tile height was not persisted');
 check_number(json_value(v_result,'$.tiles[0].gridColumn' returning number),2,'Grid column was not persisted');
 check_number(json_value(v_result,'$.tiles[0].gridRow' returning number),2,'Grid row was not persisted');
 check_number(nvl(json_value(v_result,'$.tiles[1].gridRow' returning number),0),0,'Moving changed another tile coordinates');
 check_text(json_value(v_result,'$.tiles[1].result.rows[0].value'),'100','Moving and resizing recalculated another tile');
 inv_dashboards.layout_tile(v_dashboard,v_catalog_tile,null,2,1);
 v_result:=inv_dashboards.read_dashboard(v_dashboard);
 check_number(json_value(v_result,'$.tiles[1].id' returning number),v_catalog_tile,'A moved tile did not append');
 check_number(json_value(v_result,'$.tiles[1].rowSpan' returning number),1,'Resizing the tile did not persist');
 check_number(nvl(json_value(v_result,'$.tiles[1].gridColumn' returning number),0),0,'Automatic placement did not clear the column');
 check_number(nvl(json_value(v_result,'$.tiles[1].gridRow' returning number),0),0,'Automatic placement did not clear the row');
 inv_dashboards.layout_tile(v_dashboard,v_catalog_tile,null,2,1,2,2);
 savepoint dashboard_edit;
 begin
  inv_dashboards.layout_tile(v_dashboard,v_catalog_tile,v_tile,1,2);
  inv_dashboards.rename_tile(v_dashboard,v_tile,'Draft title');
  inv_dashboards.remove_tile(v_dashboard,v_admin_tile);
  raise_application_error(-20101,'A staged edit could remove a tile from another dashboard');
 exception when others then
  if sqlcode<>-20055 then raise; end if;
  rollback to dashboard_edit;
 end;
 v_result:=inv_dashboards.read_dashboard(v_dashboard);
 check_text(json_value(v_result,'$.tiles[0].title'),'Amounts by currency','A failed draft changed the saved visualization title');
 check_number(json_value(v_result,'$.tiles[1].id' returning number),v_catalog_tile,'A failed draft could not roll back tile order');
 check_number(json_value(v_result,'$.tiles[1].columnSpan' returning number),2,'A failed draft changed the saved width');
 check_number(json_value(v_result,'$.tiles[1].gridRow' returning number),2,'A failed draft changed the saved row');

 inv_dashboards.refresh_tile(v_dashboard,v_tile);
 v_result:=inv_dashboards.read_dashboard(v_dashboard);
 check_text(json_value(v_result,'$.tiles[0].result.rows[0].value'),'12345678901234567890.123456789',
  'Manual refresh did not save the amount at full precision');
 select count(*) into v_count from dual where json_exists(v_result,'$.tiles[1].result.rows');
 check_number(v_count,0,'Refreshing one tile calculated another tile');
 select filters into v_original_filters from inv_dashboard_tile where tile_id=v_tile;
 update inv_dashboard_tile set filters='{"metric":"unknown"}' where tile_id=v_tile;
 begin
  inv_dashboards.refresh_tile(v_dashboard,v_tile);
  raise_application_error(-20101,'A failed result replaced the previous snapshot');
 exception when others then if sqlcode<>-20052 then raise; end if;
 end;
 update inv_dashboard_tile set filters=v_original_filters where tile_id=v_tile;
 v_result:=inv_dashboards.read_dashboard(v_dashboard);
 check_text(json_value(v_result,'$.tiles[0].result.rows[0].value'),'12345678901234567890.123456789',
  'Failed refresh changed the previous snapshot');
 update inv_operator set permission='ADMIN' where username='LOCAL_B';
 insert into inv_templates(name,version_no,definition) values('Unassigned synthetic template',1,'{}') returning version_id into v_changed_version;
 insert into inv_route values('source/unassigned/',v_changed_version,'QA');
 inv_dashboards.refresh_tile(v_dashboard,v_catalog_tile);
 v_result:=inv_dashboards.read_dashboard(v_dashboard);
 check_text(json_value(v_result,'$.tiles[1].result.rows[1].group'),'Unassigned synthetic template',
  'Administrator refresh did not save the permitted template catalog');
 update inv_operator set permission='REVIEW' where username='LOCAL_B';
 v_result:=inv_dashboards.read_dashboard(v_dashboard);
 check_number(json_value(v_result,'$.tiles[1].id' returning number),v_catalog_tile,'Review tile was lost after role change');
 select count(*) into v_count from dual where json_exists(v_result,'$.tiles[1].result.rows');
 check_number(v_count,0,'Review access exposed a snapshot calculated with administrator permissions');
 inv_dashboards.refresh_tile(v_dashboard,v_catalog_tile);
 v_result:=inv_dashboards.read_dashboard(v_dashboard);
 check_text(json_value(v_result,'$.tiles[1].result.rows[0].group'),'Synthetic template','Reviewer refresh did not restore visible rows');
 select count(*) into v_count from dual where json_exists(v_result,'$.tiles[1].result.rows[1]');
 check_number(v_count,0,'Reviewer refresh read an administrator-only template');
 if dbms_cloud_ai.observed_prompt is not null then
  raise_application_error(-20101,'Reading or manually refreshing the dashboard invoked the provider');
 end if;
 select count(*) into v_count from inv_dashboard_tile where tile_id=v_tile
  and (json_exists(filters,'$.rows') or json_exists(filters,'$.sql'));
 check_number(v_count,0,'Tile stored query rows or SQL instead of normalized filters');
 inv_dashboards.remove_tile(v_dashboard,v_tile);
 begin
  inv_dashboards.remove_tile(v_dashboard,v_tile);
  raise_application_error(-20101,'An outdated tile could be removed again');
 exception when others then if sqlcode<>-20055 then raise; end if;
 end;
 inv_dashboards.remove_tile(v_dashboard,v_catalog_tile);
 select count(*) into v_count from inv_dashboard_tile_snapshot where tile_id in(v_tile,v_catalog_tile);
 check_number(v_count,0,'Removing visualizations did not clear their saved snapshots');
 v_result:=inv_dashboards.read_dashboard(v_dashboard);
 select count(*) into v_count from dual where json_exists(v_result,'$.tiles[0]');
 check_number(v_count,0,'Tile removal did not clear the owned dashboard');
 inv_dashboards.delete_dashboard(v_dashboard);
 v_result:=inv_dashboards.list_dashboards();
 select count(*) into v_count
   from json_table(v_result,'$.dashboards[*]' columns (dashboard_id number path '$.id'))
  where dashboard_id=v_dashboard;
 check_number(v_count,0,'A deleted dashboard was still listed');
 begin
  inv_dashboards.delete_dashboard(v_dashboard);
  raise_application_error(-20101,'An outdated dashboard could be deleted again');
 exception when others then if sqlcode<>-20051 then raise; end if;
 end;

 sys.proof_session.use_session('LOCAL_A','41');
 inv_dashboards.delete_dashboard(v_admin_dashboard);
 select count(*) into v_count from inv_dashboard_tile_snapshot where tile_id=v_admin_tile;
 check_number(v_count,0,'Deleting a dashboard did not remove its saved snapshot');
 select count(*) into v_count from inv_dashboard_tile where tile_id=v_admin_tile;
 check_number(v_count,0,'Deleting a dashboard did not remove its visualization');
 begin
  inv_users.set_active('LOCAL_A','N');
  raise_application_error(-20101,'The last active administrator was disabled');
 exception when others then if sqlcode<>-20049 then raise; end if;
 end;
 inv_users.set_active('LOCAL_B','N');
 sys.proof_session.use_session('LOCAL_B','42');
 check_number(inv_ui.permitted('REVIEW'),0,'Disabled operator retained access');
 rollback;
 dbms_output.put_line('PASS: native SQL, scoped data and protected user roles');
 dbms_output.put_line('PASS: private dashboards, role-scoped saved results, manual refresh and persistent card layout');
end;
/
declare
 v_version number;
 v_count number;
 v_existing number;
 v_started number;
 v_elapsed number;
 v_plan varchar2(32767);
begin
 sys.proof_session.use_session('LOCAL_A','701');
 select min(version_id) into v_version from inv_templates;
 select count(*) into v_existing from inv_ai_monitoring where source='Direct' and received_at>systimestamp-interval '30' day;
 insert into inv_processing(test_id,actor,version_id,filename,state)
 select 'QA-BENCH-'||level,
        case when mod(level,200)=0 then 'LOCAL_A' else 'QA_OTHER' end,
        v_version,'synthetic.pdf','DONE'
 from dual connect by level<=5000;
 v_started:=dbms_utility.get_time;
 select count(*) into v_count from inv_ai_monitoring where source='Direct' and received_at>systimestamp-interval '30' day;
 v_elapsed:=dbms_utility.get_time-v_started;
 if v_count<>v_existing+25 then raise_application_error(-20101,'Volume query returned rows belonging to other operators'); end if;
 select count(*) into v_count from user_ind_columns
 where table_name='INV_PROCESSING' and index_name='INV_TEST_ACTOR_IX'
   and column_name='ACTOR' and column_position=1;
 if v_count<>1 or dbms_lob.instr(dbms_metadata.get_ddl('INDEX','INV_TEST_ACTOR_IX'),'"CREATED_AT"')=0 then
  raise_application_error(-20101,'The direct history index changed');
 end if;
 execute immediate q'~explain plan set statement_id='QA_SCOPE' for
  select count(*) from inv_ai_monitoring where source='Direct' and received_at>systimestamp-interval '30' day~';
 select listagg(operation||' '||options||' '||object_name,' / ' on overflow truncate) within group (order by id)
 into v_plan from plan_table where statement_id='QA_SCOPE';
 if v_plan is null then raise_application_error(-20101,'No plan was produced for Monitoring'); end if;
 dbms_output.put_line('PASS: 5,000 synthetic PDFs; scoped Monitoring count took '||v_elapsed*10||' ms on local Oracle');
 dbms_output.put_line('PLAN: '||v_plan);
 rollback;
end;
/
