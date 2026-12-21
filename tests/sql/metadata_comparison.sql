-- Disposable Oracle Free, with the application context from prove_select_ai.py.
declare
 v_id number;
 v_payload clob;
 v_count number;
 procedure store_path(path_ varchar2,kind_ varchar2,valid_ boolean) is
 begin
  select json_object('name' value 'Path QA','fields' value json_array(json_object(
   'key' value 'key1','label' value 'Value','labels' value json_array('Value'),
   'type' value 'string','applicability' value 'optional','json_path' value path_,'json_type' value kind_)))
  into v_payload from dual;
  inv_catalog.save_template(v_payload,v_id,null);
  if not valid_ then raise_application_error(-20101,'Invalid mapping accepted '||path_); end if;
  select count(*) into v_count from inv_metadata_mapping where version_id=v_id and json_path=path_ and json_type=kind_;
  if v_count<>1 or dbms_lob.instr(inv_catalog.execution_definition(v_payload,null),'json_path')>0 then
   raise_application_error(-20101,'Path lost or included in extraction payload');
  end if;
  rollback to path_fixture;
 exception when others then if valid_ or sqlcode<>-20011 then raise; end if;
 end;
 procedure source_case(extra varchar2,valid_ boolean) is
 begin
  v_payload:='{"name":"Source QA","fields":[{"key":"pdf","label":"PDF","type":"string","labels":["PDF"],"applicability":"required"},'
    ||'{"label":"Metadata","type":"string","applicability":"optional",'||extra||'}]}';
  inv_catalog.save_template(v_payload,v_id,null);
  if not valid_ then raise_application_error(-20101,'Invalid field accepted'); end if;
  select count(*) into v_count from inv_template_fields where version_id=v_id;
  if v_count<>1 or dbms_lob.instr(inv_catalog.execution_definition(v_payload,null),'Metadata')>0 then
   raise_application_error(-20101,'Metadata included in worker contract'); end if;
  select count(*) into v_count from inv_metadata_mapping where version_id=v_id and field_key='meta' and json_path='$.id';
  if v_count<>1 then raise_application_error(-20101,'Metadata mapping lost'); end if;
  rollback to path_fixture;
 exception when others then if valid_ or sqlcode<>-20011 then raise; end if;
 end;
begin
 insert into inv_target values('FACTURAS','Test catalog');
 savepoint path_fixture;
 source_case('"key":"meta","field_source":"metadata","json_path":"$.id"',true);
 source_case('"key":"meta","field_source":"metadata"',false);
 source_case('"key":"meta","field_source":"metadata","json_path":"$.id","labels":["PDF"]',false);
 source_case('"key":"meta","field_source":"extraction","json_path":"$.id","labels":["PDF"]',false);
 source_case('"key":"pdf","field_source":"metadata","json_path":"$.id"',false);
 source_case('"key":"meta","field_source":"unknown","labels":["PDF"]',false);
 store_path('$."Order ID"[*].code','string',true);
 store_path('$[1].total','number',true);
 store_path('$.id','object',false);
 store_path('$.foo[0][*]','any',false);
 store_path('$.foo..x','any',false);
 store_path('$.x?(@.b)','string',false);
 store_path('$.x[01]','boolean',false);
 store_path('$."simple"','number',false);
 store_path('$.'||rpad('a',511,'x'),'number',false);
 store_path(null,'number',false);
 rollback;
end;
/
declare
 v_version number;
 reply clob;
 v_grant number;
 n number;
 procedure expect_rows(expected number,label varchar2) is
 begin
  select count(*) into n from inv_metadata_comparison where test_id='compare.fixture';
  if n<>expected then raise_application_error(-20101,label||' (rows='||n||')'); end if;
 end;
