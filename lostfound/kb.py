"""Knowledge Base 읽기: 건물 별칭, 물품 분류, 색 표현, 처리 기준.

kb/ 폴더의 파일만 읽는다. 외부 패키지를 쓰지 않는다.
"""
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# 기본은 저장소의 kb/ 폴더. 다른 곳의 Knowledge Base를 쓰려면 LOSTFOUND_KB_DIR로 바꾼다.
KB_DIR = Path(os.environ.get("LOSTFOUND_KB_DIR") or ROOT / "kb").expanduser()

_places = json.loads((KB_DIR / "places.json").read_text(encoding="utf-8"))
_cats = json.loads((KB_DIR / "categories.json").read_text(encoding="utf-8"))

BUILDINGS = _places["buildings"]
GROUPS = _places.get("groups", {})
CATEGORIES = _cats["categories"]
COLORS = _cats["colors"]
RESTRICTED = {c["name"] for c in CATEGORIES if c.get("restricted")}
OTHER = "기타"


def squash(text):
    """공백을 없애고 소문자로 바꾼다."""
    return re.sub(r"\s+", "", text or "").lower()


# 색 표현을 대표 이름 하나로 바꾸는 표 (긴 표현부터 찾는다)
_color_map = {}
for _canon, _variants in COLORS.items():
    _color_map[squash(_canon)] = _canon
    for _v in _variants:
        _color_map[squash(_v)] = _canon
_color_re = re.compile("|".join(sorted(map(re.escape, _color_map), key=len, reverse=True)))


def canon(text):
    """비교용 글: 공백 제거, 소문자, 색 표현 통일. (노란색 -> 노랑)"""
    return _color_re.sub(lambda m: _color_map[m.group(0)], squash(text))


def rules_text():
    return (KB_DIR / "rules.md").read_text(encoding="utf-8")


def category_names():
    return [c["name"] for c in CATEGORIES] + [OTHER]


def norm_category(*texts):
    """글에서 물품 분류를 찾는다. 앞에 준 글을 먼저 본다. 못 찾으면 '기타'."""
    for text in texts:
        t = squash(text)
        if not t:
            continue
        for c in CATEGORIES:
            if squash(c["name"]) == t:
                return c["name"]
        best = None
        for c in CATEGORIES:
            for word in [c["name"]] + c["synonyms"]:
                w = squash(word)
                if len(w) >= 2 and w in t and (best is None or len(w) > best[0]):
                    best = (len(w), c["name"])
        if best:
            return best[1]
    return OTHER


def norm_color(*texts):
    """글에서 처음 나오는 색을 대표 이름으로 돌려준다. 없으면 빈 글."""
    for text in texts:
        m = _color_re.search(squash(text))
        if m:
            return _color_map[m.group(0)]
    return ""


def resolve_buildings(text):
    """장소 글을 건물 이름 목록으로 바꾼다. '2공' -> ['제2공학관'], '공학관' -> 두 건물."""
    t = squash(text)
    if not t:
        return []
    # 긴 이름부터 찾고, 찾은 부분은 지운다. ('제2공학관' 안의 '학관'을 학생회관으로 읽지 않게)
    terms = []
    for b in BUILDINGS:
        for n in [b["name"]] + b.get("aliases", []):
            terms.append((squash(n), [b["name"]]))
    for group, members in GROUPS.items():
        terms.append((squash(group), list(members)))
    hits = []
    for term, targets in sorted(terms, key=lambda x: -len(x[0])):
        if term and term in t:
            t = t.replace(term, "|")
            for name in targets:
                if name not in hits:
                    hits.append(name)
    return hits


def expand_buildings(names):
    """건물 목록에 걸어서 가까운 건물을 더한다."""
    out = list(names)
    for b in BUILDINGS:
        if b["name"] in names:
            for n in b.get("near", []):
                if n not in out:
                    out.append(n)
    return out


_PARTICLES = ["으로", "에서", "에는", "이고", "이며", "에", "가", "이", "을", "를", "은", "는", "의", "로", "과", "와", "도", "만"]
_STOP = {canon(w) for w in """
있음 있다 있고 있는 있어요 있습니다 없음 붙어 붙은 붙어있음 붙임 달려 달린 달림 적혀 적힌 적힘 써 쓰여 쓰인
새겨 새긴 새겨짐 들어 들어있음 든 안쪽 바깥쪽 안 밖 뒷면 앞면 옆면 위 아래 부분 쪽 하나 한 두 개 약간 조금 그리고 또
것 거 물건 특징 모양 색 색깔 글씨 글자 표시 케이스 뚜껑 겉면 내부 외부 왼쪽 오른쪽 가운데 모서리 끝 정도 같은 작은 큰
""".split()}


def secret_keywords(secret_desc, given=None, public_text=""):
    """비공개 특징에서 핵심 낱말을 뽑는다.

    조사를 떼고, 흔한 말과 이미 공개된 말은 뺀다. Hook의 유출 검사와 주인 확인에 쓴다.
    """
    public = canon(public_text)
    words = list(given or []) + re.findall(r"[0-9A-Za-z가-힣]+", secret_desc or "")
    out = []
    for w in words:
        w = str(w).strip()
        if re.fullmatch(r"[가-힣]{3,}", w):
            for p in _PARTICLES:
                if w.endswith(p) and len(w) - len(p) >= 2:
                    w = w[: -len(p)]
                    break
        k = canon(w)
        if not k or k in _STOP or k in out:
            continue
        if public and k in public:
            continue
        out.append(k)
    return out


def leaked_keywords(text, keywords):
    """글에 들어 있는 비공개 핵심 낱말(두 글자 이상)을 돌려준다."""
    t = canon(text)
    return [k for k in keywords if len(k) >= 2 and k in t]


def matched_count(answer, keywords):
    """주인 확인 답변이 맞힌 핵심 낱말 수."""
    t = canon(answer)
    return sum(1 for k in keywords if k in t)
