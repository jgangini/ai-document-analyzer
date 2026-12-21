declare
 -- Run as ADMIN after compiling INV_DATA.INV_RAG_SCOPE. Keep DBMS_RLS private.
 n number;
begin
 select count(*) into n from inv_data.inv_native_rag_idx$vectab;
 if n<>0 then raise_application_error(-20061,'Check pending or abandoned vector rows before enabling RAG.'); end if;
 select count(*) into n from dba_policies
 where object_owner='INV_DATA' and object_name='INV_NATIVE_RAG_IDX$VECTAB' and policy_name='INV_RAG_TURN';
 if n=0 then
  dbms_rls.add_policy(object_schema=>'INV_DATA',object_name=>'INV_NATIVE_RAG_IDX$VECTAB',
    policy_name=>'INV_RAG_TURN',function_schema=>'INV_DATA',policy_function=>'INV_RAG_SCOPE.PREDICATE',
    statement_types=>'SELECT',policy_type=>dbms_rls.dynamic);
 end if;
 select count(*) into n from dba_policies
 where object_owner='INV_DATA' and object_name='INV_NATIVE_RAG_IDX$VECTAB' and policy_name='INV_RAG_TURN'
   and pf_owner='INV_DATA' and package='INV_RAG_SCOPE' and function='PREDICATE' and enable='YES' and sel='YES'
     and del='NO' and ins='NO' and upd='NO' and policy_type='DYNAMIC';
 if n<>1 then raise_application_error(-20061,'Unexpected vector access policy.'); end if;
end;
/
