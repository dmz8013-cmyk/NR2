"""14차(11/30 13:00 정치 브리핑 취합) 테스트 — 채움 출처 태그·0건 섹션 재검색·섹션 예약·같은 사건 병합·사실만 쓰기.
실행: python3 -m pytest tests/test_round14.py"""
import os
import sys
import types
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import section_fill as sf
import src_bind
import briefing_dedup as bd
import political_briefing as pb

KST = ZoneInfo("Asia/Seoul")
T0 = datetime(2026, 11, 30, 11, 0, tzinfo=KST)

HDR = "🔥【한방에 정리하는 정치권 이슈 - 반박시니말이맞음(261130 13:00)】🔥\n제목\n\n⸻⸻⸻⸻\n\n"


def _briefing(gov=("▪ 정부 항목 하나 {src:#1}", "▪ 정부 항목 둘 {src:#2}"), dem=(), ppp=(), minor=(), law=()):
    def sec(h, items):
        return f"{h}\n\n" + "\n".join(items) + "\n\n⸻⸻⸻⸻\n\n"
    return (HDR + sec("🇰🇷 이재명 정부 🇰🇷", gov) + sec("🟦 더불어민주당 🟦", dem) + sec("🟥 국민의힘 🟥", ppp)
            + sec("🎸 비교섭단체 및 기타 정치 🪕", minor) + "🌐 법조 및 국제 🌐\n\n" + "\n".join(law) + "\n")


def _art(title, mins=0, desc=""):
    return {"title": title, "description": desc or title, "link": f"https://ex.com/{abs(hash(title))}",
            "pub_date": T0 + timedelta(minutes=mins), "breaking": bool(pb.BREAKING_RE.search(title))}


class Client:
    """프롬프트를 기록하고, 섹션별 고정 응답을 돌려준다. reply(prompt) → text."""
    def __init__(self, reply):
        self.prompts, self._reply = [], reply
        self.messages = self

    def create(self, **kw):
        p = kw["messages"][0]["content"]
        self.prompts.append(p)
        return types.SimpleNamespace(content=[types.SimpleNamespace(text=self._reply(p))])


# ── B: 채움 항목에 출처 태그 ─────────────────────────────────────────────

def test_gen_items_tags_with_pool_ids_and_validates():
    pool = [_art("정부 기사 하나"), _art("국민의힘 장동혁 대표, 최고위서 종부세 개편 비판", 5)]
    target = pool[1]
    c = Client(lambda p: "▪ 장동혁 대표, 최고위원회의에서 종부세 개편 방향 비판함. {src:#2}\n"
                         "▪ 출처 번호가 후보 밖인 항목은 버려야 하는 문장임. {src:#1}")
    out = sf._gen_items("국민의힘", [target], 2, c, "m", pool=pool)
    assert out == ["장동혁 대표, 최고위원회의에서 종부세 개편 방향 비판함. {src:#2}"]
    assert "[#2] 국민의힘 장동혁" in c.prompts[0] and "{src:#번호}" in c.prompts[0]
    assert "사실만 쓰기" in c.prompts[0]


def test_gen_items_untagged_gets_unique_match_else_dropped():
    pool = [_art("국민의힘 장동혁 대표, 최고위서 종부세 개편 비판"), _art("국민의힘 정점식 원내대표, 외교 비판")]
    c = Client(lambda p: "▪ 국민의힘 장동혁 대표, 종부세 개편 비판 발언을 최고위서 내놓음\n"
                         "▪ 국민의힘 지도부가 여러 사안을 두고 비판 수위를 높였음")
    out = sf._gen_items("국민의힘", pool, 2, c, "m", pool=pool)
    assert out == ["국민의힘 장동혁 대표, 종부세 개편 비판 발언을 최고위서 내놓음 {src:#1}"]


