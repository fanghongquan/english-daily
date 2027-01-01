import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class FrontendAuthContractTest(unittest.TestCase):
    """前端用本机口令（云账号密码）解锁 + 云数据库；不再走 WorkBuddy OAuth。"""

    def test_template_uses_password_unlock_and_cloud_database(self):
        template = (ROOT / "template.html").read_text(encoding="utf-8")
        for marker in (
            'id="login-btn"',
            "输入口令解锁",
            'id="login-pass"',
            "signInWithPassword",
            "UNLOCK_ACCOUNT",
            "cloud.auth.getSession",
            "WorkBuddyCloud.createWorkBuddyCloud",
            "endpoint: CLOUD_CONFIG.endpoint",
            "oauthRelayBaseUrl: CLOUD_CONFIG.oauthRelayBaseUrl",
            "publishableKey: CLOUD_CONFIG.publishableKey",
            "cloud.database.from('feedback_events').upsert",
            "cloud.database.from('maimemo_queue').upsert",
        ):
            self.assertIn(marker, template)

    def test_no_oauth_redirect_flow_left(self):
        template = (ROOT / "template.html").read_text(encoding="utf-8")
        for marker in (
            "signInWithOAuth",
            "handleWorkBuddyCallback",
            "location.assign(data.url)",
            "redirectTo:back.toString()",
        ):
            self.assertNotIn(marker, template)

    def test_unlock_restores_session_on_load(self):
        template = (ROOT / "template.html").read_text(encoding="utf-8")
        self.assertIn("async function restoreAuth()", template)
        self.assertIn("if(session) scheduleLearningFeedbackSync()", template)
        self.assertGreater(template.index("restoreAuth();"),
                           template.index("async function restoreAuth()"))

    def test_no_legacy_access_key_or_hmac(self):
        template = (ROOT / "template.html").read_text(encoding="utf-8")
        for marker in (
            "APP_ACCESS_KEY", "crypto.subtle.importKey", "X-App-Signature",
            "protectedFetch", "accessKey()", "__API_ENDPOINT__",
        ):
            self.assertNotIn(marker, template)

    def test_legacy_github_pages_redirects_to_official_host(self):
        """GitHub Pages 旧地址无法调云接口（CORS 只放行官方域名），要跳回官方站。"""
        template = (ROOT / "template.html").read_text(encoding="utf-8")
        build = (ROOT / "build.py").read_text(encoding="utf-8")
        for text in (template, build):
            self.assertIn("english-daily-38353.app.workbuddy.host", text)
            self.assertIn("github", text)
            self.assertIn("location.replace(", text)

    def test_unlock_error_distinguishes_network_from_wrong_code(self):
        template = (ROOT / "template.html").read_text(encoding="utf-8")
        self.assertIn("口令不对", template)
        self.assertIn("连不上云服务", template)

    def test_offline_feedback_sync_waits_for_unlock(self):
        template = (ROOT / "template.html").read_text(encoding="utf-8")
        handler = template[
            template.index("async function syncLearningFeedback"):
            template.index("let feedbackSyncTimer")]
        self.assertIn("if(!session){", handler)
        self.assertIn("解锁后自动同步", handler)
        self.assertIn("feedbackSyncPromise=drainLearningFeedback()", handler)


if __name__ == "__main__":
    unittest.main()
