begin
 -- One-time provisioning by ADMIN. Scheduler runs as INV_DATA.
 dbms_scheduler.create_job(job_name=>'INV_DATA.INV_INDEX_DOCUMENTS',job_type=>'STORED_PROCEDURE',
   job_action=>'INV_DATA.INV_DOCUMENT_EVIDENCE.DRAIN_QUEUE',
   repeat_interval=>'FREQ=MINUTELY;INTERVAL=1',enabled=>true,auto_drop=>false);
end;
/
