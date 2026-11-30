"""briefing_dedup.py — 섹션 간·섹션 내 중복 병합 (2026-10-30 E).

1차: 결속 URL 이 같고 어간 겹침이 임계 이상 → 같은 사건
2차: 같은 섹션 안에서 rapidfuzz token_set_ratio >= 임계 → 같은 사건
병합된 항목은 src 를 2개 유지한다(같은 사건이므로 1:1 규칙의 예외).
상대 당 반박 항목은 예외로 남긴다.

어떤 실패도 발행을 막지 않는다 — 판정 불가면 원문 유지.
"""
import os
import json
import logging

logger = logging.getLogger("briefing_dedup")
_HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(_HERE, "config", "briefing_dedup.json")
_CFG = None
STANCE = ("비판", "반박", "규탄", "반발", "지적", "겨냥", "촉구", "질타")


def config() -> dict:
    global _CFG
    if _CFG is None:
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                _CFG = json.load(f)
        except Exception as e:
            logger.warning(f"[병합] 설정 로드 실패 — 기본값: {e}")
            _CFG = {"url_match_min_overlap": 4, "token_set_ratio": 85, "rebuttal_exempt": True}
    return _CFG


def ratio(a: str, b: str) -> float:
    """token_set_ratio. rapidfuzz 없으면 difflib 로 근사 (scrap_dedup 과 같은 폴백 방침)."""
    try:
        from rapidfuzz import fuzz
        return float(fuzz.token_set_ratio(a, b))
    except ImportError:
        import difflib
        return difflib.SequenceMatcher(None, a, b).ratio() * 100


def _toks(t: str) -> set:
    try:
        from source_bind import tokens
        return tokens(t)
    except Exception:
        return set((t or "").split())


# 3차(2026-11-30): 같은 사건을 다른 기사·다른 표현으로 쓴 항목 — URL 도 다르고 문장 유사도도
# 낮다(11/30 13:00 조세소위 전기차 세액공제 2줄: 유사도 51%). 같은 섹션 안에서
#   ① 브리핑 내 2개 항목 이하에만 나오는 고유 어간을 event_min_shared(3)개 이상 공유하고
#   ② 공유 수 / 짧은 쪽 어간 수 >= event_min_coef(0.4) 이면 같은 사건.
# 정치 61편 30일 리플레이: 병합 2건(11/30 조세소위, 11/17 국무회의 상정) — 둘 다 실제 중복.
# ②가 없으면 같은 흐름(조작기소·한덕수 등)의 다른 사건 5건이 오병합됐다(계수 0.23~0.33).
GENERIC = {
    "국회", "여야", "정부", "대통령", "이재명", "민주당", "더불어민주당", "국민의힘", "국힘", "與", "野", "여당", "야당",
    "의결", "처리", "통과", "추진", "발표", "비판", "반박", "촉구", "지적", "강조", "언급", "제기", "논란", "규탄",
    "주장", "요구", "입장", "검토", "예정", "개최", "참석", "회의", "최고위", "최고위원", "대표", "원내대표", "의원",
    "위원장", "장관", "국내", "신설", "관련", "대해", "위해", "속에", "속에도", "오늘", "내일", "이번", "올해", "내년",
    "공식", "결정", "확정", "방침", "계획", "법안", "개정안", "본회의", "상임위", "소위", "전체회의", "기자회견",
    "반대", "찬성", "당내", "주목", "대응", "의혹", "발언", "갈등", "공세", "책임", "논의", "문제",
}


import re as _re
_DATE_RE = _re.compile(r"^\d+(일|월|년|시|명|건|배|%|조|억|만)?$")


def _same_stem(x: str, y: str) -> bool:
    """같은 어간. 접두 일치는 짧은 쪽이 3자 이상일 때만(조세소위/조세소위원장 O, 경찰/경찰청장 X)."""
    if x == y:
        return True
    short, long_ = (x, y) if len(x) <= len(y) else (y, x)
    return len(short) >= 3 and long_.startswith(short)


_JOSA_RE = _re.compile(r"(이라고|라고|에서|에게|으로|부터|까지|에도|에는|과의|와의|이며|이고|을|를|이|가|은|는|의|에|로|과|와|도|만|서)$")
_JUNK = {"이라고", "라고", "에서", "으로", "부터", "까지"}


def _stem(x: str) -> str:
    y = _JOSA_RE.sub("", x)
    return y if len(y) >= 2 else x