def test_filled_items_survive_src_bind():
    """11/30 회귀: 채움 2건이 '무출처'로 삭제돼 국민의힘이 보도없음으로 나갔다."""
    pool = [_art("정부 항목 하나"), _art("정부 항목 둘"),
            _art("국민의힘 장동혁 대표, 최고위서 종부세 개편 비판", 3),
            _art("국민의힘 정점식 원내대표, 대통령 외교 고립 비판", 4)]
    b = _briefing()
    c = Client(lambda p: ("▪ 장동혁 대표, 최고위에서 종부세 개편 비판함 {src:#3}\n▪ 정점식 원내대표, 대통령 외교 고립 비판함 {src:#4}"
                          if "'국민의힘' 섹션" in p else "NONE"))
    out, notes = sf.fill_empty_sections(b, pool, c)
    assert any(n.startswith("채움:국민의힘 2건") for n in notes)
    bound, info = src_bind.enforce(out, pool)
    assert not info["dropped"] and "장동혁 대표" in bound and "정점식 원내대표" in bound


# ── A: 0건 섹션 재검색 ──────────────────────────────────────────────────

def test_fill_researches_empty_section_and_extends_pool():
    pool = [_art("정부 항목 하나"), _art("정부 항목 둘")]
    asked = []

    def research(sec):
        asked.append(sec)
        return [_art("개혁신당, 경기남부 정당 선언…총선 10석 목표", 7)] if sec == "비교섭단체" else []

    c = Client(lambda p: "▪ 개혁신당, 경기남부 정당 선언하며 차기 총선 10석 목표 제시 {src:#3}"
               if "'비교섭단체' 섹션" in p else "NONE")
    out, notes = sf.fill_empty_sections(_briefing(), pool, c, research=research)
    assert "비교섭단체" in asked and len(pool) == 3                  # 풀에 붙었다 → 뒤 단계가 #3 을 찾는다
    assert "재검색:비교섭단체 +1건" in notes and any(n.startswith("채움:비교섭단체") for n in notes)
    secs = sf.parse_sections(out)
    assert "개혁신당" in secs["비교섭단체"]["items"][0][1]
    assert "{src:#3}" in secs["비교섭단체"]["items"][0][1]
    # 재검색도 못 찾은 섹션만 보도없음
    assert any(n.startswith("보도없음:국민의힘") for n in notes) and "국민의힘" in asked


def test_fill_does_not_research_non_empty_section():
    pool = [_art("정부 항목 하나"), _art("정부 항목 둘")]
    asked = []
    b = _briefing(ppp=("▪ 국민의힘 항목 하나 {src:#1}",), dem=("▪ a {src:#1}", "▪ b {src:#2}"),
                  minor=("▪ c {src:#1}", "▪ d {src:#2}"), law=("▪ e {src:#1}", "▪ f {src:#2}"))
    sf.fill_empty_sections(b, pool, Client(lambda p: "NONE"), research=lambda s: asked.append(s) or [])
    assert asked == []                                                  # 1건 있는 섹션은 재검색 대상 아님


def test_research_section_window_and_dedup(monkeypatch):
    start, end = T0 - timedelta(hours=13), T0 + timedelta(hours=2)
    def fmt(d): return d.strftime('%a, %d %b %Y %H:%M:%S %z')
    items = {
        "조국혁신당": [
            {"title": "조국혁신당 신장식, 최고위서 <b>검찰개혁</b> 촉구", "link": "https://a/1", "pubDate": fmt(T0)},
            {"title": "이미 풀에 있는 기사 제목입니다 앞삼십자 동일하게", "link": "https://a/2", "pubDate": fmt(T0)},
            {"title": "창 밖 옛 기사", "link": "https://a/3", "pubDate": fmt(start - timedelta(hours=3))},
        ],
        "개혁신당": [{"title": "개혁신당 경기남부 정당 선언", "link": "https://www.a/1?utm_source=x", "pubDate": fmt(T0)}],
    }
    items["진보당"] = [{"title": "한일의원연맹 도쿄 합동총회", "link": "https://a/7", "pubDate": fmt(T0)}]   # 제목에 섹션어 없음
    monkeypatch.setattr(pb, "search_naver_news", lambda q, display=10, sort="date": items.get(q, []))
    pool = [{"title": "이미 풀에 있는 기사 제목입니다 앞삼십자 동일하게", "link": "https://b/9"}]
    out = pb.research_section("비교섭단체", pool, window=(start, end))
    assert [a["title"] for a in out] == ["조국혁신당 신장식, 최고위서 검찰개혁 촉구"]   # URL 정규화로 개혁신당 중복도 제거
    assert out[0]["query"] == "재검색:조국혁신당"


