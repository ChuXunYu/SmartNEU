"""演示数据：--demo 时无需账号即可查看界面。"""
from __future__ import annotations

import datetime as dt


CURRENT_TERM = "2026-2027-1"
CURRENT_WEEK = 9

TERMS = [
    {"code": "2026-2027-2", "name": "2026-2027学年春季学期", "current": False},
    {"code": "2026-2027-1", "name": "2026-2027学年秋季学期", "current": True},
    {"code": "2025-2026-2", "name": "2025-2026学年春季学期", "current": False},
]

_COURSES_BY_TERM = {
    "2026-2027-1": [
        {
            "course": "高等数学 A", "teacher": "张老师", "place": "何世礼教学馆 201",
            "day": 1, "begin_section": 1, "end_section": 2, "begin": "08:00", "end": "09:40",
            "weeks": list(range(1, 17)), "weeks_text": "1-16周[理论]/张老师[主讲]",
            "arranged": True, "color": "",
        },
        {
            "course": "高等数学 A", "teacher": "张老师", "place": "何世礼教学馆 201",
            "day": 3, "begin_section": 1, "end_section": 2, "begin": "08:00", "end": "09:40",
            "weeks": list(range(1, 17)), "weeks_text": "1-16周[理论]/张老师[主讲]",
            "arranged": True, "color": "",
        },
        {
            "course": "高等数学 A", "teacher": "张老师", "place": "何世礼教学馆 201",
            "day": 5, "begin_section": 1, "end_section": 2, "begin": "08:00", "end": "09:40",
            "weeks": list(range(1, 17)), "weeks_text": "1-16周[理论]/张老师[主讲]",
            "arranged": True, "color": "",
        },
        {
            "course": "大学物理实验", "teacher": "李老师", "place": "实验楼 B302",
            "day": 2, "begin_section": 5, "end_section": 6, "begin": "14:00", "end": "16:00",
            "weeks": [1, 3, 5, 7, 9, 11, 13, 15], "weeks_text": "1-15周(单)/李老师[主讲]",
            "arranged": True, "color": "",
        },
        {
            "course": "大学物理实验", "teacher": "李老师", "place": "实验楼 B302",
            "day": 4, "begin_section": 5, "end_section": 6, "begin": "14:00", "end": "16:00",
            "weeks": [1, 3, 5, 7, 9, 11, 13, 15], "weeks_text": "1-15周(单)/李老师[主讲]",
            "arranged": True, "color": "",
        },
    ],
    "2025-2026-2": [
        {
            "course": "数据结构", "teacher": "王老师", "place": "建筑学馆 A102",
            "day": 2, "begin_section": 1, "end_section": 2, "begin": "08:30", "end": "10:10",
            "weeks": list(range(1, 17)), "weeks_text": "1-16周[理论]/王老师[主讲]",
            "arranged": True, "color": "",
        },
        {
            "course": "线性代数", "teacher": "赵老师", "place": "机电学馆 304",
            "day": 4, "begin_section": 3, "end_section": 4, "begin": "10:30", "end": "12:10",
            "weeks": list(range(1, 13)), "weeks_text": "1-12周[理论]/赵老师[主讲]",
            "arranged": True, "color": "",
        },
    ],
    "2026-2027-2": [
        {
            "course": "操作系统", "teacher": "陈老师", "place": "信息学馆 B204",
            "day": 1, "begin_section": 3, "end_section": 4, "begin": "10:30", "end": "12:10",
            "weeks": list(range(1, 17)), "weeks_text": "1-16周[理论]/陈老师[主讲]",
            "arranged": True, "color": "",
        },
        {
            "course": "计算机网络", "teacher": "刘老师", "place": "信息学馆 A301",
            "day": 3, "begin_section": 5, "end_section": 6, "begin": "14:00", "end": "15:40",
            "weeks": list(range(1, 17)), "weeks_text": "1-16周[理论]/刘老师[主讲]",
            "arranged": True, "color": "",
        },
    ],
}


def _by_term() -> dict:
    return {
        t["code"]: {
            "term": t["code"],
            "term_name": t["name"],
            "courses": _COURSES_BY_TERM.get(t["code"], []),
        }
        for t in TERMS
    }


