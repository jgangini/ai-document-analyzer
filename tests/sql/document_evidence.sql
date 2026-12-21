declare
 -- Run from an isolated ADMIN test connection bound to the APEX 100 workspace.
 a varchar2(64):='INV_QA_'||rawtohex(sys_guid());
 b varchar2(64):=a||'B';
 doc varchar2(32):=lower(rawtohex(sys_guid()));
 peer_id varchar2(32):=lower(rawtohex(sys_guid()));
 ver number;
 gid number;
 sid number;
 changed number;
 hit clob;
 procedure expect_paths(n number) is
  found_ number;
 begin
  select count(*) into found_ from graph_table(inv_data.inv_evidence_graph
   match (t is template_version)<-[v is extracted_with]-(d is visible_pdf)-[e is contains_fragment]->(f is fragment)
   columns (d.document_ref as ref_id,t.version_id as template_id,f.page_no as page_num))
   where ref_id='Direct:'||doc and template_id=ver and page_num=1;
  if found_<>n then raise_application_error(-20100,'Unexpected evidence paths'); end if;
 end;
 procedure expect_hits(term varchar2,n number,threshold number default 1) is
  result_ json_array_t;
 begin
  hit:=inv_data.inv_document_evidence.search(term,threshold,5);
  result_:=json_array_t.parse(hit);
  if result_.get_size<>n then raise_application_error(-20100,'Unexpected number of visible fragments for '||term); end if;
 end;
 procedure cleanup is
 begin
  rollback;
  if sid is not null then apex_session.delete_session(sid); end if;
 end;
