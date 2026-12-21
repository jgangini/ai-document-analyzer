create or replace package inv_apex.inv_device_session authid definer
 accessible by (function inv_data.inv_mcp_dispatch, trigger inv_data.inv_bind_device) as
 function active_id(p_username varchar2) return number;
 procedure open_session(p_username varchar2,p_id number,p_session out number);
 procedure close_session(p_session number);
end;
/
create or replace package body inv_apex.inv_device_session as
 function active_id(p_username varchar2) return number is
  n number;
 begin
  if sys_context('APEX$SESSION','APP_SESSION') is null then
   apex_util.set_workspace('INVOICES');
  end if;
  select count(*) into n from apex_workspace_apex_users where workspace_name='INVOICES'
   and user_name=p_username and account_locked='No';
  if n=1 then return apex_util.get_user_id(p_username); end if;
  return null;
 end;

 procedure open_session(p_username varchar2,p_id number,p_session out number) is
 begin
  if sys_context('APEX$SESSION','APP_SESSION') is not null or p_id is null
     or nvl(active_id(p_username),-1)<>p_id then
   raise_application_error(-20052,'Device access denied.');
  end if;
  apex_session.create_session(p_app_id=>100,p_page_id=>1,p_username=>p_username);
  p_session:=to_number(sys_context('APEX$SESSION','APP_SESSION'));
 end;

 procedure close_session(p_session number) is
 begin
  apex_session.delete_session(p_session_id=>p_session);
 end;
end;
/
grant execute on inv_apex.inv_device_session to inv_data
/
create or replace trigger inv_data.inv_bind_device
 before insert on inv_data.inv_mcp_devices for each row
begin
 :new.apex_user_id:=inv_apex.inv_device_session.active_id(:new.owner_username);
 if :new.apex_user_id is null then raise_application_error(-20052,'Device access denied.'); end if;
end;
/
-- One active pairing per individual database principal. The code and token
-- never enter MCP. APEX approval and revocation use the existing device row.
create table if not exists inv_data.inv_mcp_principal (
 db_username varchar2(128) primary key,
 db_user_id number not null,
 device_id varchar2(32) unique not null references inv_data.inv_mcp_devices on delete cascade
)
/
create or replace procedure inv_data.inv_mcp_pair(p_code varchar2,p_fingerprint out varchar2)
 authid definer as
 v_login varchar2(128):=sys_context('USERENV','SESSION_USER');
 v_token varchar2(64);
begin
 savepoint before_pair;
 inv_mcp_gateway.claim(p_code,v_token,p_fingerprint);
 delete from inv_mcp_principal m where m.db_username=v_login
  and exists (select 1 from inv_mcp_devices d where d.device_id=m.device_id
              and (d.revoked_at is not null or d.expires_at<=systimestamp));
 insert into inv_mcp_principal(db_username,db_user_id,device_id)
  select v_login,to_number(sys_context('USERENV','SESSION_USERID')),device_id
  from inv_mcp_devices where token_hash=standard_hash(v_token,'SHA256');
 if sql%rowcount<>1 then raise no_data_found; end if;
exception when others then
 rollback to before_pair;
 raise_application_error(-20051,'Pairing failed. Check the code or revoke the previous device.');
end;
/
create or replace function inv_data.inv_mcp_dispatch(
 p_token varchar2,p_login varchar2,p_uid number,p_question varchar2,p_thread varchar2,p_team varchar2
) return clob authid definer
 accessible by (function inv_data.inv_ask_team, function inv_data.inv_device_query) as
 -- Callers can select a team but cannot supply an operator, SQL or consent.
 v_user inv_operator.username%type;
 v_device inv_mcp_devices.device_id%type;
 v_id number;
 v_sid number;
 v_epoch number;
 v_thread varchar2(32);
 v_answer clob;
 v_grant raw(16);
 function team_grant return raw is
  v_key raw(16);
 begin
  select grant_id into v_key from inv_mcp_available_teams where agent_team_name=p_team;
  return v_key;
 exception when no_data_found then
  raise_application_error(-20052,'Device access denied.');
 end;
 function authorized_device return varchar2 is
  v_key inv_mcp_devices.device_id%type;
 begin
  select d.device_id into v_key
   from inv_mcp_devices d join inv_operator o on o.username=d.owner_username
   left join inv_mcp_principal m on m.device_id=d.device_id
   where o.active='Y' and d.approved_at is not null and d.revoked_at is null and d.expires_at>systimestamp
    and ((p_login is null and p_token is not null and m.device_id is null
          and d.token_hash=standard_hash(p_token,'SHA256'))
      or (p_token is null and m.db_username=p_login and m.db_user_id=p_uid));
  return v_key;
 exception when no_data_found then
  raise_application_error(-20052,'Device access denied.');
 end;
 procedure verify_device is
 begin
  if authorized_device()<>v_device
     or nvl(inv_apex.inv_device_session.active_id(v_user),-1)<>v_id
     or inv_access.current_epoch()<>v_epoch
     or (v_grant is not null and team_grant()<>v_grant) then
   raise_application_error(-20052,'Device access denied.');
  end if;
 end;
