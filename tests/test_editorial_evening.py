"""석간 사설 아시아경제 추가(2026-11-28) 테스트. 실행: python3 -m pytest tests/test_editorial_evening.py"""
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import editorial_bot as eb


def test_evening_order_and_whitelist():
    names = [p['name'] for p in eb.EVENING_PAPERS['석간지']]
    assert names == ['문화일보', '내일신문', '헤럴드경제', '아시아경제']
    assert '아시아경제' in eb.EVENING_ALLOWED
    assert '아시아경제' not in eb.ALLOWED_PAPERS and len(eb.ALLOWED_PAPERS) == 16


def _rows(**titles):
    order = ['문화일보', '내일신문', '헤럴드경제', '아시아경제']
    return {'석간지': [(n, titles.get(n, []), None) for n in order]}


def test_evening_format_includes_asia_last():
    ed = _rows(문화일보=['a'], 내일신문=['b'], 헤럴드경제=['c'], 아시아경제=['d1', 'd2'])
    msg = eb.format_message(ed, header='H', allowed=eb.EVENING_ALLOWED)
    i = [msg.index(f'◇{n}') for n in ('문화일보', '내일신문', '헤럴드경제', '아시아경제')]
    assert i == sorted(i)
    assert '◇아시아경제\n-d1\n-d2' in msg


def test_cross_publish_still_blocked():
    # 아침 메시지에 아시아경제가 섞여 들어와도 화이트리스트 게이트가 뺀다
    ed = {'경제지': [('매일경제', ['m'], None), ('아시아경제', ['x'], None)]}
    assert '아시아경제' not in eb.format_message(ed)
    # 석간 메시지에 아침 매체가 섞여도 뺀다
    ed = {'석간지': [('조선일보', ['c'], None), ('아시아경제', ['x'], None)]}
    msg = eb.format_message(ed, allowed=eb.EVENING_ALLOWED)
    assert '조선일보' not in msg and '◇아시아경제' in msg


def test_missing_paper_dropped_and_admin_dm():
    sent = []
    orig = eb._notify_admin
    eb._notify_admin = sent.append
    try:
        ed = _rows(문화일보=['a'], 내일신문=['b'], 헤럴드경제=['c'])
        assert eb._notify_evening_missing(ed) == ['아시아경제']
    finally:
        eb._notify_admin = orig
    assert len(sent) == 1 and '아시아경제 0건' in sent[0]
    assert '◇아시아경제' not in eb.format_message(ed, allowed=eb.EVENING_ALLOWED)


def test_no_dm_when_all_present():
    sent = []
    orig = eb._notify_admin
    eb._notify_admin = sent.append
    try:
        assert eb._notify_evening_missing(_rows(문화일보=['a'], 내일신문=['b'], 헤럴드경제=['c'], 아시아경제=['d'])) == []
    finally:
        eb._notify_admin = orig
    assert sent == []


def test_asia_uses_naver_fallback():
    # kind 'none' → 1차 수집 경로 없음 → _collect_editorials 가 네이버 보완 대상으로 넘긴다
    p = next(p for p in eb.EVENING_PAPERS['석간지'] if p['name'] == '아시아경제')
    assert eb.fetch_titles(p) is None


def test_weekend_and_holiday_skip_unchanged():
    assert eb._evening_skip_reason(datetime(2026, 11, 28, 13, 30)) == 'weekend'   # 토
    assert eb._evening_skip_reason(datetime(2026, 11, 27, 13, 30)) is None        # 금
    assert eb._evening_skip_reason(datetime(2026, 9, 24, 13, 30)) == 'holiday'    # 추석
