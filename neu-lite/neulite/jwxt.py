"""新教务系统（jwxt.neu.edu.cn，金智 jwapp）适配。

已实测可用的数据接口（2026-10-27，真实账号）：
  * 当前学期/教学周：/jwapp/sys/homeapp/api/home/currentUser.do
  * 课表：        POST /jwapp/sys/kbapp/api/wdkbcx/getMyScheduleDetail.do  {XNXQDM}
  * 考试安排：    POST /jwapp/sys/wdkwapp/api/wdks/queryMyExamArrangeMent.do
  * 成绩：        POST /jwapp/sys/cjzhcxapp/modules/wdcj/cxwdcj.do
  * 绩点/排名：   POST /jwapp/sys/cjzhcxapp/api/wdcj/queryPjxfjd.do
"""
from __future__ import annotations

import datetime as dt
import json
import re
import time

from . import config, state as state_mod, webvpn
from .session import ApiSession, SessionExpired

JW = config.JWXT_BASE + "/jwapp/sys"
CURRENT_USER = JW + "/homeapp/api/home/currentUser.do"
TERMS = JW + "/homeapp/api/home/kb/xnxq.do"
TIMETABLE = JW + "/kbapp/api/wdkbcx/getMyScheduleDetail.do"
EXAMS = JW + "/wdkwapp/api/wdks/queryMyExamArrangeMent.do"
GRADES = JW + "/cjzhcxapp/modules/wdcj/cxwdcj.do"
GPA_RANK = JW + "/cjzhcxapp/api/wdcj/queryPjxfjd.do"

WS_RE = re.compile(r"(\d+)\s*-\s*(\d+)\s*周|(\d+)\s*周")
TERM_CODE_RE = re.compile(r"^(\d{4})-(\d{4})-([1-3])$")
TERM_SEASON = {"1": "秋季学期", "2": "春季学期", "3": "夏季学期"}


def _term_name(code: str) -> str:
    m = TERM_CODE_RE.match(str(code or "").strip())
    if not m:
        return str(code or "")
    y1, y2, sem = m.groups()
    return f"{y1}-{y2}学年{TERM_SEASON.get(sem, '')}"


def _step_term(code: str, delta: int) -> str | None:
    m = TERM_CODE_RE.match(str(code or "").strip())
    if not m:
        return None
    y1, y2, sem = int(m.group(1)), int(m.group(2)), int(m.group(3))
    step = 1 if delta >= 0 else -1
    for _ in range(abs(delta)):
        if step > 0:
            if sem == 1:
                sem = 2
            else:
                y1 += 1
                y2 += 1
                sem = 1
        else:
            if sem == 3:
                sem = 2
            elif sem == 2:
                sem = 1
            else:
                y1 -= 1
                y2 -= 1
                sem = 2
    return f"{y1}-{y2}-{sem}"


def _synthesize_terms(current_code: str, past: int = 5, future: int = 1) -> list[str]:
    codes: list[str] = []
    for d in range(future, 0, -1):
        c = _step_term(current_code, d)
        if c:
            codes.append(c)
    if current_code:
        codes.append(current_code)
    for d in range(1, past + 1):
        c = _step_term(current_code, -d)
        if c:
            codes.append(c)
    return sorted(set(codes), reverse=True)


def _extract_term_rows(datas) -> list[dict]:
    if isinstance(datas, list):
        return [x for x in datas if isinstance(x, dict)]
    if isinstance(datas, dict):
        for key in ("rows", "xnxq", "list", "items"):
            v = datas.get(key)
            if isinstance(v, list) and all(isinstance(x, dict) for x in v):
                return v
        for v in datas.values():
            if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
                return v
    return []


def parse_weeks(text: str) -> list[int]:
    """'10-14周,16-17周[理论]/...' -> [10..14, 16, 17]"""
    out = set()
    for m in WS_RE.finditer(text or ""):
        if m.group(1):
            a, b = int(m.group(1)), int(m.group(2))
            if 0 < a <= b <= 40:
                out.update(range(a, b + 1))
        elif m.group(3):
            n = int(m.group(3))
            if 0 < n <= 40:
                out.add(n)
    return sorted(out)


