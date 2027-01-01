import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class WordQueueRuntimeTest(unittest.TestCase):
    """前端生词待同步队列：先落本机，失败不丢，恢复后补传。"""

    def run_scenario(self, scenario):
        html = (ROOT / "template.html").read_text(encoding="utf-8")
        section = html[
            html.index("const wordQueueKey="):
            html.index("async function doAdd")]
        prelude = r"""
const storage = new Map();
const localStorage = {
  getItem: key => storage.has(key) ? storage.get(key) : null,
  setItem: (key, value) => storage.set(key, String(value)),
  removeItem: key => storage.delete(key),
};
let session = {user:{name:'tester'}};
let upsertCalls = [];
let upsertHandler = async()=>({error:null});
let cloud = {database:{from:table=>({upsert:(payload,opts)=>{
  upsertCalls.push({table,payload,opts});
  return upsertHandler(payload,opts);
}})}};
function ensureCloud(){ return cloud; }
"""
        script = prelude + section + "\n(async()=>{" + scenario + r"""
})().catch(error=>{ console.error(error.stack||error); process.exitCode=1; });
"""
        result = subprocess.run(
            ["node", "-e", script],
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(0, result.returncode, result.stderr)

    def test_successful_sync_drains_queue(self):
        self.run_scenario(r"""
queueWord('apple');
queueWord('bee');
const ok = await syncWords();
if(ok !== true) throw new Error('sync should succeed');
if(Object.keys(readWordQueue()).length) throw new Error('queue not emptied');
if(upsertCalls.length !== 2) throw new Error('expected 2 upserts, got ' + upsertCalls.length);
for(const call of upsertCalls){
  if(call.table !== 'maimemo_queue') throw new Error('wrong table');
  if(call.payload.status !== 'pending') throw new Error('wrong status');
  if(!call.opts || call.opts.onConflict !== 'owner_id,word') throw new Error('missing onConflict');
}
""")

    def test_failed_sync_keeps_word_locally_and_reports_false(self):
        self.run_scenario(r"""
queueWord('apple');
upsertHandler = async()=>({error:{message:'upstream down'}});
const first = await syncWords();
if(first !== false) throw new Error('failed sync must return false');
if(!readWordQueue()['apple']) throw new Error('word was dropped on failure');
upsertHandler = async()=>({error:null});
const second = await syncWords();
if(second !== true) throw new Error('retry should succeed');
if(Object.keys(readWordQueue()).length) throw new Error('queue not cleared after retry');
if(upsertCalls.length !== 2) throw new Error('expected retry to call upsert again');
""")

    def test_sync_waits_for_unlock(self):
        self.run_scenario(r"""
session = null;
queueWord('apple');
const result = await syncWords();
if(result !== false) throw new Error('sync without session must return false');
if(!readWordQueue()['apple']) throw new Error('word lost while locked');
if(upsertCalls.length) throw new Error('must not touch cloud while locked');
""")

    def test_empty_queue_sync_is_noop(self):
        self.run_scenario(r"""
const result = await syncWords();
if(result !== true) throw new Error('empty queue should be a no-op success');
if(upsertCalls.length) throw new Error('empty queue must not call upsert');
""")


if __name__ == "__main__":
    unittest.main()
