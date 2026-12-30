import datetime as dt
import io
import sys
import types
import unittest
from unittest import mock

# 允许在未安装可选三方依赖的环境下单独运行本测试文件
if "cryptography" not in sys.modules:
    try:
        import cryptography  # noqa: F401
    except ImportError:
        for _name in (
            "cryptography",
            "cryptography.hazmat",
            "cryptography.hazmat.primitives",
            "cryptography.hazmat.primitives.serialization",
            "cryptography.hazmat.primitives.asymmetric",
            "cryptography.hazmat.primitives.asymmetric.padding",
        ):
            sys.modules[_name] = types.ModuleType(_name)
        sys.modules["cryptography.hazmat.primitives.serialization"].load_pem_public_key = lambda *a, **kw: mock.MagicMock()
        sys.modules["cryptography.hazmat.primitives.serialization"].load_pem_private_key = lambda *a, **kw: mock.MagicMock()
        sys.modules["cryptography.hazmat.primitives.asymmetric.padding"].PKCS1v15 = mock.MagicMock()
if "requests" not in sys.modules:
    try:
        import requests  # noqa: F401
    except ImportError:
        _req = types.ModuleType("requests")
        _req.Session = type("_DummySession", (), {"__init__": lambda s: (setattr(s, "headers", {}), setattr(s, "cookies", mock.MagicMock()))})
        sys.modules["requests"] = _req
if "Crypto" not in sys.modules:
    try:
        import Crypto  # noqa: F401
    except ImportError:
        for _name in ("Crypto", "Crypto.Cipher", "Crypto.Cipher.AES"):
            sys.modules[_name] = types.ModuleType(_name)
        sys.modules["Crypto.Cipher"].AES = sys.modules["Crypto.Cipher.AES"]
        sys.modules["Crypto.Cipher.AES"].MODE_CFB = 3
        sys.modules["Crypto.Cipher.AES"].new = mock.MagicMock()

from neulite import jwxt as jwxt_mod
from neulite import mock as mock_mod
from neulite import server
from neulite.jwxt import Jwxt


class _FixedDate(dt.date):
    @classmethod
    def today(cls):
        return cls(2026, 11, 2)


def _sample_course(name: str, day: int, weeks: list[int], weeks_text: str):
    return {
        "courseName": name,
        "dayOfWeek": day,
        "beginSection": 1,
        "endSection": 2,
        "beginTime": "08:30",
        "endTime": "10:10",
        "placeName": "何世礼201",
        "weeksAndTeachers": weeks_text,
        "arranged": True,
    }


