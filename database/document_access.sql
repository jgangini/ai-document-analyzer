create or replace view inv_access_actor as
 select username,permission,access_epoch from inv_operator
 where username=upper(sys_context('APEX$SESSION','APP_USER')) and active='Y'
 and sys_context('APEX$SESSION','APP_ID')='100' and sys_context('APEX$SESSION','APP_SESSION') is not null
/
create or replace view inv_read_grantees as
 select coalesce(g.username,m.username) username,coalesce(g.group_id,g.system_group_id) group_id,g.test_id,g.document_id,g.batch_id,g.version_id,g.folder,g.template_until
 from inv_read_grant g left join inv_group_roster m on m.group_id=coalesce(g.group_id,g.system_group_id)
/
-- Keep each reason for access here. The session views collapse overlapping grants.
create or replace view inv_direct_paths as
 select p.actor username,p.test_id,1 is_owner,cast(null as number) group_id,'Owner' scope_name
 from inv_processing p
 union all
 select g.username,p.test_id,0,g.group_id,
        case when g.test_id is not null then 'PDF' when g.version_id is not null then 'Template version' else 'Folder' end
 from inv_processing p join inv_read_grantees g on (g.test_id=p.test_id or (g.version_id=p.version_id and (g.template_until is null or p.created_at<g.template_until))
    or substr(p.object_key,1,length(g.folder))=g.folder)
 where p.history_hidden_at is null and g.username is not null
/
create or replace view inv_batch_paths as
 select b.owner_username username,b.batch_id,1 is_owner,cast(null as number) group_id,'Owner' scope_name
 from inv_monitoring b where b.owner_username is not null
 union all
 select g.username,b.batch_id,0,g.group_id,
        case when g.batch_id is not null then 'ZIP' when g.version_id is not null then 'Template version' else 'Folder' end
 from inv_monitoring b join inv_read_grantees g on (g.batch_id=b.batch_id or (g.version_id=b.version_id and (g.template_until is null or b.created_at<g.template_until))
    or substr(b.object_key,1,length(g.folder))=g.folder)
 where b.owner_username is not null and b.history_hidden_at is null and g.username is not null
/
create or replace view inv_member_paths as
 select z.username,d.document_id,d.batch_id,z.is_owner,z.group_id,z.scope_name
 from inv_document d join inv_batch_paths z on z.batch_id=d.batch_id
 union all
 select g.username,d.document_id,d.batch_id,0,g.group_id,'PDF'
 from inv_document d join inv_monitoring b on b.batch_id=d.batch_id
 join inv_read_grantees g on g.document_id=d.document_id
 where b.owner_username is not null and b.history_hidden_at is null and g.username is not null
/
create or replace view inv_access_direct as
 select p.test_id,max(p.is_owner) is_owner
 from inv_direct_paths p join inv_access_actor a on a.username=p.username group by p.test_id
/
create or replace view inv_access_batches as
 select p.batch_id,max(p.is_owner) is_owner
 from inv_batch_paths p join inv_access_actor a on a.username=p.username group by p.batch_id
/
create or replace view inv_access_documents as
 select p.document_id,p.batch_id,max(p.is_owner) is_owner
 from inv_member_paths p join inv_access_actor a on a.username=p.username group by p.document_id,p.batch_id
/
-- Internal catalog for downstream retrieval. No ZIP key or owner identity is exposed.
create or replace view inv_access_files as
 select 'Direct' source,'Direct:'||p.test_id document_ref,p.test_id,
        cast(null as number) document_id,cast(null as number) batch_id,p.version_id,1 generation,
        p.object_version storage_version,p.object_etag etag,p.filename,p.created_at received_at,
        case when p.state='DONE' then p.updated_at end processed_at,a.is_owner
 from inv_processing p join inv_access_direct a on a.test_id=p.test_id
 where p.history_hidden_at is null
 union all
 select 'Batch','Batch:'||to_char(d.document_id,'TM9'),null,d.document_id,d.batch_id,d.version_id,
        b.generation,b.source_version,b.etag,d.member_name,b.created_at,c.finished_at,a.is_owner
 from inv_document d join inv_access_documents a on a.document_id=d.document_id
 join inv_monitoring b on b.batch_id=d.batch_id
 left join inv_doc_checkpoint c on c.document_id=d.document_id and c.generation=b.generation
 where b.history_hidden_at is null
/
create or replace view inv_metadata_mapping as
 select t.version_id,j.field_key,j.json_path,coalesce(j.json_type,'any') json_type
 from inv_templates t cross apply json_table(t.definition,'$.fields[*]' columns (
   field_key varchar2(64) path '$.key',json_path varchar2(512 byte) path '$.json_path',
   json_type varchar2(12) path '$.json_type')) j
 where j.json_path is not null
