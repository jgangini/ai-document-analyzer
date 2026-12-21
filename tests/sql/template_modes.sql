-- Run as INV_DATA on a freshly seeded disposable instance. No Object Storage calls.
whenever sqlerror exit failure rollback
set serveroutput on
declare
 v_count number; v_version number; v_batch number; v_generation number;
 v_template clob; v_prefix inv_route.prefix%type;
 v_doc json_object_t:=json_object_t.parse('{"fields":[]}');
 procedure reject_mode(p_mode varchar2) is
 begin
  v_doc.put('direct_mode',p_mode);
  inv_catalog.save_template(v_doc.to_clob(),v_version,null);
  raise_application_error(-20131,'Unexpectedly accepted an invalid or empty fields template.');
 exception when others then if sqlcode<>-20011 then raise; end if;
 end;
begin
 select count(*) into v_count from inv_v_active_templates t cross join inv_settings s
  where (t.prefix=s.source_prefix||'billing/' and t.field_count>0 and t.is_default=1)
   or (t.prefix in (s.source_prefix||'contracts/',s.source_prefix||'authorizations/',s.source_prefix||'accident-reports/')
       and t.field_count=0 and json_value(t.definition,'$.direct_mode')='segments');
 if v_count<>4 then raise_application_error(-20130,'Missing starter route or unexpected default.'); end if;
 v_doc.put('name','QA segments '||lower(rawtohex(sys_guid())));
 reject_mode('unknown');
 reject_mode('fields');
 v_doc.put('direct_mode','segments');
 inv_catalog.save_template(v_doc.to_clob(),v_version,null);
 select prefix,inv_catalog.execution_definition(definition,null) into v_prefix,v_template
  from inv_v_active_templates where version_id=v_version;
 if nvl(json_value(v_template,'$.direct_mode'),'missing')<>'segments' then
  raise_application_error(-20132,'Lost segment mode in worker input.');
 end if;
 inv_ingest.open_batch(v_prefix||'test.zip','test',null,v_batch,v_generation,v_template);
 if v_batch is not null then raise_application_error(-20133,'Fieldless route accepted a ZIP.'); end if;
 rollback;
 dbms_output.put_line('PASS: default categories, mode validation, worker input and ZIP protection.');
exception when others then rollback; raise;
end;
/
