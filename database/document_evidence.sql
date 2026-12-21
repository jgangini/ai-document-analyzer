-- Optional INV_DATA installation after uploads.sql and the pinned E5 Small import.
-- No grants on the cache. Only a session-scoped search may return document text.
create table if not exists inv_evidence_vector (
 test_id varchar2(32) not null,
 page_no number not null,
 fragment_no number not null check(fragment_no>0),
 content_hash raw(32) not null,
 model_name varchar2(128) not null,
 embedding vector(384,float32) not null,
 primary key(test_id,page_no,fragment_no,model_name),
 foreign key(test_id,page_no) references inv_test_page(test_id,page_no) on delete cascade
)
/
comment on table inv_evidence_vector is 'Direct PDF fragment vectors. The model name identifies a pinned ONNX revision. Text, version and authorization are resolved at search time.'
/
-- Internal queue and extraction input. No grants, including to INV_APEX and INV_FN.
create table if not exists inv_index_queue (
 test_id varchar2(32) primary key references inv_processing(test_id) on delete cascade,
 queued_at timestamp with time zone default systimestamp not null,
 attempts number(1) default 0 not null check (attempts between 0 and 3),
 last_error number
)
/
-- Document templates use the shared Markdown renderer. Extract keeps the
-- original page fragments and boxes. No application grants on this cache.
create table if not exists inv_document_passage (
 test_id varchar2(32) not null, page_no number not null, end_page number not null,
 passage_no number not null, text_value varchar2(1000 char) not null,
 primary key(test_id,page_no,passage_no),
 foreign key(test_id,page_no) references inv_test_page(test_id,page_no) on delete cascade,
 check(end_page>=page_no and passage_no>0)
)
/
-- Template edits freeze earlier executions in TEMPLATE_INPUT.
create or replace view inv_index_inputs as
 select p.test_id,nvl(json_value(nvl(p.template_input,t.definition),'$.direct_mode'),'fields') direct_mode
 from inv_processing p join inv_templates t on t.version_id=p.version_id
 where p.state='DONE' and p.history_hidden_at is null
/
create or replace view inv_index_fragments as
 select g.test_id,g.page_no,j.fragment_no,j.text_value,standard_hash(j.text_value,'SHA256') content_hash,
        g.page_no end_page,j.evidence_box
 from inv_test_page g join inv_index_inputs p on p.test_id=g.test_id
 cross apply json_table(g.ocr_lines,'$[*]' columns(
  fragment_no for ordinality,text_value varchar2(500 char) path '$.text',cut number path '$.cut',
  evidence_box varchar2(128) format json path '$.box')) j
 where j.text_value is not null and nvl(j.cut,0)=0
   and p.direct_mode<>'segments'
 union all
 select d.test_id,d.page_no,d.passage_no,d.text_value,standard_hash(d.text_value,'SHA256'),d.end_page,null
 from inv_document_passage d join inv_index_inputs p on p.test_id=d.test_id and p.direct_mode='segments'
/
create or replace view inv_search_source as
 select a.test_id,a.document_ref,a.filename,a.version_id,a.generation,a.is_owner,
        f.page_no,f.fragment_no,g.method,f.text_value,f.evidence_box,f.content_hash,f.end_page
 from inv_access_files a join inv_index_fragments f on f.test_id=a.test_id
 join inv_v_test_pages g on g.test_id=f.test_id and g.page_no=f.page_no
 where a.source='Direct' and a.processed_at is not null
/
create or replace view inv_evidence_source as
 select a.test_id,a.document_ref,a.version_id,a.generation,a.is_owner,
        f.page_no,f.fragment_no,f.method,f.text_value,f.evidence_box,
        standard_hash(f.text_value,'SHA256') content_hash
 from inv_access_files a join inv_v_test_fragments f on f.test_id=a.test_id
 where a.source='Direct' and a.processed_at is not null
   and f.text_value is not null and nvl(f.text_truncated,0)=0
/
create table if not exists inv_rag_setting (
 id number primary key check(id=1),
 model_name varchar2(128) not null check(model_name in ('INV_E5_SMALL_0A68DCD','cohere.embed-v4.0')),
 min_score number not null check(min_score between 0 and 1),
 max_hits integer not null check(max_hits between 1 and 25)
)
/
declare
 n number;