def schedule(start: str | None = None, term: str | None = None, week: int | None = None) -> dict:
    today = dt.date.today()
    anchor = dt.date.fromisoformat(start) if start else today
    sunday = anchor - dt.timedelta(days=(anchor.weekday() + 1) % 7)  # 周日为一周第一天
    target_term = (term or CURRENT_TERM).strip()
    matched = next((t for t in TERMS if t["code"] == target_term), TERMS[1])
    target_term = matched["code"]
    target_name = matched["name"]
    is_current = target_term == CURRENT_TERM
    courses = _COURSES_BY_TERM.get(target_term, [])
    if week is not None and int(week) > 0:
        label_week = int(week)
    elif is_current:
        this_sunday = today - dt.timedelta(days=(today.weekday() + 1) % 7)
        label_week = CURRENT_WEEK + (sunday - this_sunday).days // 7
    else:
        all_weeks = [w for c in courses for w in (c.get("weeks") or []) if w > 0]
        label_week = min(all_weeks) if all_weeks else 1
    days = []
    for i in range(7):
        d = sunday + dt.timedelta(days=i)
        col_day = 7 if i == 0 else i
        items = []
        for c in courses:
            if not c.get("arranged") or c.get("day") != col_day:
                continue
            if label_week not in (c.get("weeks") or []):
                continue
            items.append({
                "title": c["course"],
                "start": f"{d.isoformat()}T{c['begin']}:00",
                "end": f"{d.isoformat()}T{c['end']}:00",
                "location": c["place"],
                "desc": c["weeks_text"],
                "teacher": c.get("teacher", ""),
                "sections": f"{c['begin_section']}-{c['end_section']}",
                "color": c.get("color", ""),
                "all_day": False,
            })
        days.append({"date": d.isoformat(), "weekday": i, "items": items})
    return {
        "start": sunday.isoformat(),
        "end": (sunday + dt.timedelta(days=6)).isoformat(),
        "week": label_week,
        "current_week": CURRENT_WEEK,
        "term": target_term,
        "term_name": target_name,
        "current_term": CURRENT_TERM,
        "is_current_term": is_current,
        "terms": list(TERMS),
        "days": days,
        "events": sum((d["items"] for d in days), []),
        "courses": courses,
        "by_term": _by_term(),
    }


def overview() -> dict:
    sched = schedule()
    return {
        "demo": True,
        "profile": {"username": "20230001", "name": "示例同学", "xgh": "20230001",
                    "role": "本科生", "role_type": "2002", "depart": "计算机科学与工程学院"},
        "session": {"logged_in": True, "imei": "demo-imei", "checked": True},
        "schedule": sched,
        "exams": {"status": "ok", "note": "演示数据",
                  "items": [
                      {"course": "高等数学 A", "time": "2026-11-05 09:00-11:00", "place": "何世礼 201", "seat": "A-023"},
                      {"course": "大学物理", "time": "2026-11-08 14:00-16:00", "place": "逸夫楼 105", "seat": "B-114"},
                  ]},
        "grades": {"status": "ok", "note": "演示数据", "rank": {"gpa": 3.72, "rank": "12/186", "major_rank": "8/57"},
                   "items": [
                       {"course": "高等数学 A", "score": "92", "credit": "6.0", "gpa": "4.2",
                        "type": "必修", "exam_type": "考试课"},
                       {"course": "大学物理", "score": "88", "credit": "5.0", "gpa": "3.8",
                        "type": "必修", "exam_type": "考查课"},
                       {"course": "程序设计基础", "score": "95", "credit": "3.0", "gpa": "4.5",
                        "type": "必修", "exam_type": "考试课"},
                   ]},
        "net": {"status": "ok", "note": "演示数据",
                "cards": [
                    {"name": "网费余额", "value": "23.50", "unit": "元"},
                    {"name": "本月已用流量", "value": "12.3", "unit": "GB"},
                ],
                "usage_gb": 12.3, "usage_text": "12.300G", "fee": 2.3,
                "policy": "波谷免费/阶段1：下行0～10G，免费/阶段2：下行10～25G，1G/元",
                "duration": "120时", "product": "学生账户", "via": "mock",
                "links": []},
        "card_balance": "23.50", "card_unit": "元", "mail_unread": "2",
    }


def card_info() -> dict:
    import time
    now = int(time.time() * 1000)
    return {
        "status": "ok", "name": "示例同学", "student_id": "20230001",
        "balance": "23.50", "unit": "元", "department": "计算机科学与工程学院",
        "qr": {"code": "NEU000000000000000000", "created_at": now, "expires_at": now + 10000},
        "valid_until": "2028-07-01",
        "gate": {"name": "默认允许进校", "color": "#006633", "result": "4"},
        "updated_at": now,
    }


def mail_info() -> dict:
    return {
        "status": "ok", "unread": 2, "web_url": "", "self": "demo@mails.neu.edu.cn",
        "items": [
            {"id": "demo1", "from": "教务处", "subject": "关于期中考试安排的通知",
             "date": "2026-10-27 09:00:00", "size": "12000", "unread": True, "attached": True},
            {"id": "demo2", "from": "图书馆", "subject": "图书借阅到期提醒",
             "date": "2026-10-26 15:30:00", "size": "8000", "unread": True, "attached": False},
            {"id": "demo3", "from": "软件学院", "subject": "本周年级大会",
             "date": "2026-10-25 10:00:00", "size": "6000", "unread": False, "attached": False},
        ],
    }


def mail_detail(mid: str) -> dict:
    return {"status": "ok", "id": mid, "subject": "关于期中考试安排的通知",
            "from": "教务处", "to": "20230001@stu.neu.edu.cn",
            "date": "2026-10-27 09:00:00",
            "text": "各位同学：\n\n本学期期中考试安排已发布，请登录教务系统查看考场与座位号。\n\n教务处",
            "attachments": ["考试安排.pdf"], "web_url": ""}
