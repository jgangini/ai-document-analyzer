-- Administrators can choose any eligible team in the application. Reviewers
-- can also choose teams shared with their groups. MCP always requires membership.
create or replace view inv_chat_choices as
 select t.agent_team_id,t.agent_team_name,g.grant_id,
  case when t.agent_team_name=s.agent_team_name then 'Y' else 'N' end is_default
 from inv_access_actor o
 cross join inv_query_setting s
 cross join user_ai_agent_teams t
 join inv_chat_teams a on a.agent_team_name=t.agent_team_name
 left join (
  select a.agent_team_id,a.grant_id,m.username
  from inv_mcp_team_group a join inv_group_roster m on m.group_id=nvl(a.group_id,0)
 ) g on g.agent_team_id=t.agent_team_id and g.username=o.username
 where s.id=1 and s.enabled='Y'
  and (o.permission='ADMIN' or t.agent_team_name=s.agent_team_name or g.grant_id is not null)
/
create or replace view inv_mcp_available_teams as
 select agent_team_name,grant_id from inv_chat_choices where grant_id is not null
/
-- Only bind an existing thread if its recorded team still exists. A thread
-- with no known team remains readable without sending its history elsewhere.
merge into inv_query_thread h
using (
 select t.thread_id,max(json_value(t.answer,'$.team')) keep (dense_rank last order by t.turn_seq) team_name
 from inv_native_turns t join inv_query_thread q on q.thread_id=t.thread_id
 where q.agent_team_name is null and json_value(t.answer,'$.team') is not null
 group by t.thread_id
) last_turn on (h.thread_id=last_turn.thread_id)
when matched then update set h.agent_team_name=last_turn.team_name,
 h.agent_team_id=(select agent_team_id from user_ai_agent_teams where agent_team_name=last_turn.team_name and oracle_maintained='N')
 where h.agent_team_name is null
/
create or replace package inv_native_agent authid definer as
 function ask(p_question varchar2,p_thread varchar2,p_consent varchar2,p_test_team varchar2 default null,p_mcp_grant raw default null,p_chat_team_id number default null) return clob;
 function query_data(request_text varchar2,title varchar2,presentation varchar2) return varchar2;
 function read_documents(file_selection varchar2,question_text varchar2,search_terms varchar2,
                         coverage varchar2,document_count varchar2) return varchar2;
 function retrieve(p_plan json_object_t,p_rows clob,p_epoch number) return json_object_t;
 -- Exposed to the schema's regression suite only. No execute grant to APEX.
 function checked_sql(p_generated varchar2) return varchar2;
