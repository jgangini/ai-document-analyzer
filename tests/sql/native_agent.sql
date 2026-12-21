declare
 procedure accepted(p varchar2) is
  q varchar2(8192):=inv_data.inv_native_agent.checked_sql(p);
 begin
  if q is null then raise_application_error(-20001,'Empty SQL'); end if;
 end;
 procedure refused(p varchar2) is
 begin
  accepted(p);
  raise_application_error(-20002,'Unsafe statement accepted');
 exception when others then if sqlcode<>-20049 then raise; end if;
 end;
begin
 accepted(q'~SELECT COUNT(*) AS "VISIBLE_PDF_COUNT"
FROM "INV_DATA"."INV_AI_DOCUMENTS" d
WHERE UPPER(d."TEMPLATE_NAME") = UPPER('Contracts')~');
 accepted(q'~SELECT d."FILENAME" AS "FILENAME" FROM "INV_DATA"."INV_AI_DOCUMENTS" d WHERE UPPER(d."TEMPLATE_NAME") = UPPER('Contracts')~');
 accepted(q'~select count(*) as total from inv_ai_documents d where upper(d.filename) like upper('contrato\_RL-IPS%') escape '\'~');
 refused(q'~select filename from inv_ai_documents where filename like 'A%' escape filename~');
 accepted('select source,count(*) as total from inv_ai_documents group by source order by total desc');
 refused('select username from inv_operator');
 refused('select * from inv_ai_documents, inv_operator');
 refused('select * from inv_ai_documents union select * from inv_operator');
 refused('select * from inv_ai_documents where exists(select 1 from inv_operator)');
 refused('select * from inv_ai_documents@remote');
 refused('select unknown_function(filename) from inv_ai_documents');
 refused('select * from inv_ai_documents; delete from inv_ai_documents');
 refused('select /*hint*/ filename from inv_ai_documents');
end;
/
