declare
 procedure rename_table(p_old varchar2, p_new varchar2) is
  old_exists number;
  new_exists number;
 begin
  select count(*) into old_exists from user_tables where table_name=p_old;
  if old_exists=0 then return; end if;
  select count(*) into new_exists from user_tables where table_name=p_new;
  if new_exists<>0 then
   raise_application_error(-20047,'Both legacy and canonical tables exist for '||p_new||'.');
  end if;
  execute immediate 'alter table '||dbms_assert.simple_sql_name(p_old)||' rename to '||dbms_assert.simple_sql_name(p_new);
 end;
begin
  rename_table('INV_TEMPLATE','INV_TEMPLATES');
  rename_table('INV_FIELD','INV_TEMPLATE_FIELDS');
  rename_table('INV_BATCH','INV_MONITORING');
  rename_table('INV_PDF_TEST','INV_PROCESSING');
  -- The retired route editor exposed the complete catalog to the parsing schema.
  for legacy in (select view_name from user_views where view_name in ('INV_V_ROUTES','INV_V_TARGETS')) loop
   execute immediate 'drop view '||dbms_assert.simple_sql_name(legacy.view_name);
  end loop;
end;
/
create table if not exists inv_operator (
 username varchar2(255) primary key, permission varchar2(10) not null check(permission in ('ADMIN','REVIEW')),
 display_name varchar2(120 char), email varchar2(254 char),
 active char(1) default 'Y' not null constraint inv_operator_active_ck check(active in ('Y','N')),
 check(username=upper(username))
)
/
declare
 n number;
begin
 select count(*) into n from user_tab_columns where table_name='INV_OPERATOR' and column_name='ACTIVE';
 if n=0 then
  execute immediate q'~alter table inv_operator add (
   active char(1) default 'Y' not null constraint inv_operator_active_ck check(active in ('Y','N')))~';
 end if;
end;
/
create table if not exists inv_groups (
 group_id number generated always as identity primary key,
 group_name varchar2(100 char) not null,
 constraint inv_group_name_ck check(trim(group_name) is not null and group_name=trim(group_name))
)
/
create unique index if not exists inv_group_name_uq on inv_groups(upper(group_name))
/
create table if not exists inv_group_members (
 group_id number references inv_groups on delete cascade not null,
 username varchar2(255) references inv_operator on delete cascade not null,
 primary key(group_id,username)
)
/
create index if not exists inv_member_user_ix on inv_group_members(username,group_id)
/
-- The system group is derived from the application role. It cannot grant
-- administrator privileges through edits to ordinary group memberships.
create or replace view inv_group_catalog as
 select 0 group_id,'Administrators' group_name,'Y' is_system from dual
 union all
 select group_id,group_name,'N' from inv_groups
/
create or replace view inv_group_roster as
 select 0 group_id,username from inv_operator where permission='ADMIN'
 union all
 select group_id,username from inv_group_members
/
create table if not exists inv_mcp_team_group (
 agent_team_id number primary key,
 group_id number references inv_groups on delete cascade,
 administrators char(1) default 'N' not null,
 grant_id raw(16) default sys_guid() unique not null,
 constraint inv_team_group_ck check((administrators='Y' and group_id is null) or
                                    (administrators='N' and group_id is not null))
)
/
create index if not exists inv_mcp_team_group_ix on inv_mcp_team_group(group_id)
/
create table if not exists inv_mcp_devices (
 device_id varchar2(32) default rawtohex(sys_guid()) primary key,
 owner_username varchar2(255) references inv_operator on delete cascade not null,
 device_name varchar2(80 char) not null,
 apex_user_id number,
 last_activity_at timestamp with time zone default systimestamp not null,
 code_hash raw(32) unique,
 token_hash raw(32) unique,
 issued_at timestamp with time zone default systimestamp not null,
 expires_at timestamp with time zone not null,
 approved_at timestamp with time zone,
 revoked_at timestamp with time zone,
 constraint inv_mcp_device_state_ck check(
   (revoked_at is null and code_hash is not null and token_hash is null and approved_at is null)
   or (revoked_at is null and code_hash is null and token_hash is not null)
   or (revoked_at is not null and code_hash is null and token_hash is null))
)
/
declare
 n number;
begin
 select count(*) into n from user_tab_columns where table_name='INV_MCP_DEVICES' and column_name='APEX_USER_ID';
 if n=0 then
  execute immediate 'alter table inv_mcp_devices add (apex_user_id number,last_activity_at timestamp with time zone default systimestamp not null)';
 end if;
