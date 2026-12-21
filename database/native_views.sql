-- Install in INV_DATA after document_evidence.sql and evidence_graph.sql.
create or replace view inv_ai_documents as
 select f.filename,t.name template_name,f.source,f.received_at,f.processed_at,
        case when d.state='DONE' and d.needs_review=1 then 'REVIEW' else coalesce(d.state,b.state) end state
 from inv_access_files f join inv_templates t on t.version_id=f.version_id
 left join inv_v_tests d on d.test_id=f.test_id
 left join inv_v_batches b on b.batch_id=f.batch_id
 where inv_chat_scope.readable()=1
/
comment on table inv_ai_documents is 'One row per visible PDF including batch members. Use FILENAME for names, TEMPLATE_NAME for document type, STATE for processing status.'
/
create or replace view inv_ai_properties as
 select m.filename,t.name template_name,m.processed_at,m.field_path,m.value_type,m.field_value
 from inv_ai_metadata m join inv_templates t on t.version_id=m.version_id
 where inv_chat_scope.readable()=1
/
comment on table inv_ai_properties is 'One authorized JSON attribute per document and field path. FIELD_VALUE is text.'
/