begin
 select count(*) into n from user_tab_columns where table_name='INV_RAG_SETTING' and column_name='PASSAGE_CHARS';
 if n=0 then
  execute immediate 'alter table inv_rag_setting add (
   passage_chars integer default 800 not null,
   overlap_chars integer default 80 not null,
   constraint inv_passage_size_ck check(passage_chars between 200 and 1000 and overlap_chars between 0 and passage_chars/4))';
 end if;
end;
/
insert into inv_rag_setting(id,model_name,min_score,max_hits) select 1,'INV_E5_SMALL_0A68DCD',0.84,8 from dual
 where not exists (select 1 from inv_rag_setting)
/
comment on table inv_rag_setting is 'Shared retrieval policy. Cloud embedding is opt-in and validated before queueing existing Direct PDFs.'
/
create table if not exists inv_cohere_vector (
 test_id varchar2(32) not null, page_no number not null, fragment_no number not null,
 content_hash raw(32) not null, embedding vector(1536,float32) not null,
 primary key(test_id,page_no,fragment_no),
 foreign key(test_id,page_no) references inv_test_page(test_id,page_no) on delete cascade
)
/
comment on table inv_cohere_vector is 'Cohere Embed 4 only. Kept separate from the 384-dimensional E5 cache.'
/
create or replace view inv_active_vector as
 select v.test_id,v.page_no,v.fragment_no,v.content_hash,v.embedding,v.model_name
 from inv_evidence_vector v join inv_rag_setting s on s.model_name=v.model_name
 union all
 select v.test_id,v.page_no,v.fragment_no,v.content_hash,v.embedding,s.model_name
 from inv_cohere_vector v join inv_rag_setting s on s.model_name='cohere.embed-v4.0'
/
create or replace package inv_document_evidence authid definer as
 procedure configure(p_model varchar2,p_score number,p_limit number,p_consent varchar2,
  p_chars number default null,p_overlap number default null);
 procedure index_pdf(p_test_id varchar2,p_changed out number);
 procedure drain_queue;
 function search(p_query varchar2,p_min_score number default null,p_limit number default null,p_file varchar2 default null,p_single number default 0) return clob;
