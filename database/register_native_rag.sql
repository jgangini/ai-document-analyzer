-- Owner-only implementation shared by installation and the admin console.
-- Keep EXECUTE private. Only installation can change the RAG tool or pipeline settings on an existing index.
create or replace procedure inv_vector_setup(p_step varchar2) authid definer as
 attrs json_object_t:=json_object_t();
 n number;
 model_ varchar2(255);
 f utl_file.file_type;
 procedure configure(name_ varchar2) is
 begin
  select count(*) into n from user_cloud_ai_profiles where profile_name=name_;
  if n=0 then
   dbms_cloud_ai.create_profile(name_,attrs.to_clob());
  end if;
 end;
begin
 if p_step is null or p_step not in ('profile','index','install') then raise value_error; end if;
 execute immediate q'~select vector_dimension_count(vector_embedding(INV_E5_SMALL_0A68DCD using 'query: documento' as data)) from dual~' into n;
 if n is null or n<>384 then raise_application_error(-20061,'Check the E5 output dimension.'); end if;
 for a in (select lower(attribute_name) k,dbms_lob.substr(attribute_value,1024) val
   from user_cloud_ai_profile_attributes where profile_name='INV_QUERY_AGENT'
    and lower(attribute_name) in ('provider','credential_name','oci_compartment_id','region')) loop
  attrs.put(a.k,a.val);
 end loop;
 select model_id into model_ from inv_query_setting where id=1;
 attrs.put('model',model_);
 attrs.put('temperature',0);
 attrs.put('conversation',false);
 attrs.put('max_tokens',1350);
 attrs.put('embedding_model','database:INV_E5_SMALL_0A68DCD');
 if p_step in ('profile','install') then
  configure('INV_NATIVE_EMBED');
  if p_step='profile' then return; end if;
 end if;
 select count(*) into n from user_cloud_ai_profiles p join user_cloud_ai_profile_attributes a
  on p.profile_name=a.profile_name and a.attribute_name='embedding_model'
  where p.profile_name='INV_NATIVE_EMBED' and (p.status='ENABLED' or p_step='install')
    and dbms_lob.substr(a.attribute_value,256)='database:INV_E5_SMALL_0A68DCD';
 if n<>1 then raise_application_error(-20061,'Check the embedding profile.'); end if;
 select count(*) into n from user_cloud_vector_indexes where index_name='INV_NATIVE_RAG_IDX';
 if n<>0 and p_step='index' then raise_application_error(-20042,'Index already exists.'); end if;
 if n=0 then
  select count(*) into n from table(dbms_cloud.list_files('INV_RAG_STAGE'));
  if n<>0 then raise_application_error(-20061,'Use an empty dedicated staging directory.'); end if;
  -- Bootstrap the managed index with a single non-document file.
  f:=utl_file.fopen('INV_RAG_STAGE','probe.txt','w');
  utl_file.put_line(f,'Initialization of the document evidence index.');
  utl_file.fclose(f);
  begin
   dbms_cloud_ai.create_vector_index(index_name=>'INV_NATIVE_RAG_IDX',
   attributes=>json_object('vector_db_provider' value 'oracle',
    'location' value 'INV_RAG_STAGE:probe.txt','profile_name' value 'INV_NATIVE_EMBED',
    'object_storage_credential_name' value 'OCI$RESOURCE_PRINCIPAL',
    'vector_dimension' value 384,'match_limit' value 48),wait_for_completion=>true);
  exception when others then
   utl_file.fremove('INV_RAG_STAGE','probe.txt');
   raise;
  end;
  utl_file.fremove('INV_RAG_STAGE','probe.txt');
 else
  dbms_cloud_ai.update_vector_index(index_name=>'INV_NATIVE_RAG_IDX',
   attributes=>'{"match_limit":48}');
 end if;
 select count(*) into n from user_cloud_pipelines
  where pipeline_name='INV_NATIVE_RAG_IDX$VECPIPELINE' and status='STARTED';
 if n=1 then
  dbms_cloud_pipeline.stop_pipeline(pipeline_name=>'INV_NATIVE_RAG_IDX$VECPIPELINE');
 end if;
 select count(*) into n from user_cloud_pipelines
  where pipeline_name='INV_NATIVE_RAG_IDX$VECPIPELINE' and status='STOPPED';
 if n<>1 then raise_application_error(-20061,'Check the vector pipeline.'); end if;
 execute immediate q'~delete from inv_native_rag_idx$vectab v where v.attributes.object_name.string()='probe.txt'~';
 execute immediate 'select count(*) from inv_native_rag_idx$vectab' into n;
 if n<>0 then raise_application_error(-20061,'Unexpected persistent vector rows.'); end if;
 commit;
 if p_step='index' then return; end if;
 attrs.put('vector_index_name','INV_NATIVE_RAG_IDX');
 configure('INV_NATIVE_RAG');
 select count(*) into n from user_ai_agent_tools where tool_name='INV_NATIVE_RAG_TOOL';
 if n=0 then
  dbms_cloud_ai_agent.create_tool(tool_name=>'INV_NATIVE_RAG_TOOL',attributes=>json_object(
   'tool_type' value 'RAG','tool_params' value json_object('profile_name' value 'INV_NATIVE_RAG')));
 end if;
end;
/
-- Run as INV_DATA after the E5 model and the main OCI profile are ready.
begin
 inv_vector_setup('install');
end;
/
