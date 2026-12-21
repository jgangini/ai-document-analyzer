-- Disposable Oracle Free only. Simulate the two independent Object Storage writes.
create package dbms_cloud as
 fail_at number;
 calls number:=0;
 procedure put_object(credential_name varchar2,object_uri varchar2,contents blob);
end;
/
create package body dbms_cloud as
 procedure put_object(credential_name varchar2,object_uri varchar2,contents blob) is
 begin
  calls:=calls+1;
  if calls=fail_at then raise_application_error(-20101,'Storage fixture'); end if;
 end;
end;
/
declare
 v_id varchar2(32);
 v_other varchar2(32);
 v_failed varchar2(32);
 v_pdf blob:=to_blob(hextoraw('255044462D'));
 n number;
 v_grant number;
 r clob;
 v_json varchar2(4000):='{"city":"PrivateNorth","items":[{"code":12},{"code":"P-09"}],"flag":false,"note":null}';
 procedure expect(ok boolean,label varchar2) is
 begin
  if not ok or ok is null then raise_application_error(-20101,label); end if;
 end;
 procedure invalid(b blob) is
 begin
  inv_upload.test_pdf('rejected.pdf',v_pdf,v_id,'source/qa/','details.json',b);
  raise_application_error(-20101,'Invalid metadata accepted');
 exception when others then if sqlcode<>-20026 then raise; end if;
 end;
 procedure send_file(p_name varchar2,p_json varchar2,p_id out varchar2) is
 begin
  dbms_cloud.calls:=0;
  inv_upload.test_pdf(p_name,v_pdf,p_id,'source/qa/','details.json',to_blob(utl_raw.cast_to_raw(p_json)));
 end;
begin
 update inv_settings set object_base_url='https://fixture.invalid/' where id=1;
 sys.proof_session.use_session('LOCAL_A','401');
 invalid(to_blob(hextoraw('7B2278223A22FF227D')));
 invalid(to_blob(utl_raw.cast_to_raw('{"a":{"x":1,"x":2}}')));
 invalid(to_blob(utl_raw.cast_to_raw('1')));
 invalid(to_blob(utl_raw.cast_to_raw('{"x":"'||rpad('x',2001,'x')||'"}')));
 invalid(to_blob(utl_raw.cast_to_raw(rpad('[',17,'[')||'0'||rpad(']',17,']'))));
 select count(*) into n from inv_processing where filename='rejected.pdf';
 expect(n=0 and dbms_cloud.calls=0,'Invalid upload persisted');
 dbms_cloud.fail_at:=1;
 send_file('unconfirmed.pdf',v_json,v_failed);
 select count(*) into n from inv_processing where test_id=v_failed and error_code='metadata_unconfirmed';
 expect(n=1 and dbms_cloud.calls=1,'PDF sent despite JSON failure');
 dbms_cloud.fail_at:=2;
 send_file('partial.pdf',v_json,v_failed);
 select count(*) into n from inv_processing where test_id=v_failed and error_code='upload_unconfirmed';
 expect(n=1 and dbms_cloud.calls=2,'Partial upload not recorded');
 dbms_cloud.fail_at:=null;
 dbms_cloud.calls:=0;
 inv_upload.test_pdf('plain.pdf',v_pdf,v_id,'source/qa/');
 select count(*) into n from inv_direct_metadata where test_id=v_id;
 expect(n=0 and dbms_cloud.calls=1,'Plain PDF changed');
 send_file('sidecar.pdf',v_json,v_id);
 expect(dbms_cloud.calls=2,'Missing original');
 send_file('other.pdf','[{"city":7,"new key":"OnlyOwner"}]',v_other);
 select count(*) into n from inv_ai_metadata;
 expect(n=0,'Pending metadata visible');
 update inv_processing set state='DONE',result_json='[{"key":"qa_amount","status":"found","method":"native","original":"123"}]'
 where test_id in (v_id,v_other);
 select count(*) into n from inv_ai_metadata where test_id=v_id;
 expect(n=5,'Scalar projection');
 select count(*) into n from inv_metadata_guide where dbms_lob.instr(field_guide,'city')>0;
 expect(n=1,'No data guide');
 r:=inv_query.run_filters('{"metric":"metadata","invoice":"sidecar.pdf","fields":["$.city","qa_amount"]}');
 expect(json_value(r,'$.rows[0].text')='PrivateNorth' and json_value(r,'$.rows[1].text')='123'
   and json_value(r,'$.rows[1].origin')='native','Mixed sources lost');
 sys.proof_session.use_session('LOCAL_B','402');
 select count(*) into n from inv_ai_metadata;
 expect(n=0,'Private metadata visible');
 sys.proof_session.use_session('LOCAL_A','401');
 inv_access.share_read(v_grant,p_username=>'LOCAL_B',p_test_id=>v_id);
 sys.proof_session.use_session('LOCAL_B','402');
 dbms_cloud_ai.fixture_answer:='{"sql":"List item codes"}';
 dbms_cloud_ai.fixture_sql:=q'~select field_value from inv_ai_properties where field_path='$.items[*].code' order by field_value~';
 r:=inv_query.ask('Que codigos aparecen en los metadatos');
 expect(json_value(r,'$.rows[0].FIELD_VALUE')='12' and json_value(r,'$.rows[1].FIELD_VALUE')='P-09'
   and not json_exists(r,'$.rows[2]'),'Bad native array lookup '||substr(r,1,540));
 expect(dbms_lob.instr(dbms_cloud_ai.observed_prompt,'PrivateNorth')=0 and
   dbms_lob.instr(dbms_cloud_ai.observed_prompt,'new key')=0 and
   dbms_lob.instr(dbms_cloud_ai.observed_prompt,'OnlyOwner')=0,'Prompt exposed values or private keys');
 r:=inv_query.run_filters('{"metric":"metadata","field":"$.items[*].code"}');
 expect(json_value(r,'$.rows[0].text')='12' and json_value(r,'$.rows[1].text')='P-09'
   and json_value(r,'$.rows[0].origin')='json','Bad dashboard array lookup '||substr(r,1,540));
 r:=inv_query.run_filters('{"metric":"metadata","term":"OnlyOwner"}');
 expect(not json_exists(r,'$.rows[0]'),'Private value exposed');
 sys.proof_session.use_session('LOCAL_A','401');
 inv_access.withdraw(v_grant);
 sys.proof_session.use_session('LOCAL_B','402');
 r:=inv_query.ask('Que codigos aparecen en los metadatos');
 expect(json_value(r,'$.route')='sql' and not json_exists(r,'$.rows[0]'),'Native SQL returned revoked JSON');
 r:=inv_query.run_filters('{"metric":"metadata","field":"$.items[*].code"}');
 expect(not json_exists(r,'$.rows[0]'),'Revoked JSON visible');
 rollback;
 delete from inv_processing where filename in ('unconfirmed.pdf','partial.pdf','plain.pdf','sidecar.pdf','other.pdf');
 update inv_settings set object_base_url=null where id=1;
 commit;
 dbms_output.put_line('PASS: strict metadata, partial writes, scoped paths, arrays, values and revocation');
end;
/
