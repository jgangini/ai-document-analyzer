declare
-- Autonomous, in a disposable APEX 100 session of the fixture owner.
-- This sends synthetic questions and the type catalog only, never PDF text.
 thread_id_ varchar2(32);
 response_ clob;
 total number;
 matched number;
 procedure ask_(question_ varchar2) is
 begin
  response_:=inv_data.inv_query_history.ask(question_,thread_id_,'N');
  if json_value(response_,'$.executionId') is null or
     json_value(response_,'$.team') is null or nvl(json_value(response_,'$.route'),'-')<>'sql' or
     nvl(json_value(response_,'$.metric'),'-')<>'sql' then
   raise_application_error(-20001,'Expected structured response. Status '||json_value(response_,'$.status')||
    ' stage '||json_value(response_,'$.route')||' code '||json_value(response_,'$.code'));
  end if;
 end;
begin
 thread_id_:=inv_data.inv_query_history.create_thread('QA Select AI');
 select count(*) into total from inv_data.inv_ai_documents where template_name='Contracts'
  and regexp_like(filename,'^contrato_RL-IPS-2026-031[1-5][.]pdf$');
 if total<>5 then raise_application_error(-20002,'Expected five fixture contracts'); end if;
 ask_('¿Cuántos contratos cuyo archivo empieza por contrato_RL-IPS-2026-031 hay?');
 if nvl(json_value(response_,'$.rows[0].*' returning number),-1)<>total then
  raise_application_error(-20003,'Count mismatch');
 end if;
 ask_('Lístame esos cinco por nombre de archivo');
 select count(distinct d.filename) into matched from inv_data.inv_ai_documents d
 where template_name='Contracts' and regexp_like(d.filename,'^contrato_RL-IPS-2026-031[1-5][.]pdf$') and d.filename in (
  select v from json_table(response_,'$.rows[*].*' columns(v varchar2(1024) path '$')));
 if matched<>total or json_value(response_,'$.rows.size()' returning number)<>total then
  raise_application_error(-20004,'The file set did not match the scope of the count');
 end if;
 inv_data.inv_query_history.delete_thread(thread_id_);
exception when others then
 if thread_id_ is not null then inv_data.inv_query_history.delete_thread(thread_id_); end if;
 raise;
end;
/