end;
/
create index if not exists inv_mcp_owner_ix on inv_mcp_devices(owner_username,issued_at)
/
comment on table inv_mcp_devices is 'One device per operator pairing. A claim consumes the code. Only owner-approved, unexpired, unrevoked tokens for active operators are usable.'
/
comment on column inv_mcp_devices.expires_at is 'Deadline for both claim and approval, then expiry of the approved device credential.'
/
create table if not exists inv_query_setting (
 id number primary key check(id=1),
 enabled char(1) default 'N' not null check(enabled in ('Y','N')),
 instructions varchar2(2000 char),
 agent_team_name varchar2(128),
 model_id varchar2(30) default 'xai.grok-4.7' not null constraint inv_query_setting_model_ck
  check(model_id in ('xai.grok-4.7','xai.grok-4.3')),
 max_question_chars number default 500 not null constraint inv_query_setting_max_chars_ck
  check(max_question_chars=trunc(max_question_chars) and max_question_chars between 1 and 1000),
 updated_at timestamp with time zone default systimestamp not null
)
/
declare
 n number;
begin
 select count(*) into n from user_tab_columns where table_name='INV_QUERY_SETTING' and column_name='AGENT_TEAM_NAME';
 if n=0 then
  execute immediate 'alter table inv_query_setting add (agent_team_name varchar2(128))';
 end if;
end;
/
declare
 n number;
begin
 select count(*) into n from user_tab_columns where table_name='INV_QUERY_SETTING' and column_name='MAX_QUESTION_CHARS';
 if n=0 then
  execute immediate 'alter table inv_query_setting add (
   max_question_chars number default 500 not null constraint inv_query_setting_max_chars_ck
    check(max_question_chars=trunc(max_question_chars) and max_question_chars between 1 and 1000))';
 end if;
end;
/
declare
 n number;
begin
 select count(*) into n from user_tab_columns where table_name='INV_QUERY_SETTING' and column_name='MODEL_ID';
 if n=0 then
  execute immediate q'~alter table inv_query_setting add (
   model_id varchar2(30) default 'xai.grok-4.7' not null constraint inv_query_setting_model_ck
    check(model_id in ('xai.grok-4.7','xai.grok-4.3')))~';
 end if;
end;
/
create table if not exists inv_query_thread (
 thread_id varchar2(32) primary key,
 owner_username varchar2(255) not null references inv_operator on delete cascade,
 permission varchar2(10) not null check(permission in ('ADMIN','REVIEW')),
 title varchar2(20 char) not null,
 updated_at timestamp with time zone default systimestamp not null
)
/
create index if not exists inv_query_thread_owner_ix on inv_query_thread(owner_username,permission,updated_at)
/
create table if not exists inv_query_turn (
 turn_seq number generated always as identity primary key,
 turn_id varchar2(32) not null unique,
 thread_id varchar2(32) not null references inv_query_thread on delete cascade,
 question varchar2(1000 char) not null,
 answer clob not null check(answer is json strict with unique keys)
)
/
create index if not exists inv_query_turn_thread_ix on inv_query_turn(thread_id,turn_seq)
/
create table if not exists inv_dashboard (
 dashboard_id number generated always as identity primary key,
 owner_username varchar2(255) not null references inv_operator on delete cascade,
 name varchar2(100 char) not null,
 created_at timestamp with time zone default systimestamp not null,
 updated_at timestamp with time zone default systimestamp not null
)
/
create unique index if not exists inv_dashboard_owner_name_uq on inv_dashboard(owner_username,upper(trim(name)))
/
create table if not exists inv_dashboard_tile (
 tile_id number generated always as identity primary key,
 dashboard_id number not null references inv_dashboard on delete cascade,
 title varchar2(100 char) not null,
 presentation varchar2(5) not null check(presentation in ('bar','pie','table','total')),
 captured_permission varchar2(10) not null check(captured_permission in ('ADMIN','REVIEW')),
 filters varchar2(500 char) not null check(filters is json strict with unique keys),
 display_order number check(display_order>0 and display_order=trunc(display_order)),
 column_span number default 1 not null check(column_span in (1,2)),
 row_span number default 1 not null check(row_span in (1,2)),
 grid_column number,
 grid_row number,
 created_at timestamp with time zone default systimestamp not null,
 constraint inv_dashboard_tile_grid_ck check(
  (grid_column is null and grid_row is null) or
  (grid_column is not null and grid_row is not null and
   grid_column between 1 and 3 and grid_column=trunc(grid_column) and
   grid_row between 1 and 40 and grid_row=trunc(grid_row)))
)
/
declare
 n number;