def parse_teacher(text: str) -> str:
    m = re.search(r"/([^/\[\]]+)\[", text or "")
    return m.group(1).strip() if m else ""


class Jwxt:
    def __init__(self, sess: ApiSession, st):
        self.s = sess
        self.st = st
        self.base = config.JWXT_BASE
        self._sso_ok = False
        self.webvpn = False
        self.webvpn_base = ""
        self._term_cache = None
        self._term_at = 0.0
        self._terms_cache = None
        self._terms_at = 0.0
        self._official_term_codes: set[str] = set()
        self._tt_cache: dict[str, tuple[float, dict]] = {}

    def invalidate(self):
        self._term_cache = None
        self._terms_cache = None
        self._official_term_codes = set()
        self._tt_cache = {}

    # ---- 会话 ------------------------------------------------------------
    def ensure(self) -> bool:
        if self._sso_ok:
            return True
        if not self.st.ticket:
            return False
        if not self.webvpn:
            if self._direct_reachable():
                self._sso_ok = self.sso().get("status") == "ok"
                if self._sso_ok:
                    return True
            self.webvpn = True
        self._sso_ok = self._webvpn_sso()
        return self._sso_ok

    def _direct_reachable(self) -> bool:
        """校外直连 jwxt 会超时；用短超时探测，避免每次卡 15 秒。"""
        try:
            r = self.s.raw_get(config.JWXT_HOME, allow_redirects=True, timeout=5)
            return r.status_code > 0
        except Exception:
            return False

    def _webvpn_sso(self) -> bool:
        try:
            if not webvpn.login(self.s):
                return False
            path = "/jwapp/sys/homeapp/index.do"
            base = webvpn.open_service(self.s, "jwxt.neu.edu.cn", path, config.JWXT_BASE + path)
            if not base:
                return False
            self.s.raw_get(base + "/jwapp/sys/homeapp/home/index.html",
                           allow_redirects=True, timeout=25)
            self.webvpn_base = base
            self.base = base
            return True
        except Exception:
            return False

    def sso(self) -> dict:
        """用 CASTGC(=TGT) 走 CAS，建立 jwxt 会话。"""
        if not self.st.ticket:
            return {"status": "need_login", "note": "尚未登录"}
        if self.webvpn:
            return {"status": "ok", "mode": "webvpn"}
        try:
            r = self.s.raw_get(config.JWXT_HOME, allow_redirects=True)
        except Exception as e:
            return {"status": "error", "note": f"访问教务失败: {e}"}
        final = r.url or ""
        if "pass.neu.edu.cn" in final or "/tpass/login" in final:
            return {"status": "need_login", "note": "CAS 未放行（需校园网/WebVPN）", "final_url": final}
        if r.status_code >= 400:
            return {"status": "error", "note": f"HTTP {r.status_code}"}
        self._html = r.text
        self._sso_ok = True
        return {"status": "ok", "final_url": final}

    def sso_login_url(self, service: str) -> str | None:
        if not self.st.ticket:
            return None
        try:
            r = self.s.s.get(config.CAS_LOGIN, params={"service": service},
                             allow_redirects=False, timeout=15)
        except Exception:
            return None
        loc = r.headers.get("Location") or ""
        return loc if "ticket=" in loc else None

    # ---- 基础请求 --------------------------------------------------------
    def _post(self, url: str, data: dict | None = None) -> dict:
        if not self.ensure():
            raise SessionExpired("教务未登录")
        if self.webvpn:
            url = self.webvpn_base + url[len(config.JWXT_BASE):]
        r = self.s.s.post(url, data=data or {}, timeout=25,
                          headers={"X-Requested-With": "XMLHttpRequest",
                                   "Referer": self.base + "/jwapp/sys/homeapp/home/index.html"})
        text = r.text.strip()
        if not text.startswith("{"):
            raise RuntimeError(f"教务返回非 JSON（{r.status_code}）")
        obj = json.loads(text)
        if str(obj.get("code")) not in ("0", "200"):
            raise RuntimeError(f"教务错误 code={obj.get('code')} msg={obj.get('msg')}")
        return obj

    def current_term(self) -> dict:
        if self._term_cache is not None and time.time() - self._term_at < 300:
            return self._term_cache
        obj = self._post(CURRENT_USER)
        info = (obj.get("datas") or {}).get("welcomeInfo") or {}
        out = {"term": info.get("xnxqdm", ""), "term_name": info.get("xnxqmc", ""),
               "week": int(info.get("classWeek") or 0), "date": info.get("date", "")}
        self._term_cache = out
        self._term_at = time.time()
        return out

    def terms(self, extra_terms: list[str] | None = None) -> list[dict]:
        """获取可用学期列表（降序，最新在前）；失败或不足时按当前学期合成相邻学期。"""
        if not extra_terms and self._terms_cache is not None and time.time() - self._terms_at < 300:
            return list(self._terms_cache)
        cur = self.current_term()
        cur_code = str(cur.get("term") or "").strip()
        cur_name = str(cur.get("term_name") or "").strip() or _term_name(cur_code)
        found: dict[str, str] = {}
        official: set[str] = set()
        if cur_code:
            found[cur_code] = cur_name
            official.add(cur_code)
        try:
            obj = self._post(TERMS)
            for row in _extract_term_rows(obj.get("datas")):
                code = str(row.get("itemCode") or row.get("XNXQDM")
                           or row.get("DM") or row.get("code") or "").strip()
                name = str(row.get("itemName") or row.get("XNXQMC")
                           or row.get("MC") or row.get("name") or "").strip()
                if not code:
                    continue
                official.add(code)
                if name or code not in found:
                    found[code] = name or _term_name(code)
        except Exception:
            pass
        for raw in extra_terms or []:
            code = str(raw or "").strip()
            if TERM_CODE_RE.match(code) and code not in found:
                found[code] = _term_name(code)
        if len(found) <= 1 and cur_code:
            for code in _synthesize_terms(cur_code, past=5, future=1):
                found.setdefault(code, _term_name(code))
        out = [
            {"code": code, "name": found[code] or _term_name(code), "current": code == cur_code}
            for code in sorted(found.keys(), reverse=True)
        ]
        self._official_term_codes.update(official)
        if not extra_terms:
            self._terms_cache = out
            self._terms_at = time.time()
        return list(out)

    # ---- 课表 ------------------------------------------------------------
    def timetable(self, term: str | None = None, term_name: str = "") -> dict:
        info = None
        if not term:
            info = self.current_term()
            term = info["term"]
            term_name = term_name or info.get("term_name", "")
        cached = self._tt_cache.get(term)
        if cached is not None and time.time() - cached[0] < 600:
            return cached[1]
        obj = self._post(TIMETABLE, {"XNXQDM": term})
        d = (obj.get("datas") or {}).get("getMyScheduleDetail") or {}
        courses = []
        for key in ("arrangedList", "practiceList", "notArrangeList"):
            for row in d.get(key) or []:
                weeks = parse_weeks(row.get("weeksAndTeachers", ""))
                courses.append({
                    "course": row.get("courseName") or "",
                    "teacher": parse_teacher(row.get("weeksAndTeachers", "")),
                    "place": row.get("placeName") or "",
                    "day": int(row.get("dayOfWeek") or 0),
                    "begin_section": row.get("beginSection"),
                    "end_section": row.get("endSection"),
                    "begin": row.get("beginTime") or "",
                    "end": row.get("endTime") or "",
                    "weeks": weeks,
                    "weeks_text": row.get("weeksAndTeachers") or "",
                    "credit": row.get("credit") or "",
                    "color": row.get("color") or "",
                    "code": row.get("courseCode") or "",
                    "teach_class": row.get("teachClassId") or "",
                    "teach_class_name": row.get("teachClassName") or "",
                    "campus": row.get("campusName") or "",
                    "tags": row.get("tags") or "",
                    "cell_detail": " / ".join(
                        x.get("text", "") for x in (row.get("cellDetail") or []) if isinstance(x, dict) and x.get("text")
                    ),
                    "arranged": key == "arrangedList",
                    "kind": key,
                })
        name = term_name or (info or {}).get("term_name", "") or _term_name(term)
        out = {"term": term, "term_name": name, "courses": courses}
        self._tt_cache[term] = (time.time(), out)
        return out

    def multi_timetables(self, max_terms: int = 6,
                         extra_terms: list[str] | None = None) -> tuple[list[dict], dict[str, dict]]:
        """拉取当前学期及最近的其他学期课表，返回 (terms, by_term)。"""
        all_terms = self.terms(extra_terms=extra_terms)
        cur = self.current_term()
        cur_code = str(cur.get("term") or "").strip()
        by_term: dict[str, dict] = {}
        # 确保当前学期先拉，其余按降序（最新在前）
        cur_items = [t for t in all_terms if t["code"] == cur_code]
        other_items = [t for t in all_terms if t["code"] != cur_code][:max(0, max_terms - len(cur_items))]
        for t in cur_items + other_items:
            code = t["code"]
            try:
                tt = self.timetable(code, t.get("name", ""))
            except Exception:
                continue
            if code == cur_code or tt.get("courses") or code in self._official_term_codes:
                by_term[code] = tt
        visible_terms = [
            t for t in all_terms
            if t["code"] == cur_code or t["code"] in by_term or t["code"] in self._official_term_codes
        ]
        return visible_terms, by_term

    # ---- 周次（周日为一周第一天） ---------------------------------------
    @staticmethod
    def _sunday_of(d: dt.date) -> dt.date:
        return d - dt.timedelta(days=(d.weekday() + 1) % 7)

    def _term_first_sunday(self) -> tuple[dt.date, int]:
        """第 1 教学周的周日（教务周次按周日—周六计）。"""
        info = self.current_term()
        week = info.get("week") or 1
        this_sunday = self._sunday_of(dt.date.today())
        first = this_sunday - dt.timedelta(days=(week - 1) * 7)
        return first, week

    def week_events(self, start: dt.date | None = None, term: str | None = None,
                    week: int | None = None) -> dict:
        """以周日为第一天展示；支持指定学期与周次，周日属于新的一周。"""
        cur = self.current_term()
        cur_term = str(cur.get("term") or "").strip()
        cur_week = cur.get("week") or 1
        target_term = (term or cur_term).strip()
        is_current = (target_term == cur_term)
        cached_terms = getattr(self, "_terms_cache", None)
        if cached_terms is not None:
            terms_list = list(cached_terms)
        else:
            try:
                terms_list = self.terms()
            except Exception:
                terms_list = ([{"code": cur_term, "name": cur.get("term_name", "") or _term_name(cur_term),
                                "current": True}] if cur_term else [])
        matched = next((t for t in terms_list if t.get("code") == target_term), None)
        target_name = ((matched or {}).get("name")
                       or (cur.get("term_name", "") if is_current else "")
                       or _term_name(target_term))
        data = self.timetable() if (is_current and not term) else self.timetable(target_term, target_name)
        target_name = data.get("term_name") or target_name
        if is_current:
            first_sunday = self._sunday_of(dt.date.today()) - dt.timedelta(days=(cur_week - 1) * 7)
            if week is not None and int(week) > 0:
                label_week = int(week)
                anchor = first_sunday + dt.timedelta(days=(label_week - 1) * 7)
            else:
                anchor = self._sunday_of(start or dt.date.today())
                label_week = ((anchor - first_sunday).days // 7) + 1
        else:
            all_weeks = [
                w for c in data["courses"]
                if c.get("arranged")
                for w in (c.get("weeks") or [])
                if isinstance(w, int) and w > 0
            ]
            default_week = min(all_weeks) if all_weeks else 1
            label_week = int(week) if (week is not None and int(week) > 0) else default_week
            anchor = self._sunday_of(dt.date.today())
            first_sunday = anchor - dt.timedelta(days=(label_week - 1) * 7)
        days = [anchor + dt.timedelta(days=i) for i in range(7)]  # 周日..周六
        events = []
        for idx, d in enumerate(days):
            col_day = 7 if idx == 0 else idx      # 周日=7，周一=1 … 周六=6
            week_no = (self._sunday_of(d) - first_sunday).days // 7 + 1
            for c in data["courses"]:
                if not c["arranged"] or c["day"] != col_day:
                    continue
                if week_no not in c["weeks"]:
                    continue
                start_s = f"{d.isoformat()}T{c['begin'] or '00:00'}:00"
                end_s = f"{d.isoformat()}T{c['end'] or '00:00'}:00"
                events.append({
                    "title": c["course"],
                    "start": start_s,
                    "end": end_s,
                    "location": c["place"],
                    "desc": c["weeks_text"],
                    "teacher": c["teacher"],
                    "sections": f"{c['begin_section']}-{c['end_section']}" if c["begin_section"] else "",
                    "color": c["color"],
                })
        events.sort(key=lambda e: (e["start"], e["title"]))
        return {
            "start": anchor.isoformat(),
            "end": (anchor + dt.timedelta(days=6)).isoformat(),
            "week": label_week,
            "current_week": cur_week,
            "term": target_term,
            "term_name": target_name,
            "current_term": cur_term,
            "is_current_term": is_current,
            "terms": terms_list,
            "events": events,
            "courses": data["courses"],
        }

    # ---- 考试 ------------------------------------------------------------
    def exams(self) -> list[dict]:
        obj = self._post(EXAMS)
        d = (obj.get("datas") or {}).get("queryMyExamArrangeMent") or {}
        out = []
        for row in d.get("arranged") or []:
            out.append({
                "course": row.get("KCM") or "",
                "time": f"{row.get('KSRQ','')} {row.get('KSSJ','')}-{row.get('JSSJ','')}".strip(),
                "place": row.get("JASMC") or "",
                "seat": str(row.get("ZWH") or ""),
                "type": row.get("KSLXDM_DISPLAY") or "",
                "term": row.get("XNXQDM") or "",
                "desc": row.get("KSSJMS") or "",
                "raw": row,
            })
        out.sort(key=lambda x: x["time"])
        return out

    # ---- 成绩与排名 ------------------------------------------------------
    def grades(self) -> dict:
        obj = self._post(GRADES)
        d = (obj.get("datas") or {}).get("cxwdcj") or {}
        items = []
        for row in d.get("rows") or []:
            items.append({
                "course": row.get("KCM") or "",
                "score": str(row.get("XSZCJ") if row.get("XSZCJ") is not None else ""),
                "credit": str(row.get("XF") if row.get("XF") is not None else ""),
                "gpa": str(row.get("JD") if row.get("JD") is not None else ""),
                "term": row.get("XNXQDM_DISPLAY") or row.get("XNXQDM") or "",
                "type": row.get("KCXZDM_DISPLAY") or "",
                "exam_type": (row.get("KSLXDM_DISPLAY") or row.get("KSFSDM_DISPLAY")
                              or row.get("KHFSDM_DISPLAY") or ""),
                "passed": row.get("SFJG_DISPLAY") or "",
            })
        rank = {}
        try:
            r = self._post(GPA_RANK)
            rd = (r.get("datas") or {}).get("queryPjxfjd") or {}
            rank = {"gpa": rd.get("ZPJXFJDNEW") or rd.get("ZPJXFJD") or "",
                    "major_rank": rd.get("ZPJXFJDPM") or ""}
        except Exception:
            pass
        return {"items": items, "rank": rank}
