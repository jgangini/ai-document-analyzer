create or replace view inv_graph_versions as
 select distinct version_id from inv_access_files
/
create or replace view inv_graph_links as
 select document_ref,version_id from inv_access_files
/
create or replace property graph inv_document_graph
 vertex tables (
   inv_access_files key (document_ref)
     label visible_pdf properties (document_ref, generation),
   inv_graph_versions key (version_id)
     label template_version properties (version_id)
 )
 edge tables (
   inv_graph_links key (document_ref)
     source key (document_ref) references inv_access_files (document_ref)
     destination key (version_id) references inv_graph_versions (version_id)
     label extracted_with no properties
 )
/