begin
 select count(*) into n from user_tab_columns where table_name='INV_DASHBOARD_TILE' and column_name='DISPLAY_ORDER';
 if n=0 then
  execute immediate 'alter table inv_dashboard_tile add (
   display_order number check(display_order>0 and display_order=trunc(display_order)),
   column_span number default 1 not null check(column_span in (1,2)),
   row_span number default 1 not null check(row_span in (1,2)))';
 end if;
end;
/
declare
 n number;
begin
 select count(*) into n from user_tab_columns where table_name='INV_DASHBOARD_TILE' and column_name='GRID_COLUMN';
 if n=0 then
  execute immediate 'alter table inv_dashboard_tile add (grid_column number,grid_row number)';
 end if;
 select count(*) into n from user_constraints where constraint_name='INV_DASHBOARD_TILE_GRID_CK' and table_name='INV_DASHBOARD_TILE';
 if n=0 then
  execute immediate 'alter table inv_dashboard_tile add constraint inv_dashboard_tile_grid_ck check(
   (grid_column is null and grid_row is null) or
   (grid_column is not null and grid_row is not null and
    grid_column between 1 and 3 and grid_column=trunc(grid_column) and
    grid_row between 1 and 40 and grid_row=trunc(grid_row)))';
 end if;
end;
/
create index if not exists inv_dashboard_tile_order_ix on inv_dashboard_tile(dashboard_id,tile_id)
/
create table if not exists inv_dashboard_tile_snapshot (
 tile_id number primary key references inv_dashboard_tile on delete cascade,
 permission varchar2(10) not null check(permission in ('ADMIN','REVIEW')),
 result_rows clob not null check(result_rows is json strict with unique keys),
 query_sql varchar2(2000 char),
 refreshed_at timestamp with time zone default systimestamp not null
)
/
declare
 v_nullable varchar2(1);
begin
 select nullable into v_nullable from user_tab_columns
  where table_name='INV_DASHBOARD_TILE_SNAPSHOT' and column_name='QUERY_SQL';
 if v_nullable='N' then
  execute immediate 'alter table inv_dashboard_tile_snapshot modify (query_sql null)';
 end if;
end;
/
create table if not exists inv_settings (
 id number primary key check(id=1), invoke_url varchar2(2048), source_prefix varchar2(512) not null,
 object_base_url varchar2(2048), deployment_compartment_id varchar2(255),
 vision_model_inventory clob check(vision_model_inventory is json strict),
 templates_seeded number(1) default 0 not null check(templates_seeded in (0,1)),
 category_templates_seeded number(1) default 0 not null check(category_templates_seeded in (0,1))
)
/
create table if not exists inv_extraction_setting (
 setting_key varchar2(24) primary key,
 setting_value varchar2(1000 char) not null,
 constraint inv_extraction_setting_key_ck check(setting_key in ('vision_model','vision_prompt'))
)
/
declare
 v_unsupported number;
begin
 -- Never turn a previously disabled preference into consent to send page images.
 select count(*) into v_unsupported from inv_extraction_setting
  where setting_key not in ('vision_model','vision_prompt');
 if v_unsupported>0 then
  raise_application_error(-20029,'Review extraction settings before installing. Keep only an authorized model and optional prompt.');
 end if;
end;
/
create table if not exists inv_templates (
 version_id number generated always as identity primary key,
 name varchar2(100) not null, version_no number not null, definition clob not null check(definition is json strict with unique keys),
 created_at timestamp with time zone default systimestamp not null,
 constraint inv_template_version unique(name,version_no)
)
/
create table if not exists inv_template_fields (
 version_id number references inv_templates not null, field_key varchar2(64) not null,
 label varchar2(200) not null, data_type varchar2(12) not null check(data_type in ('string','date','currency')),
 required_flag number(1) not null check(required_flag in (0,1)),
 primary key(version_id,field_key)
)
/
create table if not exists inv_target (
 target_key varchar2(64) primary key, title varchar2(200) not null
)
/
create table if not exists inv_route (
 prefix varchar2(512) primary key, version_id number references inv_templates not null,
 target_key varchar2(64) references inv_target not null
)
/
create table if not exists inv_monitoring (
 batch_id number generated always as identity primary key, object_key varchar2(1024 byte) not null,
 etag varchar2(128) not null, source_version varchar2(256), route_prefix varchar2(512) not null,
 target_key varchar2(64) references inv_target not null, version_id number references inv_templates not null,
 generation number default 1 not null, expected_docs number, error_code varchar2(80),
 state varchar2(12) default 'RUNNING' not null check(state in ('RUNNING','DONE','REVIEW','ERROR')),
 created_at timestamp with time zone default systimestamp not null,
 docvlm_prompt varchar2(1000 char),
 history_hidden_at timestamp with time zone, history_hidden_by varchar2(255),
 unique(batch_id,version_id)
)
/
create unique index if not exists inv_batch_revision_uq on inv_monitoring
 (object_key,case when source_version is not null then 'v:'||source_version else 'e:'||etag end)
