-- Run as INV_DATA after installing the formatter, evidence package and trigger.
-- The existing worker commits each PDF independently and retries failed jobs.
merge into inv_index_queue q using (
 select test_id from inv_index_inputs where direct_mode='segments'
) d on (q.test_id=d.test_id)
when matched then update set attempts=0,last_error=null,queued_at=systimestamp
when not matched then insert(test_id) values(d.test_id);
commit;