class MultiTermTest(unittest.TestCase):
    def _make_jwxt(self, post_fn):
        j = object.__new__(Jwxt)
        j._term_cache = None
        j._term_at = 0.0
        j._terms_cache = None
        j._terms_at = 0.0
        j._official_term_codes = set()
        j._tt_cache = {}
        j._post = post_fn
        return j

    def test_terms_parses_official_and_synthesizes_fallback(self):
        # 1) 官方 xnxq.do 返回数组
        def post_ok(url, data=None):
            if url == jwxt_mod.CURRENT_USER:
                return {"datas": {"welcomeInfo": {
                    "xnxqdm": "2026-2027-1", "xnxqmc": "2026-2027学年秋季学期", "classWeek": 10
                }}}
            if url == jwxt_mod.TERMS:
                return {"datas": [
                    {"itemCode": "2025-2026-2", "itemName": "2025-2026学年春季学期"},
                    {"XNXQDM": "2026-2027-1", "XNXQMC": "2026-2027学年秋季学期"},
                ]}
            raise AssertionError(url)

        j = self._make_jwxt(post_ok)
        ts = j.terms()
        self.assertEqual([t["code"] for t in ts], ["2026-2027-1", "2025-2026-2"])
        self.assertTrue(ts[0]["current"])
        self.assertFalse(ts[1]["current"])

        # 2) 官方 xnxq.do 失败时自动合成相邻学期
        def post_fail(url, data=None):
            if url == jwxt_mod.CURRENT_USER:
                return {"datas": {"welcomeInfo": {
                    "xnxqdm": "2026-2027-1", "xnxqmc": "2026-2027学年秋季学期", "classWeek": 10
                }}}
            raise RuntimeError("boom")

        j2 = self._make_jwxt(post_fail)
        ts2 = j2.terms()
        codes = [t["code"] for t in ts2]
        self.assertIn("2026-2027-2", codes)
        self.assertIn("2026-2027-1", codes)
        self.assertIn("2025-2026-2", codes)
        self.assertEqual(codes, sorted(codes, reverse=True))
        self.assertTrue(next(t for t in ts2 if t["code"] == "2026-2027-1")["current"])

    def test_multi_timetables_and_non_current_week_events(self):
        def post_fn(url, data=None):
            if url == jwxt_mod.CURRENT_USER:
                return {"datas": {"welcomeInfo": {
                    "xnxqdm": "2026-2027-1", "xnxqmc": "2026-2027学年秋季学期", "classWeek": 10
                }}}
            if url == jwxt_mod.TERMS:
                return {"datas": {"rows": [
                    {"code": "2026-2027-1", "name": "2026-2027学年秋季学期"},
                    {"code": "2025-2026-2", "name": "2025-2026学年春季学期"},
                ]}}
            if url == jwxt_mod.TIMETABLE:
                term = (data or {}).get("XNXQDM")
                if term == "2026-2027-1":
                    return {"datas": {"getMyScheduleDetail": {
                        "arrangedList": [_sample_course("高等数学", 1, [10], "10周[理论]/张老师[主讲]")]
                    }}}
                if term == "2025-2026-2":
                    return {"datas": {"getMyScheduleDetail": {
                        "arrangedList": [_sample_course("数据结构", 2, [3, 4], "3-4周[理论]/王老师[主讲]")]
                    }}}
            return {"datas": {}}

        j = self._make_jwxt(post_fn)
        terms, by_term = j.multi_timetables(max_terms=6)
        self.assertEqual([t["code"] for t in terms], ["2026-2027-1", "2025-2026-2"])
        self.assertIn("2026-2027-1", by_term)
        self.assertIn("2025-2026-2", by_term)
        self.assertEqual(by_term["2025-2026-2"]["courses"][0]["course"], "数据结构")

        with mock.patch.object(jwxt_mod.dt, "date", _FixedDate):
            # 非当前学期默认落到最早有课周次（第 3 周）
            we = j.week_events(term="2025-2026-2")
            self.assertFalse(we["is_current_term"])
            self.assertEqual(we["term"], "2025-2026-2")
            self.assertEqual(we["current_term"], "2026-2027-1")
            self.assertEqual(we["week"], 3)
            self.assertEqual([e["title"] for e in we["events"]], ["数据结构"])

            # 指定第 5 周时无课
            we5 = j.week_events(term="2025-2026-2", week=5)
            self.assertEqual(we5["week"], 5)
            self.assertEqual(we5["events"], [])

    def test_mock_multi_term_and_server_export_filename(self):
        ov = mock_mod.overview()
        sched = ov["schedule"]
        self.assertEqual(len(sched["terms"]), 3)
        self.assertIn("2025-2026-2", sched["by_term"])
        self.assertIn("2026-2027-2", sched["by_term"])

        past = mock_mod.schedule(term="2025-2026-2", week=1)
        self.assertFalse(past["is_current_term"])
        self.assertEqual(past["term"], "2025-2026-2")
        self.assertEqual(past["week"], 1)
        self.assertTrue(any(e["title"] == "数据结构" for e in past["events"]))

        # 验证 server.py 按学期导出文件名
        self.assertEqual(server._safe_filename_part("2025-2026-2"), "2025-2026-2")
        self.assertEqual(server._safe_filename_part("2025/2026:2"), "2025_2026_2")

        captured = {}

        class _FakeJwxt:
            def timetable(self, term=None):
                captured["term"] = term
                return {"term": term, "term_name": "2025-2026学年春季学期", "courses": []}

        class _FakeCtx:
            demo = False
            lock = mock.MagicMock()
            lock.__enter__ = lambda s: s
            lock.__exit__ = lambda s, *a: False
            st = mock.MagicMock(profile={"name": "张三", "xgh": "20230001"})
            jwxt = _FakeJwxt()

        h = object.__new__(server.Handler)
        h.ctx = _FakeCtx()
        h.path = "/api/export/timetable.csv?term=2025-2026-2"
        h.headers = {"Host": "127.0.0.1:8765"}
        h.wfile = io.BytesIO()
        h.send_response = mock.MagicMock()
        h.send_header = mock.MagicMock()
        h.end_headers = mock.MagicMock()

        h.do_GET()
        self.assertEqual(captured["term"], "2025-2026-2")
        disp_calls = [c.args[1] for c in h.send_header.call_args_list if c.args[0] == "Content-Disposition"]
        self.assertTrue(disp_calls and "20230001-2025-2026-2.csv" in disp_calls[0])


if __name__ == "__main__":
    unittest.main()