/
create table if not exists inv_document (
 document_id number generated always as identity primary key, batch_id number not null, version_id number not null,
 member_name varchar2(1024 byte) not null, unique(batch_id,member_name), unique(document_id,version_id),
 foreign key(batch_id,version_id) references inv_monitoring(batch_id,version_id)
)
/
create table if not exists inv_run (
 run_id number generated always as identity primary key, document_id number not null, version_id number not null,
 generation number not null, extractor_version varchar2(80) not null,
 created_at timestamp with time zone default systimestamp not null, error_code varchar2(80),
 unique(document_id,generation), unique(run_id,version_id),
 foreign key(document_id,version_id) references inv_document(document_id,version_id)
)
/
create table if not exists inv_result (
 result_id number generated always as identity primary key, run_id number not null, version_id number not null,
 field_key varchar2(64) not null, status varchar2(12) not null check(status in ('found','absent','ambiguous','invalid')),
 original_text varchar2(2000 char), normalized_text varchar2(2000 char), amount number, currency_code varchar2(3),
 page_no number, method varchar2(8) constraint inv_result_source_method check(method in ('native','ocr','genai')), evidence varchar2(250 char),
 unique(run_id,field_key), foreign key(run_id,version_id) references inv_run(run_id,version_id),
 foreign key(version_id,field_key) references inv_template_fields(version_id,field_key)
)
/
declare
 n number;
begin
 select count(*) into n from user_constraints where table_name='INV_RESULT' and constraint_name='INV_RESULT_SOURCE_METHOD';
 if n=0 then
  execute immediate q'~alter table inv_result add constraint inv_result_source_method check(method in ('native','ocr','genai'))~';
 end if;
 for old in (select constraint_name from user_constraints
    where table_name='INV_RESULT' and constraint_type='C'
      and constraint_name<>'INV_RESULT_SOURCE_METHOD' and upper(search_condition_vc) like '%METHOD IN%') loop
  execute immediate 'alter table inv_result drop constraint '||dbms_assert.simple_sql_name(old.constraint_name);
 end loop;
end;
/
create table if not exists inv_review (
 review_id number generated always as identity primary key, result_id number references inv_result not null,
 approved_value varchar2(2000 char) not null, reason varchar2(500 char) not null, actor varchar2(255) not null,
 created_at timestamp with time zone default systimestamp not null
)
/
create index if not exists inv_batch_state_ix on inv_monitoring(state,created_at)
/
create index if not exists inv_review_result_ix on inv_review(result_id,review_id)
/
declare
 n number;
begin
 select count(*) into n from user_tab_columns where table_name='INV_SETTINGS' and column_name='OBJECT_BASE_URL';
 if n=0 then execute immediate 'alter table inv_settings add object_base_url varchar2(2048)'; end if;
 select count(*) into n from user_tab_columns where table_name='INV_SETTINGS' and column_name='DEPLOYMENT_COMPARTMENT_ID';
 if n=0 then execute immediate 'alter table inv_settings add deployment_compartment_id varchar2(255)'; end if;
 select count(*) into n from user_tab_columns where table_name='INV_SETTINGS' and column_name='VISION_MODEL_INVENTORY';
 if n=0 then execute immediate 'alter table inv_settings add vision_model_inventory clob check(vision_model_inventory is json strict)'; end if;
 select count(*) into n from user_tab_columns where table_name='INV_SETTINGS' and column_name='TEMPLATES_SEEDED';
 if n=0 then execute immediate 'alter table inv_settings add templates_seeded number(1) default 0 not null check(templates_seeded in (0,1))'; end if;
 select count(*) into n from user_tab_columns where table_name='INV_SETTINGS' and column_name='CATEGORY_TEMPLATES_SEEDED';
 if n=0 then execute immediate 'alter table inv_settings add category_templates_seeded number(1) default 0 not null check(category_templates_seeded in (0,1))'; end if;
