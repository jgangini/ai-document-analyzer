-- Manual installation by the DBA on a private deployment only.
-- Provision INV_MCP_CLIENT separately with CREATE SESSION and no roles.
whenever sqlerror exit failure
create or replace procedure inv_data.inv_claim_device(
 p_code varchar2, p_token out varchar2, p_fingerprint out varchar2
) authid definer as
begin
 inv_data.inv_mcp_gateway.claim(p_code,p_token,p_fingerprint);
end;
/
grant execute on inv_data.inv_claim_device to inv_mcp_client;
grant execute on inv_data.inv_device_query to inv_mcp_client;
