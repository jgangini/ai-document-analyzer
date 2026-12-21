declare
 v_group number;
 v_id varchar2(32);
 v_code varchar2(64);
 v_token varchar2(64);
 v_fingerprint varchar2(12);
 v_other varchar2(32);
 v_other_code varchar2(64);
 v_count number;
 v_list clob;

 procedure expect(p_ok boolean,p_reason varchar2) is
 begin
  if p_ok is null or not p_ok then raise_application_error(-20101,p_reason); end if;
 end;
 procedure deny_token(p_secret varchar2) is
  v_actor varchar2(255);
 begin
  v_actor:=inv_mcp_gateway.authenticated_operator(p_secret);
  raise_application_error(-20101,'An unauthorized credential was accepted');
 exception when others then
  if sqlcode<>-20052 then raise; end if;
 end;
 procedure deny_claim(p_secret varchar2) is
  v_secret varchar2(64);
  v_check varchar2(12);
 begin
  inv_mcp_gateway.claim(p_secret,v_secret,v_check);
  raise_application_error(-20101,'A code was reusable, expired or revoked');
 exception when others then
  if sqlcode<>-20051 then raise; end if;
 end;
 procedure deny_approval(p_check varchar2) is
 begin
  inv_mcp_devices_ui.approve(v_id,p_check);
  raise_application_error(-20101,'Invalid device confirmation succeeded');
 exception when others then
  if sqlcode<>-20050 then raise; end if;
 end;
