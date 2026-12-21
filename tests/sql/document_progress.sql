declare
  -- Run as INV_DATA with the evidence queue installed. The fixture is rolled back.
  id_ varchar2(32):=lower(rawtohex(sys_guid()));
  claim_ varchar2(32):=lower(rawtohex(sys_guid()));
  n number;
  cache_ clob;
  procedure start_qa(p_pages number) is
  begin
    insert into inv_processing(test_id,actor,version_id,filename,state,claim_id,file_data)
      select id_,'LOCAL-QA',min(version_id),'checkpoint.pdf','RUNNING',claim_,empty_blob() from inv_templates;
    inv_test_worker.start_document(id_,claim_,p_pages,n,cache_);
    if n<>0 or cache_ is not null then raise_application_error(-20101,'Unexpected initial progress'); end if;
  end;
  procedure add_page(p_page number) is
  begin
    inv_test_worker.save_page(id_,claim_,p_page,100,200,empty_blob(),1,1,
      '[{"text":"Sample","box":[0.1,0.2,0.5,0.3],"cut":0}]','ocr',1,0);
  end;
begin
  start_qa(100);
  for i in 1..51 loop add_page(i); end loop;
  begin
    add_page(51);
    raise_application_error(-20102,'Duplicate page accepted');
  exception when others then if sqlcode<>-20025 then raise; end if; end;
  begin
    add_page(53);
    raise_application_error(-20103,'Page gap accepted');
  exception when others then if sqlcode<>-20025 then raise; end if; end;
  begin
    inv_test_worker.finish(id_,claim_,'[]',null);
    raise_application_error(-20104,'Incomplete document accepted');
  exception when others then if sqlcode<>-20025 then raise; end if; end;
  inv_test_worker.checkpoint(id_,claim_,'{"sheet":{"1":"Sample"}}');
  inv_test_worker.pause_document(id_,claim_);
  begin
    add_page(52);
    raise_application_error(-20105,'Expired claim accepted');
  exception when others then if sqlcode<>-20025 then raise; end if; end;
  select count(*) into n from inv_index_queue where test_id=id_;
  if n<>0 then raise_application_error(-20106,'Partial document queued'); end if;
  claim_:=lower(rawtohex(sys_guid()));
  update inv_processing set state='RUNNING',claim_id=claim_ where test_id=id_ and state='QUEUED';
  inv_test_worker.start_document(id_,claim_,100,n,cache_);
  if n<>51 or nvl(json_value(cache_,'$.sheet."1"'),'-')<>'Sample' then
    raise_application_error(-20107,'Lost progress on resume');
  end if;
  for i in 52..100 loop add_page(i); end loop;
  inv_test_worker.finish(id_,claim_,'[]',null);
  select count(*) into n from inv_processing p join inv_index_queue q on q.test_id=p.test_id
    where p.test_id=id_ and p.review_cache is null and p.state='DONE' and p.pages_total=100;
  if n<>1 then raise_application_error(-20108,'Completed document missing from queue'); end if;
  id_:=lower(rawtohex(sys_guid()));
  start_qa(1);
  inv_test_worker.save_page(id_,claim_,1,100,200,empty_blob(),0,0,'[]','ocr',0,0);
  inv_test_worker.finish(id_,claim_,'[]',null);
  select count(*) into n from inv_processing where test_id=id_ and state='ERROR' and error_code='no_document_text';
  if n<>1 then raise_application_error(-20109,'Empty document not reported'); end if;
  rollback;
exception when others then rollback; raise;
end;
/