end;
/
create or replace package body inv_native_agent as
 -- Oracle selects a tool in this session. Only server-side
 -- results are returned to APEX. The model never supplies consent, SQL or citations.
 g_epoch number;
 g_question varchar2(32767);
 g_consent varchar2(1);
 g_guard boolean:=false;
 -- The model may select a result from this turn, never provide trusted
 -- rows, SQL, consent or citations. Retain the last result for tasks that
 -- deliver directly instead of echoing a reference.
 type result_map is table of clob index by varchar2(32);
 g_verified result_map;
 g_latest varchar2(32);
 g_answer clob;
 g_tool varchar2(128);
 g_route varchar2(20);
 g_error number;

 -- Rebuild a single read from tokens. Never execute the provider's original string.
 function checked_sql(p_generated varchar2) return varchar2 is
  type tokens is table of varchar2(8192) index by pls_integer;
  t tokens;
  type names is table of boolean index by varchar2(128);
  allowed names;
  aliases names;
  pos pls_integer:=1;
  i pls_integer:=0;
  src pls_integer:=0;
  finish pls_integer;
  word varchar2(8192);
  relation varchar2(128);
  qualifier varchar2(128);
  stmt varchar2(32767);
  functions constant varchar2(500):=' COUNT SUM AVG MIN MAX ROUND TRUNC LOWER UPPER INITCAP ABS NVL COALESCE NULLIF TO_CHAR TO_DATE TO_NUMBER EXTRACT LENGTH SUBSTR INSTR ADD_MONTHS LAST_DAY FLOOR CEIL ';
  keywords constant varchar2(500):=' SELECT DISTINCT AS WHERE AND OR NOT IS NULL LIKE IN BETWEEN GROUP BY HAVING ORDER ASC DESC NULLS FIRST LAST FETCH NEXT ROW ROWS ONLY OFFSET SYSDATE CURRENT_DATE SYSTIMESTAMP DATE TIMESTAMP INTERVAL YEAR MONTH DAY HOUR CASE WHEN THEN ELSE END ';
  procedure reject is
  begin raise_application_error(-20049,'Select AI query outside the allowed projection.'); end;
 begin
  if p_generated is null or lengthb(p_generated)>8000 then reject; end if;
  while pos<=length(p_generated) loop
   word:=regexp_substr(substr(p_generated,pos),q'~^([[:space:]]+|'(''|[^'])*'|"[[:alnum:]_ ]+"|[a-zA-Z][a-zA-Z0-9_]*|[0-9]+(\.[0-9]+)?|<>|!=|<=|>=|\|\||[(),.*/+<>=;-])~',1,1,'c');
   if word is null then reject; end if;
   pos:=pos+length(word);
   if regexp_like(word,'^[[:space:]]') then continue; end if;
   i:=i+1;
   t(i):=case when substr(word,1,1) in ('''','"') then word else upper(word) end;
   if t(i)='FROM' then
    if src>0 then reject; end if;
    src:=i;
   end if;
  end loop;
  if i<4 or t(1)<>'SELECT' or src<3 or src>=i then reject; end if;
  if t(i)=';' then i:=i-1; end if;
  t(i+1):=' ';
  finish:=src+1;
  if trim('"' from t(finish))='INV_DATA' and t(finish+1)='.' then finish:=finish+2; end if;
  if finish>i then reject; end if;
  relation:=trim('"' from t(finish));
  if relation not in ('INV_AI_DOCUMENTS','INV_AI_MONITORING','INV_AI_TEMPLATES','INV_AI_PROPERTIES','INV_AI_AMOUNTS') then reject; end if;
  qualifier:=relation;
  if t(finish+1)='AS' then finish:=finish+1; end if;
  if finish<i and t(finish+1) not in ('WHERE','GROUP','HAVING','ORDER','FETCH','OFFSET') then
   finish:=finish+1;
   qualifier:=trim('"' from t(finish));
   if not regexp_like(qualifier,'^[A-Z][A-Z0-9_]{0,29}$','c') then reject; end if;
  end if;
  if finish<i and t(finish+1) not in ('WHERE','GROUP','HAVING','ORDER','FETCH','OFFSET') then reject; end if;
  for col in (select column_name from user_tab_columns where table_name=relation) loop
   allowed(col.column_name):=true;
  end loop;
  for k in 1..i loop
   if k=src then stmt:=stmt||' FROM '||dbms_assert.enquote_name(sys_context('USERENV','CURRENT_USER'))||'.'||relation; continue; end if;
   if k between src and finish then continue; end if;
   word:=trim('"' from t(k));
   if t(k+1)='.' then
    if word<>qualifier or k+2>i or not allowed.exists(trim('"' from t(k+2))) then reject; end if;
    continue;
   elsif t(k)='.' then
    if k=1 or trim('"' from t(k-1))<>qualifier then reject; end if;
    continue;
   elsif substr(word,1,1)='''' or regexp_like(word,'^[0-9]+(\.[0-9]+)?$') then null;
   elsif t(k)='ESCAPE' then
    if length(t(k+1))<>3 or substr(t(k+1),1,1)<>'''' then reject; end if;
   elsif t(k) in ('(',')',',','*','/','+','-','<','>','=','<>','!=','<=','>=','||') then null;
   elsif k>1 and t(k-1)='AS' and regexp_like(word,'^[[:alpha:]][[:alnum:]_ ]{0,60}$') then
    aliases(word):=true;
    t(k):='"'||word||'"';
   elsif t(k+1)='(' and t(k) not in ('IN','AND','OR','WHERE','NOT','WHEN','SELECT','BY','HAVING') then
    if instr(functions,' '||t(k)||' ')=0 then reject; end if;
   elsif aliases.exists(word) then t(k):='"'||word||'"';
   elsif not allowed.exists(word) and instr(keywords,' '||t(k)||' ')=0 then reject;
   end if;
   stmt:=stmt||' '||t(k);
  end loop;
  return trim(stmt);
 end;

 function retrieve(p_plan json_object_t,p_rows clob,p_epoch number) return json_object_t is
  passages json_array_t:=json_array_t();
  sources json_array_t:=json_array_t();
  context_data json_object_t:=json_object_t();
  item json_object_t;
  hits clob;
  ranked clob;
  discover number:=case when p_plan.get_boolean('discover') then 1 else 0 end;
  neighbors clob;
  source_json clob;
  term varchar2(500 char):=substr(p_plan.get_string('search'),1,500);
  use_graph number:=case when p_plan.has('native_rag') then 0 else 1 end;
  radius number:=case when p_plan.get_boolean('multiple') then 1 else 0 end;
  full_doc number:=case when p_plan.get_boolean('whole') then 1 else 0 end;
  pg number;
  page_text clob;
  total_chars number:=0;
  n number:=0;
  reply json_object_t:=json_object_t();
  function clarify(p_reason varchar2) return json_object_t is
  begin
   reply.put('status','unclear');
   reply.put('reason',p_reason);
   return reply;
  end;
  procedure finish_page is
  begin
   if page_text is null then return; end if;
   item:=json_object_t();
   item.put('source',sources.get_size);
   item.put('text',page_text);
   item.put('document',treat(sources.get(sources.get_size-1) as json_object_t).get_string('document'));
   item.put('filename',treat(sources.get(sources.get_size-1) as json_object_t).get_string('filename'));
   item.put('page',pg);
   passages.append(item);
   page_text:=null;
  end;
 begin
  -- Discovery is an explicit, single-answer operation. Never broaden an
  -- empty filename selection or trust provider-supplied document references.
  if discover=1 then
   if p_rows is not null or full_doc=1 or radius=1 or use_graph=0
      or term is null or length(p_plan.get_string('search'))>500
      or instr(lower(term),'.pdf')>0 then return clarify('scope'); end if;
   ranked:=inv_document_evidence.search(term,p_single=>1);
   if not json_exists(ranked,'$[0]') then return clarify('not_found'); end if;
  end if;
  for doc in (
   with candidates as (
    select j.ref,j.ver,j.gen,min(j.pos) pos,
           json_arrayagg(json_object('page' value j.pg,'endPage' value j.last_pg) order by j.pos returning clob) ranges
    from json_table(ranked,'$[*]' columns(pos for ordinality,ref varchar2(1024) path '$.document',
      ver number path '$.version',gen number path '$.generation',pg number path '$.page',
      last_pg number path '$.endPage')) j
    group by j.ref,j.ver,j.gen
   )
   select f.document_ref,f.filename,f.version_id,f.processed_at,t.name,f.copies,c.ranges
   from (select a.*,count(*) over(partition by a.filename) copies from inv_access_files a) f
   join inv_templates t on t.version_id=f.version_id
   left join candidates c on c.ref=f.document_ref and c.ver=f.version_id and c.gen=f.generation
   where (discover=1 and c.pos is not null)
      or (discover=0 and f.filename in (select filename from json_table(p_rows,'$[*]'
          columns(filename varchar2(1024) path '$.FILENAME'))))
   order by c.pos,f.filename
  ) loop
   n:=n+1;
   if doc.copies<>1 or (discover=0 and n>1 and case when p_plan.get_boolean('multiple') then 1 else 0 end=0) then
    return clarify('ambiguous');
   end if;
   if n>10 then return clarify('scope'); end if;
   hits:='[]';
   if discover=1 then
    hits:=doc.ranges;
   elsif term is not null and full_doc=0 then
    hits:=inv_document_evidence.search(term,p_file=>doc.filename);
   end if;
   pg:=null;
   -- Expand matching fragments through the PDF to the other fragments on
   -- those pages. Include adjacent pages for comparisons so a hit on an
   -- annex or a clause split across pages does not hide the governing text.
   if use_graph=1 then
    select json_arrayagg(json_object('p' value g.pg_no,'f' value g.frag) returning clob)
    into neighbors
    from graph_table(inv_evidence_graph
     match (d is visible_pdf)-[c is contains_fragment]->(x is fragment)
     columns(d.document_ref as ref_id,x.page_no as pg_no,x.fragment_no as frag)) g
    where g.ref_id=doc.document_ref;
   end if;
   for f in (
    select s.page_no,s.fragment_no,s.text_value,s.method
    from inv_evidence_source s
    where s.document_ref=doc.document_ref and s.version_id=doc.version_id
     and (use_graph=0 or (s.page_no,s.fragment_no) in (select pg_no,frag from json_table(neighbors,'$[*]' columns(
      pg_no number path '$.p',frag number path '$.f'))))
     and (full_doc=1 or (discover=0 and not json_exists(hits,'$[0]')) or exists (
      select 1 from json_table(hits,'$[*]' columns(pg_no number path '$.page',end_pg number path '$.endPage')) hit
      where s.page_no between hit.pg_no-radius and nvl(hit.end_pg,hit.pg_no)+radius))
    order by s.page_no,s.fragment_no
   ) loop
    if pg is null or pg<>f.page_no then
     finish_page;
     pg:=f.page_no;
     select json_object('document' value doc.document_ref,'filename' value doc.filename,
      'template' value doc.name,'version' value doc.version_id,'processedAt' value doc.processed_at,
      'page' value pg,'fragment' value f.fragment_no,'origin' value f.method,
      'field' value 'Página '||pg,'text' value substr(f.text_value,1,180) returning clob)
      into source_json from dual;
     item:=json_object_t.parse(source_json);
     sources.append(item);
    end if;
    total_chars:=total_chars+length(f.text_value)+1;
    if total_chars>60000 then return clarify('scope'); end if;
    page_text:=page_text||to_clob(f.text_value)||chr(10);
   end loop;
   if pg is null then return clarify('no_text'); end if;
   finish_page;
  end loop;
  if n=0 then return clarify('not_found'); end if;
  if discover=0 and n<>json_array_t.parse(p_rows).get_size then return clarify('ambiguous'); end if;
  if p_epoch<>inv_access.current_epoch() then return json_object_t.parse('{"status":"stale"}'); end if;
  context_data.put('request',p_plan.get_string('rag'));
  context_data.put('pages',passages);
  context_data.put('sources',sources);
  return context_data;
 end;

 function cited_answer(sources json_array_t,file_count number,output_ clob) return json_object_t is
  cited json_array_t:=json_array_t();
  answer_ clob;
  marker pls_integer;
  part_ varchar2(32767);
  ref_ pls_integer;
  type flags is table of boolean index by varchar2(1024);
  seen_pages flags;
  seen_files flags;
  source_ json_object_t;
  reply json_object_t:=json_object_t();
  claim json_object_t:=json_object_t();
  claims json_array_t:=json_array_t();
 begin
  if output_ is null or json_value(output_,'$.status')='error' then
   raise_application_error(-20063,'Native RAG failed.');
  end if;
  -- Oracle appends its own source list. Resolve only known numeric keys.
  marker:=instr(output_,chr(10)||'Sources:',-1);
  if marker>1 then
   answer_:=regexp_replace(substr(output_,1,marker-1),'[[:space:]]+$','');
   if json_value(answer_,'$.status')='error' then
    raise_application_error(-20063,'Native RAG failed.');
   end if;
   part_:=dbms_lob.substr(output_,8000,marker+length('Sources:')+1);
   for i in 1..18 loop
    ref_:=to_number(regexp_substr(part_,'^[[:space:]]*- source-([0-9]{1,2})\.txt ',1,i,'m',1));
    exit when ref_ is null;
    if ref_ between 1 and sources.get_size and not seen_pages.exists(to_char(ref_)) then
     source_:=treat(sources.get(ref_-1) as json_object_t);
     seen_pages(to_char(ref_)):=true;
     seen_files(source_.get_string('filename')):=true;
     cited.append(source_);
    end if;
   end loop;
  end if;
  -- Oracle may append valid source keys even when the reader abstains.
  if cited.get_size=0 or answer_ is null or json_value(answer_,'$.status')='unclear' then
   return json_object_t.parse('{"status":"unclear","reason":"no_text"}');
  end if;
  -- Do not present partial retrieval as a comparison of the full selection.
  if seen_files.count<>file_count then
   return json_object_t.parse('{"status":"unclear","reason":"scope"}');
  end if;
  -- Use the verified filename for a single document, independent of how
  -- the provider labels its internal sources.
  if seen_files.count=1 then
   answer_:=to_clob(seen_files.first)||chr(10)||chr(10)||answer_;
  end if;
  claim.put('text',answer_);
  claim.put('source',1);
  claims.append(claim);
  reply.put('status','sources');
  reply.put('metric','evidence');
  reply.put('claims',claims);
  reply.put('rows',cited);
  return reply;
 end;

 function document_answer(p_plan json_object_t,p_rows clob,p_epoch number) return json_object_t is
  context_data json_object_t:=retrieve(p_plan,p_rows,p_epoch);
  sources json_array_t;
  pages json_array_t;
  output_ clob;
 begin
  if context_data.has('status') then return context_data; end if;
  sources:=context_data.get_array('sources');
  pages:=context_data.get_array('pages');
  if pages.get_size>18 then return json_object_t.parse('{"status":"unclear","reason":"scope"}'); end if;
  output_:=inv_rag_generate(to_clob('Responde en español directamente. Una frase breve por dato solicitado con su página (p. N). Conserva nombres, fechas, importes y moneda. Cita el PDF si hay varios. Omite etiquetas internas y explicaciones del proceso. Señala datos ausentes o ilegibles. Si ninguna fuente vincula el sujeto y sus condiciones con el dato solicitado, devuelve solo {"status":"unclear"}. Pregunta: ')||p_plan.get_string('rag'),pages.to_clob());
  if p_plan.get_boolean('discover') then
   return cited_answer(sources,1,output_);
  end if;
  return cited_answer(sources,json_array_t.parse(p_rows).get_size,output_);
 end;

 procedure clear_turn is
 begin
  g_epoch:=null;
  g_question:=null;
  g_consent:=null;
  g_guard:=false;
  inv_chat_scope.restrict_reads(false);
  g_tool:=null;
  g_verified.delete;
  g_latest:=null;
  g_answer:=null;
  g_route:=null;
  g_error:=null;
 end;

 function execute_query(request_text varchar2, filenames boolean, stmt out varchar2, service varchar2 default null,provided clob default null) return clob is
  prompt_ varchar2(16000);
  generated clob;
  result_rows clob;
 begin
  prompt_:='Use one simple SELECT on a single view. No joins, subqueries, CTEs or comments. Use AS for output aliases. For partial filenames use LIKE with literal patterns. '||
   case when filenames then
     'Return only the FILENAME column without renaming it from INV_AI_DOCUMENTS. Use LIKE for partial filenames. Selection: '
    else 'Task: ' end||request_text;
  for attempt in 1..2 loop
   if attempt=1 and provided is not null then generated:=provided;
   else generated:=dbms_cloud_ai_agent.sql_tool(nvl(service,'INV_DOCUMENT_SQL'),prompt_,'showsql'); end if;
   begin
    if dbms_lob.getlength(generated)>8000 then raise_application_error(-20049,'Query too long.'); end if;
    stmt:=checked_sql(generated);
    exit;
   exception when others then
    if sqlcode<>-20049 or attempt=2 then raise; end if;
    prompt_:='Previous SQL rejected. Avoid table aliases, use simple column names and literal filters. '||prompt_;
   end;
  end loop;
  inv_chat_scope.restrict_reads(false);
  execute immediate 'select coalesce(json_arrayagg(json_object(q.* returning clob) returning clob),to_clob(''[]'')) from ('||
    stmt||') q where rownum<=51' into result_rows;
  inv_chat_scope.restrict_reads(g_guard);
  return result_rows;
 exception when others then inv_chat_scope.restrict_reads(g_guard); raise;
 end;

 function ready return boolean is
 begin
  inv_ui.require_permission('REVIEW');
  if g_epoch is null or g_epoch<>inv_access.current_epoch() then
   raise_application_error(-20003,'No authorized agent turn.');
  end if;
  return g_answer is null and g_error is null;
 end;

 function deliver(result_ in out json_object_t) return varchar2 is
 begin
  if result_.get_string('status')<>'sources' then
   g_answer:=result_.to_clob();
   return 'No verified result. Finish now.';
  end if;
  result_.put('route',g_route);
  if g_tool is not null then result_.put('tool',g_tool); end if;
  g_latest:=rawtohex(sys_guid());
  g_verified(g_latest):=result_.to_clob();
  return 'Verified. Return only this result reference: '||g_latest;
 end;

 function run_sql(service varchar2,request_text varchar2,title varchar2,presentation varchar2,provided clob default null) return varchar2 is
  stmt varchar2(32767);
  result json_object_t:=json_object_t();
  data clob;
 begin
  if not ready then return 'Turn complete.'; end if;
  g_route:='sql';
  g_tool:=service;
  data:=execute_query(request_text,false,stmt,service,provided);
  result.put('status','sources');
  result.put('metric','sql');
  result.put('title',substr(title,1,120));
  result.put('rows',json_array_t.parse(data));
  result.put('presentation',case when presentation in ('bar','pie') then presentation else 'table' end);
  result.put('sql',stmt);
  result.put('task',substr(request_text,1,4000));
  return deliver(result);
 exception when others then
  g_error:=sqlcode;
  return 'Query unavailable. Finish now.';
 end;

 function query_data(request_text varchar2,title varchar2,presentation varchar2) return varchar2 is
 begin
  return run_sql(null,request_text,title,presentation);
 end;
 function read_documents(file_selection varchar2,question_text varchar2,search_terms varchar2,
                         coverage varchar2,document_count varchar2) return varchar2 is
  stmt varchar2(32767);
  selected clob;
  literal_ varchar2(32767);
  options_ json_object_t:=json_object_t();
  result json_object_t;
 begin
  if not ready then return 'Turn complete.'; end if;
  g_tool:=null;
  g_route:='sql+graph_rag';
  if nvl(g_consent,'N')<>'Y' then
   g_answer:=to_clob('{"status":"consent"}');
   return 'The interface will request consent. Finish now.';
  end if;
  if trim(file_selection) is null or trim(question_text) is null then
   g_answer:=to_clob('{"status":"unclear","reason":"scope"}');
   return 'Ask for a precise selection and question. Finish now.';
  end if;
  -- The agent can copy one literal from this turn. Never interpret it as SQL
  -- or a LIKE pattern. A second visible match is enough to require clarification.
  if lower(trim(file_selection))='search' then
   if nvl(lower(coverage),'-')<>'focused' or nvl(lower(document_count),'-')<>'single' then
    g_answer:=to_clob('{"status":"unclear","reason":"scope"}');
    return 'Ask for a precise search. Finish now.';
   end if;
   options_.put('discover',true);
  elsif lower(substr(file_selection,1,9))='filename:' then
   literal_:=trim(substr(file_selection,10));
   if nvl(lower(document_count),'-')<>'single' or literal_ is null
      or instr(upper(g_question),upper(literal_))=0 then
    g_answer:=to_clob('{"status":"unclear","reason":"scope"}');
    return 'Ask for an explicit filename. Finish now.';
   end if;
   select coalesce(json_arrayagg(json_object('FILENAME' value filename) returning clob),to_clob('[]'))
    into selected from inv_access_files
    where instr(upper(filename),upper(literal_))>0 and rownum<=2;
   if json_exists(selected,'$[1]') then
    g_answer:=to_clob('{"status":"unclear","reason":"ambiguous"}');
    return 'Multiple filenames match. Finish now.';
   end if;
  else
   selected:=execute_query(file_selection,true,stmt);
  end if;
  options_.put('rag',case when options_.has('discover') then g_question else question_text end);
  options_.put('search',case when options_.has('discover') then g_question else search_terms end);
  options_.put('whole',lower(coverage)='whole');
  options_.put('multiple',lower(document_count)='multiple');
  result:=document_answer(options_,selected,g_epoch);
  if stmt is not null then result.put('sql',stmt); end if;
  result.put('selection',case when options_.has('discover') then 'search' when literal_ is null then 'sql_tool' else 'filename' end);
  result.put('task',substr(file_selection||' '||question_text,1,4000));
  return deliver(result);
 exception when others then
  g_error:=sqlcode;
  return 'Document retrieval unavailable. Finish now.';
 end;

 -- Select evidence from the original request, never a rewritten filename.
 -- Only resolve pages named in the original question after consent.
 function native_context return json_object_t is
  selected clob;
  opts json_object_t:=json_object_t();
  ctx json_object_t;
  overlap_count number;
 begin
  if g_consent<>'Y' then return json_object_t.parse('{"status":"consent"}'); end if;
  select coalesce(json_arrayagg(json_object('FILENAME' value filename) returning clob),to_clob('[]'))
    into selected from (
     select filename,instr(upper(g_question),upper(filename)) pos from inv_access_files
    ) where pos>0 and rownum<=11
    and (pos=1 or not regexp_like(substr(g_question,pos-1,1),'[[:alnum:]_-]'))
    and not regexp_like(nvl(substr(g_question,pos+length(filename),1),' '),'[[:alnum:]_-]');
  if not json_exists(selected,'$[0]') then
   return json_object_t.parse('{"status":"unclear","reason":"not_found"}');
  end if;
  select count(*) into overlap_count
  from json_table(selected,'$[*]' columns(n for ordinality,f varchar2(1024) path '$.FILENAME')) a
  join json_table(selected,'$[*]' columns(n for ordinality,f varchar2(1024) path '$.FILENAME')) b
   on a.n<>b.n and instr(upper(a.f),upper(b.f))>0;
  if overlap_count>0 then return json_object_t.parse('{"status":"unclear","reason":"ambiguous"}'); end if;
  opts.put('whole',true);
  opts.put('multiple',true);
  opts.put('native_rag',true);
  ctx:=retrieve(opts,selected,g_epoch);
  if ctx.get_string('reason')='scope' or (not ctx.has('status') and ctx.get_array('pages').get_size>18) then
   opts.put('whole',false);
   opts.put('search',substr(g_question,1,500));
   ctx:=retrieve(opts,selected,g_epoch);
  end if;
  if not ctx.has('status') then
   if ctx.get_array('pages').get_size>18 then return json_object_t.parse('{"status":"unclear","reason":"scope"}'); end if;
   ctx.put('files',json_array_t.parse(selected).get_size);
  end if;
  return ctx;
 end;

 -- Match the recorded invocation to this execution and its original slot.
 -- Never take tool names, actions, rows or citations from the agent's prose.
 procedure native_results(team_ varchar2,exec_id varchar2,plan_ clob,last_seq number,ctx json_object_t) is
  feedback varchar2(4000);
  doc json_object_t;
  generated clob;

 begin
  for r in (
   select j.seq,j.tool,j.kind,json_value(h.input,'$.QUERY') request_text,
    upper(json_value(h.input,'$.ACTION')) act,json_value(h.output,'$.result' returning clob) answer
   from user_ai_agent_team_history e join user_ai_agent_tool_history h on h.team_exec_id=e.team_exec_id
   join json_table(plan_,'$[*]' columns(seq number path '$.seq',ag varchar2(128) path '$.agent',
     tk varchar2(128) path '$.task',tool varchar2(128) path '$.tool',kind varchar2(8) path '$.kind')) j
    on j.tool=h.tool_name and j.ag=h.agent_name and j.tk=h.task_name and j.seq=h.task_order+1
   where e.team_exec_id=exec_id and e.team_name=team_ and e.state='SUCCEEDED' and j.kind is not null
   order by h.start_date,h.invocation_id
  ) loop
   exit when not ready;
   if r.seq<last_seq and (r.kind='SQL' or g_consent='Y') then continue; end if;
   if r.kind='SQL' and r.act in ('SHOWSQL','RUNSQL') and r.request_text is not null then
    generated:=case when r.act='SHOWSQL' then r.answer end;
    feedback:=run_sql(r.tool,r.request_text,null,'table',generated);
   elsif r.kind='RAG' then
    g_tool:=r.tool;
    g_route:='rag';
    if ctx.has('status') then
     g_answer:=ctx.to_clob();
    else
     -- Only use the output recorded by the configured team's invocation.
     doc:=cited_answer(ctx.get_array('sources'),ctx.get_number('files'),r.answer);
     doc.put('selection','filename');
     doc.put('task',substr(g_question,1,4000));
     feedback:=deliver(doc);
    end if;
   end if;
  end loop;
 end;

 function ask(p_question varchar2,p_thread varchar2,p_consent varchar2,p_test_team varchar2 default null,p_mcp_grant raw default null,p_chat_team_id number default null) return clob is
  cfg inv_query_setting%rowtype;
  data clob;
  result json_object_t;
  conversation varchar2(128);
  exec_id varchar2(128);
  completion clob;
  started number:=dbms_utility.get_time;
  error_no number;
  task_count number;
  plan_ clob;
  params_ clob;
  ctx json_object_t;
  procedure cleanup is
  begin
   clear_turn;
   inv_rag_scope.finish;
   if conversation is not null then
    dbms_cloud_ai.drop_conversation(conversation);
    conversation:=null;
   end if;
  end;
 begin
  clear_turn;
  inv_rag_scope.finish;
  inv_ui.require_permission('REVIEW');
  if p_test_team is not null then
   inv_ui.require_permission('ADMIN');
   if p_thread is not null then raise_application_error(-20057,'Team tests cannot use chat history.'); end if;
  end if;
  lock table inv_query_setting in row share mode nowait;
  select * into cfg from inv_query_setting where id=1 and enabled='Y';
  if p_chat_team_id is not null or p_mcp_grant is not null then
   begin
    select agent_team_name into cfg.agent_team_name from inv_chat_choices
     where agent_team_id=p_chat_team_id and (p_mcp_grant is null or grant_id=p_mcp_grant);
   exception when no_data_found then
    return to_clob('{"status":"team_unavailable"}');
   end;
  elsif p_test_team is not null then cfg.agent_team_name:=p_test_team;
  end if;
  if trim(p_question) is null or length2(p_question)>cfg.max_question_chars then
   raise_application_error(-20057,'Invalid question length.');
  end if;
  begin
   select native_plan,task_count into plan_,task_count from inv_chat_teams where agent_team_name=cfg.agent_team_name;
  exception when no_data_found then
   return to_clob('{"status":"unavailable","route":"team"}');
  end;
  g_epoch:=inv_access.current_epoch();
  g_question:=p_question;
  g_consent:=case when p_consent='Y' then 'Y' else 'N' end;
  g_route:='team';
  select json_object('types' value (select json_arrayagg(template_name order by template_name returning clob)
      from (select distinct template_name from inv_ai_documents)),
   'history' value (select json_arrayagg(json_object('question' value question,'task' value task_text)
                     order by turn_seq returning clob)
    from (select t.question,t.turn_seq,json_value(t.answer,'$.task') task_text
     from inv_native_turns t join inv_query_thread h on h.thread_id=t.thread_id
     join inv_access_actor a on a.username=h.owner_username and a.permission=h.permission and a.access_epoch=h.access_epoch
     where h.thread_id=p_thread and h.updated_at>systimestamp-interval '30' minute
       and json_value(t.answer,'$.team')=cfg.agent_team_name
     order by t.turn_seq desc fetch first 3 rows only)),
   'question' value p_question returning clob) into data from dual;
  conversation:=dbms_cloud_ai.create_conversation('{}');
  params_:=json_object('conversation_id' value conversation);
  if json_exists(plan_,'$[*]?(@.kind == "RAG")') then
   ctx:=native_context;
   if ctx.has('status') then inv_rag_scope.prepare(null);
   else inv_rag_scope.prepare(ctx.get_array('pages').to_clob()); end if;
  end if;
  if json_exists(plan_,'$[*]?(@.kind == "SQL")') then
   g_guard:=true;
   inv_chat_scope.restrict_reads(true);
   select json_mergepatch(data,'{"sql_action":"Use SHOWSQL only. Return a single SELECT on one authorized view."}' returning clob) into data from dual;
  end if;
  completion:=dbms_cloud_ai_agent.run_team(team_name=>cfg.agent_team_name,user_prompt=>data,params=>params_,team_exec_id=>exec_id);
  inv_rag_scope.finish;
  g_guard:=false;
  inv_chat_scope.restrict_reads(false);
  if plan_ is not null and g_epoch=inv_access.current_epoch() then
   begin
    native_results(cfg.agent_team_name,exec_id,plan_,task_count,ctx);
   exception when others then g_error:=sqlcode;
   end;
  end if;
  if g_epoch<>inv_access.current_epoch() then
   result:=json_object_t.parse('{"status":"stale"}');
  elsif g_error is not null then
   result:=json_object_t.parse('{"status":"unavailable"}');
   result.put('code',g_error);
   if g_tool is not null then result.put('tool',g_tool); end if;
  elsif g_answer is not null then
   result:=json_object_t.parse(g_answer);
   if g_tool is not null then result.put('tool',g_tool); end if;
  elsif g_latest is not null then
   if dbms_lob.getlength(completion)<=64 and regexp_like(trim(dbms_lob.substr(completion,64)),'^[A-F0-9]{32}$')
      and g_verified.exists(trim(dbms_lob.substr(completion,64))) then
    result:=json_object_t.parse(g_verified(trim(dbms_lob.substr(completion,64))));
   elsif g_verified.count=1 and (task_count=1 or g_tool is not null) then
    result:=json_object_t.parse(g_verified(g_latest));
   else
    result:=json_object_t.parse('{"status":"unclear","reason":"intent","route":"team"}');
   end if;
   g_route:=result.get_string('route');
  else
   result:=json_object_t.parse('{"status":"unclear","reason":"intent"}');
  end if;
  -- Custom functions receive no tool name. Use only this team's execution
  -- history, without guessing which registration invoked the function.
  if not result.has('tool') and g_epoch=inv_access.current_epoch() then
   select case when count(distinct h.tool_name)=1 then min(h.tool_name) end into g_tool
    from user_ai_agent_team_history e join user_ai_agent_tool_history h on h.team_exec_id=e.team_exec_id
    where e.team_exec_id=exec_id and e.team_name=cfg.agent_team_name and e.state='SUCCEEDED';
   if g_tool is not null then result.put('tool',g_tool); end if;
  end if;
  result.put('team',cfg.agent_team_name);
  result.put('executionId',exec_id);
  result.put('route',g_route);
  result.put('elapsedMs',(dbms_utility.get_time-started)*10);
  cleanup;
  return result.to_clob();
 exception when others then
  error_no:=sqlcode;
  cleanup;
  if error_no in (-20057,-20003) then raise; end if;
  return to_clob(json_object('status' value 'unavailable','route' value 'team','code' value error_no));
 end;
end;
/
