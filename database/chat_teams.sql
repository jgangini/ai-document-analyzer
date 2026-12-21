-- The installer profiles define the trusted OCI connection and data scope.
-- Only the generation model may differ. Keep private attributes in Oracle.
-- Disabled profiles retain their identity for management and reactivation.
create or replace view inv_framework_profiles as
with templates as (
 select 'Agent' purpose,'INV_QUERY_AGENT' base_name from dual union all
 select 'SQL','INV_NATIVE_SQL' from dual union all
 select 'RAG','INV_NATIVE_RAG' from dual
), attrs as (
 select profile_name,attribute_name k,attribute_value v from user_cloud_ai_profile_attributes
), safe as (
 select p.profile_name,max(case when k='model' then dbms_lob.substr(v,256) end) model_id,
  max(case when k='vector_index_name' then dbms_lob.substr(v,128) end) vector_name,
  max(case when k='enforce_object_list' then dbms_lob.substr(v,10) end) enforced,
  max(case when k='object_list' and json_exists(v,'$[0]')
    and not exists (select 1 from json_table(v,'$[*]' columns(
      schema_name varchar2(128) path '$.owner',obj varchar2(128) path '$.name')) j
      where nvl(j.schema_name,'-')<>'INV_DATA' or nvl(j.obj,'-') not in
       ('INV_AI_DOCUMENTS','INV_AI_MONITORING','INV_AI_TEMPLATES','INV_AI_PROPERTIES','INV_AI_AMOUNTS'))
    then 1 else 0 end) scoped,
  count(*) attr_count
 from user_cloud_ai_profiles p join attrs a on a.profile_name=p.profile_name
 where p.oracle_maintained='N' and p.status in ('ENABLED','DISABLED')
 group by p.profile_name
 having max(case when k='provider' then dbms_lob.substr(v,32) end)='oci'
  and max(case when k='conversation' then dbms_lob.substr(v,10) end)='false'
  and count(case when k in ('credential_name','region','oci_compartment_id') then 1 end)=3
  and count(case when k not in ('model','provider','credential_name','region','oci_compartment_id',
    'temperature','max_tokens','conversation','comments','constraints','enforce_object_list',
    'object_list','embedding_model','vector_index_name') then 1 end)=0
)
select p.profile_name,t.purpose,t.base_name,p.model_id
from templates t join safe b on b.profile_name=t.base_name
join safe p on p.attr_count=b.attr_count
where p.model_id is not null and
 ((t.purpose in ('Agent','SQL') and p.vector_name is null and p.enforced='true' and p.scoped=1)
   or (t.purpose='RAG' and p.vector_name='INV_NATIVE_RAG_IDX'))
 and not exists (
  select 1 from attrs a left join attrs r on r.profile_name=t.base_name and r.k=a.k
  where a.profile_name=p.profile_name and a.k<>'model'
   and (r.k is null or nvl(dbms_lob.compare(a.v,r.v),1)<>0))
/

-- Only the bound profile must be enabled. Template attributes still constrain copies.
create or replace view inv_chat_profiles as
select f.profile_name,f.purpose,f.base_name,f.model_id
from inv_framework_profiles f join user_cloud_ai_profiles p on p.profile_name=f.profile_name
where p.status='ENABLED'
/

-- Keep every assignment and tool slot until validation so a missing or
-- unsafe link rejects the team, including indirect custom tool dependencies.
create or replace view inv_chat_teams as
with tool_config as (
 select u.tool_name,
  max(case when a.attribute_name='function' then upper(dbms_lob.substr(a.attribute_value,256)) end) fn,
  max(case when a.attribute_name='tool_type' then dbms_lob.substr(a.attribute_value,32) end) kind,
  max(case when a.attribute_name='tool_params' then json_value(a.attribute_value,'$.profile_name') end) profile_name
 from user_ai_agent_tools u join user_ai_agent_tool_attributes a on a.tool_id=u.tool_id
 where u.status='ENABLED' and u.oracle_maintained='N'
 group by u.tool_name
), native_tools as (
 select u.tool_name,u.kind from tool_config u join inv_chat_profiles p
 on p.profile_name=u.profile_name and p.purpose=u.kind where u.fn is null
), assignments as (
 select t.agent_team_name,j.seq,j.agent_name,j.task_name
 from user_ai_agent_teams t
 join user_ai_agent_team_attributes a on a.agent_team_id=t.agent_team_id and a.attribute_name='agents'
 cross apply json_table(a.attribute_value,'$[*]' columns(seq for ordinality,
  agent_name varchar2(128) path '$.name',task_name varchar2(128) path '$.task')) j
 where t.status='ENABLED' and t.oracle_maintained='N'
  and exists (select 1 from user_ai_agent_team_attributes p where p.agent_team_id=t.agent_team_id
    and p.attribute_name='process' and dbms_lob.substr(p.attribute_value,100)='sequential')
), links as (
 select x.*,j.pos,u.tool_name,u.kind,
  case when ag.status='ENABLED' and tk.status='ENABLED'
    and exists (select 1 from inv_chat_profiles pr where pr.profile_name=dbms_lob.substr(p.attribute_value,128) and pr.purpose='Agent')
    and lower(dbms_lob.substr(h.attribute_value,10))='false'
    and (exists (select 1 from native_tools nt where nt.tool_name=u.tool_name)
      or (u.kind is null and u.fn in ('INV_NATIVE_AGENT.QUERY_DATA','INV_NATIVE_AGENT.READ_DOCUMENTS')
        and exists (select 1 from native_tools nt where nt.tool_name='INV_DOCUMENT_SQL' and nt.kind='SQL')
        and (u.fn='INV_NATIVE_AGENT.QUERY_DATA' or exists (
          select 1 from native_tools nt where nt.tool_name='INV_NATIVE_RAG_TOOL' and nt.kind='RAG'))))
    then 1 else 0 end valid
 from assignments x
 left join user_ai_agents ag on ag.agent_name=x.agent_name
 left join user_ai_agent_attributes p on p.agent_id=ag.agent_id and p.attribute_name='profile_name'
 left join user_ai_agent_tasks tk on tk.task_name=x.task_name
 left join user_ai_agent_task_attributes h on h.task_id=tk.task_id and h.attribute_name='enable_human_tool'
 left join user_ai_agent_task_attributes a on a.task_id=tk.task_id and a.attribute_name='tools'
 outer apply json_table(a.attribute_value,'$[*]' columns(pos for ordinality,tool_name varchar2(128) path '$')) j
 left join tool_config u on u.tool_name=j.tool_name
)
select agent_team_name,max(seq) task_count,
 case when count(kind)>0 then json_arrayagg(json_object('seq' value seq,'agent' value agent_name,
  'task' value task_name,'tool' value tool_name,'kind' value kind)
  order by seq,pos returning clob) end native_plan
from links group by agent_team_name having min(valid)=1
/