end;
/
create table if not exists inv_doc_checkpoint (
 document_id number references inv_document not null, generation number not null,
 started_at timestamp with time zone default systimestamp not null, finished_at timestamp with time zone,
 primary key(document_id,generation)
)
/
create table if not exists inv_processing (
 test_id varchar2(32) primary key, actor varchar2(255) not null,
 version_id number references inv_templates not null, filename varchar2(255 char) not null,
 file_data blob, result_json clob check(result_json is json strict), claim_id varchar2(32),
 object_key varchar2(1024 byte), object_etag varchar2(128), object_version varchar2(256),
 state varchar2(10) default 'QUEUED' not null check(state in ('QUEUED','RUNNING','DONE','ERROR')),
 stage varchar2(20) default 'QUEUED' not null, error_code varchar2(80),
 created_at timestamp with time zone default systimestamp not null, updated_at timestamp with time zone default systimestamp not null,
 docvlm_prompt varchar2(1000 char),
 history_hidden_at timestamp with time zone, history_hidden_by varchar2(255)
)
/
declare
 n number;
begin
 select count(*) into n from user_tab_columns where table_name='INV_PROCESSING' and column_name='OBJECT_KEY';
 if n=0 then execute immediate 'alter table inv_processing add (object_key varchar2(1024 byte),object_etag varchar2(128),object_version varchar2(256))'; end if;
end;
/
create unique index if not exists inv_pdf_test_object_uq on inv_processing(object_key)
/
create index if not exists inv_test_actor_ix on inv_processing(actor,created_at)
/
create table if not exists inv_direct_metadata (
 test_id varchar2(32) primary key references inv_processing(test_id) on delete cascade,
 filename varchar2(255 char) not null,
 object_key varchar2(1024 byte) not null unique,
 content_sha256 raw(32) not null,
 payload json not null,
 leaves json not null
)
/
comment on table inv_direct_metadata is 'Optional immutable UTF-8 sidecar. Actor, template and access come from its direct PDF. SHA-256 covers original bytes in Object Storage.'
/
comment on column inv_direct_metadata.leaves is 'Derived scalar projection for static JSON_TABLE. Each entry retains indexed path, wildcard path, type and value.'
/
create table if not exists inv_direct_review (
 test_id varchar2(32) references inv_processing on delete cascade not null,
 field_key varchar2(64) not null,
 decision varchar2(8) not null check(decision in ('APPROVE','CORRECT')),
 approved_value varchar2(2000 char) not null, reason varchar2(500 char), actor varchar2(255) not null,
 created_at timestamp with time zone default systimestamp not null,
 primary key(test_id,field_key), check(decision='APPROVE' or reason is not null)
)
/
declare
 n number;
begin
 select count(*) into n from user_tab_columns where table_name='INV_MONITORING' and column_name='HISTORY_HIDDEN_AT';
 if n=0 then
  execute immediate 'alter table inv_monitoring add (history_hidden_at timestamp with time zone,history_hidden_by varchar2(255))';
 end if;
 select count(*) into n from user_tab_columns where table_name='INV_PROCESSING' and column_name='HISTORY_HIDDEN_AT';
 if n=0 then
  execute immediate 'alter table inv_processing add (history_hidden_at timestamp with time zone,history_hidden_by varchar2(255))';
 end if;
 select count(*) into n from user_tab_columns where table_name='INV_MONITORING' and column_name='DOCVLM_PROMPT';
 if n=0 then execute immediate 'alter table inv_monitoring add docvlm_prompt varchar2(1000 char)'; end if;
 select count(*) into n from user_tab_columns where table_name='INV_PROCESSING' and column_name='DOCVLM_PROMPT';
 if n=0 then execute immediate 'alter table inv_processing add docvlm_prompt varchar2(1000 char)'; end if;
end;
/
create table if not exists inv_test_page (
 test_id varchar2(32) references inv_processing on delete cascade not null,
 page_no number not null constraint inv_page_positive check(page_no>=1 and page_no=trunc(page_no)),
 width_px number not null check(width_px between 1 and 1280), height_px number not null check(height_px between 1 and 1280),
 picture blob not null,
 ocr_total number, ocr_shown number default 0 not null, ocr_lines clob check(ocr_lines is json strict),
 text_method varchar2(6) check(text_method in ('native','ocr')),
 primary key(test_id,page_no)
)
/
-- Document checkpoints. Page rows are the authoritative record of completed work.
declare
 n number;
