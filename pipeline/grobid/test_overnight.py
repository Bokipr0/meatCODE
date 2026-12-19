import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import overnight
import batch_worker


class OvernightTests(unittest.TestCase):
    def test_uncertain_table_submission_stays_held(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            with patch.object(overnight,'RUN',root):db=overnight.tables_ledger()
            path=root/'table.txt';path.write_text('Source table values')
            doc={'source_id':'table-1','body_path':str(path),
                 'body_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
            with patch.object(overnight,'api',side_effect=TimeoutError):
                with self.assertRaises(TimeoutError):overnight.table_submit(db,doc)
            self.assertEqual(db.execute('SELECT status FROM documents').fetchone()[0],'submission_unknown')
            db.close()

    def test_changed_prepared_document_is_not_submitted(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            with patch.object(overnight,'RUN',root):db=overnight.tables_ledger()
            p=root/'table.txt';p.write_text('Changed source')
            with patch.object(overnight,'api') as call:
                with self.assertRaises(ValueError):overnight.table_submit(db,
                    {'source_id':'x','body_path':str(p),'body_sha256':'incorrect'})
                call.assert_not_called()
            db.close()

    def test_explicit_retry_is_limited_and_keeps_original_track(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);storage=root/'LightRAG/rag_storage';storage.mkdir(parents=True)
            (storage/'kv_store_doc_status.json').write_text(json.dumps({'doc':{'status':'failed','track_id':'original-track'}}))
            papers=batch_worker.connect_ledger(root/'papers.sqlite')
            batch_worker.record(papers,'hash',root/'paper.pdf','failed',track_id='original-track')
            with patch.object(overnight,'RUN',root),patch.object(Path,'home',return_value=root), \
                 patch.object(overnight.worker,'check_runtime_reasoning'),patch.object(overnight,'api',return_value={}) as call:
                tables=overnight.tables_ledger()
                self.assertTrue(overnight.recover_failed(papers,tables))
                with self.assertRaises(RuntimeError):overnight.recover_failed(papers,tables)
                self.assertEqual(sum(x.args[:2]==('POST','/documents/reprocess_failed') for x in call.call_args_list),1)
                tables.close()
            papers.close()


if __name__=='__main__':unittest.main()