begin
 sys.proof_session.use_session('LOCAL_A','411');
 insert into inv_templates(name,version_no,definition) values('Compare',1,
  '{"fields":[
    {"key":"amount","type":"currency","json_path":"$.totals[*]","json_type":"number"},
    {"key":"localized","type":"currency","json_path":"$.local","json_type":"string"},
    {"key":"issued","type":"date","json_path":"$.date","json_type":"string"},
    {"key":"customer","type":"string","json_path":"$.names[1]","json_type":"any"},
    {"key":"suggested","type":"string","json_path":"$.flag","json_type":"boolean"},
    {"key":"unreadable","type":"string","json_path":"$.empty","json_type":"string"},
    {"key":"absent","type":"string","json_path":"$.missing","json_type":"string"},
    {"key":"unmapped","type":"string"}
  ]}') returning version_id into v_version;
 insert into inv_template_fields(version_id,field_key,label,data_type,required_flag)
  select t.version_id,j.field_key,j.field_key,j.data_type,1 from inv_templates t
  cross apply json_table(t.definition,'$.fields[*]' columns(
   field_key varchar2(64) path '$.key',data_type varchar2(12) path '$.type')) j
  where t.version_id=v_version;
 insert into inv_processing(test_id,actor,version_id,filename,state,result_json)
  values('compare.fixture','LOCAL_A',v_version,'comparison.pdf','DONE',
  '[{"key":"amount","status":"found","method":"ocr","page":2,"original":"$ 1.234,50","normalized":"1234.50"},
    {"key":"localized","status":"found","method":"native","original":"1.234,5","normalized":"1234.5"},
    {"key":"issued","status":"found","method":"native","original":"31-12-2025","normalized":"2025-12-31"},
    {"key":"customer","status":"found","method":"native","original":"  Ana   Perez "},
    {"key":"suggested","status":"found","method":"genai","original":"true"},
    {"key":"unreadable","status":"invalid","method":"ocr","original":"invalid"},
    {"key":"absent","status":"found","method":"native","original":"present"}]');
 expect_rows(0,'PDF without attachment');
 insert into inv_direct_metadata(test_id,filename,object_key,content_sha256,payload,leaves)
  values('compare.fixture','comparison.json','source/compare/comparison.json',standard_hash('fixture','SHA256'),
   '{"totals":[1234.5,1234.51,"1234.50",null],"local":"1.234,50","date":"31/12/2025",
     "names":["Private","ana perez"],"flag":true,"empty":" ","unmapped":"Hidden"}',
   '[{"path":"$.totals[0]","key":"$.totals[*]","type":"number","value":1234.5},
     {"path":"$.totals[1]","key":"$.totals[*]","type":"number","value":1234.51},
     {"path":"$.totals[2]","key":"$.totals[*]","type":"string","value":"1234.50"},
     {"path":"$.totals[3]","key":"$.totals[*]","type":"null","value":null},
     {"path":"$.local","key":"$.local","type":"string","value":"1.234,50"},
     {"path":"$.date","key":"$.date","type":"string","value":"31/12/2025"},
     {"path":"$.names[0]","key":"$.names[*]","type":"string","value":"Private"},
     {"path":"$.names[1]","key":"$.names[*]","type":"string","value":"ana perez"},
     {"path":"$.flag","key":"$.flag","type":"boolean","value":true},
     {"path":"$.empty","key":"$.empty","type":"string","value":" "},
     {"path":"$.unmapped","key":"$.unmapped","type":"string","value":"Hidden"}]');
 select count(*) into n from inv_ai_metadata where test_id='compare.fixture'
  and location_path in ('$.unmapped','$.names[0]');
 if n<>0 then raise_application_error(-20101,'Unpublished metadata visible'); end if;
 expect_rows(10,'Expected all mapped fields and each wildcard position');
 select count(*) into n from inv_metadata_comparison where test_id='compare.fixture' and (
  (location_path='$.totals[0]' and comparison='match' and pdf_value='$ 1.234,50' and page_no=2 and method='ocr')
  or (location_path='$.totals[1]' and comparison='different')
  or (location_path='$.totals[2]' and comparison='type_mismatch' and value_type='string' and expected_type='number')
  or (location_path='$.totals[3]' and comparison='missing_json')
  or (location_path in ('$.local','$.date','$.names[1]') and comparison='match' and method='native')
  or (location_path='$.flag' and comparison='missing_pdf' and pdf_value is null)
  or (location_path='$.empty' and comparison='missing_both' and pdf_value is null)
  or (location_path='$.missing' and comparison='missing_json' and json_value_text is null));
 if n<>10 then raise_application_error(-20101,'Unexpected comparison, source or evidence (passed='||n||')'); end if;
 reply:=inv_query.run_filters('{"metric":"metadata","comparison":"differences","field":"$.totals[*]"}');
 if not json_exists(reply,'$.rows[2]') or json_exists(reply,'$.rows[3]') or
    nvl(json_value(reply,'$.rows[0].comparison'),'?')<>'different' or
    nvl(json_value(reply,'$.rows[0].page'),'?')<>'2' then
  raise_application_error(-20101,'Bad differences '||substr(reply,1,550));
 end if;
 reply:=inv_query.run_filters('{"metric":"metadata","invoice":"comparison.pdf","field":"$.totals[*]"}');
 if not json_exists(reply,'$.rows[0]') then raise_application_error(-20101,'No initial JSON context'); end if;
 reply:=inv_query.run_filters('{"metric":"metadata","invoice":"comparison.pdf","comparison":"all"}');
 if not json_exists(reply,'$.rows[9]') or json_exists(reply,'$.rows[10]') then
  raise_application_error(-20101,'Comparison inherited a narrow JSON path');
 end if;
 reply:=inv_query.run_filters('{"metric":"metadata","comparison":"all","field":"suggested"}');
 if nvl(json_value(reply,'$.rows[0].comparison'),'?')<>'missing_pdf' then
  raise_application_error(-20101,'Missing source dropped');
 end if;
 select count(*) into n from inv_metadata_guide where version_id=v_version and dbms_lob.instr(field_guide,'unmapped')>0;
 if n<>0 then raise_application_error(-20101,'Guide includes unpublished paths'); end if;
 update inv_processing set state='RUNNING' where test_id='compare.fixture';
 expect_rows(0,'Pending PDF');
 update inv_processing set state='DONE',history_hidden_at=systimestamp where test_id='compare.fixture';
 expect_rows(0,'Hidden PDF');
 update inv_processing set history_hidden_at=null where test_id='compare.fixture';
 sys.proof_session.use_session('LOCAL_B','412');
 expect_rows(0,'Private PDF');
 sys.proof_session.use_session('LOCAL_A','411');
 inv_access.share_read(v_grant,p_username=>'LOCAL_B',p_test_id=>'compare.fixture');
 sys.proof_session.use_session('LOCAL_B','412');
 expect_rows(10,'Shared PDF');
 sys.proof_session.use_session('LOCAL_A','411');
 inv_access.withdraw(v_grant);
 sys.proof_session.use_session('LOCAL_B','412');
 expect_rows(0,'Revoked PDF');
 reply:=inv_query.run_filters('{"metric":"metadata","comparison":"all"}');
 if json_exists(reply,'$.rows[0]') then raise_application_error(-20101,'Revoked comparison returned'); end if;
 rollback;
 dbms_output.put_line('PASS: mapped JSON comparisons, indexed arrays, provenance, missing values and revocation');
end;
/
