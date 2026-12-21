declare
 v_thread varchar2(32);
 v_chart_thread varchar2(32);
 v_answer_id varchar2(32);
 v_sql_turn varchar2(32);
 v_reply clob;
 v_count number;
 v_board number;
 v_tile number;
 v_calls number;
 v_field_id varchar2(32):=rawtohex(sys_guid());

 procedure expect(p_condition boolean,p_message varchar2) is
 begin
  if p_condition is null or not p_condition then raise_application_error(-20101,p_message); end if;
 end;
begin
 sys.proof_session.use_session('LOCAL_A','901');
 dbms_cloud_ai.fixture_answer:='{"sql":"Group execution count by source","presentation":"pie"}';
 dbms_cloud_ai.fixture_sql:='select source,count(*) as total from inv_ai_monitoring group by source';
 v_reply:=inv_query_history.ask('Count the executions by source');
 v_thread:=json_value(v_reply,'$.conversationId');
 expect(v_thread is not null and json_value(v_reply,'$.route')='sql','Missing native SQL conversation');
 expect(json_value(v_reply,'$.presentation')='pie','The initial circular chart was lost');

 v_sql_turn:=json_value(v_reply,'$.turnId');
 expect(v_sql_turn is not null,'Missing saved SQL turn ID');
 v_reply:=inv_query_history.dashboard_answer(v_sql_turn);
 expect(json_value(v_reply,'$.filters.metric')='sql_snapshot','Generated SQL must be a snapshot');
 v_board:=json_value(inv_dashboards.create_dashboard('SQL snapshot test'),'$.id' returning number);
 v_tile:=json_value(inv_dashboards.pin_tile(v_board,'Counts','bar',v_reply,'ADMIN'),'$.id' returning number);
 inv_dashboards.refresh_tile(v_board,v_tile);
 v_reply:=inv_dashboards.read_dashboard(v_board);
 expect(json_exists(v_reply,'$.tiles[0].result.rows[0]'),'Refresh lost SQL snapshot');
 inv_dashboards.delete_dashboard(v_board);

 -- Insert saved dashboard results directly. The chat must neither restore them
 -- as agent replies nor include them in future prompts.
 v_answer_id:=rawtohex(sys_guid());
 v_reply:=inv_query.run_filters('{"metric":"executions","dimension":"source"}');
 insert into inv_query_turn(turn_id,thread_id,question,answer)
 values(v_answer_id,v_thread,'Previous dashboard entry',v_reply);
 insert into inv_query_turn(turn_id,thread_id,question,answer) values(v_field_id,v_thread,'Historic ranking',
  '{"status":"field_matches","rows":[{"invoiceNumber":"RANK-HISTORIC","currency":"USD","text":"USD 20"}]}');
 insert into inv_query_turn(turn_id,thread_id,question,answer) values(rawtohex(sys_guid()),v_thread,'Old tool',
  '{"status":"sources","metric":"evidence","rows":[{"text":"uncited"}]}');

 sys.proof_session.use_session('LOCAL_A','902');
 v_reply:=inv_query_history.restore(v_thread);
 expect(json_value(v_reply,'$.conversationId')=v_thread,'Conversation was lost after signing in again');
 expect(json_value(v_reply,'$.turns[0].result.turnId')=v_sql_turn,'Wrong restored turn ID');
 expect(json_value(v_reply,'$.turns[0].result.metric')='sql' and not json_exists(v_reply,'$.turns[1]'),
        'Unsupported saved results appeared in chat');
 v_reply:=inv_query_history.dashboard_answer(v_answer_id);
 expect(json_value(v_reply,'$.status')='ok','An aggregate answer cannot be pinned after signing in again');
 dbms_cloud_ai.fixture_answer:='{"sql":"Count batch executions","presentation":"table"}';
 dbms_cloud_ai.fixture_sql:=q'~select count(*) as total from inv_ai_monitoring where source='Batch'~';
 v_reply:=inv_query_history.ask('Only in batches?',v_thread);
 expect(json_value(v_reply,'$.presentation')='table' and
        dbms_lob.instr(dbms_cloud_ai.observed_prompt,'Group execution count by source')>0 and
        dbms_lob.instr(dbms_cloud_ai.observed_prompt,'Previous dashboard entry')=0 and
        dbms_lob.instr(dbms_cloud_ai.observed_prompt,'Historic ranking')=0 and
        dbms_lob.instr(dbms_cloud_ai.observed_prompt,'Old tool')=0,
        'Unexpected context for a follow-up in a new APEX session');

 sys.proof_session.use_session('LOCAL_B','903');
 v_reply:=inv_query_history.restore(v_thread);
 expect(json_value(v_reply,'$.conversationId') is null,'A different owner restored the conversation');
 v_reply:=inv_query_history.ask('Change the visible conversation?',v_thread);
 expect(json_value(v_reply,'$.status')='stale','A different owner wrote to the conversation');
 begin
  v_reply:=inv_query_history.dashboard_answer(v_answer_id);
  raise_application_error(-20101,'A different owner could pin the saved answer');
 exception when no_data_found then null;
 end;

 sys.proof_session.use_session('LOCAL_A','904');
 update inv_operator set permission='REVIEW' where username='LOCAL_A';
 v_reply:=inv_query_history.restore(v_thread);
 expect(json_value(v_reply,'$.conversationId') is null,'A lower role restored an admin conversation');
 update inv_operator set permission='ADMIN' where username='LOCAL_A';


 v_chart_thread:=inv_query_history.create_thread('Other chart');
 v_reply:=inv_query_history.ask('Count executions',v_chart_thread);
 expect(json_value(v_reply,'$.route')='sql' and
        dbms_lob.instr(dbms_cloud_ai.observed_prompt,'Only in batches?')=0,
        'A different conversation inherited the last question');
 dbms_cloud_ai.delete_thread_id:=v_chart_thread;
 v_reply:=inv_query_history.ask('Late result',v_chart_thread);
 select count(*) into v_count from inv_query_turn where thread_id=v_chart_thread;
 expect(json_value(v_reply,'$.status')='stale' and v_count=0,'A late result reopened a deleted conversation');
 update inv_query_thread set updated_at=systimestamp-interval '31' minute where thread_id=v_thread;
 dbms_cloud_ai.fixture_answer:='{"clarify":true}';
 v_reply:=inv_query_history.ask('¿Y ahora?',v_thread);
 expect(json_value(v_reply,'$.status')='unclear' and
        dbms_lob.instr(dbms_cloud_ai.observed_prompt,'Only in batches?')=0,
        'Expired history reached the provider');

 insert into inv_test_page(test_id,page_no,width_px,height_px,picture,ocr_total,ocr_shown,ocr_lines,text_method)
 values('synthetic.two',1,100,100,empty_blob(),1,1,'[{"text":"Verified synthetic clause"}]','ocr');
 insert into inv_test_page(test_id,page_no,width_px,height_px,picture,ocr_total,ocr_shown,ocr_lines,text_method)
 values('synthetic.one',1,100,100,empty_blob(),1,1,'[{"text":"Private clause"}]','ocr');
 dbms_cloud_ai.fixture_answer:='{"sql":"Find fixture document","rag":"Resume la cláusula","search":"synthetic","multiple":false,"whole":false}';
 dbms_cloud_ai.fixture_sql:=q'~select filename from inv_ai_documents where filename like 'private-fixture-%'~';
 v_calls:=dbms_cloud_ai.sql_calls;
 v_reply:=inv_query_history.ask('Resume la cláusula',v_thread,'N');
 expect(json_value(v_reply,'$.status')='consent' and dbms_cloud_ai.sql_calls=v_calls and dbms_cloud_ai.rag_calls=0,
        'GraphRAG ran without consent');
 v_reply:=inv_query_history.ask('Resume la cláusula',v_thread,'Y');
 expect(json_value(v_reply,'$.metric')='evidence' and dbms_cloud_ai.rag_calls=1
        and json_value(v_reply,'$.claims[0].source' returning number)=1
        and json_value(v_reply,'$.rows[0].document')='Direct:synthetic.two' and not json_exists(v_reply,'$.rows[1]'),
        'GraphRAG did not cite the authorized page '||substr(v_reply,1,500));
 v_reply:=inv_query_history.restore(v_thread);
 expect(json_value(v_reply,'$.turns[2].result.status')='unclear' and
        json_value(v_reply,'$.turns[3].result.metric')='evidence' and not json_exists(v_reply,'$.turns[4]'),
        'Invalid persisted chat history after consent');
 dbms_cloud_ai.fixture_sql:=q'~select filename from inv_ai_documents where filename='private-fixture-a.pdf'~';
 v_reply:=inv_query_history.ask('Read the unshared document',v_thread,'Y');
 expect(json_value(v_reply,'$.status')='unclear' and dbms_cloud_ai.rag_calls=1,'Unauthorized content reached RAG');

 savepoint partial_comparison;
 insert into inv_processing(test_id,actor,version_id,filename,state)
 select 'synthetic.more',actor,version_id,'more.pdf','DONE' from inv_processing where test_id='synthetic.two';
 insert into inv_test_page(test_id,page_no,width_px,height_px,picture,ocr_total,ocr_shown,ocr_lines,text_method)
 values('synthetic.more',1,100,100,empty_blob(),1,1,'[{"text":"Another synthetic clause"}]','ocr');
 dbms_cloud_ai.fixture_answer:='{"sql":"Compare files","rag":"Compare clauses","multiple":true,"whole":true}';
 dbms_cloud_ai.fixture_sql:=q'~select filename from inv_ai_documents where filename in ('private-fixture-b.pdf','more.pdf')~';
 v_reply:=inv_query.ask('Compare both files',v_thread,'Y');
 expect(json_value(v_reply,'$.reason')='scope' and dbms_cloud_ai.rag_calls=2,
        'One source was accepted for a two-document comparison');
 dbms_cloud_ai.fixture_answer:='{"sql":"filename:p","rag":"Summarize p","whole":true}';
 v_calls:=dbms_cloud_ai.sql_calls;
 v_reply:=inv_query.ask('Summarize p',v_thread,'Y');
 expect(json_value(v_reply,'$.reason')='ambiguous' and dbms_cloud_ai.rag_calls=2,
        'Ambiguous filename reached RAG '||substr(v_reply,1,400));
 rollback to partial_comparison;

 dbms_cloud_ai.fixture_answer:='{"sql":"filename:private-fixture-b","rag":"Resume el documento","whole":true}';
 v_reply:=inv_query.ask('Resume private-fixture-b',v_thread,'N');
 expect(json_value(v_reply,'$.status')='consent' and dbms_cloud_ai.rag_calls=2,'Filename bypassed consent');
 v_reply:=inv_query.ask('Resume otro documento',v_thread,'Y');
 expect(json_value(v_reply,'$.reason')='scope' and dbms_cloud_ai.rag_calls=2,'Accepted an invented identifier');
 v_reply:=inv_query.ask('Resume PRIVATE-fixture-B',v_thread,'Y');
 expect(json_value(v_reply,'$.selection')='filename' and json_value(v_reply,'$.metric')='evidence'
        and json_value(v_reply,'$.rows[0].document')='Direct:synthetic.two' and dbms_cloud_ai.rag_calls=3
        and instr(json_value(v_reply,'$.claims[0].text'),'private-fixture-b.pdf')=1,
        'Literal lookup did not use the authorized graph '||substr(v_reply,1,400));
 dbms_cloud_ai.fixture_answer:='{"sql":"filename:private-fixture-a.pdf","rag":"Read file","whole":true}';
 v_reply:=inv_query.ask('Read private-fixture-a.pdf',v_thread,'Y');
 expect(json_value(v_reply,'$.reason')='not_found','Unauthorized PDF matched');
 dbms_cloud_ai.fixture_answer:='{"sql":"filename:private-fixture-%","rag":"Read file","whole":true}';
 v_reply:=inv_query.ask('Read private-fixture-%',v_thread,'Y');
 expect(json_value(v_reply,'$.reason')='not_found' and dbms_cloud_ai.rag_calls=3
        and dbms_cloud_ai.sql_calls=v_calls,'Filename treated as wildcard or sent to SQL_TOOL');
 dbms_cloud_ai.staged:=0;
 dbms_cloud_ai.fixture_answer:='{"native":"PAGES","sql":"filename:private-fixture-a.pdf","rag":"Read file","whole":true}';
 v_reply:=inv_query.ask('Read private-fixture-a.pdf',v_thread,'N');
 expect(json_value(v_reply,'$.status')='consent' and dbms_cloud_ai.rag_calls=3,'Native RAG bypassed consent');
 v_reply:=inv_query.ask('Read private-fixture-a.pdf',v_thread,'Y');
 expect(json_value(v_reply,'$.reason')='not_found' and dbms_cloud_ai.rag_calls=3
        and dbms_cloud_ai.sql_calls=v_calls and dbms_cloud_ai.staged=0,'Native RAG reached an unauthorized file or an unassigned SQL tool');
 savepoint overlapping_names;
 insert into inv_processing(test_id,actor,version_id,filename,state)
 select 'synthetic.short',actor,version_id,'b.pdf','DONE' from inv_processing where test_id='synthetic.two';
 dbms_cloud_ai.fixture_answer:='{"native":"PAGES","sql":"Rewritten search","answer":"Respuesta del equipo\nSources:\n  - source-1.txt (p. 1)"}';
 v_reply:=inv_query.ask('Resume private-fixture-b.pdf',v_thread,'Y');
 expect(json_value(v_reply,'$.rows[0].filename')='private-fixture-b.pdf' and dbms_cloud_ai.staged=1
        and not inv_rag_scope.opened and dbms_cloud_ai.rag_calls=3
        and instr(json_value(v_reply,'$.claims[0].text'),'Respuesta del equipo')>0,
        'Filename suffix expanded the selection or lost the verified native source');
 dbms_cloud_ai.fixture_answer:='{"native":"PAGES","sql":"Rewritten search","answer":"{\"status\":\"error\",\"message\":\"No matching results found from vector search\"}"}';
 v_reply:=inv_query.ask('Resume private-fixture-b.pdf',v_thread,'Y');
 expect(json_value(v_reply,'$.status')='unavailable' and dbms_cloud_ai.rag_calls=3 and not inv_rag_scope.opened,
        'Native retrieval error must close the scope without a second call');
 rollback to overlapping_names;

 -- A provider can attach valid citations to an explicit abstention.
 dbms_cloud_ai.fixture_answer:='{"sql":"filename:private-fixture-b.pdf","rag":"Verify requested detail","reader":"{\"status\":\"unclear\"}","search":"synthetic"}';
 v_reply:=inv_query.ask('Verify private-fixture-b.pdf',v_thread,'Y');
 expect(json_value(v_reply,'$.status')='unclear' and json_value(v_reply,'$.reason')='no_text'
        and not json_exists(v_reply,'$.claims') and not json_exists(v_reply,'$.rows'),
        'Abstention with valid citations became a verified answer');
 dbms_cloud_ai.fixture_answer:='{"sql":"filename:private-fixture-b.pdf","rag":"Verify requested detail","reader":"{\"status\":\"error\"}","search":"synthetic"}';
 v_reply:=inv_query.ask('Verify private-fixture-b.pdf',v_thread,'Y');
 expect(json_value(v_reply,'$.status')='unavailable' and json_value(v_reply,'$.code' returning number)=-20063
        and not json_exists(v_reply,'$.claims') and not json_exists(v_reply,'$.rows'),
        'Reader error with valid citations became a verified answer');

 v_calls:=dbms_cloud_ai.sql_calls;
 dbms_cloud_ai.fixture_answer:='{"sql":" ","rag":"Read file"}';
 v_reply:=inv_query.ask('synthetic',v_thread,'Y');
 expect(json_value(v_reply,'$.reason')='scope' and dbms_cloud_ai.sql_calls=v_calls,
        'Blank selection reached SQL');
 dbms_cloud_ai.fixture_answer:='{"sql":"search","rag":"Read clause","search":"Private"}';
 v_reply:=inv_query.ask('synthetic',v_thread,'N');
 expect(json_value(v_reply,'$.status')='consent','Discovery bypassed consent');
 v_reply:=inv_query.ask('Private clause',v_thread,'Y');
 expect(json_value(v_reply,'$.reason')='not_found','Invisible document reached discovery');
 v_reply:=inv_query.ask('synthetic',v_thread,'Y');
 expect(json_value(v_reply,'$.selection')='search' and json_value(v_reply,'$.metric')='evidence'
        and json_value(v_reply,'$.rows[0].document')='Direct:synthetic.two' and dbms_cloud_ai.sql_calls=v_calls,
        'Discovery lost the original question or used SQL');

 v_reply:=inv_query_history.dashboard_answer(v_field_id);
 v_board:=json_value(inv_dashboards.create_dashboard('Historic proof'),'$.id' returning number);
 v_tile:=json_value(inv_dashboards.pin_tile(v_board,'Historic ranking','table',v_reply,'ADMIN'),'$.id' returning number);
 inv_dashboards.refresh_tile(v_board,v_tile);
 v_reply:=inv_dashboards.read_dashboard(v_board);
 expect(json_value(v_reply,'$.tiles[0].result.status')='field_matches' and
        json_value(v_reply,'$.tiles[0].result.filters.metric')='field_snapshot' and
        json_value(v_reply,'$.tiles[0].result.rows[0].invoiceNumber')='RANK-HISTORIC',
        'Historic ranking did not keep its saved rows');

 inv_query_history.delete_thread(v_thread);
 select count(*) into v_count from inv_query_turn where thread_id=v_thread;
 expect(v_count=0,'Deleting a conversation left orphaned turns');
 v_reply:=inv_query_history.ask('Retry a deleted conversation',v_thread);
 expect(json_value(v_reply,'$.status')='stale','A deleted conversation was recreated');
 dbms_output.put_line('PASS: native history and graph citations, access, consent and dashboard isolation');
 rollback;
end;
/
