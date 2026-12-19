import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class FeedbackQueueRuntimeTest(unittest.TestCase):
    """用 Node 跑前端反馈队列切片，mock 云数据库，验证离线队列语义不变。"""

    def run_scenario(self, scenario):
        html = (ROOT / "template.html").read_text(encoding="utf-8")
        section = html[
            html.index("const feedbackQueueKey="):
            html.index("/* ========== 渲染文章")]
        prelude = r"""
const storage = new Map();
const localStorage = {
  getItem: key => storage.has(key) ? storage.get(key) : null,
  setItem: (key, value) => storage.set(key, String(value)),
  removeItem: key => storage.delete(key),
};
const ARTICLE = {date:'2026-07-28'};
let progressState = {
  difficultyFeedback:null, completed:false, quizFirstScore:null, quizTotal:0,
  wordActionCount:0, phraseActionCount:0, learningActionKeys:[],
};
function saveProgress(patch){ progressState={...progressState,...patch}; return progressState; }
const statusNode = {textContent:''};
const document = {
  getElementById: id => statusNode,
  querySelectorAll: () => [],
};
let session = {user:{name:'tester'}};
let upsertHandler = async()=>({error:null});
const cloud = {database:{from:()=>({upsert:payload=>upsertHandler(payload)})}};
function addEventListener(){}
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

    def test_drains_prior_dates_and_does_not_create_blank_current_event(self):
        self.run_scenario(r"""
const sent=[];
upsertHandler=async payload=>{
  sent.push(payload);
  return {error:null};
};
writeFeedbackQueue({
  '2026-07-27':{article_date:'2026-07-27',difficulty:'hard',
    completed:true,quiz_first_score:2,quiz_total:4,word_action_count:8,phrase_action_count:1},
  '2026-07-28':{article_date:'2026-07-28',difficulty:'balanced',
    completed:true,quiz_first_score:3,quiz_total:4,word_action_count:6,phrase_action_count:1},
});
await syncLearningFeedback(false);
if(sent.map(item=>item.article_date).join(',')!=='2026-07-27,2026-07-28')
  throw new Error('pending dates were not drained in order');
if(Object.keys(readFeedbackQueue()).length)throw new Error('queue was not emptied');
await syncLearningFeedback(false);
if(sent.length!==2)throw new Error('empty retry synthesized a new observation');
""")

    def test_newer_same_date_payload_survives_older_in_flight_response(self):
        self.run_scenario(r"""
let releaseFirst;
const firstResponse=new Promise(resolve=>{releaseFirst=resolve;});
const sent=[];
upsertHandler=async payload=>{
  sent.push(JSON.parse(JSON.stringify(payload)));
  if(sent.length===1)return firstResponse;
  return {error:null};
};
queueLearningFeedback({article_date:'2026-07-28',difficulty:'easy',
  completed:true,quiz_first_score:4,quiz_total:4,word_action_count:2,phrase_action_count:0});
const running=syncLearningFeedback(false);
await new Promise(resolve=>setTimeout(resolve,0));
queueLearningFeedback({article_date:'2026-07-28',difficulty:'hard',
  completed:true,quiz_first_score:4,quiz_total:4,word_action_count:2,phrase_action_count:0});
releaseFirst({error:null});
await running;
if(sent.length!==2)throw new Error('newer payload was not retried');
if(sent[1].payload.difficulty!=='hard')throw new Error('newer difficulty was lost');
if(Object.keys(readFeedbackQueue()).length)throw new Error('latest payload remains queued');
""")

    def test_failed_drain_stays_pending_without_retry_loop(self):
        self.run_scenario(r"""
let scheduled=0;
global.setTimeout=(callback,delay)=>{ scheduled+=1; return scheduled; };
upsertHandler=async()=>({error:{message:'upstream down'}});
queueLearningFeedback({article_date:'2026-07-28',difficulty:'hard',
  completed:true,quiz_first_score:2,quiz_total:4,word_action_count:8,phrase_action_count:1});
const result=await syncLearningFeedback(false);
if(result!==false)throw new Error('failed sync must return false');
if(scheduled!==0)throw new Error('failed sync scheduled an automatic retry');
if(Object.keys(readFeedbackQueue()).length!==1)throw new Error('failed payload was lost');
""")

    def test_sync_waits_for_login(self):
        self.run_scenario(r"""
session=null;
queueLearningFeedback({article_date:'2026-07-28',difficulty:'hard',
  completed:true,quiz_first_score:2,quiz_total:4,word_action_count:8,phrase_action_count:1});
const result=await syncLearningFeedback(false);
if(result!==false)throw new Error('sync without login must return false');
if(Object.keys(readFeedbackQueue()).length!==1)throw new Error('offline payload was lost');
""")


if __name__ == "__main__":
    unittest.main()
