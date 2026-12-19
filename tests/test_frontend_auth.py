import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class FrontendAuthContractTest(unittest.TestCase):
    """前端用 WorkBuddy 账号登录 + 云数据库，不再有访问码/HMAC。"""

    def test_template_uses_workbuddy_login_and_cloud_database(self):
        template = (ROOT / "template.html").read_text(encoding="utf-8")
        for marker in (
            'id="login-btn"',
            "使用 WorkBuddy 登录",
            "signInWithOAuth",
            "provider:'workbuddy'",
            "handleWorkBuddyCallback",
            "cloud.auth.getSession",
            "WorkBuddyCloud.createWorkBuddyCloud",
            "endpoint: CLOUD_CONFIG.endpoint",
            "oauthRelayBaseUrl: CLOUD_CONFIG.oauthRelayBaseUrl",
            "publishableKey: CLOUD_CONFIG.publishableKey",
            "cloud.database.from('feedback_events').upsert",
            "cloud.database.from('maimemo_queue').upsert",
        ):
            self.assertIn(marker, template)

    def test_callback_runs_before_route_guard_and_clears_only_oauth_params(self):
        template = (ROOT / "template.html").read_text(encoding="utf-8")
        self.assertIn("async function restoreAuth()", template)
        self.assertIn("for(const k of ['code','state','provider']) url.searchParams.delete(k)", template)
        self.assertIn("history.replaceState(null,'',`${url.pathname}${url.search}${url.hash}`)", template)
        self.assertIn("location.assign(data.url)", template)
        self.assertIn("redirectTo:back.toString()", template)
        # 保留 sharecode：回调参数回跳时不能丢当前 query
        self.assertIn("for(const k of ['code','state','provider']) back.searchParams.delete(k)", template)
        # OAuth 跳转前处理回调：restoreAuth 调用在 script 末尾
        self.assertGreater(template.index("restoreAuth();"), template.index("async function restoreAuth()"))

    def test_no_legacy_access_key_or_hmac(self):
        template = (ROOT / "template.html").read_text(encoding="utf-8")
        for marker in (
            "APP_ACCESS_KEY", "crypto.subtle.importKey", "X-App-Signature",
            "protectedFetch", "accessKey()", "__API_ENDPOINT__",
        ):
            self.assertNotIn(marker, template)

    def test_offline_feedback_sync_waits_for_login(self):
        template = (ROOT / "template.html").read_text(encoding="utf-8")
        handler = template[
            template.index("async function syncLearningFeedback"):
            template.index("let feedbackSyncTimer")]
        self.assertIn("if(!session){", handler)
        self.assertIn("登录 WorkBuddy 后自动同步", handler)
        self.assertIn("feedbackSyncPromise=drainLearningFeedback()", handler)


if __name__ == "__main__":
    unittest.main()
