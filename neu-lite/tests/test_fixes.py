import io
import json
import sys
import types
import unittest
from unittest import mock

# 在未安装可选三方依赖（cryptography / pycryptodome / requests）的环境下提供最小桩，
# 以便 CI 或精简环境也能独立验证核心修复逻辑。
if "cryptography" not in sys.modules:
    try:
        import cryptography  # noqa: F401
    except ImportError:
        crypto_pkg = types.ModuleType("cryptography")
        hazmat = types.ModuleType("cryptography.hazmat")
        primitives = types.ModuleType("cryptography.hazmat.primitives")
        serialization = types.ModuleType("cryptography.hazmat.primitives.serialization")
        serialization.load_pem_public_key = lambda *a, **kw: mock.MagicMock()
        serialization.load_pem_private_key = lambda *a, **kw: mock.MagicMock()
        asymmetric = types.ModuleType("cryptography.hazmat.primitives.asymmetric")
        padding = types.ModuleType("cryptography.hazmat.primitives.asymmetric.padding")
        padding.PKCS1v15 = mock.MagicMock()
        sys.modules["cryptography"] = crypto_pkg
        sys.modules["cryptography.hazmat"] = hazmat
        sys.modules["cryptography.hazmat.primitives"] = primitives
        sys.modules["cryptography.hazmat.primitives.serialization"] = serialization
        sys.modules["cryptography.hazmat.primitives.asymmetric"] = asymmetric
        sys.modules["cryptography.hazmat.primitives.asymmetric.padding"] = padding

if "requests" not in sys.modules:
    try:
        import requests  # noqa: F401
    except ImportError:
        req = types.ModuleType("requests")

        class _DummySession:
            def __init__(self):
                self.headers = {}
                self.cookies = mock.MagicMock()

        req.Session = _DummySession
        sys.modules["requests"] = req

if "Crypto" not in sys.modules:
    try:
        import Crypto  # noqa: F401
    except ImportError:
        crypto_mod = types.ModuleType("Crypto")
        cipher_mod = types.ModuleType("Crypto.Cipher")
        aes_mod = types.ModuleType("Crypto.Cipher.AES")
        aes_mod.MODE_CFB = 3
        aes_mod.new = mock.MagicMock()
        cipher_mod.AES = aes_mod
        crypto_mod.Cipher = cipher_mod
        sys.modules["Crypto"] = crypto_mod
        sys.modules["Crypto.Cipher"] = cipher_mod
        sys.modules["Crypto.Cipher.AES"] = aes_mod

from neulite import auth as auth_mod  # noqa: E402
from neulite import ecode, exports, server, state as state_mod  # noqa: E402


class BackendFixesTest(unittest.TestCase):
    def test_auth_login_sends_password_and_preserves_sms_context(self):
        st = state_mod.State(imei="test-imei")
        captured = []

        class _FakeSession:
            def __init__(self, s):
                self.state = s
                self.s = mock.MagicMock()

            def _seed_portal_cookies(self):
                pass

            def post(self, url, payload=None, **kw):
                captured.append((url, payload))
                if len(captured) == 1:
                    return {"d": {"login_code": "3", "login_result": "tmp-tok"}}
                return {
                    "d": {
                        "login_code": "1",
                        "login_ticket": "TGT-1",
                        "name": "张三",
                        "xgh": "20230001",
                    }
                }

        sess = _FakeSession(st)
        a = auth_mod.Auth(st, sess)
        with mock.patch.object(state_mod, "save"):
            with self.assertRaises(auth_mod.NeedSms):
                a.login("20230001", "s3cr3t!", remember=True)
            self.assertEqual(captured[0][1].get("password"), "s3cr3t!")
            self.assertNotIn("password_removed", captured[0][1])

            res = a.verify_sms("123456", trust_device=False)
            self.assertEqual(res["status"], "ok")
            self.assertEqual(st.profile["username"], "20230001")
            self.assertEqual(st.remember["username"], "20230001")
            self.assertEqual(st.remember["name"], "张三")
            self.assertNotIn("password", st.remember)

    def test_state_import_bytes_strips_password(self):
        raw = json.dumps({
            "imei": "abc",
            "remember": {"username": "20230001", "password": "plain-password"},
        }).encode("utf-8")
        st = state_mod.import_bytes(raw)
        self.assertEqual(st.remember.get("username"), "20230001")
        self.assertNotIn("password", st.remember)

    def test_exports_skips_suspended_course(self):
        courses = [
            {
                "arranged": True,
                "day": 1,
                "begin_section": 1,
                "end_section": 2,
                "course": "停课课程",
                "place": "停课*",
                "teacher": "李四",
                "weeks_text": "1-8周",
            },
            {
                "arranged": True,
                "day": 2,
                "begin_section": 3,
                "end_section": 4,
                "course": "正常课程",
                "place": "何世礼201",
                "teacher": "王五",
                "weeks_text": "1-16周",
            },
        ]
        csv_text = exports.timetable_csv(courses).decode("utf-8-sig")
        self.assertNotIn("停课课程", csv_text)
        self.assertIn("正常课程", csv_text)

    def test_ecode_webvpn_base_includes_ecode_path(self):
        class _FakeResp:
            url = "https://pass.neu.edu.cn/tpass/login"

        class _FakeSession:
            def __init__(self):
                self.s = mock.MagicMock()
                self.s.get.return_value = _FakeResp()

            def raw_get(self, *a, **kw):
                return _FakeResp()

        with mock.patch.object(ecode.webvpn, "login", return_value=True), \
             mock.patch.object(ecode.webvpn, "proxy_url", return_value="https://webvpn.neu.edu.cn/https/deadbeef"), \
             mock.patch.object(ecode.webvpn, "ticket", return_value="ST-1"):
            self.assertEqual(
                ecode._base(_FakeSession()),
                "https://webvpn.neu.edu.cn/https/deadbeef/ecode",
            )

    def test_server_import_and_security_guards(self):
        handler = object.__new__(server.Handler)
        handler.headers = {"Host": "127.0.0.1:8765"}
        self.assertTrue(handler._local_request_allowed())

        handler.headers = {"Host": "evil.example.com:8765"}
        self.assertFalse(handler._local_request_allowed())

        handler.headers = {"Host": "127.0.0.1:8765", "Origin": "https://evil.example.com"}
        self.assertFalse(handler._local_request_allowed())

        handler.headers = {"Host": "127.0.0.1:8765", "Origin": "http://localhost:8765"}
        self.assertTrue(handler._local_request_allowed())

        # Content-Length 校验与上限
        handler.headers = {"Content-Length": "not-an-int"}
        with self.assertRaises(ValueError):
            handler._read_json()

        handler.headers = {"Content-Length": str(server.Handler.MAX_BODY_BYTES + 1)}
        with self.assertRaises(ValueError):
            handler._read_json()

        handler.headers = {"Content-Length": "2"}
        handler.rfile = io.BytesIO(b"{}")
        self.assertEqual(handler._read_json(), {})

        # json_bytes 已返回 bytes，可直接交给 import_bytes
        st = state_mod.import_bytes(server.json_bytes({"imei": "x"}))
        self.assertEqual(st.imei, "x")


if __name__ == "__main__":
    unittest.main()