begin
 for r in (select constraint_name from user_constraints where table_name='INV_TEST_PAGE'
           and constraint_type='C' and lower(search_condition_vc)='page_no between 1 and 64') loop
  execute immediate 'alter table inv_test_page drop constraint '||dbms_assert.enquote_name(r.constraint_name);
 end loop;
 select count(*) into n from user_constraints where table_name='INV_TEST_PAGE' and constraint_name='INV_PAGE_POSITIVE';
 if n=0 then execute immediate 'alter table inv_test_page add constraint inv_page_positive check(page_no>=1 and page_no=trunc(page_no))'; end if;
 select count(*) into n from user_tab_columns where table_name='INV_PROCESSING' and column_name='PAGES_TOTAL';
 if n=0 then execute immediate 'alter table inv_processing add (
   pages_total number check(pages_total>=1 and pages_total=trunc(pages_total)),
   review_cache clob check(review_cache is json strict))'; end if;
 select count(*) into n from user_tab_columns where table_name='INV_TEST_PAGE' and column_name='CORRECTED_LINES';
 if n=0 then execute immediate 'alter table inv_test_page add (
   corrected_lines number default 0 not null check(corrected_lines>=0),
   pending_lines number default 0 not null check(pending_lines>=0))'; end if;
end;
/
declare
 n number;
begin
 select count(*) into n from user_tab_columns where table_name='INV_TEST_PAGE' and column_name='OCR_LINES';
 if n=0 then execute immediate 'alter table inv_test_page add (ocr_total number,ocr_shown number default 0 not null,ocr_lines clob check(ocr_lines is json strict))'; end if;
 select count(*) into n from user_tab_columns where table_name='INV_TEST_PAGE' and column_name='TEXT_METHOD';
 if n=0 then execute immediate q'~alter table inv_test_page add (text_method varchar2(6) check(text_method in ('native','ocr')))~'; end if;
end;
/
declare
 procedure add_column(p_table varchar2,p_name varchar2,p_definition varchar2) is
  n number;
 begin
  select count(*) into n from user_tab_columns where table_name=p_table and column_name=p_name;
  if n=0 then execute immediate 'alter table '||p_table||' add ('||p_name||' '||p_definition||')'; end if;
 end;
begin
 add_column('INV_MONITORING','OWNER_USERNAME','varchar2(255) references inv_operator');
 add_column('INV_MONITORING','OWNER_ASSIGNED_BY','varchar2(255) references inv_operator');
 add_column('INV_MONITORING','OWNER_ASSIGNED_AT','timestamp with time zone');
 -- Historical results lack evidence of an access check. Preserve them outside the current epoch.
 add_column('INV_OPERATOR','ACCESS_EPOCH','number default 1 not null');
 add_column('INV_OPERATOR','DISPLAY_NAME','varchar2(120 char)');
 add_column('INV_OPERATOR','EMAIL','varchar2(254 char)');
 add_column('INV_QUERY_THREAD','ACCESS_EPOCH','number default 0 not null');
 add_column('INV_QUERY_THREAD','AGENT_TEAM_ID','number');
 add_column('INV_QUERY_THREAD','AGENT_TEAM_NAME','varchar2(128)');
 add_column('INV_DASHBOARD_TILE_SNAPSHOT','ACCESS_EPOCH','number default 0 not null');
end;
/
create index if not exists inv_batch_owner_ix on inv_monitoring(owner_username,created_at)
/
create table if not exists inv_batch_upload (
 object_key varchar2(1024 byte) primary key,
 content_sha256 raw(32) not null,
 owner_username varchar2(255) not null references inv_operator,
 created_at timestamp with time zone default systimestamp not null
)
/
create table if not exists inv_read_grant (
 grant_id number generated always as identity primary key,
 username varchar2(255) references inv_operator,
 group_id number references inv_groups,
 test_id varchar2(32) references inv_processing on delete cascade,
 document_id number references inv_document on delete cascade,
 batch_id number references inv_monitoring on delete cascade,
 version_id number references inv_templates,
 folder varchar2(512),
 granted_by varchar2(255) not null references inv_operator,
 granted_at timestamp with time zone default systimestamp not null,
 constraint inv_reader_ck check(nvl2(username,1,0)+nvl2(group_id,1,0)=1),
 constraint inv_read_scope_ck check(nvl2(test_id,1,0)+nvl2(document_id,1,0)+nvl2(batch_id,1,0)
   +nvl2(version_id,1,0)+nvl2(folder,1,0)=1),
 constraint inv_read_folder_ck check(substr(folder,-1)='/'),
 constraint inv_read_grant_uq unique(username,group_id,test_id,document_id,batch_id,version_id,folder)
)
/
declare
 n number;
