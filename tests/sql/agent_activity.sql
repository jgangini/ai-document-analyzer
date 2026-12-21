declare
 -- Run in an isolated APEX admin session with fixture write access.
 thread_ varchar2(32);
 page_ clob;
 cursor_ number;
 first_ number;
 last_ number;
 other_ varchar2(32):=rawtohex(sys_guid());
 procedure expect_private is
 begin
  page_:=inv_data.inv_ai_console.agent_runs(last_+1);
  if nvl(json_value(page_,'$[0].CAN_VIEW'),'Y')<>'N'
     or nvl(dbms_lob.compare(inv_data.inv_ai_console.agent_turn(last_),to_clob('{}')),1)<>0 then
   raise_application_error(-20101,'Inaccessible chat detail');
  end if;
 end;
begin
 savepoint activity_fixture;
 thread_:=inv_data.inv_query_history.create_thread('QA activity');
 for i in 1..55 loop
  insert into inv_data.inv_query_turn(turn_id,thread_id,question,answer)
  values(rawtohex(sys_guid()),thread_,'Fixture question',
   json_object('route' value case mod(i,3) when 0 then 'team' when 1 then 'sql' else 'sql+graph_rag' end,
               'status' value 'sources','metric' value 'sql','elapsedMs' value i,
               'rows' value json_array(json_object('name' value 'Fixture text'))))
  returning turn_seq into last_;
  if i=1 then first_:=last_; end if;
 end loop;
 page_:=inv_data.inv_ai_console.agent_runs(last_+1);
 if json_array_t.parse(page_).get_size()<>51 or
    nvl(json_value(page_,'$[0].ELAPSED_MS' returning number),0)<>55 or
    nvl(json_value(page_,'$[50].ELAPSED_MS' returning number),0)<>5 or
    nvl(json_value(page_,'$[0].CAN_VIEW'),'N')<>'Y' or dbms_lob.instr(page_,'Fixture')>0 then
  raise_application_error(-20101,'Invalid activity order, page boundary or metadata projection');
 end if;
 cursor_:=json_value(page_,'$[49].TURN_SEQ' returning number);
 page_:=inv_data.inv_ai_console.agent_runs(cursor_);
 if nvl(json_value(page_,'$[0].ELAPSED_MS' returning number),0)<>5 or
    nvl(json_value(page_,'$[4].TURN_SEQ' returning number),0)<>first_ then
  raise_application_error(-20101,'Skipped or repeated turns when loading older activity');
 end if;
 page_:=inv_data.inv_ai_console.agent_turn(last_);
 if nvl(json_value(page_,'$.question'),'-')<>'Fixture question'
    or nvl(json_value(page_,'$.result.rows[0].name'),'-')<>'Fixture text' then
  raise_application_error(-20101,'Missing saved question or answer');
 end if;
 update inv_data.inv_query_thread set access_epoch=access_epoch+1 where thread_id=thread_;
 expect_private;
 update inv_data.inv_query_thread set access_epoch=access_epoch-1,permission='REVIEW' where thread_id=thread_;
 expect_private;
 insert into inv_data.inv_operator(username,permission) values(other_,'ADMIN');
 update inv_data.inv_query_thread set permission='ADMIN',owner_username=other_ where thread_id=thread_;
 expect_private;
 rollback to activity_fixture;
exception when others then
 rollback to activity_fixture;
 raise;
end;
/