end;
/
create or replace package body inv_document_evidence as
 c_model constant varchar2(128):='INV_E5_SMALL_0A68DCD';

 c_cloud constant varchar2(128):='cohere.embed-v4.0';

 function remote_vectors(p_text json_array_t,p_type varchar2) return json_array_t is
  v_region varchar2(40);
  v_scope varchar2(255);
  v_data blob;
  v_text clob:=p_text.to_clob();
  v_reply dbms_cloud_types.resp;
  v_values json_array_t;
 begin
  select regexp_substr(object_base_url,'^https://objectstorage\.([a-z0-9-]+)\.',1,1,null,1),deployment_compartment_id
    into v_region,v_scope from inv_settings where id=1;
  if v_region is null or v_scope is null then raise_application_error(-20028,'Missing OCI scope.'); end if;
  select json_object('compartmentId' value v_scope,'inputType' value p_type,
    'servingMode' value json_object('servingType' value 'ON_DEMAND','modelId' value c_cloud),
    'inputs' value v_text format json returning blob) into v_data from dual;
  v_reply:=dbms_cloud.send_request(credential_name=>'OCI$RESOURCE_PRINCIPAL',
    uri=>'https://inference.generativeai.'||v_region||'.oci.oraclecloud.com/20231130/actions/embedText',
    method=>'POST',headers=>'{"Content-Type":"application/json"}',body=>v_data);
  v_values:=json_object_t.parse(dbms_cloud.get_response_text(v_reply)).get_array('embeddings');
  if v_values is null or v_values.get_size<>p_text.get_size then raise_application_error(-20028,'Incomplete embeddings.'); end if;
  return v_values;
 end;

 function remote_query(p_text varchar2) return vector is
  v_input json_array_t:=json_array_t();
  v_values json_array_t;
  v_result vector(1536,float32);
 begin
  v_input.append(p_text);
  v_values:=remote_vectors(v_input,'SEARCH_QUERY');
  v_result:=to_vector(v_values.get(0).to_clob(),1536,float32);
  return v_result;
 end;

 procedure configure(p_model varchar2,p_score number,p_limit number,p_consent varchar2,
  p_chars number default null,p_overlap number default null) is
  v_old inv_rag_setting%rowtype;
  v_chars number;
  v_overlap number;
  v_check vector;
 begin
  inv_ui.require_permission('ADMIN');
  if p_model is null or p_model not in (c_model,c_cloud) or p_score is null or p_score not between 0 and 1
   or p_limit is null or p_limit<>trunc(p_limit) or p_limit not between 1 and 25 then raise value_error; end if;
  select * into v_old from inv_rag_setting where id=1 for update nowait;
  v_chars:=nvl(p_chars,v_old.passage_chars);
  v_overlap:=nvl(p_overlap,v_old.overlap_chars);
  if v_chars not between 200 and 1000 or v_chars<>trunc(v_chars) or
     v_overlap not between 0 and v_chars/4 or v_overlap<>trunc(v_overlap) then raise value_error; end if;
  if p_model=c_cloud then
   if nvl(p_consent,'N')<>'Y' then raise value_error; end if;
   v_check:=remote_query('validation');
  else
   select vector_embedding(INV_E5_SMALL_0A68DCD using 'query: validation' as data) into v_check from dual;
  end if;
  if v_check is null then raise value_error; end if;
  update inv_rag_setting set model_name=p_model,min_score=p_score,max_hits=p_limit,
    passage_chars=v_chars,overlap_chars=v_overlap where id=1;
  if v_old.model_name<>p_model or v_chars<>v_old.passage_chars or v_overlap<>v_old.overlap_chars then
   merge into inv_index_queue q using (
    select test_id from inv_index_inputs where v_old.model_name<>p_model or direct_mode='segments') p
   on (q.test_id=p.test_id)
   when matched then update set attempts=0,last_error=null
   when not matched then insert(test_id) values(p.test_id);
  end if;
 end;

 procedure refresh_cloud(v_id varchar2,p_changed out number) is
  cursor missing is select f.* from inv_index_fragments f where f.test_id=v_id and not exists(
    select 1 from inv_cohere_vector v where v.test_id=f.test_id and v.page_no=f.page_no
      and v.fragment_no=f.fragment_no and v.content_hash=f.content_hash);
  type batch is table of missing%rowtype;
  v_batch batch;
  v_input json_array_t;
  v_values json_array_t;
  v_embedding vector(1536,float32);
 begin
  p_changed:=0;
  delete from inv_cohere_vector v where v.test_id=v_id and not exists(
   select 1 from inv_index_fragments f where f.test_id=v.test_id and f.page_no=v.page_no
    and f.fragment_no=v.fragment_no and f.content_hash=v.content_hash);
  open missing;
  loop
   fetch missing bulk collect into v_batch limit 8;
   exit when v_batch.count=0;
   v_input:=json_array_t();
   for i in 1..v_batch.count loop v_input.append(v_batch(i).text_value); end loop;
   v_values:=remote_vectors(v_input,'SEARCH_DOCUMENT');
   for i in 1..v_batch.count loop
    v_embedding:=to_vector(v_values.get(i-1).to_clob(),1536,float32);
    insert into inv_cohere_vector values(v_id,v_batch(i).page_no,v_batch(i).fragment_no,v_batch(i).content_hash,v_embedding);
   end loop;
   p_changed:=p_changed+v_batch.count;
  end loop;
  close missing;
 end;

 procedure rebuild_passages(v_id varchar2,p_chars number,p_overlap number) is
  v_lines json;
  v_passages json;
 begin
  select json_arrayagg(json_object(
    'PAGE_NO' value g.page_no, 'TEXT_VALUE' value case when nvl(j.cut,0)=0 then j.txt end, 'EVIDENCE_BOX' value j.box format json,
    'FRAGMENT_TRUNCATED' value case when g.ocr_total>g.ocr_shown then 1 else 0 end,
    'TEXT_TRUNCATED' value j.cut returning json)
    order by g.page_no,j.seq returning json)
  into v_lines
  from inv_test_page g cross apply json_table(g.ocr_lines,'$[*]' columns(
    seq for ordinality,txt varchar2(500 char) path '$.text',box varchar2(128) format json path '$.box',
    cut number path '$.cut')) j
  where g.test_id=v_id;
  if v_lines is null then raise_application_error(-20028,'No complete fragments for document.'); end if;
  v_passages:=inv_build_passages(v_lines,p_chars,p_overlap);
  delete from inv_document_passage where test_id=v_id;
  insert into inv_document_passage(test_id,page_no,end_page,passage_no,text_value)
   select v_id,j.pg,j.last_pg,j.seq,j.txt from json_table(v_passages,'$[*]' error on error columns(
    seq for ordinality,pg number path '$.page',last_pg number path '$.endPage',
    txt varchar2(1000 char) path '$.text' error on error)) j;
  if sql%rowcount=0 then raise_application_error(-20028,'Empty document reconstruction.'); end if;
 end;

 procedure refresh_vectors(v_id varchar2,p_changed out number) is
  v_config inv_rag_setting%rowtype;
  v_mode varchar2(20);
 begin
  select * into v_config from inv_rag_setting where id=1 for update;
  select direct_mode into v_mode from inv_index_inputs where test_id=v_id;
  if v_mode='segments' then
   rebuild_passages(v_id,v_config.passage_chars,v_config.overlap_chars);
  end if;
  if v_config.model_name=c_cloud then refresh_cloud(v_id,p_changed); return; end if;
  merge into inv_evidence_vector v
  using (select s.* from inv_index_fragments s where s.test_id=v_id) src
   on (v.test_id=src.test_id and v.page_no=src.page_no and v.fragment_no=src.fragment_no
       and v.model_name=c_model)
  when matched then update set v.content_hash=src.content_hash,
    v.embedding=vector_embedding(INV_E5_SMALL_0A68DCD using 'passage: '||src.text_value as data)
    where v.content_hash<>src.content_hash
  when not matched then insert(test_id,page_no,fragment_no,model_name,content_hash,embedding)
    values(src.test_id,src.page_no,src.fragment_no,c_model,src.content_hash,
           vector_embedding(INV_E5_SMALL_0A68DCD using 'passage: '||src.text_value as data));
  p_changed:=sql%rowcount;
  delete from inv_evidence_vector v
   where v.test_id=v_id and v.model_name=c_model and not exists (
    select 1 from inv_index_fragments s where s.test_id=v.test_id
     and s.page_no=v.page_no and s.fragment_no=v.fragment_no and s.content_hash=v.content_hash
   );
  p_changed:=p_changed+sql%rowcount;
 end;

 -- Scheduler only. Isolate failures per PDF. Never commit the caller's transaction.
 procedure drain_queue is
  pragma autonomous_transaction;
  v_id inv_processing.test_id%type;
  v_changed number;
  v_code number;
 begin
  for job in (select test_id from inv_index_queue where attempts<3 order by queued_at fetch first 5 rows only) loop
   begin
    select test_id into v_id from inv_processing where test_id=job.test_id
     and state='DONE' and history_hidden_at is null for update skip locked;
    refresh_vectors(v_id,v_changed);
    delete from inv_index_queue where test_id=v_id;
    commit;
   exception
    when no_data_found then rollback;
    when others then
     v_code:=sqlcode;
     rollback;
     update inv_index_queue set attempts=attempts+1,last_error=v_code where test_id=job.test_id and attempts<3;
     commit;
   end;
  end loop;
 end;

 procedure index_pdf(p_test_id varchar2,p_changed out number) is
  v_id inv_processing.test_id%type;
 begin
  savepoint inv_before_index;
  -- Serialize reindexing on the PDF. Caller controls commit and rollback.
  select p.test_id into v_id from inv_processing p
   where p.test_id=p_test_id and p.state='DONE' and p.history_hidden_at is null
     and exists (select 1 from inv_access_files a where a.test_id=p.test_id and a.is_owner=1)
   for update nowait;
  refresh_vectors(v_id,p_changed);
  delete from inv_index_queue where test_id=v_id;
 exception when others then
  rollback to inv_before_index;
  raise;
 end;

 function search(p_query varchar2,p_min_score number default null,p_limit number default null,p_file varchar2 default null,p_single number default 0) return clob is
  v_term varchar2(500 char);
  v_normal varchar2(500 char);
  v_identifier number:=0;
  v_min number;
  v_query vector;
  v_config inv_rag_setting%rowtype;
  v_result clob;
 begin
  if trim(p_query) is null or length(p_query)>500 or p_limit<>trunc(p_limit)
     or p_limit not between 1 and 25 or p_min_score not between 0 and 1 then
   raise_application_error(-20026,'Invalid evidence search parameters.');
  end if;
  select trim(p_query) into v_term from inv_access_actor;
  select * into v_config from inv_rag_setting where id=1;
  if v_config.model_name=c_cloud then
   v_query:=remote_query(v_term);
  else
   select vector_embedding(INV_E5_SMALL_0A68DCD using 'query: '||v_term as data) into v_query from dual;
  end if;
  v_min:=nvl(p_min_score,v_config.min_score);
  v_normal:=translate(lower(v_term),'áéíóúü','aeiouu');
  if regexp_like(v_normal,'^[[:alnum:]]+(-[[:alnum:]]+)*$') and regexp_like(v_normal,'[[:digit:]]') then
   v_identifier:=1;
  end if;
  -- All frequencies and candidate matches are local to the caller's visible scope.
  with tokens as (
   select distinct regexp_substr(v_normal,'[[:alnum:]]+(-[[:alnum:]]+)*',1,level) word
   from dual connect by level<=regexp_count(v_normal,'[[:alnum:]]+(-[[:alnum:]]+)*')
  ), terms as (
   select word,case when regexp_like(word,'[[:digit:]]') and regexp_like(word,'[[:alpha:]]') then 1 else 0 end is_code
   from tokens
   where (length(word)>=3 or regexp_like(word,'[[:digit:]]'))
    and word not in ('que','por','para','con','del','los','las','una','uno','unos','unas','como','cual',
     'donde','cuando','cuanto','esta','este','the','and','for','what','which','from','with')
  ), scored as (
   select s.*,
          1-vector_distance(v.embedding,v_query,cosine) score,
          ' '||regexp_replace(translate(lower(s.text_value),'áéíóúü','aeiouu'),'[^[:alnum:]-]+',' ')||' ' body_terms,
          ' '||regexp_replace(translate(lower(s.filename),'áéíóúü','aeiouu'),'[^[:alnum:]-]+',' ')||' ' file_terms
   from inv_search_source s join inv_active_vector v
    on v.test_id=s.test_id and v.page_no=s.page_no and v.fragment_no=s.fragment_no
       and v.model_name=v_config.model_name and v.content_hash=s.content_hash
   where p_file is null or lower(s.filename)=lower(p_file)
  ), matches as (
   select s.document_ref,s.page_no,s.fragment_no,t.word,t.is_code,
     case when instr(s.body_terms,' '||t.word||' ')>0 then 1 else 0 end in_body,
     case when instr(s.file_terms,' '||t.word||' ')>0 then 1 else 0 end in_name
   from scored s join terms t on (instr(s.body_terms,' '||t.word||' ')>0 or instr(s.file_terms,' '||t.word||' ')>0)
  ), weights as (
   select word,ln(1+(select count(distinct document_ref) from scored)/count(distinct document_ref)) idf
   from matches group by word
  ), docs as (
   select document_ref,max(is_code*in_name) named,max(is_code) coded,sum(idf) doc_weight,
          count(*) matched_terms,listagg(word,' ') within group(order by word) matched_words
   from (select distinct document_ref,word,in_name,is_code from matches) join weights using(word)
   group by document_ref
  ), passages as (
   select document_ref,page_no,fragment_no,sum(idf*in_body) passage_weight
   from matches join weights using(word) group by document_ref,page_no,fragment_no
  ), candidates as (
   select s.*,case when v_identifier=1 then
            case when instr(s.body_terms,' '||v_normal||' ')>0 then 1 else 0 end
          when instr(lower(s.text_value),lower(v_term))>0 then 1 else 0 end literal_hit,
     row_number() over(partition by s.document_ref order by s.score desc,s.page_no,s.fragment_no) best_pos,
     nvl(d.named,0) named,nvl(d.coded,0) coded,nvl(p.passage_weight,0) passage_weight,
     d.matched_terms,d.matched_words,max(s.score) over(partition by s.document_ref) best_score,
     nvl((d.doc_weight+nvl(p.passage_weight,0))/(select sum(idf) from weights),0) lexical
   from scored s left join docs d on d.document_ref=s.document_ref
    left join passages p on p.document_ref=s.document_ref and p.page_no=s.page_no and p.fragment_no=s.fragment_no
  ), peers as (
   -- Detect a broad match shared by the entire visible template.
   select candidates.*,
     count(distinct document_ref) over(partition by version_id) copies,
     min(best_score) over(partition by version_id) weakest,
     count(distinct nvl(matched_words,' ')) over(partition by version_id) signatures
   from candidates
  ), leading_template as (
   -- Each visible PDF votes once. Restrict only a single-document discovery,
   -- never a comparison, a scoped filename search or a numeric reference.
   select version_id from (
    select version_id, dense_rank() over(order by avg(best_score) desc) family_rank
    from peers where p_single=1 and p_file is null and best_pos=1 group by version_id
   ) where family_rank=1
  ), template_words as (
   select distinct p.document_ref,m.word
   from peers p join leading_template l on l.version_id=p.version_id
    join matches m on m.document_ref=p.document_ref and m.page_no=p.page_no and m.fragment_no=p.fragment_no
   where p.copies>1 and (select count(*) from leading_template)=1
  ), exact_coverage as (
   select min(document_ref) document_ref
   from docs
   where matched_terms>1 and matched_terms=(select count(distinct word) from template_words)
     and document_ref in (select document_ref from template_words)
     and not exists (select 1 from terms t where regexp_like(t.word,'[[:digit:]]'))
   having count(*)=1
  ), anchored as (
   select e.document_ref from exact_coverage e
   where exists (select 1 from peers p where p.document_ref=e.document_ref
    and (p.score=(select max(score) from peers) or p.lexical=(select max(lexical) from peers)))
  ), fused as (
   select peers.*,
     row_number() over(partition by named,literal_hit,coded order by score+lexical desc,score desc,document_ref,page_no,fragment_no) hybrid_pos,
     row_number() over(order by score desc,document_ref,page_no,fragment_no) vector_pos
   from peers
   where (not exists (select 1 from anchored)
          or document_ref in (select document_ref from anchored))
     and (literal_hit=1 or score>=v_min
     or (named=1 and best_pos=1)
     or (passage_weight>0 and (coded=1 or matched_terms=(select count(*) from terms)
         or (best_score>=v_min and matched_terms>1) or exists (select 1 from anchored))))
  ), ranked as (
   -- Keep the semantic leader alongside the hybrid leader, after exact references.
   select fused.*,row_number() over(order by named desc,literal_hit desc,coded desc,
     case when hybrid_pos=1 then 1 when vector_pos=1 and score>=v_min then 2 else 3 end,hybrid_pos) pos
   from fused
  ), reviewed as (
   -- With no discriminating coverage, require agreement on the leading passage.
   select ranked.*,max(case when pos=1 and copies>1 and weakest>=v_min
     and signatures=1 and nvl(matched_terms,0)<(select count(*) from terms)
     and exists (select 1 from weights)
     and coded=0 and literal_hit=0 and (passage_weight=0 or vector_pos<>1)
     then 1 else 0 end) over() ambiguous
   from ranked
  )
  select json_arrayagg(json_object('document' value document_ref,'version' value version_id,
    'generation' value generation,'page' value page_no,'endPage' value end_page,'fragment' value fragment_no,
    'method' value method,'text' value text_value,'box' value evidence_box format json,
    'literal' value literal_hit,'score' value round(score,6),
    'matchType' value case when literal_hit=1 then 'literal' when named=1 then 'filename'
      when passage_weight=0 then 'vector' when score>=v_min then 'hybrid' else 'lexical' end returning clob)
    order by pos returning clob) into v_result from reviewed where ambiguous=0 and pos<=nvl(p_limit,v_config.max_hits);
  return coalesce(v_result,to_clob('[]'));
 exception when no_data_found then return to_clob('[]');
 end;
end;
/
