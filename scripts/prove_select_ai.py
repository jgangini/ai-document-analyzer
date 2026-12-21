from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import secrets
import subprocess

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description='Verify Select AI contracts only in the disposable invoice-select-ai-oracle container.')
parser.add_argument('--baseline-schema', type=Path, help='Install this legacy schema before upgrading.')
baseline = parser.parse_args().baseline_schema
owner = 'PROOF_' + secrets.token_hex(4).upper()
pw = 'Aa1_' + secrets.token_hex(14)
def read(path):
    return (root / path).read_text(encoding='utf-8-sig')

sql = f"""
whenever oserror exit failure
whenever sqlerror exit failure rollback
set echo off feedback off heading off verify off define off
set serveroutput on
alter session set container=FREEPDB1;
declare n number;
begin
 select count(*) into n from dba_registry where comp_id='APEX';
 if n<>0 then raise_application_error(-20000,'Use a disposable Oracle Free container without APEX'); end if;
end;
/
create user {owner} identified by {pw} default tablespace users quota unlimited on users;
grant create session, create table, create sequence, create view, create procedure, create property graph to {owner};
grant execute on sys.dbms_crypto to {owner};
create or replace package proof_session as
 procedure use_session(p_name varchar2,p_session varchar2);
end;
/
create or replace package body proof_session as
 procedure use_session(p_name varchar2,p_session varchar2) is
 begin
  dbms_session.set_context('APEX$SESSION','APP_ID','100');
  dbms_session.set_context('APEX$SESSION','APP_USER',p_name);
  dbms_session.set_context('APEX$SESSION','APP_SESSION',p_session);
 end;
end;
/
create or replace context APEX$SESSION using sys.proof_session;
grant execute on proof_session to {owner};
connect {owner}/{pw}@//localhost:1521/FREEPDB1
set define off
set serveroutput on
"""
if baseline:
    sql += baseline.read_text(encoding='utf-8-sig') + """
insert into inv_settings(id,source_prefix) values(1,'source/');
insert into inv_operator(username,permission) values('OWNER_A','ADMIN');
variable legacy_settings number
begin
 select count(*) into :legacy_settings from user_tables where table_name='INV_EXTRACTION_SETTING';
 if :legacy_settings=1 then
  execute immediate q'~insert into inv_extraction_setting(setting_key,setting_value) values('vision_model','fixture.model')~';
 end if;
end;
/
insert into inv_template(name,version_no,definition) values('Proof',1,'{}');
insert into inv_field values(1,'qa','Fixture','string',1);
insert into inv_target values('QA','QA');
insert into inv_batch(object_key,etag,route_prefix,target_key,version_id)
 values('source/qa/fixture.zip','test','source/qa/','QA',1);
create or replace view inv_v_routes as select version_id from inv_template;
create or replace view inv_v_targets as select target_key from inv_target;
insert into inv_pdf_test(test_id,actor,version_id,filename,file_data)
 values('proof','OWNER_A',1,'fixture.pdf',empty_blob());
insert into inv_test_page(test_id,page_no,width_px,height_px,picture) values('proof',1,10,10,empty_blob());
commit;
"""
schema = read('database/schema.sql')
sql += schema + schema
if baseline:
    sql += """
declare n number;
begin
 select count(*) into n from inv_processing p join inv_test_page page on page.test_id=p.test_id
 join inv_template_fields field on field.version_id=p.version_id
 join inv_operator op on op.username=p.actor
 where p.test_id='proof' and p.file_data is not null and field.field_key='qa' and op.active='Y';
 if n<>1 then raise_application_error(-20000,'Renaming tables or upgrading operators lost existing data'); end if;
 select count(*) into n from inv_extraction_setting
 where setting_key='vision_model' and setting_value='fixture.model';
 if n<>:legacy_settings then raise_application_error(-20000,'Unexpected extraction settings after migration'); end if;
 select count(*) into n from inv_direct_metadata;
 if n<>0 then raise_application_error(-20000,'Unexpected attachment on a historical PDF'); end if;
 select count(*) into n from inv_monitoring where object_key='source/qa/fixture.zip' and owner_username is null;
 if n<>1 then raise_application_error(-20000,'Unassigned archive lost or attributed'); end if;
 select count(*) into n from user_views where view_name in ('INV_V_ROUTES','INV_V_TARGETS');
 if n<>0 then raise_application_error(-20000,'Legacy route views still present'); end if;
end;
/
"""
for name in ['document_access','api','uploads','query_agent','query_history','users','mcp_devices','ai_console']:
    sql += read(f'database/{name}.sql')
sql += read('database/document_graph.sql')
# Reuse the actual session-filtered source view without installing the cloud
# provider or the ONNX-dependent vector package in Oracle Free.
evidence = read('database/document_evidence.sql')
start = evidence.index('create or replace view inv_evidence_source as')
sql += evidence[start:evidence.index('\n/\n', start) + 3]
sql += read('tests/sql/provider_doubles.sql')
sql += read('database/evidence_graph.sql')
sql += read('database/native_views.sql')
sql += read('database/native_agent.sql')
sql += """
declare n number;
begin
 select count(*) into n from user_errors where attribute='ERROR';
 for e in (select name,type,line,text from user_errors where attribute='ERROR') loop
   dbms_output.put_line(e.name||' '||e.type||' line '||e.line||' '||e.text);
 end loop;
 if n<>0 then raise_application_error(-20000,'Oracle compilation errors'); end if;
end;
/
"""
if not baseline:
    sql += read('tests/sql/native_agent.sql').replace('inv_data.inv_native_agent', 'inv_native_agent')
    sql += read('tests/sql/query_agent.sql')
    sql += read('tests/sql/query_history.sql')
    sql += read('tests/sql/mcp_devices.sql')
    sql += read('tests/sql/document_access.sql')
    sql += read('tests/sql/direct_metadata.sql')
    sql += read('tests/sql/metadata_comparison.sql')
    # Both sessions receive the same synthetic challenge without logging an issued code.
    challenge = secrets.token_hex(32).upper()
    sql += f"""
insert into inv_mcp_devices(owner_username,device_name,code_hash,expires_at)
 values('LOCAL_B','Race',standard_hash('{challenge}','SHA256'),systimestamp+interval '5' minute);
commit;
"""

def run_sql(script):
    result = subprocess.run(['docker','exec','-i','invoice-select-ai-oracle','sqlplus','-L','-s','/','as','sysdba'],
                            input=(script+'\nexit success\n').encode('utf-8'),capture_output=True,timeout=180)
    output = (result.stdout+result.stderr).decode('utf-8',errors='replace').replace(pw,'[redacted]').strip()
    if result.returncode:
        raise SystemExit(output or 'SQL*Plus failed')
    return output

print(run_sql(sql))
if not baseline:
    claim = f"""
whenever sqlerror exit failure rollback
connect {owner}/{pw}@//localhost:1521/FREEPDB1
set serveroutput on feedback off
declare
 v_token varchar2(64);
 v_fingerprint varchar2(12);
begin
 inv_mcp_gateway.claim('{challenge}',v_token,v_fingerprint);
 dbms_session.sleep(1);
 commit;
 dbms_output.put_line('CLAIMED');
exception when others then
 if sqlcode<>-20051 then raise; end if;
 dbms_output.put_line('DENIED');
end;
/
"""
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = sorted(pool.map(run_sql, [claim, claim]))
    if outcomes != ['CLAIMED','DENIED']:
        raise SystemExit(f'Expected exactly one successful claim, got {outcomes}')
    print('PASS: two concurrent Oracle sessions, one successful claim')
print('LOCAL ORACLE PASS')
