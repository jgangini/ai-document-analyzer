create or replace package inv_mcp_devices_ui authid definer as
 -- Only the authenticated APEX parsing schema receives this package.
 procedure issue(p_device_name varchar2,p_device_id out varchar2,p_code out varchar2);
 function list_json return clob;
 procedure approve(p_device_id varchar2,p_fingerprint varchar2);
 procedure revoke_device(p_device_id varchar2);
end;
/
create or replace package body inv_mcp_devices_ui as
 function current_operator return varchar2 is
 begin
  inv_ui.require_permission('REVIEW');
  if sys_context('APEX$SESSION','APP_SESSION') is null then
   raise_application_error(-20003,'Sign in to manage devices.');
  end if;
  return upper(sys_context('APEX$SESSION','APP_USER'));
 end;

 procedure issue(p_device_name varchar2,p_device_id out varchar2,p_code out varchar2) is
  v_owner inv_operator.username%type:=current_operator;
  v_active inv_operator.active%type;
 begin
  if trim(p_device_name) is null or length(trim(p_device_name))>80 or regexp_like(p_device_name,'[[:cntrl:]]') then
   raise_application_error(-20050,'Choose a device name of up to 80 characters.');
  end if;
  -- Serialize issuance with account deactivation, including sessions already waiting for a lock.
  select active into v_active from inv_operator where username=v_owner for update;
  if v_active<>'Y' then raise_application_error(-20003,'Account disabled.'); end if;
  delete from inv_mcp_devices where owner_username=v_owner and approved_at is null
   and expires_at<=systimestamp;
  p_code:=rawtohex(dbms_crypto.randombytes(32));
  insert into inv_mcp_devices(owner_username,device_name,code_hash,expires_at)
   values(v_owner,trim(p_device_name),standard_hash(p_code,'SHA256'),systimestamp+interval '5' minute)
   returning device_id into p_device_id;
 end;

 function list_json return clob is
  v_owner inv_operator.username%type:=current_operator;
  v_list clob;
 begin
  select json_arrayagg(json_object(
    'id' value device_id,'name' value device_name,
    'state' value case when revoked_at is not null then 'revoked'
                       when expires_at<=systimestamp then 'expired'
                       when approved_at is not null then 'active'
                       when code_hash is not null then 'issued' else 'claimed' end,
    'lastActivity' value to_char(sys_extract_utc(coalesce(revoked_at,last_activity_at)),'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
    'expiresAt' value to_char(sys_extract_utc(expires_at),'YYYY-MM-DD"T"HH24:MI:SS"Z"')
    returning clob) order by issued_at desc,device_id returning clob)
   into v_list from inv_mcp_devices where owner_username=v_owner;
  return coalesce(v_list,to_clob('[]'));
 end;

 procedure approve(p_device_id varchar2,p_fingerprint varchar2) is
  v_owner inv_operator.username%type:=current_operator;
  v_lock inv_mcp_devices.device_id%type;
 begin
  -- Check the deadline after acquiring the lock. A delayed request cannot extend a pairing.
  select device_id into v_lock from inv_mcp_devices
   where device_id=p_device_id and owner_username=v_owner for update;
  update inv_mcp_devices set last_activity_at=systimestamp,approved_at=systimestamp,expires_at=systimestamp+interval '90' day
   where device_id=v_lock and approved_at is null and revoked_at is null and expires_at>systimestamp
    and substr(rawtohex(token_hash),1,12)=upper(trim(p_fingerprint));
  if sql%rowcount<>1 then raise no_data_found; end if;
 exception when no_data_found then
  raise_application_error(-20050,'Check the device, fingerprint and pairing deadline.');
 end;

 procedure revoke_device(p_device_id varchar2) is
  v_owner inv_operator.username%type:=current_operator;
 begin
  update inv_mcp_devices set revoked_at=systimestamp,code_hash=null,token_hash=null
   where device_id=p_device_id and owner_username=v_owner and revoked_at is null;
 end;
end;
/
create or replace package inv_mcp_gateway authid definer as
 -- Internal contract for the future ORDS handlers. Do not grant to the APEX or Function schema.
 procedure claim(p_code varchar2,p_token out varchar2,p_fingerprint out varchar2);
 function authenticated_operator(p_token varchar2) return varchar2;
end;
/
create or replace package body inv_mcp_gateway as
 procedure claim(p_code varchar2,p_token out varchar2,p_fingerprint out varchar2) is
  v_id inv_mcp_devices.device_id%type;
  v_hash inv_mcp_devices.token_hash%type;
 begin
  if p_code is null or length(p_code)<>64 or not regexp_like(p_code,'^[0-9A-F]+$','c') then
   raise no_data_found;
  end if;
  select device_id into v_id from inv_mcp_devices
   where code_hash=standard_hash(p_code,'SHA256') for update;
  p_token:=rawtohex(dbms_crypto.randombytes(32));
  update inv_mcp_devices d set last_activity_at=systimestamp,code_hash=null,token_hash=standard_hash(p_token,'SHA256')
   where device_id=v_id and code_hash=standard_hash(p_code,'SHA256') and expires_at>systimestamp
    and exists (select 1 from inv_operator o where o.username=d.owner_username and o.active='Y')
   returning token_hash into v_hash;
  if sql%rowcount<>1 then raise no_data_found; end if;
  p_fingerprint:=substr(rawtohex(v_hash),1,12);
 exception when no_data_found then
  raise_application_error(-20051,'Invalid or expired pairing code.');
 end;

 function authenticated_operator(p_token varchar2) return varchar2 is
  v_owner inv_operator.username%type;
 begin
  if p_token is null or length(p_token)<>64 then raise no_data_found; end if;
  select o.username into v_owner from inv_mcp_devices d join inv_operator o on o.username=d.owner_username
   where d.token_hash=standard_hash(p_token,'SHA256') and o.active='Y'
    and d.approved_at is not null and d.revoked_at is null and d.expires_at>systimestamp;
  return v_owner;
 exception when no_data_found then
  raise_application_error(-20052,'Device access denied.');
 end;
end;
/
