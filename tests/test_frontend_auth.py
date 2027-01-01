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
            'id="login-ok"',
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

    def test_cloud_sdk_is_deferred_and_version_pinned(self):
        """正文渲染不依赖云端：SDK 必须 defer，且锁定版本避免上游漂移。"""
        template = (ROOT / "template.html").read_text(encoding="utf-8")
        self.assertIn('<script defer src="https://cdn.jsdelivr.net/npm/@tencent-ai/workbuddy-cloud-sdk@0.1.4/', template)
        self.assertIn("workbuddy-analytics@0.1.4/", template)
        self.assertNotIn("workbuddy-cloud-sdk@dev", template)
        self.assertNotIn("workbuddy-analytics@latest", template)
        # 云端客户端不能在建页时同步构造，只在 DOMContentLoaded / 首次使用时建
        self.assertIn("function ensureCloud()", template)
        self.assertIn("function bootCloud()", template)
        self.assertIn("DOMContentLoaded", template)

    def test_head_has_share_metadata_and_icon(self):
        template = (ROOT / "template.html").read_text(encoding="utf-8")
        build = (ROOT / "build.py").read_text(encoding="utf-8")
        for marker in ('name="description" content="__DESC__"',
                       'property="og:title"', 'property="og:description"',
                       'rel="icon"'):
            self.assertIn(marker, template)
        self.assertIn('.replace("__DESC__"', build)
        self.assertIn('rel="icon"', build)
        self.assertIn('id="q"', build)
        self.assertIn('class="month"', build)

    def test_scroll_progress_writes_are_throttled(self):
        """滚动每帧都写 localStorage 会掉帧；只在进度变化 ≥1% 或读完时落盘。"""
        template = (ROOT / "template.html").read_text(encoding="utf-8")
        body = template[
            template.index("function updateReadingProgress()"):
            template.index("let progressFrame=0")]
        self.assertIn("Math.abs(ratio-Number(progressState.ratio||0))>=.01", body)
        self.assertEqual(1, body.count("saveProgress("))
        self.assertIn('id="toast" role="status" aria-live="polite"', template)


if __name__ == "__main__":
    unittest.main()