def _stems(t: str) -> list:
    """일반어·날짜·숫자를 뺀 어간(조사 제거). 접두 변형(조세소위/조세소위원장)은 짧은 쪽 하나로 합친다."""
    raw = sorted({_stem(x) for x in _toks(t) if len(x) >= 2 and x not in _JUNK}, key=len)
    raw = [x for x in raw if x not in GENERIC and not _DATE_RE.match(x)]
    out = []
    for x in raw:
        if not any(_same_stem(x, y) for y in out):
            out.append(x)
    return out


def shared_specific(a: str, b: str, doc_freq: dict) -> list:
    """두 항목이 공유하는 '특정' 어간 — 브리핑 전체에서 2개 항목 이하에만 나오는 어간.

    조희대·탄핵처럼 여러 항목에 걸친 흐름어는 세지 않는다(서로 다른 주체의 입장 항목이
    같은 사건으로 묶이는 것을 막는다, 30일 리플레이 기준).
    """
    B = _stems(b)
    out = []
    for x in _stems(a):
        if any(_same_stem(x, y) for y in B) and doc_freq.get(x, 0) <= 2:
            out.append(x)
    return out


def _doc_freq(bodies: list) -> dict:
    stems = [_stems(b) for b in bodies]
    vocab = []
    for st in stems:
        for x in st:
            if not any(_same_stem(x, v) for v in vocab):
                vocab.append(x)
    df = {}
    for v in vocab:
        n = sum(1 for st in stems if any(_same_stem(v, y) for y in st))
        for st in stems:
            for y in st:
                if _same_stem(v, y):
                    df[y] = max(df.get(y, 0), n)
    return df


def _is_rebuttal(a: str, b: str) -> bool:
    """서로 다른 주체의 반박 쌍이면 병합하지 않는다."""
    if not config().get("rebuttal_exempt", True):
        return False
    return any(w in a for w in STANCE) and any(w in b for w in STANCE)


def dedup(briefing: str, bound: list[dict], event: bool = False) -> tuple[str, list[str]]:
    """→ (텍스트, 메모). bound 는 source_bind.bind 의 결속 메타.

    event=True 면 3차 '같은 사건' 규칙을 켠다(정치 브리핑 전용 — 아침/저녁 브리핑은
    스포츠·경제 단신이 많아 30일 리플레이에서 오병합이 컸다).
    """
    cfg = config()
    by_body = {b["body"]: b for b in (bound or [])}
    lines = briefing.split("\n")
    try:
        from briefing_layout import SECTION_HEADER_RE
    except Exception:
        import re
        SECTION_HEADER_RE = re.compile(r'^(🏛️|💰|🤖|🎯|📌|🇰🇷|🟦|🟥|🎸|🌐)')

    items, cur = [], None          # (줄번호, 본문, 섹션, url)
    for i, ln in enumerate(lines):
        s = (ln or "").strip()
        if SECTION_HEADER_RE.match(s):
            cur = s
            continue
        if not s.startswith("▪") or "보도 없음" in s or "이슈 없음" in s:
            continue
        body = s.lstrip("▪").strip()
        items.append((i, body, cur, (by_body.get(body) or {}).get("url")))

    notes, dropped = [], set()
    df = _doc_freq([b for _, b, _, _ in items]) if event else {}
    for x in range(len(items)):
        if x in dropped:
            continue
        ix, bx, sx, ux = items[x]
        for y in range(x + 1, len(items)):
            if y in dropped:
                continue
            iy, by, sy, uy = items[y]
            if _is_rebuttal(bx, by):
                continue
            same = False
            if ux and uy and ux == uy:
                if len(_toks(bx) & _toks(by)) >= cfg["url_match_min_overlap"]:
                    same, why = True, "URL 일치"
            if not same and sx == sy and ratio(bx, by) >= cfg["token_set_ratio"]:
                same, why = True, f"유사도 {ratio(bx, by):.0f}%"
            if not same and event and sx == sy:
                sh = shared_specific(bx, by, df)
                base = min(len(_stems(bx)), len(_stems(by))) or 1
                if len(sh) >= cfg.get("event_min_shared", 3) and len(sh) / base >= cfg.get("event_min_coef", 0.4):
                    same, why = True, f"같은 사건({'·'.join(sh[:4])})"
            if same:
                dropped.add(y)
                notes.append(f"{why}: '{by[:38]}' → '{bx[:38]}' 로 병합")
    for y in sorted(dropped, reverse=True):
        lines[items[y][0]] = None
    if notes:
        logger.warning(f"[병합] {len(notes)}건: {notes[:3]}")
    return "\n".join(l for l in lines if l is not None), notes