begin
 sys.proof_session.use_session('LOCAL_A','501');
 inv_users.create_group('Contabilidad',v_group);
 inv_users.set_membership(v_group,'LOCAL_B','Y');
 inv_users.set_membership(v_group,'LOCAL_B','Y');
 select count(*) into v_count from inv_group_members where group_id=v_group;
 expect(v_count=1,'Repeated membership is not idempotent');
 sys.proof_session.use_session('LOCAL_B','502');
 deny_claim(null);
 deny_token(null);
 begin
  inv_users.set_membership(v_group,'LOCAL_A','Y');
  raise_application_error(-20101,'Reviewer changed group membership');
 exception when others then
  if sqlcode<>-20003 then raise; end if;
 end;
 inv_mcp_devices_ui.issue('Codex',v_id,v_code);
 select count(*) into v_count from inv_mcp_devices where device_id=v_id
  and code_hash=standard_hash(v_code,'SHA256') and token_hash is null
  and expires_at between systimestamp+interval '4' minute and systimestamp+interval '5' minute;
 expect(v_count=1,'Unexpected pairing lifetime');
 v_list:=inv_mcp_devices_ui.list_json;
 expect(json_value(v_list,'$[0].lastActivity') is not null,'Missing device activity');
 expect(json_value(v_list,'$[0].state')='issued' and instr(v_list,v_code)=0,'Code leaked in list');
 deny_token(v_code);
 inv_mcp_gateway.claim(v_code,v_token,v_fingerprint);
 select count(*) into v_count from inv_mcp_devices where device_id=v_id
  and code_hash is null and token_hash=standard_hash(v_token,'SHA256')
  and substr(rawtohex(token_hash),1,12)=v_fingerprint;
 expect(v_count=1,'Claim did not replace the code with the expected credential digest');
 deny_claim(v_code);
 deny_token(v_token);
 deny_approval('wrong');
 v_list:=inv_mcp_devices_ui.list_json;
 expect(json_value(v_list,'$[0].state')='claimed' and instr(v_list,v_token)=0
  and instr(v_list,v_fingerprint)=0,'Listed a device secret');
 sys.proof_session.use_session('LOCAL_A','503');
 deny_approval(v_fingerprint);
 inv_mcp_devices_ui.revoke_device(v_id);
 expect(dbms_lob.getlength(inv_mcp_devices_ui.list_json)=2,'Other users devices were listed');
 sys.proof_session.use_session('LOCAL_B','504');
 inv_mcp_devices_ui.approve(v_id,v_fingerprint);
 deny_approval(v_fingerprint);
 select count(*) into v_count from inv_mcp_devices where device_id=v_id
  and expires_at=approved_at+interval '90' day;
 expect(v_count=1,'Incorrect device credential lifetime');
 expect(inv_mcp_gateway.authenticated_operator(v_token)='LOCAL_B','The device lost its owner');
 inv_mcp_devices_ui.revoke_device(v_id);
 deny_token(v_token);

 -- A lost response after claim must never make the original code reusable.
 inv_mcp_devices_ui.issue('Retry pairing',v_id,v_code);
 inv_mcp_gateway.claim(v_code,v_token,v_fingerprint);
 deny_claim(v_code);
 inv_mcp_devices_ui.revoke_device(v_id);
 deny_approval(v_fingerprint);
 inv_mcp_devices_ui.issue('Retry pairing',v_other,v_other_code);
 expect(v_id<>v_other and v_code<>v_other_code,'Retry reused the original device or code');
 deny_token(v_token);
 deny_claim(v_code);
 inv_mcp_gateway.claim(v_other_code,v_token,v_fingerprint);
 inv_mcp_devices_ui.approve(v_other,v_fingerprint);
 expect(inv_mcp_gateway.authenticated_operator(v_token)='LOCAL_B','Replacement pairing failed');
 inv_mcp_devices_ui.revoke_device(v_other);
 deny_token(v_token);

 inv_mcp_devices_ui.issue('Too late',v_id,v_code);
 update inv_mcp_devices set expires_at=systimestamp-interval '1' second where device_id=v_id;
 deny_claim(v_code);
 inv_mcp_devices_ui.issue('Late approval',v_id,v_code);
 inv_mcp_gateway.claim(v_code,v_token,v_fingerprint);
 update inv_mcp_devices set expires_at=systimestamp-interval '1' second where device_id=v_id;
 deny_approval(v_fingerprint);
 deny_token(v_token);

 inv_mcp_devices_ui.issue('Device 1',v_id,v_code);
 inv_mcp_gateway.claim(v_code,v_token,v_fingerprint);
 inv_mcp_devices_ui.approve(v_id,v_fingerprint);
 update inv_mcp_devices set expires_at=systimestamp-interval '1' second where device_id=v_id;
 deny_token(v_token);
 inv_mcp_devices_ui.issue('Device 2',v_id,v_code);
 inv_mcp_gateway.claim(v_code,v_token,v_fingerprint);
 inv_mcp_devices_ui.approve(v_id,v_fingerprint);
 inv_mcp_devices_ui.issue('Pending',v_other,v_other_code);
 sys.proof_session.use_session('LOCAL_A','505');
 inv_users.set_active('LOCAL_B','N');
 begin
  inv_users.set_membership(v_group,'LOCAL_B','Y');
  raise_application_error(-20101,'Inactive account could join a group');
 exception when others then
  if sqlcode<>-20049 then raise; end if;
 end;
 deny_claim(v_other_code);
 deny_token(v_token);
 inv_users.set_membership(v_group,'LOCAL_B','N');
 select count(*) into v_count from inv_group_members where group_id=v_group;
 expect(v_count=0,'Could not revoke membership');
 inv_users.set_active('LOCAL_B','Y');
 deny_claim(v_other_code);
 deny_token(v_token);
 select count(*) into v_count from inv_mcp_devices where owner_username='LOCAL_B'
  and (token_hash is not null or code_hash is not null);
 expect(v_count=0,'A disabled account retained credentials');
 sys.proof_session.use_session('LOCAL_B',null);
 begin
  inv_mcp_devices_ui.issue('No session',v_id,v_code);
  raise_application_error(-20101,'Pairing did not require an APEX session');
 exception when others then
  if sqlcode<>-20003 then raise; end if;
 end;
 dbms_output.put_line('PASS: groups, one-time claim, owner approval, deadlines, revocation and reactivation');
 rollback;
end;
/
declare
 v_email constant varchar2(100):='qa'||'@'||'example.org';
 v_group number;
 v_other number;
 v_ids clob;
 v_result clob;
 v_count number;
 v_id varchar2(32);
 v_code varchar2(64);

 procedure expect(p_ok boolean,p_reason varchar2) is
 begin
  if p_ok is null or not p_ok then raise_application_error(-20101,p_reason); end if;
 end;
 procedure expect_protected(p_reason varchar2) is
 begin
  inv_users.delete_user('QA_PERSON');
  raise_application_error(-20101,p_reason);
 exception when others then
  if sqlcode<>-20049 then raise; end if;
 end;
