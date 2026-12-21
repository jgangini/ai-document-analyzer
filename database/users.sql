create or replace package inv_users authid definer as
 function list_json(p_search varchar2 default null,p_active varchar2 default null) return clob;
 procedure validate_new(p_username varchar2,p_permission varchar2,p_password varchar2);
 procedure add_role(p_username varchar2,p_permission varchar2);
 procedure set_active(p_username varchar2,p_active varchar2);
 procedure save_user(p_username varchar2,p_permission varchar2,p_active varchar2,
                     p_display_name varchar2,p_email varchar2,p_groups_json clob);
 procedure delete_user(p_username varchar2);
 procedure create_group(p_name varchar2,p_id out number);
 procedure delete_group(p_group_id number);
 function groups_json(p_username varchar2) return clob;
 procedure set_membership(p_group_id number,p_username varchar2,p_member char);
end;
/
create or replace package body inv_users as
 procedure validate_role(p_username varchar2,p_permission varchar2) is
 begin
  inv_ui.require_permission('ADMIN');
  if p_username is null or not regexp_like(p_username,'^[A-Z][A-Z0-9_.-]{2,63}$','c')
    or p_permission is null or p_permission not in ('ADMIN','REVIEW') then
   raise_application_error(-20049,'Enter a valid username and application role.');
  end if;
 end;

 function list_json(p_search varchar2 default null,p_active varchar2 default null) return clob is
  v_users clob;
 begin
  inv_ui.require_permission('ADMIN');
  if length(p_search)>64 then raise_application_error(-20049,'Search using up to 64 characters.'); end if;
  if p_active not in ('Y','N') then raise_application_error(-20049,'Choose a valid account state.'); end if;
  select json_arrayagg(json_object('username' value u.username,'permission' value u.permission,'active' value u.active,
     'displayName' value u.display_name,'email' value u.email,
     'groupIds' value coalesce((select json_arrayagg(m.group_id order by m.group_id returning clob)
      from inv_group_roster m where m.username=u.username),to_clob('[]')) format json returning clob)
     order by u.username returning clob)
  into v_users
  from (select username,permission,active,display_name,email from inv_operator
        where (p_active is null or active=p_active)
          and (p_search is null or instr(username,upper(p_search))>0
            or instr(upper(display_name),upper(p_search))>0 or instr(upper(email),upper(p_search))>0
            or exists (select 1 from inv_group_roster m join inv_group_catalog g on g.group_id=m.group_id
                       where m.username=inv_operator.username and instr(upper(g.group_name),upper(p_search))>0))
        order by username fetch first 100 rows only) u;
  return to_clob('{"users":')||coalesce(v_users,to_clob('[]'))||'}';
 end;

 procedure validate_new(p_username varchar2,p_permission varchar2,p_password varchar2) is
  v_existing number;
 begin
  validate_role(p_username,p_permission);
  if p_password is null or length(p_password)<12 or lengthb(p_password)>128
     or not regexp_like(p_password,'[[:upper:]]') or not regexp_like(p_password,'[[:lower:]]')
     or not regexp_like(p_password,'[[:digit:]]') or not regexp_like(p_password,'[[:punct:]]')
     or regexp_like(p_password,'[[:cntrl:]]') then
   raise_application_error(-20049,'Use 12 or more characters, including uppercase, lowercase, a number and a symbol.');
  end if;
  select count(*) into v_existing from inv_operator where username=p_username;
  if v_existing<>0 then raise_application_error(-20049,'This application username already exists.'); end if;
 end;

 procedure add_role(p_username varchar2,p_permission varchar2) is
 begin
  validate_role(p_username,p_permission);
  insert into inv_operator(username,permission) values(p_username,p_permission);
 exception when dup_val_on_index then
  raise_application_error(-20049,'This application username already exists.');
 end;

 -- Serialize changes to access and recheck the administrator after waiting.
 procedure lock_access_settings is
  v_lock number;
 begin
  inv_ui.require_permission('ADMIN');
  select id into v_lock from inv_settings where id=1 for update;
  inv_ui.require_permission('ADMIN');
 end;

 procedure set_active(p_username varchar2,p_active varchar2) is
  v_admins number;
  v_role inv_operator.permission%type;
  v_active inv_operator.active%type;
 begin
  lock_access_settings;
  if p_active is null or p_active not in ('Y','N') then
   raise_application_error(-20049,'Choose a valid account state.');
  end if;
  select permission,active into v_role,v_active from inv_operator where username=p_username for update;
  if p_active='N' and v_active='Y' and v_role='ADMIN' then
   select count(*) into v_admins from inv_operator where permission='ADMIN' and active='Y';
   if v_admins<=1 then raise_application_error(-20049,'At least one application administrator must remain active.'); end if;
   if p_username=upper(sys_context('APEX$SESSION','APP_USER')) then
    raise_application_error(-20049,'You cannot disable your own account.');
   end if;
  end if;
  update inv_operator set active=p_active where username=p_username;
  if p_active='N' then
   update inv_mcp_devices set revoked_at=systimestamp,code_hash=null,token_hash=null
    where owner_username=p_username and revoked_at is null;
  end if;
 exception when no_data_found then
  raise_application_error(-20049,'The account is no longer available.');
 end;

 function groups_json(p_username varchar2) return clob is
  v_list clob;
 begin
  inv_ui.require_permission('ADMIN');
  select json_arrayagg(json_object('id' value g.group_id,'name' value g.group_name,
    'system' value g.is_system,
    'memberCount' value (select count(*) from inv_group_roster gm where gm.group_id=g.group_id),
    'member' value case when m.username is null then 'N' else 'Y' end)
    order by upper(g.group_name) returning clob) into v_list
   from inv_group_catalog g left join inv_group_roster m on m.group_id=g.group_id and m.username=p_username;
  return coalesce(v_list,to_clob('[]'));
 end;

 procedure create_group(p_name varchar2,p_id out number) is
 begin
  lock_access_settings;
  if trim(p_name) is null or length(trim(p_name))>100 or regexp_like(p_name,'[[:cntrl:]]') then
   raise_application_error(-20049,'Enter a group name of up to 100 characters.');
  end if;
  if upper(trim(p_name))='ADMINISTRATORS' then raise_application_error(-20049,'This group name is reserved.'); end if;
  insert into inv_groups(group_name) values(trim(p_name)) returning group_id into p_id;
 exception when dup_val_on_index then
  raise_application_error(-20049,'This group name already exists.');
 end;

 procedure delete_group(p_group_id number) is
  v_count number;
 begin
  lock_access_settings;
  if p_group_id=0 then raise_application_error(-20049,'Administrators is a system group.'); end if;
  select count(*) into v_count from inv_group_members where group_id=p_group_id;
  if v_count>0 then raise_application_error(-20049,'Remove all members before deleting this group.'); end if;
  select count(*) into v_count from inv_read_grant where group_id=p_group_id;
  if v_count>0 then raise_application_error(-20049,'Remove document grants before deleting this group.'); end if;
  delete from inv_groups where group_id=p_group_id;
  if sql%rowcount=0 then raise_application_error(-20049,'The group is no longer available.'); end if;
 end;

 procedure set_membership(p_group_id number,p_username varchar2,p_member char) is
  v_active inv_operator.active%type;
 begin
  lock_access_settings;
  select o.active into v_active from inv_operator o cross join inv_groups g
   where o.username=p_username and g.group_id=p_group_id;
  if p_member='N' then
   delete from inv_group_members where group_id=p_group_id and username=p_username;
   if sql%rowcount=1 then
    update inv_operator set access_epoch=access_epoch+1 where username=p_username
     and exists (select 1 from inv_read_grant where group_id=p_group_id);
   end if;
  elsif p_member='Y' and v_active='Y' then
   insert into inv_group_members(group_id,username)
    select p_group_id,p_username from dual
    where not exists (select 1 from inv_group_members where group_id=p_group_id and username=p_username);
  else
   raise_application_error(-20049,'Choose an active account and a valid membership state.');
  end if;
 exception when no_data_found then
  raise_application_error(-20049,'The account or group is unavailable.');
 end;

 procedure save_user(p_username varchar2,p_permission varchar2,p_active varchar2,
                     p_display_name varchar2,p_email varchar2,p_groups_json clob) is
  v_groups json_array_t;
  v_item json_element_t;
  v_role inv_operator.permission%type;
 begin
  savepoint before_user_edit;
  lock_access_settings;
  if p_permission is null or p_permission not in ('ADMIN','REVIEW') then
   raise_application_error(-20049,'Choose a valid application role.');
  end if;
  if p_username=upper(sys_context('APEX$SESSION','APP_USER')) and p_permission<>'ADMIN' then
   raise_application_error(-20049,'You cannot remove your own administrator role.');
  end if;
  if length(trim(p_display_name))>120 or regexp_like(p_display_name,'[[:cntrl:]]') then
   raise_application_error(-20049,'Enter a name of up to 120 characters.');
  end if;
  if length(trim(p_email))>254 or regexp_like(p_email,'[[:cntrl:]]') or
     not regexp_like(trim(p_email),'^[^@[:space:]]+@[^@[:space:].]+(\.[^@[:space:].]+)+$') then
   raise_application_error(-20049,'Enter a valid email address of up to 254 characters.');
  end if;
  begin
   v_groups:=json_array_t.parse(p_groups_json);
   for i in 0..v_groups.get_size-1 loop
    v_item:=v_groups.get(i);
    if not v_item.is_number or v_groups.get_number(i)<=0 or
       v_groups.get_number(i)<>trunc(v_groups.get_number(i)) then
     raise value_error;
    end if;
   end loop;
  exception when others then
   raise_application_error(-20049,'Choose valid groups.');
  end;

  -- Serialize role, activation and group changes under the same administrator check.
  set_active(p_username,p_active);
  select permission into v_role from inv_operator where username=p_username;
  update inv_operator set display_name=trim(p_display_name),email=trim(p_email),
   permission=p_permission,access_epoch=access_epoch+case when permission<>p_permission then 1 else 0 end
   where username=p_username;
  if v_role<>p_permission then
   update inv_mcp_devices set revoked_at=systimestamp,code_hash=null,token_hash=null
    where owner_username=p_username and revoked_at is null;
  end if;

  -- Keep unchanged memberships, including those of suspended accounts.
  for change_ in (
   select coalesce(m.group_id,j.group_id) group_id,case when j.group_id is null then 'N' else 'Y' end member_flag
   from (select group_id from inv_group_members where username=p_username) m
    full outer join (select distinct group_id from json_table(p_groups_json,'$[*]'
       columns(group_id number path '$' error on error))) j on j.group_id=m.group_id
   where m.group_id is null or j.group_id is null
  ) loop
   set_membership(change_.group_id,p_username,change_.member_flag);
  end loop;
 exception when others then
  rollback to before_user_edit;
  raise;
 end;

 procedure delete_user(p_username varchar2) is
  v_user inv_operator.username%type;
  v_count number;
  busy exception;
  pragma exception_init(busy,-54);
  has_references exception;
  pragma exception_init(has_references,-2292);
 begin
  lock_access_settings;
  if p_username=upper(sys_context('APEX$SESSION','APP_USER')) then
   raise_application_error(-20049,'You cannot delete your own account.');
  end if;
  -- The authenticated administrator remains active. This row lock also serializes device issuance.
  select username into v_user from inv_operator where username=p_username for update;
  select count(*) into v_count from inv_group_members where username=v_user;
  if v_count>0 then raise_application_error(-20049,'Remove group memberships before deleting this user.'); end if;
  select count(*) into v_count from inv_mcp_devices
   where owner_username=v_user and revoked_at is null and expires_at>systimestamp;
  if v_count>0 then raise_application_error(-20049,'Revoke pending or active devices before deleting this user.'); end if;
  -- Threads and dashboards have cascading foreign keys. Direct PDFs use the username as owner.
  -- Refuse concurrent writes instead of racing the check and losing private data.
  lock table inv_query_thread,inv_dashboard,inv_processing in share mode nowait;
  select count(*) into v_count from dual
   where exists (select 1 from inv_query_thread where owner_username=v_user)
      or exists (select 1 from inv_dashboard where owner_username=v_user)
      or exists (select 1 from inv_processing where actor=v_user)
      or exists (select 1 from inv_review where actor=v_user)
      or exists (select 1 from inv_direct_review where actor=v_user);
  if v_count>0 then
   raise_application_error(-20049,'This user has documents, reviews, conversations or dashboards. Disable the account instead.');
  end if;
  -- Only application access and expired or revoked device registrations are removed.
  delete from inv_operator where username=v_user;
 exception
  when no_data_found then raise_application_error(-20049,'The account is no longer available.');
  when busy then raise_application_error(-20049,'Data is being updated. Try again later.');
  when has_references then raise_application_error(-20049,'This account has assignments or access grants. Disable it instead.');
 end;
end;
/
