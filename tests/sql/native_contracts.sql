declare
 files clob;
 plan json_object_t:=json_object_t.parse('{"whole":true,"multiple":true}');
 data json_object_t;
 pages json_array_t;
 expected number;
 actual number;
 total number;
begin
 select json_arrayagg(json_object('FILENAME' value filename) returning clob),count(*)
  into files,total from inv_data.inv_ai_documents where template_name='Contracts'
  and regexp_like(filename,'^contrato_RL-IPS-2026-031[1-5][.]pdf$');
 if total<>5 then raise_application_error(-20001,'Expected exactly five fixture PDFs'); end if;
 data:=inv_data.inv_native_agent.retrieve(plan,files,inv_data.inv_access.current_epoch());
 pages:=data.get_array('pages');
 if pages is null or pages.get_size<>15 then raise_application_error(-20002,'Expected 15 pages'); end if;
 for i in 0..pages.get_size-1 loop
  declare
   pg json_object_t:=treat(pages.get(i) as json_object_t);
   filename_ varchar2(1024):=pg.get_string('filename');
   page_ number:=pg.get_number('page');
   page_text clob:=pg.get_clob('text');
  begin
   select sum(length(s.text_value)+1) into expected from inv_data.inv_evidence_source s
    join inv_data.inv_access_files a on a.document_ref=s.document_ref
    where a.filename=filename_ and s.page_no=page_;
   -- Visual review must reach the same passages that GraphRAG supplies to the agent.
   if (filename_='contrato_RL-IPS-2026-0311.pdf' and page_=1 and
       instr(page_text,'Rehabilitación Altos del Roble')=0)
    or (filename_='contrato_RL-IPS-2026-0311.pdf' and page_=3 and
       instr(page_text,'Cualquier modificación')=0) then
    raise_application_error(-20009,'Missing visual OCR correction on page '||page_);
   end if;
   -- These three facts were missing from the initial scan of the synthetic PDFs.
   if (filename_='contrato_RL-IPS-2026-0311.pdf' and page_=3 and
       instr(replace(lower(page_text),' '),'tobilloderecho')=0)
    or (filename_='contrato_RL-IPS-2026-0314.pdf' and page_=1 and
       instr(replace(lower(page_text),' '),'serviciosdeterapiaocupacional')=0)
    or (filename_='contrato_RL-IPS-2026-0314.pdf' and page_=2 and
       instr(page_text,'31/12/2027')=0) then
    raise_application_error(-20008,'Missing OCR evidence for '||filename_||' page '||page_);
   end if;
   if expected is null or nvl(length(page_text),0)<>expected then raise_application_error(-20003,'Incomplete context'); end if;
  end;
 end loop;
 plan.put('whole',false);
 plan.put('search','renovación');
 data:=inv_data.inv_native_agent.retrieve(plan,files,inv_data.inv_access.current_epoch());
 files:=data.to_clob();
 select count(distinct j.filename) into actual
 from json_table(files,'$.pages[*]' columns(filename varchar2(1024) path '$.filename',pg number path '$.page')) j where pg=2;
 if actual<>total then raise_application_error(-20004,'Missing renewal evidence'); end if;
 select json_arrayagg(json_object('FILENAME' value filename) returning clob) into files from inv_data.inv_ai_documents where template_name='Contracts'
  and regexp_like(filename,'^contrato_RL-IPS-2026-031[1-5][.]pdf$');
 plan.put('search','Las tarifas rigen');
 data:=inv_data.inv_native_agent.retrieve(plan,files,inv_data.inv_access.current_epoch());
 declare expanded clob:=data.to_clob();
 begin
  select count(distinct j.filename) into actual
   from json_table(expanded,'$.pages[*]' columns(filename varchar2(1024) path '$.filename',pg number path '$.page')) j where pg=2;
  if actual<>total then raise_application_error(-20007,'Missing page adjacent to tariffs'); end if;
 end;
 plan.put('multiple',false);
 data:=inv_data.inv_native_agent.retrieve(plan,files,inv_data.inv_access.current_epoch());
 if nvl(data.get_string('reason'),'-')<>'ambiguous' then raise_application_error(-20005,'Ambiguous scope'); end if;
 data:=inv_data.inv_native_agent.retrieve(plan,'[{"FILENAME":"__absent__.pdf"}]',inv_data.inv_access.current_epoch());
 if nvl(data.get_string('reason'),'-')<>'not_found' then raise_application_error(-20006,'Unknown scope'); end if;
end;
/