begin
 if trim(p_question) is null or length2(p_question)>1000 or
   (p_thread is not null and not regexp_like(p_thread,'^[0-9A-F]{32}$','c')) then
  raise_application_error(-20048,'Invalid request.');
 end if;
 v_device:=authorized_device();
 select owner_username,apex_user_id into v_user,v_id from inv_mcp_devices where device_id=v_device;
 inv_apex.inv_device_session.open_session(v_user,v_id,v_sid);
 v_epoch:=inv_access.current_epoch();
 verify_device;
 if p_team is null or p_team='*' then
  select json_object('status' value 'teams','teams' value coalesce(
    json_arrayagg(agent_team_name order by agent_team_name returning clob),to_clob('[]')) format json returning clob)
   into v_answer from inv_mcp_available_teams;
 else
  v_grant:=team_grant();
  if p_thread is null then
   v_thread:=inv_query_history.create_thread('Consulta de equipo',p_team);
  else
   v_thread:=p_thread;
  end if;
  v_answer:=inv_query_history.ask(p_question,v_thread,'N',v_grant);
 end if;
 verify_device;
 update inv_mcp_devices set last_activity_at=systimestamp
  where device_id=v_device and revoked_at is null
    and expires_at>systimestamp;
 if sql%rowcount<>1 then raise_application_error(-20052,'Device access denied.'); end if;
 verify_device;
 select json_mergepatch(v_answer,'{"sql":null,"filters":null,"turnId":null}' returning clob)
  into v_answer from dual;
 commit;
 inv_apex.inv_device_session.close_session(v_sid);
 return v_answer;
exception when others then
 rollback;
 if v_sid is not null then inv_apex.inv_device_session.close_session(v_sid); end if;
 raise;
end;
/

create or replace function inv_data.inv_device_query(
 p_token varchar2,p_question varchar2,p_thread varchar2 default null,p_team varchar2 default null
) return clob authid definer as
begin
 return inv_mcp_dispatch(p_token,null,null,p_question,p_thread,p_team);
end;
/
create or replace function inv_data.inv_ask_team(question varchar2,team varchar2 default null)
 return clob authid current_user as
 pragma autonomous_transaction;
 v_login varchar2(128):=sys_context('USERENV','CURRENT_USER');
 v_uid number:=to_number(sys_context('USERENV','CURRENT_USERID'));
 v_answer clob;
begin
 v_answer:=inv_data.inv_mcp_dispatch(null,v_login,v_uid,question,null,team);
 commit;
 return v_answer;
exception when others then
 rollback;
 if sqlcode=-20052 then return '{"status":"denied"}'; end if;
 if sqlcode=-20048 then return '{"status":"invalid"}'; end if;
 return '{"status":"unavailable"}';
end;
/

-- The DBA saves the HTTPS URL shown under Tool configuration after enabling MCP.
-- Do not cache an access token or claim that the service is reachable.
create table if not exists inv_data.inv_mcp_endpoint (
 id number primary key check(id=1),
 server_url varchar2(1024) not null
)
/
create or replace function inv_data.inv_mcp_info return clob authid definer as
 v_info clob;
 v_owner varchar2(255):=upper(sys_context('APEX$SESSION','APP_USER'));
begin
 inv_ui.require_permission('REVIEW');
 if sys_context('APEX$SESSION','APP_SESSION') is null then
  raise_application_error(-20003,'Sign in to manage devices.');
 end if;
 select json_object(
   'url' value (select server_url from inv_mcp_endpoint where id=1),
   'teams' value coalesce((select json_arrayagg(agent_team_name order by agent_team_name returning clob)
     from inv_mcp_available_teams),to_clob('[]')) format json,
   'accounts' value (select json_objectagg(m.device_id value m.db_username returning clob)
    from inv_mcp_principal m join inv_mcp_devices d on d.device_id=m.device_id
    where d.owner_username=v_owner and d.revoked_at is null and d.expires_at>systimestamp) format json
   returning clob) into v_info from dual;
 return v_info;
end;
/
grant execute on inv_data.inv_mcp_info to inv_apex
/