begin
 if sys_context('APEX$SESSION','APP_SESSION') is not null then raise_application_error(-20100,'Use a new connection'); end if;
 expect_hits('private',0);
 apex_session.create_session(100,1,a);
 sid:=to_number(v('APP_SESSION'));
 insert into inv_data.inv_operator(username,permission) values(a,'REVIEW');
 insert into inv_data.inv_operator(username,permission) values(b,'REVIEW');
 insert into inv_data.inv_groups(group_name) values(a) returning group_id into gid;
 insert into inv_data.inv_group_members(group_id,username) values(gid,a);
 select min(version_id) into ver from inv_data.inv_route;
 insert into inv_data.inv_processing(test_id,actor,version_id,filename,state,template_input)
 values(doc,a,ver,'coverage.pdf','DONE','{"direct_mode":"fields"}');
 insert into inv_data.inv_test_page(test_id,page_no,width_px,height_px,picture,ocr_total,ocr_shown,ocr_lines,text_method)
 values(doc,1,100,100,empty_blob(),3,3,
  '[{"text":"Private insurance coverage for hospital treatment","box":[0.1,0.2,0.8,0.4]},{"text":"The water pump requires annual inspection"},{"text":"truncated fragment","cut":1}]','ocr');
 inv_data.inv_document_evidence.index_pdf(doc,changed);
 if changed<>2 then raise_application_error(-20100,'Expected two complete fragments'); end if;
 inv_data.inv_document_evidence.index_pdf(doc,changed);
 if changed<>0 then raise_application_error(-20100,'Duplicate indexing'); end if;
 hit:=inv_data.inv_document_evidence.search('private',p_file=>'other.pdf');
 if json_exists(hit,'$[0]') then
  raise_application_error(-20100,'Filename scope was ignored');
 end if;
 hit:=inv_data.inv_document_evidence.search('private',p_file=>'coverage.pdf');
 if nvl(json_value(hit,'$[0].document'),'-')<>'Direct:'||doc
    or nvl(json_value(hit,'$[0].fragment'),'-')<>'1' then
  raise_application_error(-20100,'Citation is not tied to the authorized fragment');
 end if;
 expect_hits('PRIVATE',1);
 expect_paths(2);
 if nvl(json_value(hit,'$[0].literal'),'-')<>'1' or nvl(json_value(hit,'$[0].box[0]'),'-')<>'0.1' then
  raise_application_error(-20100,'Missing evidence');
 end if;
 expect_hits('truncated',0);
 expect_hits('unrelated request',0);
 hit:=inv_data.inv_document_evidence.search('cobertura de gastos de hospitalización',0.70,1);
 if nvl(json_value(hit,'$[0].fragment'),'-')<>'1' or nvl(json_value(hit,'$[0].literal'),'-')<>'0' then
  raise_application_error(-20100,'Cross-language ranking failed');
 end if;
 -- A reference may occur only in the filename. Rank the matching passage first.
 update inv_data.inv_processing set filename='report_QA-4096.pdf' where test_id=doc;
 expect_hits('QA-4096',1);
 expect_hits('QA-409',0);
 expect_hits('inspection annual',1);
 if nvl(json_value(hit,'$[0].matchType'),'-')<>'lexical' then
  raise_application_error(-20100,'Unordered terms did not retrieve lexical evidence');
 end if;
 hit:=inv_data.inv_document_evidence.search('QA-4096 annual inspection',1,1);
 if nvl(json_value(hit,'$[0].fragment'),'-')<>'2' or nvl(json_value(hit,'$[0].matchType'),'-')<>'filename' then
  raise_application_error(-20100,'Filename and passage ranking failed');
 end if;
 hit:=inv_data.inv_document_evidence.search('QA-4096',1,1,'other.pdf');
 if json_exists(hit,'$[0]') then raise_application_error(-20100,'Reference escaped filename scope'); end if;
 -- Two visible copies share only generic vocabulary. Force the semantic
 -- leader onto the other passage so this check is independent of model drift.
 savepoint common_layout;
 insert into inv_data.inv_processing(test_id,actor,version_id,filename,state,template_input)
 select peer_id,actor,version_id,'peer.pdf',state,template_input from inv_data.inv_processing where test_id=doc;
 insert into inv_data.inv_test_page(test_id,page_no,width_px,height_px,picture,ocr_total,ocr_shown,ocr_lines,text_method)
 select peer_id,page_no,width_px,height_px,empty_blob(),ocr_total,ocr_shown,ocr_lines,text_method
 from inv_data.inv_test_page where test_id=doc;
 inv_data.inv_document_evidence.index_pdf(peer_id,changed);
 update inv_data.inv_evidence_vector set embedding=vector_embedding(inv_data.INV_E5_SMALL_0A68DCD
   using 'query: insurance nonexistent' as data) where test_id in (doc,peer_id) and fragment_no=2;
 expect_hits('insurance nonexistent',0,0);
 expect_hits('insurance',2);
 hit:=inv_data.inv_document_evidence.search('insurance nonexistent',0,1,'peer.pdf');
 if not json_exists(hit,'$[0]') then raise_application_error(-20100,'Scoped search suppressed by peers'); end if;
 update inv_data.inv_processing set actor=b where test_id=peer_id;
 expect_hits('insurance nonexistent',2,0);
 rollback to common_layout;
 -- Simulate a different owner within this rolled-back fixture, keeping the cache.
 update inv_data.inv_processing set actor=b where test_id=doc;
 expect_hits('private',0);
 expect_paths(0);
 expect_hits('QA-4096',0);
 update inv_data.inv_processing set filename='coverage.pdf' where test_id=doc;
 insert into inv_data.inv_read_grant(group_id,test_id,granted_by) values(gid,doc,b);
 expect_hits('private',1);
 expect_paths(2);
 begin
  inv_data.inv_document_evidence.index_pdf(doc,changed);
  raise_application_error(-20100,'Reader indexed another operator document');
 exception when no_data_found then null;
 end;
 delete from inv_data.inv_group_members where group_id=gid and username=a;
 expect_hits('private',0);
 expect_paths(0);
 hit:=inv_data.inv_document_evidence.search('private',p_file=>'coverage.pdf');
 if json_exists(hit,'$[0]') then raise_application_error(-20100,'Search exposed revoked PDF'); end if;
 update inv_data.inv_processing set actor=a where test_id=doc;
 update inv_data.inv_test_page set ocr_lines='[{"text":"Replacement content"}]' where test_id=doc;
 expect_hits('Replacement',0);
 inv_data.inv_document_evidence.index_pdf(doc,changed);
 if changed<>2 then raise_application_error(-20100,'Expected one replacement and one removal'); end if;
 expect_hits('Replacement',1);
 expect_paths(1);
 insert into inv_data.inv_cohere_vector(test_id,page_no,fragment_no,content_hash,embedding)
 select test_id,page_no,fragment_no,content_hash,to_vector('['||rpad('0,',3070,'0,')||'0]',1536,float32)
 from inv_data.inv_evidence_vector where test_id=doc;
 if sql%rowcount<>1 then raise_application_error(-20100,'Missing test vector'); end if;
 update inv_data.inv_processing set history_hidden_at=systimestamp where test_id=doc;
 expect_hits('Replacement',0);
 expect_paths(0);
 select (select count(*) from inv_data.inv_evidence_vector where test_id=doc)
       +(select count(*) from inv_data.inv_cohere_vector where test_id=doc)
       +(select count(*) from inv_data.inv_index_queue where test_id=doc) into changed from dual;
 if changed<>0 then raise_application_error(-20100,'Hidden execution retained vectors or queued work'); end if;
 update inv_data.inv_processing set history_hidden_at=null where test_id=doc;
 select count(*) into changed from inv_data.inv_index_queue where test_id=doc;
 if changed<>1 then raise_application_error(-20100,'Restored execution not queued'); end if;
 inv_data.inv_document_evidence.index_pdf(doc,changed);
 expect_hits('Replacement',1);
 delete from inv_data.inv_processing where test_id=doc;
 select count(*) into changed from inv_data.inv_evidence_vector where test_id=doc;
 if changed<>0 then raise_application_error(-20100,'Vector retained after deletion'); end if;
 -- Same template version, different execution snapshot. Keep a list across pages.
 insert into inv_data.inv_processing(test_id,actor,version_id,filename,state,template_input)
 values(doc,a,ver,'list.pdf','DONE','{"direct_mode":"segments"}');
 for pg in 1..2 loop
  insert into inv_data.inv_test_page(test_id,page_no,width_px,height_px,picture,ocr_total,ocr_shown,ocr_lines,text_method)
  values(doc,pg,100,100,empty_blob(),1,1,
    case pg when 1 then '[{"text":"1. Insurance\n  - Private"}]'
    else '[{"text":"  - Public\n2. Other"}]' end,'native');
 end loop;
 inv_data.inv_document_evidence.index_pdf(doc,changed);
 if changed<>1 then raise_application_error(-20100,'Expected one Markdown passage'); end if;
 expect_hits('Private Insurance',1);
 expect_hits('Insurance',1);
 if json_value(hit,'$[0].page' returning number)<>1 or json_value(hit,'$[0].endPage' returning number)<>2
    or nvl(json_value(hit,'$[0].text'),'-')<> '1. Insurance'||chr(10)||'    - Private'||chr(10)||'    - Public'||chr(10)||'2. Other' then
  raise_application_error(-20100,'List markup or citation range changed');
 end if;
 inv_data.inv_document_evidence.index_pdf(doc,changed);
 if changed<>0 then raise_application_error(-20100,'Duplicate Markdown indexing'); end if;
 update inv_data.inv_processing set actor=b where test_id=doc;
 expect_hits('Insurance',0);
 expect_hits('Private Insurance',0);
 update inv_data.inv_processing set history_hidden_at=systimestamp where test_id=doc;
 select count(*) into changed from inv_data.inv_document_passage where test_id=doc;
 if changed<>0 then raise_application_error(-20100,'Hidden PDF retained Markdown'); end if;
 cleanup;
exception when others then cleanup; raise;
end;
/