begin
 sys.proof_session.use_session('LOCAL_A','501');
 inv_users.add_role('QA_PERSON','REVIEW');
 inv_users.create_group('QA first',v_group);
 inv_users.create_group('QA second',v_other);
 v_ids:='['||v_group||','||v_other||']';
 inv_users.save_user('QA_PERSON','REVIEW','Y','Test Person',v_email,v_ids);
 v_result:=inv_users.list_json('qa second','Y');
 expect(json_value(v_result,'$.users[0].displayName')='Test Person'
    and json_value(v_result,'$.users[0].email')=v_email
    and json_value(v_result,'$.users[0].groupIds[1]' returning number)=v_other,'Missing user details');
 sys.proof_session.use_session('LOCAL_B','502');
 begin
  inv_users.save_user('QA_PERSON','ADMIN','Y',null,null,'[]');
  raise_application_error(-20101,'Reviewer changed application roles');
 exception when others then
  if sqlcode<>-20003 then raise; end if;
 end;
 sys.proof_session.use_session('LOCAL_A','501');
 inv_users.save_user('QA_PERSON','REVIEW','N',null,null,'['||v_group||']');
 begin
  inv_users.save_user('QA_PERSON','ADMIN','N','Unexpected',null,v_ids);
  raise_application_error(-20101,'Assigned new groups to a disabled account');
 exception when others then
  if sqlcode<>-20049 then raise; end if;
 end;
 v_result:=inv_users.list_json('qa_person','N');
 expect(json_value(v_result,'$.users[0].permission')='REVIEW','Failed edit changed the role');
 v_result:=inv_users.groups_json(null);
 select count(*) into v_count from json_table(v_result,'$[*]'
  columns(gid number path '$.id',members number path '$.memberCount')) where gid=v_group and members=1;
 expect(v_count=1,'Disabled members must count toward group membership');
 begin
  inv_users.delete_group(v_group);
  raise_application_error(-20101,'Removed a group with disabled members');
 exception when others then
  if sqlcode<>-20049 then raise; end if;
 end;
 expect_protected('Deleted a user with group assignments');
 inv_users.save_user('QA_PERSON','ADMIN','Y',null,null,'[]');
 inv_users.delete_group(v_group);
 inv_users.delete_group(v_other);
 begin
  inv_users.save_user('LOCAL_A','REVIEW','Y',null,null,'[]');
  raise_application_error(-20101,'An administrator removed their own role');
 exception when others then
  if sqlcode<>-20049 then raise; end if;
 end;
 sys.proof_session.use_session('QA_PERSON','503');
 expect_protected('An administrator deleted their own account');
 inv_mcp_devices_ui.issue('Test device',v_id,v_code);
 sys.proof_session.use_session('LOCAL_A','501');
 expect_protected('Deleted a user with pending devices');
 inv_users.save_user('QA_PERSON','ADMIN','N',null,null,'[]');
 insert into inv_dashboard(owner_username,name) values('QA_PERSON','Test dashboard');
 expect_protected('Deleted a user with a dashboard');
 delete from inv_dashboard where owner_username='QA_PERSON';
 expect(sql%rowcount=1,'The dashboard was not preserved');
 inv_users.delete_user('QA_PERSON');
 select count(*) into v_count from inv_mcp_devices where device_id=v_id;
 expect(v_count=0,'Orphaned revoked device after user deletion');
 select count(*) into v_count from inv_operator where username='QA_PERSON';
 expect(v_count=0,'Application account not deleted');
 dbms_output.put_line('PASS: account editing, group counts, dependency checks and application account removal');
 rollback;
end;
/
declare
 v_version varchar2(64);
 v_group number;
 v_other number;
 v_grant raw(16);
 v_thread varchar2(32);
 v_reply clob;
 v_before varchar2(128);
 v_total number;
 v_req clob;
 function snapshot return varchar2 is
 begin
  return json_value(inv_ai_console.team_access('EDITOR_TEAM'),'$.version');
 end;
 procedure expect_count(n number) is
  cnt number;
 begin
  select count(*) into cnt from inv_mcp_available_teams;
  if cnt<>n then raise_application_error(-20101,'Wrong teams visible to the current operator'); end if;
 end;