begin
 -- The virtual Administrators group has no INV_GROUPS row. It can receive a single PDF only.
 select count(*) into n from user_constraints where table_name='INV_READ_GRANT' and constraint_name='INV_READER_TARGET_CK';
 if n=0 then
  execute immediate 'alter table inv_read_grant add (
   system_group_id number invisible,
   constraint inv_reader_target_ck check(
    nvl2(username,1,0)+nvl2(group_id,1,0)+nvl2(system_group_id,1,0)=1 and
    (system_group_id is null or (system_group_id=0 and (test_id is not null or document_id is not null)))))';
 end if;
 -- Keep the old check in force until the replacement is validated.
 select count(*) into n from user_constraints where table_name='INV_READ_GRANT' and constraint_name='INV_READER_CK';
 if n=1 then execute immediate 'alter table inv_read_grant drop constraint inv_reader_ck'; end if;
end;
/
declare
 -- Preserve the inputs used by existing work when its template is edited in place.
 procedure ensure_column(tbl varchar2, col varchar2, ddl varchar2) is
  n number;
 begin
  select count(*) into n from user_tab_cols where table_name=tbl and column_name=col;
  if n=0 then execute immediate 'alter table '||tbl||' add ('||col||' '||ddl||')'; end if;
 end;
begin
 ensure_column('INV_PROCESSING','TEMPLATE_INPUT','clob invisible');
 ensure_column('INV_MONITORING','TEMPLATE_INPUT','clob invisible');
 ensure_column('INV_TEMPLATE_FIELDS','RETIRED','number(1) invisible default 0 not null');
 ensure_column('INV_READ_GRANT','TEMPLATE_UNTIL','timestamp with time zone invisible');
end;
/
create or replace view inv_current_fields as
 select version_id,field_key,label,data_type,required_flag from inv_template_fields where retired=0
/
create or replace view inv_execution_fields as
 select p.test_id,cast(null as number) batch_id,f.field_key,f.label,f.data_type,f.required_flag
 from inv_processing p join inv_current_fields f on f.version_id=p.version_id
 where p.template_input is null
 union all
 select null,b.batch_id,f.field_key,f.label,f.data_type,f.required_flag
 from inv_monitoring b join inv_current_fields f on f.version_id=b.version_id
 where b.template_input is null
 union all
 select p.test_id,null,j.field_key,j.label,j.data_type,case when j.applicability='required' then 1 else 0 end
 from inv_processing p cross apply json_table(p.template_input,'$.fields[*]' columns(
  field_key varchar2(64) path '$.key',label varchar2(200 char) path '$.label',data_type varchar2(12) path '$.type',
  applicability varchar2(20) path '$.applicability',field_source varchar2(20) path '$.field_source')) j
 where nvl(j.field_source,'extraction')<>'metadata'
 union all
 select null,b.batch_id,j.field_key,j.label,j.data_type,case when j.applicability='required' then 1 else 0 end
 from inv_monitoring b cross apply json_table(b.template_input,'$.fields[*]' columns(
  field_key varchar2(64) path '$.key',label varchar2(200 char) path '$.label',data_type varchar2(12) path '$.type',
  applicability varchar2(20) path '$.applicability',field_source varchar2(20) path '$.field_source')) j
 where nvl(j.field_source,'extraction')<>'metadata'
