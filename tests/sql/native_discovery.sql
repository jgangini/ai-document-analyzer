declare
 ctx json_object_t;
 plan json_object_t:=json_object_t.parse('{"discover":true,"multiple":false,"whole":false}');
 epoch number:=inv_data.inv_access.current_epoch();
 procedure reject_scope is
 begin
  ctx:=inv_data.inv_native_agent.retrieve(plan,null,epoch);
  if nvl(ctx.get_string('reason'),'-')<>'scope' then
   raise_application_error(-20001,'A restricted search changed scope');
  end if;
 end;
begin
 plan.put('search','absent.pdf');
 reject_scope;
 plan.put('search',rpad('x',501,'x'));
 reject_scope;
 plan.put('search','¿Qué servicio fue autorizado para la rehabilitación del tobillo?');
 plan.put('multiple',true);
 reject_scope;
 plan.put('multiple',false);
 ctx:=inv_data.inv_native_agent.retrieve(plan,'[]',epoch);
 if nvl(ctx.get_string('reason'),'-')<>'scope' then
  raise_application_error(-20002,'Explicit empty selection expanded');
 end if;
 ctx:=inv_data.inv_native_agent.retrieve(plan,null,epoch);
 if ctx.has('status') or ctx.get_array('sources').get_size=0 then
  raise_application_error(-20003,'Expected graph evidence for description');
 end if;
 declare
  answer clob:=ctx.to_clob();
  expected number;
  leaks number;
 begin
  select count(case when j.filename like '%AUT-2026-056421%' then 1 end),
         count(case when a.document_ref is null then 1 end)
   into expected,leaks
   from json_table(answer,'$.sources[*]' columns(
    doc varchar2(1024) path '$.document',filename varchar2(1024) path '$.filename',
    ver number path '$.version')) j left join inv_data.inv_access_files a
   on a.document_ref=j.doc and a.version_id=j.ver and a.filename=j.filename;
  if expected=0 or leaks<>0 then raise_application_error(-20004,'Incorrect document scope'); end if;
 end;
 plan.put('search','¿Dónde se autorizó una colonoscopia?');
 ctx:=inv_data.inv_native_agent.retrieve(plan,null,epoch);
 if nvl(ctx.get_string('reason'),'-')<>'not_found' then
  raise_application_error(-20005,'No-match must not read the whole corpus');
 end if;
end;
/