begin
 sys.proof_session.use_session('LOCAL_A','501');
 select agent_team_name into v_before from inv_query_setting where id=1;
 update inv_query_setting set enabled='Y' where id=1;
 expect_count(0);
 begin
  inv_users.delete_group(0);
  raise_application_error(-20101,'Removed the system group');
 exception when others then if sqlcode<>-20049 then raise; end if;
 end;
 begin
  inv_users.set_membership(0,'LOCAL_B','Y');
  raise_application_error(-20101,'Manually added an administrator');
 exception when others then if sqlcode<>-20049 then raise; end if;
 end;
 select count(*) into v_total from json_table(inv_users.groups_json(null),'$[*]'
  columns (gid number path '$.id',protected_ varchar2(1) path '$.system',members number path '$.memberCount'))
  where gid=0 and protected_='Y' and members>0;
 if v_total<>1 then raise_application_error(-20101,'Missing administrators group'); end if;
 v_version:=snapshot;
 inv_ai_console.share_team(json_object('team' value 'EDITOR_TEAM','groupId' value '0','version' value v_version));
 expect_count(1);
 sys.proof_session.use_session('LOCAL_B','502');
 expect_count(0);
 sys.proof_session.use_session('LOCAL_A','501');
 inv_users.create_group('QA MCP group',v_group);
 inv_users.create_group('QA other group',v_other);
 inv_users.set_membership(v_group,'LOCAL_B','Y');
 v_version:=snapshot;
 begin
  inv_ai_console.share_team(json_object('team' value 'EDITOR_TEAM','users' value json_array('LOCAL_B'),'version' value v_version));
  raise_application_error(-20101,'Individual sharing is no longer supported');
 exception when others then if sqlcode<>-20041 then raise; end if;
 end;
 v_req:=json_object('team' value 'EDITOR_TEAM','groupId' value to_char(v_group),'version' value v_version);
 inv_ai_console.share_team(v_req);
 expect_count(0);
 begin
  inv_ai_console.share_team(v_req);
  raise_application_error(-20101,'Accepted stale sharing request');
 exception when others then if sqlcode<>-20042 then raise; end if;
 end;
 sys.proof_session.use_session('LOCAL_B','502');
 expect_count(1);
 select grant_id into v_grant from inv_mcp_available_teams where agent_team_name='EDITOR_TEAM';
 v_thread:=inv_query_history.create_thread('Shared team','EDITOR_TEAM');
 select count(*) into v_total from inv_query_setting where id=1 and decode(agent_team_name,v_before,1,0)=1;
 if v_total<>1 then raise_application_error(-20101,'Creating a conversation changed the default'); end if;
 update inv_query_setting set agent_team_name=null where id=1;
 v_reply:=inv_query_history.restore(v_thread);
 if nvl(json_value(v_reply,'$.teamId'),'-')<>'178' or nvl(json_value(v_reply,'$.team'),'-')<>'EDITOR_TEAM' then
  raise_application_error(-20101,'Conversation lost its original team');
 end if;
 begin
  inv_ai_console.share_team(v_req);
  raise_application_error(-20101,'Reviewer changed sharing');
 exception when others then if sqlcode<>-20003 then raise; end if;
 end;
 update inv_operator set active='N' where username='LOCAL_B';
 expect_count(0);
 update inv_operator set active='Y' where username='LOCAL_B';
 sys.proof_session.use_session('LOCAL_A','501');
 inv_users.set_membership(v_group,'LOCAL_B','N');
 sys.proof_session.use_session('LOCAL_B','502');
 expect_count(0);
 sys.proof_session.use_session('LOCAL_A','501');
 inv_users.set_membership(v_group,'LOCAL_B','Y');
 sys.proof_session.use_session('LOCAL_B','502');
 expect_count(1);
 sys.proof_session.use_session('LOCAL_A','501');
 v_version:=snapshot;
 v_req:=json_object('team' value 'EDITOR_TEAM','groupId' value to_char(v_other),'version' value v_version);
 inv_ai_console.share_team(v_req);
 sys.proof_session.use_session('LOCAL_B','502');
 expect_count(0);
 sys.proof_session.use_session('LOCAL_A','501');
 v_version:=snapshot;
 v_req:=json_object('team' value 'EDITOR_TEAM','groupId' value null,'version' value v_version);
 inv_ai_console.share_team(v_req);
 select count(*) into v_total from inv_mcp_team_group where agent_team_id=178 or grant_id=v_grant;
 if v_total<>0 then raise_application_error(-20101,'Sharing was not revoked'); end if;
 sys.proof_session.use_session('LOCAL_B','502');
 expect_count(0);
 v_reply:=inv_query_history.ask('Question after revocation',v_thread);
 if nvl(json_value(v_reply,'$.status'),'-')<>'team_unavailable' then
  raise_application_error(-20101,'A different team could read a revoked conversation');
 end if;
 begin
  v_thread:=inv_query_history.create_thread('Denied','EDITOR_TEAM');
  raise_application_error(-20101,'An unshared team could be selected');
 exception when no_data_found then null;
 end;
 select count(*) into v_total from inv_query_setting where id=1 and agent_team_name is null;
 if v_total<>1 then raise_application_error(-20101,'Sharing changed chat selection'); end if;
 dbms_output.put_line('PASS: group team sharing, membership, transfer, stale save, reviewer denial and revocation');
 rollback;
end;
/
