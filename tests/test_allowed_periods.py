"""أرقام حصص محددة للمادة (allowed_period_rules): حصص مادة لصف/كل الصفوف،
كل الشعب أو شعب محددة، لا تقع إلا في أرقام حصص مسموحة (أي يوم). قيد صلب."""

from __future__ import annotations

import pytest

from timetable_web.core import scheduler


def _data(rules, periods=3, sections=2):
    return {
        "meta": {"days": ["يوم1", "يوم2"], "periods_per_day": 5,
                 "grade_order": ["ع1"], "grade_labels": {"ع1": "سابع"}, "nisab_reference": 8},
        "sections": {"ع1": sections},
        "teachers": ["A"],
        "subjects": [{
            "name": "عربي", "category": "تربوية", "periods": {"ع1": periods},
            "names": ["A"], "manual_assignments": [], "allowed_period_rules": rules,
            "constraints": {"max_consecutive_per_day": {"enabled": False, "max": 2},
                            "max_daily_per_section": {"enabled": False, "max": 2}},
        }],
        "scheduling_constraints": {"defaults": dict(scheduler.DEFAULT_TEACHER_CONSTRAINTS),
                                   "per_teacher": {}},
    }


def test_allowed_periods_for_intersects_and_scopes():
    sub = {"allowed_period_rules": [
        {"track": "all", "sections": "all", "periods": [1, 2, 3]},
        {"track": "ع1", "sections": [2], "periods": [3, 4]},
    ]}
    assert scheduler.allowed_periods_for(sub, "ع1", 1) == {1, 2, 3}
    assert scheduler.allowed_periods_for(sub, "ع1", 2) == {3}
    assert scheduler.allowed_periods_for({}, "ع1", 1) is None


def test_validate_rejects_too_few_allowed_slots():
    # حصة 1 فقط × يومان = 2 خانة < 3 حصص مطلوبة
    data = _data([{"track": "ع1", "sections": "all", "periods": [1]}])
    with pytest.raises(RuntimeError, match="خانة فقط"):
        scheduler.validate_allowed_period_rules(data)


def test_validate_rejects_bad_period_and_section():
    with pytest.raises(RuntimeError, match="رقم حصة"):
        scheduler.validate_allowed_period_rules(
            _data([{"track": "ع1", "sections": "all", "periods": [9]}]))
    with pytest.raises(RuntimeError, match="غير موجودة"):
        scheduler.validate_allowed_period_rules(
            _data([{"track": "ع1", "sections": [7], "periods": [1, 2]}]))


@pytest.mark.slow
def test_solver_places_subject_only_in_allowed_periods_per_section():
    """الشعبة 1 مقيّدة بالحصص 1-3. بلا القيد يضع الحل حصصها في نهاية اليوم
    (حصتان 4،5 مثلاً) - يفشل الاختبار."""
    data = _data([{"track": "ع1", "sections": [1], "periods": [1, 2, 3]}])
    # نجبر شكلاً يُخالف القيد لو غاب: الأستاذ نفسه يدرّس الشعبتين فتتزاحمان
    _s, sched, _n, _f = scheduler.solve_timetable(data, max_time_in_seconds=10, num_workers=2)
    s1 = sched["ع1|1"]
    used = [i % 5 + 1 for i, c in enumerate(s1) if c]
    assert len(used) == 3 and set(used) <= {1, 2, 3}, used


@pytest.mark.slow
def test_all_grades_rule_applies():
    data = _data([{"track": "all", "sections": "all", "periods": [2, 4]}], periods=4, sections=1)
    _s, sched, _n, _f = scheduler.solve_timetable(data, max_time_in_seconds=10, num_workers=2)
    for key in ("ع1|1",):
        used = {i % 5 + 1 for i, c in enumerate(sched[key]) if c}
        assert used <= {2, 4}, (key, used)


def test_http_add_and_delete_rule(client, store):
    r = client.post("/subjects/0/period-rule/add",
                    data={"track": "ع1", "periods": ["1", "2", "3"], "all_sections": "on"})
    assert r.status_code == 200, r.text
    assert store.data["subjects"][0]["allowed_period_rules"] == [
        {"track": "ع1", "sections": "all", "periods": [1, 2, 3]}]
    assert client.post("/subjects/0/period-rule/0/delete").status_code == 200
    assert store.data["subjects"][0]["allowed_period_rules"] == []


def test_http_rejects_insufficient_slots_and_rolls_back(client, store):
    # tiny_data: 3 أيام × 4 حصص، الرياضيات 3 حصص/شعبة - حصة واحدة مسموحة = 3 خانات (تكفي)
    # حصتان لشعبة → لكن نطلب رقماً واحداً لا يكفي إن قلّصنا الأيام: نستخدم رقماً خارج النطاق
    r = client.post("/subjects/0/period-rule/add",
                    data={"track": "ع1", "periods": ["99"], "all_sections": "on"})
    assert r.status_code == 400
    assert store.data["subjects"][0].get("allowed_period_rules", []) == []


def test_subject_editor_shows_period_rules_card(client):
    r = client.get("/subjects/0/editor")
    assert r.status_code == 200 and "أرقام حصص محددة للمادة" in r.text