/
create or replace view inv_direct_mapping as
 select p.test_id,m.field_key,m.json_path,m.json_type
 from inv_processing p join inv_metadata_mapping m on m.version_id=p.version_id
 where p.template_input is null
 union all
 select p.test_id,j.field_key,j.json_path,coalesce(j.json_type,'any')
 from inv_processing p cross apply json_table(p.template_input,'$.fields[*]' columns (
   field_key varchar2(64) path '$.key',json_path varchar2(512 byte) path '$.json_path',
   json_type varchar2(12) path '$.json_type')) j
 where j.json_path is not null
/
create or replace view inv_ai_metadata as
 select f.test_id,f.version_id,f.filename,f.received_at,f.processed_at,j.ordinal,j.location_path,
        coalesce(w.json_path,a.json_path,j.field_path) field_path,j.value_type,j.field_value
 from inv_access_files f join inv_direct_metadata m on m.test_id=f.test_id
 cross apply json_table(m.leaves,'$[*]' columns (
   ordinal for ordinality, location_path varchar2(512 byte) path '$.path',
   field_path varchar2(512 byte) path '$.key', value_type varchar2(12) path '$.type',
   field_value varchar2(2000 byte) path '$.value')) j
 left join (select distinct test_id,json_path from inv_direct_mapping) a
   on a.test_id=f.test_id and a.json_path=j.location_path
 left join (select distinct test_id,json_path from inv_direct_mapping) w
   on w.test_id=f.test_id and w.json_path=j.field_path
 where f.source='Direct' and f.processed_at is not null
   and (a.json_path is not null or w.json_path is not null or not exists(select 1 from inv_direct_mapping k where k.test_id=f.test_id))
/
comment on table inv_ai_metadata is 'Authorized scalar JSON metadata from completed visible PDFs. LOCATION_PATH identifies array positions. FIELD_PATH groups equivalent keys across array elements.'
/
create or replace view inv_metadata_guide as
 select f.version_id,json_dataguide(m.payload) field_guide
 from inv_access_files f join inv_direct_metadata m on m.test_id=f.test_id
 where f.source='Direct' and f.processed_at is not null
   and not exists(select 1 from inv_direct_mapping k where k.test_id=f.test_id)
 group by f.version_id
 union all
 select version_id,json_arrayagg(json_object('o:path' value field_path,'type' value value_type) returning clob)
 from (select distinct m.version_id,m.field_path,m.value_type from inv_ai_metadata m
       where exists(select 1 from inv_direct_mapping k where k.test_id=m.test_id))
 group by version_id
/
comment on table inv_access_files is 'One visible PDF per source and document ID, including shared ZIP members. Hidden and unassigned executions are excluded.'
/
comment on column inv_access_files.document_ref is 'Stable within the installation across retries. Combine with GENERATION for extraction results. Never use this reference as authorization.'
/
comment on column inv_access_files.version_id is 'Historical template version, independent of the storage revision and processing generation.'
/
create or replace package inv_access authid definer as
 function current_epoch return number;
 function effective_access(p_username varchar2) return clob;
 function unassigned_batches return clob;
 procedure assign_batch(p_batch_id number,p_owner varchar2);
 procedure share_read(p_grant_id out number,p_username varchar2 default null,p_group_id number default null,
   p_test_id varchar2 default null,p_document_id number default null,p_batch_id number default null,
   p_version_id number default null,p_folder varchar2 default null);
 procedure withdraw(p_grant_id number);
 function pdf_sharing(p_test_id varchar2,p_document_id number,p_action varchar2,
   p_kind varchar2 default null,p_reader varchar2 default null,p_grant_id number default null) return clob;
