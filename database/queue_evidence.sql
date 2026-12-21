create or replace trigger inv_data.inv_queue_evidence
 after update of state,history_hidden_at on inv_data.inv_processing for each row
begin
 if :new.history_hidden_at is not null or :new.state<>'DONE' then
  delete from inv_index_queue where test_id=:new.test_id;
  delete from inv_document_passage where test_id=:new.test_id;
  if :old.history_hidden_at is null and :new.history_hidden_at is not null then
   delete from inv_evidence_vector where test_id=:new.test_id;
   delete from inv_cohere_vector where test_id=:new.test_id;
  end if;
 elsif :old.state<>'DONE' or :old.history_hidden_at is not null then
  insert into inv_index_queue(test_id) values(:new.test_id);
 end if;
end;
/
