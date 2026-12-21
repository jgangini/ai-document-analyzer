-- Run as ADMIN with F5 in SQL Developer, once per dedicated Oracle login.
whenever sqlerror exit failure rollback
set define on
accept principal char prompt 'Dedicated database user (unquoted name): '
declare
 u varchar2(128):=dbms_assert.schema_name(upper(trim('&principal')));
begin
 if not regexp_like(u,'^MCP_[A-Z0-9_]+$','c') then
  raise_application_error(-20048,'Use a dedicated MCP_ account.');
 end if;
 execute immediate 'grant create session to '||u;
 execute immediate 'grant execute on dbms_cloud_ai_agent to '||u;
 execute immediate 'grant execute on inv_data.inv_mcp_pair to '||u;
 execute immediate 'grant execute on inv_data.inv_mcp_dispatch to '||u;
 execute immediate 'grant execute on inv_data.inv_ask_team to '||u;
 execute immediate 'grant inherit privileges on user '||u||' to inv_data';
end;
/
undefine principal