/
create index if not exists inv_grant_group_ix on inv_read_grant(group_id)
/
create index if not exists inv_grant_direct_ix on inv_read_grant(test_id)
/
create index if not exists inv_grant_doc_ix on inv_read_grant(document_id)
/
create index if not exists inv_grant_batch_ix on inv_read_grant(batch_id)
/
create index if not exists inv_grant_version_ix on inv_read_grant(version_id)
/
comment on table inv_read_grant is 'One read grant to a registered operator or group for a PDF, ZIP revision, template or source folder. Template access stops covering new uploads after an edit.'
/
comment on column inv_monitoring.owner_username is 'APEX uploader or explicitly assigned owner. Unassigned archives are quarantined.'
/
comment on table inv_monitoring is 'One Object Storage archive revision. Direct executions live in INV_PROCESSING. INV_AI_MONITORING combines both at execution grain.'
/
comment on column inv_monitoring.source_version is 'Object Storage version used to deduplicate deliveries. The ETag is the fallback when versioning is absent.'
/
comment on column inv_monitoring.generation is 'Latest ingestion attempt. Documents persist across attempts, while extraction runs are keyed by document and generation.'
/
comment on column inv_monitoring.history_hidden_at is 'An operator hid the execution from Monitoring. Files, results and review history are retained.'
/
comment on column inv_monitoring.docvlm_prompt is 'Custom DocVLM wording captured when this archive revision is first registered. Keeps retries consistent.'
/
comment on table inv_processing is 'One direct PDF extraction requested by a registered user. The initial template input, original locator and result are retained.'
/
comment on column inv_processing.result_json is 'The immutable direct result with evidence and metadata. Corrections are stored separately in INV_DIRECT_REVIEW.'
/
comment on column inv_processing.docvlm_prompt is 'Custom DocVLM wording captured when this direct PDF is registered. Null uses only the standard prompt.'
/
comment on table inv_templates is 'One editable template with a stable identifier. The canonical definition preserves matching rules and the export format.'
/
comment on table inv_template_fields is 'One field per template and field key. Retired keys preserve batch result references.'
/
comment on table inv_settings is 'Singleton installation configuration. Runtime URLs, Object Storage routing and cached model availability are internal.'
/
comment on table inv_operator is 'Registered application access and role by normalized APEX account name. APEX owns authentication.'
/
comment on table inv_query_setting is 'Singleton administrator preferences for the Select AI query agent.'
/
comment on table inv_query_thread is 'Saved assistant conversation scoped to a registered operator and the permission used to generate its answers.'
/
comment on table inv_query_turn is 'A saved assistant question and answer snapshot. Deleting its parent conversation removes the turn.'
/
comment on table inv_dashboard is 'A private saved dashboard owned by one registered APEX operator. Names are unique within an owner.'
/
comment on table inv_dashboard_tile is 'A saved display of validated query filters. Manual refresh evaluates them under the owner current permissions.'
/
comment on column inv_dashboard_tile.captured_permission is 'Access level of the originating answer. ADMIN tiles are hidden from reviewers.'
/
comment on column inv_dashboard_tile.filters is 'Validated query criteria, or a marker for historic field results without saved criteria. Stores no result rows, original question or executable SQL.'
/
comment on column inv_dashboard_tile.display_order is 'Relative tile order within the dashboard. Null ranks follow ordered tiles by creation identifier.'
/
comment on column inv_dashboard_tile.column_span is 'Preferred grid width in one or two columns, subject to available viewport width.'
/
comment on column inv_dashboard_tile.row_span is 'Preferred grid height in one or two rows.'
/
comment on column inv_dashboard_tile.grid_column is 'Preferred grid column on a full-width dashboard, from 1 to 3. Null with GRID_ROW means automatic placement.'
/
comment on column inv_dashboard_tile.grid_row is 'Preferred grid row, from 1 to 40. Null with GRID_COLUMN means automatic placement.'
/
comment on table inv_dashboard_tile_snapshot is 'Latest saved results for a visualization, initialized from its approved answer and replaced on successful manual refresh. Tiles created before snapshots require manual refresh.'
/
comment on column inv_dashboard_tile_snapshot.permission is 'Operator access level when the result was calculated. ADMIN snapshots are hidden from reviewers.'
/
comment on column inv_dashboard_tile_snapshot.result_rows is 'Bounded result rows. Monetary totals retain their exact decimal representation and currency.'
/
comment on column inv_dashboard_tile_snapshot.query_sql is 'Parameterized statement shown by View SQL for aggregate results. Field tables use the approved search and have no displayable SQL.'
/
comment on column inv_dashboard_tile_snapshot.refreshed_at is 'When the result was saved to this visualization by pinning or by manual refresh.'
/
comment on table inv_extraction_setting is 'Administrator-authorized document vision model and optional instructions. Executions capture their own instructions at registration.'
/
comment on table inv_target is 'Logical destination for the extraction route.'
/
comment on table inv_route is 'Active translation from an Object Storage prefix to a template and destination.'
/
comment on table inv_document is 'One PDF member per archive revision. The composite foreign key pins the archive template ID.'
/
comment on table inv_run is 'One extraction attempt per archive document and generation. References the same template as the document.'
/
comment on table inv_result is 'One extraction result per run and field. Composite foreign keys keep the run and field in the same template.'
/
comment on column inv_result.amount is 'Normalized monetary value. Aggregate only within the same currency and business field.'
/
comment on table inv_review is 'Append-only decisions for archive extraction results, with reason and operator.'
/
comment on table inv_doc_checkpoint is 'Processing start and finish for one archive document and generation.'
/
comment on table inv_direct_review is 'Current operator decision per direct PDF and field, separate from the original extraction result.'
/
comment on table inv_test_page is 'Rendered page and recognized text evidence for the direct PDF viewer.'
/

