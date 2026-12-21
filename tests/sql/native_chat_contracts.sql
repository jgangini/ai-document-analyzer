declare
 -- Run in an isolated session with explicit consent for the five synthetic PDFs.
 thread_ varchar2(32);
 reply clob;
 question_ varchar2(500);
 filename_ varchar2(100);
 pages number;
 n number;
begin
 for id in 311..315 loop
  filename_:='contrato_RL-IPS-2026-0'||id||'.pdf';
  select count(*) into n from inv_data.inv_ai_documents where filename=filename_ and template_name='Contracts';
  if n<>1 then raise_application_error(-20001,'Missing or ambiguous test file'); end if;
  select count(*) into n from inv_data.inv_ai_documents where instr(upper(filename),'RL-IPS-2026-0'||id)>0;
  if n<>1 then raise_application_error(-20001,'Ambiguous contract identifier'); end if;
  thread_:=inv_data.inv_query_history.create_thread('QA native chat');
  question_:='Resume el contrato RL-IPS-2026-0'||id||'. Incluye el prestador y objeto, vigencia y preaviso, y el primer servicio con su tarifa. Cita las paginas.';
  if id=311 then
   reply:=inv_data.inv_query_history.ask(question_,thread_,'N');
   if nvl(json_value(reply,'$.status'),'-')<>'consent' then raise_application_error(-20002,'Consent not requested'); end if;
  end if;
  reply:=inv_data.inv_query_history.ask(question_,thread_,'Y');
  select count(*) into n from dba_ai_agent_tool_history
   where team_exec_id=json_value(reply,'$.executionId') and tool_name='INV_CHAT_GRAPH_RAG';
  if n=0 or nvl(json_value(reply,'$.metric'),'-')<>'evidence'
   or nvl(instr(json_value(reply,'$.claims[0].text' returning clob),'RL-IPS-2026-0'||id),0)=0 then
   raise_application_error(-20003,'Missing native answer for '||filename_);
  end if;
  if nvl(json_value(reply,'$.selection'),'-')<>'filename' then
   raise_application_error(-20006,'Expected a direct filename lookup for '||filename_);
  end if;
  dbms_output.put_line(filename_||' elapsedMs='||json_value(reply,'$.elapsedMs'));
  select count(distinct pg) into pages from json_table(reply,'$.rows[*]'
   columns(pdf varchar2(1024) path '$.filename',pg number path '$.page'))
   where pdf=filename_ and pg between 1 and 3;
  if pages<>3 or json_value(reply,'$.rows.size()' returning number)<>3 then
   raise_application_error(-20004,'Wrong page citations for '||filename_);
  end if;
  select count(*) into n from inv_data.inv_native_rag_idx$vectab;
  if n<>0 then raise_application_error(-20005,'Persistent request vectors'); end if;
  dbms_output.put_line(json_value(reply,'$.claims[0].text' returning clob));
  inv_data.inv_query_history.delete_thread(thread_);
  thread_:=null;
 end loop;
exception when others then
 if thread_ is not null then inv_data.inv_query_history.delete_thread(thread_); end if;
 raise;
end;
/