# ── C: 60건 상한 섹션 예약 ──────────────────────────────────────────────

def test_reserve_sections_keeps_party_articles_under_breaking_flood():
    flood = [_art(f"[속보] 조희대 탄핵 관련 보도 {i}", i) for i in range(70)]
    ppp = [_art(f"국민의힘 장동혁 발언 {i}", -100 - i) for i in range(10)]
    minor = [_art(f"조국혁신당 논평 {i}", -200 - i) for i in range(3)]
    arts = flood + ppp + minor
    arts.sort(key=lambda x: (not x['breaking'], -x['pub_date'].timestamp()))
    out = pb._reserve_sections(arts, 60)
    assert len(out) == 60
    assert sum("국민의힘" in a["title"] for a in out) == 8
    assert sum("조국혁신당" in a["title"] for a in out) == 3
    assert [arts.index(a) for a in out] == sorted(arts.index(a) for a in out)    # 순서 유지


def test_reserve_sections_noop_when_under_cap():
    arts = [_art(f"국민의힘 {i}") for i in range(5)]
    assert pb._reserve_sections(arts, 60) == arts


# ── D: 같은 사건 병합 ──────────────────────────────────────────────────

def _dem(*items):
    return "🟦 더불어민주당 🟦\n\n" + "\n".join(f"▪ {x}" for x in items) + "\n"


def test_event_dedup_merges_1130_pair():
    b = _dem("국회 조세소위, 국내 생산 전기차 세액공제 신설 의결…여야 갈등 속에도 처리",
             "오기형 재경위 조세소위원장, 전기차 국내생산 세액공제·주가누르기방지법 PBR 0.8배 등 의결",
             "최민희 최고위원, 당원권 정지 2년 중징계에 재심 기각 시 법적 대응 예고")
    out, notes = bd.dedup(b, [], event=True)
    assert out.count("▪") == 2 and "같은 사건" in notes[0] and "최민희" in out


def test_event_dedup_keeps_same_storyline_different_events():
    b = _dem("더불어민주당이 '조작기소 특검법' 본회의 상정, 윤석열 정부 출범 이후 검찰의 표적 수사, 수사 예정.",
             "법원·법무부가 '조작기소 특검법안'에 반발, 검찰 인력 동원 기준·'제거 등' 개념 명확화 요구.")
    out, notes = bd.dedup(b, [], event=True)
    assert out.count("▪") == 2 and not notes


def test_event_dedup_off_by_default():
    b = _dem("국회 조세소위, 국내 생산 전기차 세액공제 신설 의결…여야 갈등 속에도 처리",
             "오기형 재경위 조세소위원장, 전기차 국내생산 세액공제·주가누르기방지법 PBR 0.8배 등 의결")
    out, _ = bd.dedup(b, [])
    assert out.count("▪") == 2                                          # 아침/저녁 브리핑 경로는 그대로


# ── E: 사실만 쓰기 프롬프트 ─────────────────────────────────────────────

def test_prompts_fact_only():
    src = open(pb.__file__, encoding="utf-8").read()
    assert '"~로 파장"' not in src and "충분히 유추 가능한" not in src
    assert "{fact_rule}" in src
    for w in ("움직임", "전망", "파장", "가능성"):
        assert w in src_bind.FACT_ONLY_RULE
    assert "주어는 기사의 주어 그대로" in src_bind.FACT_ONLY_RULE
    assert "{interp}" in src_bind.SPLIT_PROMPT


def test_main_prompt_contains_fact_rule(monkeypatch):
    seen = {}

    class FakeAnthropic:
        def __init__(self, **kw):
            self.messages = self

        def create(self, **kw):
            seen["p"] = kw["messages"][0]["content"]
            return types.SimpleNamespace(content=[types.SimpleNamespace(text="x")])

    monkeypatch.setitem(sys.modules, "anthropic", types.SimpleNamespace(Anthropic=FakeAnthropic))
    monkeypatch.setattr(pb, "ANTHROPIC_API_KEY", "k")
    pb.generate_political_briefing([_art("노사 다 반대하는데… 與 '65세 정년' 연내 발의 강행")])
    assert "[사실만 쓰기" in seen["p"] and "말투는 단정하게" in seen["p"]
