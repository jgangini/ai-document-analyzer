-- Optional after document_graph.sql and document_evidence.sql. Use the same
-- APEX session views on both endpoints and the edge, including after revocation.
create or replace view inv_graph_evidence as
 select document_ref||':'||to_char(page_no,'TM9')||':'||to_char(fragment_no,'TM9') evidence_ref,
        document_ref,page_no,fragment_no,method
 from inv_evidence_source
/
create or replace property graph inv_evidence_graph
 vertex tables (
   inv_access_files key (document_ref)
     label visible_pdf properties (document_ref, generation),
   inv_graph_versions key (version_id)
     label template_version properties (version_id),
   inv_graph_evidence key (evidence_ref)
     label fragment properties (evidence_ref, page_no, fragment_no, method)
 )
 edge tables (
   inv_graph_links key (document_ref)
     source key (document_ref) references inv_access_files (document_ref)
     destination key (version_id) references inv_graph_versions (version_id)
     label extracted_with no properties,
   inv_graph_evidence as inv_contains key (evidence_ref)
     source key (document_ref) references inv_access_files (document_ref)
     destination key (evidence_ref) references inv_graph_evidence (evidence_ref)
     label contains_fragment no properties
 )
/