end;
/
create or replace package body inv_access as
 function current_epoch return number is
  v_epoch number;
 begin
  select access_epoch into v_epoch from inv_access_actor;
  return v_epoch;
 exception when no_data_found then raise_application_error(-20003,'Invalid application session.');
 end;

 procedure identify(p_actor out varchar2,p_role out varchar2,p_lock boolean default true) is
  v_lock number;
 begin
  select username,permission into p_actor,p_role from inv_access_actor;
  if p_lock then
   select id into v_lock from inv_settings where id=1 for update;
   select username,permission into p_actor,p_role from inv_access_actor;
  end if;
 exception when no_data_found then raise_application_error(-20003,'Invalid application session.');
 end;

 function effective_access(p_username varchar2) return clob is
  v_actor inv_operator.username%type;
  v_role inv_operator.permission%type;
  v_user inv_operator.username%type;
  v_active inv_operator.active%type;
  v_summary clob;
 begin
  identify(v_actor,v_role,false);
  if v_role<>'ADMIN' then raise_application_error(-20003,'Administrator required.'); end if;
  select username,active into v_user,v_active from inv_operator where username=upper(trim(p_username));
  -- Only aggregate counts and group names leave the owner schema.
  with paths as (
   select 'D'||p.test_id ref,p.group_id,p.scope_name from inv_direct_paths p
    join inv_processing d on d.test_id=p.test_id
    where p.username=v_user and d.history_hidden_at is null and v_active='Y'
   union all
   select 'B'||to_char(p.document_id,'TM9'),p.group_id,p.scope_name from inv_member_paths p
    join inv_monitoring b on b.batch_id=p.batch_id
    where p.username=v_user and b.history_hidden_at is null and v_active='Y'
  ), totals as (
   select group_id,scope_name,count(distinct ref) pdf_count from paths group by group_id,scope_name
  )
  select json_object('active' value v_active,
    'documents' value (select count(distinct ref) from paths),
    'archives' value (select count(distinct p.batch_id) from inv_batch_paths p
      join inv_monitoring b on b.batch_id=p.batch_id
      where p.username=v_user and b.history_hidden_at is null and v_active='Y'),
    'paths' value coalesce((select json_arrayagg(json_object('scope' value t.scope_name,
      'group' value g.group_name,'count' value t.pdf_count)
      order by g.group_name nulls first,t.scope_name returning clob)
      from totals t left join inv_group_catalog g on g.group_id=t.group_id),to_clob('[]')) format json returning clob)
   into v_summary from dual;
  return v_summary;
 end;

 function unassigned_batches return clob is
  v_actor inv_operator.username%type;
  v_role inv_operator.permission%type;
  v_list clob;
 begin
  identify(v_actor,v_role,false);
  if v_role<>'ADMIN' then raise_application_error(-20003,'Administrator required.'); end if;
  select json_arrayagg(json_object('batchId' value batch_id,'versionId' value version_id,
    'receivedAt' value to_char(sys_extract_utc(created_at),'DD-MM-YYYY HH24:MI:SS') returning clob) order by batch_id returning clob)
   into v_list from (select batch_id,version_id,created_at from inv_monitoring b where owner_username is null
    and not exists (select 1 from inv_batch_upload u where u.object_key=b.object_key
     and u.created_at>systimestamp-interval '1' day)
    order by batch_id fetch first 100 rows only);
  return coalesce(v_list,to_clob('[]'));
 end;

 procedure assign_batch(p_batch_id number,p_owner varchar2) is
  v_actor inv_operator.username%type;
  v_role inv_operator.permission%type;
 begin
  identify(v_actor,v_role);
  if v_role<>'ADMIN' then raise_application_error(-20003,'Administrator required.'); end if;
  update inv_monitoring set owner_username=upper(trim(p_owner)),owner_assigned_by=v_actor,owner_assigned_at=systimestamp
   where batch_id=p_batch_id and owner_username is null
    and not exists (select 1 from inv_batch_upload u where u.object_key=inv_monitoring.object_key
     and u.created_at>systimestamp-interval '1' day)
    and exists(select 1 from inv_operator where username=upper(trim(p_owner)) and active='Y');
  if sql%rowcount=0 then raise_application_error(-20060,'Invalid owner or unassigned batch.'); end if;
 end;

 procedure share_read(p_grant_id out number,p_username varchar2 default null,p_group_id number default null,
   p_test_id varchar2 default null,p_document_id number default null,p_batch_id number default null,
   p_version_id number default null,p_folder varchar2 default null) is
  v_actor inv_operator.username%type;
  v_role inv_operator.permission%type;
  v_user inv_operator.username%type;
  n number;
 begin
  identify(v_actor,v_role);
  select nvl2(p_username,1,0)+nvl2(p_group_id,1,0) into n from dual;
  if n<>1 then raise no_data_found; end if;
  if p_group_id is not null then
   if p_group_id=0 and p_test_id is null and p_document_id is null then raise no_data_found; end if;
   select group_id into n from inv_group_catalog where group_id=p_group_id;
  else
   select username into v_user from inv_operator where username=upper(trim(p_username)) and active='Y';
  end if;
  select nvl2(p_test_id,1,0)+nvl2(p_document_id,1,0)+nvl2(p_batch_id,1,0)
   +nvl2(p_version_id,1,0)+nvl2(p_folder,1,0) into n from dual;
  if n<>1 then raise no_data_found; end if;
  if p_test_id is not null then
   select 1 into n from inv_processing where test_id=p_test_id and actor=v_actor and history_hidden_at is null;
  elsif p_document_id is not null then
   select 1 into n from inv_document d join inv_monitoring b on b.batch_id=d.batch_id
    where d.document_id=p_document_id and b.owner_username=v_actor and b.history_hidden_at is null;
  elsif p_batch_id is not null then
   select 1 into n from inv_monitoring where batch_id=p_batch_id and owner_username=v_actor and history_hidden_at is null;
  elsif v_role<>'ADMIN' then
   raise no_data_found;
  elsif p_version_id is not null then
   select 1 into n from inv_templates where version_id=p_version_id for update;
  else
   select 1 into n from inv_route r cross join inv_settings s
    where s.id=1 and r.prefix=p_folder and substr(p_folder,-1)='/' and r.prefix<>s.source_prefix
     and substr(r.prefix,1,length(s.source_prefix))=s.source_prefix;
  end if;
  insert into inv_read_grant(username,group_id,system_group_id,test_id,document_id,batch_id,version_id,folder,granted_by)
   values(v_user,nullif(p_group_id,0),case when p_group_id=0 then 0 end,
          p_test_id,p_document_id,p_batch_id,p_version_id,p_folder,v_actor)
   returning grant_id into p_grant_id;
 exception
  when no_data_found then raise_application_error(-20060,'Invalid reader or unavailable scope.');
  when dup_val_on_index then raise_application_error(-20061,'Read access already granted.');
 end;

 procedure withdraw(p_grant_id number) is
  v_actor inv_operator.username%type;
  v_role inv_operator.permission%type;
  v_user inv_operator.username%type;
  v_group number;
 begin
  identify(v_actor,v_role);
  delete from inv_read_grant where grant_id=p_grant_id and (granted_by=v_actor or v_role='ADMIN')
   returning username,coalesce(group_id,system_group_id) into v_user,v_group;
  if sql%rowcount=0 then raise_application_error(-20060,'Grant unavailable.'); end if;
  update inv_operator set access_epoch=access_epoch+1
   where username=v_user or username in (select username from inv_group_roster where group_id=v_group);
 end;

 function pdf_sharing(p_test_id varchar2,p_document_id number,p_action varchar2,
   p_kind varchar2 default null,p_reader varchar2 default null,p_grant_id number default null) return clob is
  v_actor inv_operator.username%type;
  v_role inv_operator.permission%type;
  v_id number;
  v_group number;
  v_list clob;
 begin
  identify(v_actor,v_role,p_action not in ('list','choices'));
  if p_test_id is not null and p_document_id is null then
   select 1 into v_id from inv_processing where test_id=p_test_id and actor=v_actor and history_hidden_at is null;
  elsif p_document_id is not null and p_test_id is null then
   select 1 into v_id from inv_document d join inv_monitoring b on b.batch_id=d.batch_id
    where d.document_id=p_document_id and b.owner_username=v_actor and b.history_hidden_at is null;
  else
   raise no_data_found;
  end if;
  if p_action='choices' then
   -- Only the owner of the selected PDF can discover eligible reader names.
   select json_arrayagg(json_object('kind' value r.kind,'name' value r.reader)
            order by r.kind,upper(r.reader) returning clob) into v_list
   from (
    select 'user' kind,username reader from inv_operator where active='Y' and username<>v_actor
    union all
    select 'group',group_name from inv_group_catalog
   ) r
   where not exists (
    select 1 from inv_read_grant g left join inv_group_catalog m on m.group_id=coalesce(g.group_id,g.system_group_id)
     where (g.test_id=p_test_id or g.document_id=p_document_id)
       and ((r.kind='user' and g.username=r.reader) or (r.kind='group' and m.group_name=r.reader))
   );
   return coalesce(v_list,to_clob('[]'));
  elsif p_action='add' and p_kind='user' then
   if upper(trim(p_reader))=v_actor then raise no_data_found; end if;
   share_read(v_id,p_username=>p_reader,p_test_id=>p_test_id,p_document_id=>p_document_id);
  elsif p_action='add' and p_kind='group' then
   select group_id into v_group from inv_group_catalog where upper(group_name)=upper(trim(p_reader));
   share_read(v_id,p_group_id=>v_group,p_test_id=>p_test_id,p_document_id=>p_document_id);
  elsif p_action='remove' then
   select grant_id into v_id from inv_read_grant where grant_id=p_grant_id
    and (test_id=p_test_id or document_id=p_document_id);
   withdraw(v_id);
  elsif p_action is null or p_action<>'list' then raise no_data_found;
  end if;
  select json_arrayagg(json_object('id' value g.grant_id,'name' value coalesce(g.username,m.group_name),
          'kind' value case when g.username is not null then 'User' else 'Group' end)
          order by g.grant_id returning clob) into v_list
   from inv_read_grant g left join inv_group_catalog m on m.group_id=coalesce(g.group_id,g.system_group_id)
   where g.test_id=p_test_id or g.document_id=p_document_id;
  return coalesce(v_list,to_clob('[]'));
 exception when no_data_found then
  raise_application_error(-20060,'Invalid reader or unavailable document.');
 end;
end;
/
