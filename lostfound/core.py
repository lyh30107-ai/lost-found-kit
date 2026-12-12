"""분실물 장부: SQLite 한 파일에 신고, 후보, 확인, 승인, 반환을 기록한다.

MCP 서버, Hook, Streamlit 화면이 모두 이 모듈을 쓴다. 외부 패키지를 쓰지 않는다.
"""
import datetime as dt
import json
import os
import secrets
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import kb

ROOT = Path(__file__).resolve().parent.parent
MAX_FAILS = 3

SCHEMA = """
CREATE TABLE IF NOT EXISTS found (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, finder TEXT, raw_text TEXT,
  category TEXT, color TEXT, place TEXT, buildings TEXT, found_date TEXT,
  public_desc TEXT, secret_desc TEXT, secret_keywords TEXT, restricted INTEGER DEFAULT 0,
  status TEXT DEFAULT '보관중');
CREATE TABLE IF NOT EXISTS lost (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, owner TEXT, raw_text TEXT,
  category TEXT, color TEXT, place TEXT, buildings TEXT, lost_date TEXT, description TEXT,
  status TEXT DEFAULT '접수', verified_found_id INTEGER, pickup_code TEXT);
CREATE TABLE IF NOT EXISTS candidates (
  lost_id INTEGER, found_id INTEGER, score REAL, model_rank INTEGER, created_at TEXT,
  PRIMARY KEY (lost_id, found_id));
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT, lost_id INTEGER, sender TEXT, text TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS verifications (
  id INTEGER PRIMARY KEY AUTOINCREMENT, lost_id INTEGER, found_id INTEGER, answer TEXT,
  passed INTEGER, by_admin TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS approvals (
  id INTEGER PRIMARY KEY AUTOINCREMENT, lost_id INTEGER, found_id INTEGER, admin TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS returns (
  id INTEGER PRIMARY KEY AUTOINCREMENT, lost_id INTEGER, found_id INTEGER, note TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS hook_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, hook TEXT, decision TEXT, reason TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, skill TEXT, ok INTEGER, seconds REAL, summary TEXT);
"""
TABLES = ["found", "lost", "candidates", "messages", "verifications", "approvals", "returns", "hook_log", "runs"]


class KitError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 오류."""


def db_path():
    return Path(os.environ.get("LOSTFOUND_DB") or ROOT / "data" / "lostfound.db")


def now():
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


@contextmanager
def db():
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path), timeout=20)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(SCHEMA)
        yield con
        con.commit()
    finally:
        con.close()


def _date(text, field):
    try:
        return dt.date.fromisoformat(str(text).strip()[:10])
    except ValueError:
        raise KitError(f"{field}는 2026-12-10 같은 형식이어야 합니다: {text!r}")


def _int(value, field):
    try:
        return int(value)
    except (TypeError, ValueError):
        raise KitError(f"{field}는 숫자여야 합니다: {value!r}")


def _row(con, table, row_id):
    row = con.execute(f"SELECT * FROM {table} WHERE id=?", (row_id,)).fetchone()
    if row is None:
        name = "습득물" if table == "found" else "분실 신고"
        raise KitError(f"{name} #{row_id}가 없습니다.")
    return row


def _public(found):
    """습득물에서 누구에게나 보여도 되는 정보만 뽑는다. 비공개 특징은 넣지 않는다."""
    return {
        "found_id": found["id"], "category": found["category"], "color": found["color"],
        "buildings": json.loads(found["buildings"] or "[]"), "found_date": found["found_date"],
        "public_desc": found["public_desc"], "status": found["status"],
    }


# ---------------------------------------------------------------- 등록

def register_found(finder, description, place, found_date, category="", color="",
                   public_desc="", secret_desc="", secret_keywords=None):
    """습득물을 등록한다. 비공개 특징은 따로 저장하고 결과에도 넣지 않는다."""
    found_date = _date(found_date, "발견한 날짜").isoformat()
    category = kb.norm_category(category, description)
    color = kb.norm_color(color, description)
    buildings = kb.resolve_buildings(place)
    public_desc = (public_desc or "").strip() or f"{color} {category}".strip()
    if isinstance(secret_keywords, str):
        secret_keywords = secret_keywords.replace(",", " ").split()
    keywords = kb.secret_keywords(secret_desc, secret_keywords, f"{category} {color} {public_desc}")
    restricted = 1 if category in kb.RESTRICTED else 0
    with db() as con:
        cur = con.execute(
            "INSERT INTO found (created_at, finder, raw_text, category, color, place, buildings, found_date,"
            " public_desc, secret_desc, secret_keywords, restricted) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (now(), finder, description, category, color, place, json.dumps(buildings, ensure_ascii=False),
             found_date, public_desc, (secret_desc or "").strip(), json.dumps(keywords, ensure_ascii=False),
             restricted))
        found_id = cur.lastrowid
        waiting = _notify_waiting(con, found_id)
    return {
        "found_id": found_id, "category": category, "color": color, "buildings": buildings,
        "found_date": found_date, "public_desc": public_desc,
        "secret_saved": bool((secret_desc or "").strip()), "secret_keyword_count": len(keywords),
        "restricted": bool(restricted),
        "note": "신분증·카드류라 자동 매칭을 하지 않습니다. 관리자가 직접 확인합니다." if restricted else "",
        "notified_lost_ids": waiting,
    }


def register_lost(owner, description, place, lost_date, category="", color=""):
    """분실 신고를 등록한다."""
    lost_date = _date(lost_date, "잃어버린 날짜").isoformat()
    category = kb.norm_category(category, description)
    color = kb.norm_color(color, description)
    buildings = kb.resolve_buildings(place)
    with db() as con:
        cur = con.execute(
            "INSERT INTO lost (created_at, owner, raw_text, category, color, place, buildings, lost_date, description)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (now(), owner, description, category, color, place, json.dumps(buildings, ensure_ascii=False),
             lost_date, description))
        lost_id = cur.lastrowid
    return {
        "lost_id": lost_id, "category": category, "color": color, "buildings": buildings,
        "search_buildings": kb.expand_buildings(buildings), "lost_date": lost_date,
        "restricted": category in kb.RESTRICTED,
    }


# ---------------------------------------------------------------- 후보 검색

def _filter(con, lost):
    """분류, 기간, 장소(별칭과 가까운 건물)로 후보를 거른다. 반환된 물건은 뺀다."""
    if lost["category"] in kb.RESTRICTED:
        return []
    lost_date = dt.date.fromisoformat(lost["lost_date"])
    lost_buildings = json.loads(lost["buildings"] or "[]")
    search_buildings = kb.expand_buildings(lost_buildings)
    out = []
    for f in con.execute("SELECT * FROM found WHERE status='보관중' AND restricted=0"):
        if kb.OTHER not in (f["category"], lost["category"]) and f["category"] != lost["category"]:
            continue
        days = (dt.date.fromisoformat(f["found_date"]) - lost_date).days
        if days < -1 or days > 30:
            continue
        f_buildings = json.loads(f["buildings"] or "[]")
        same = bool(set(f_buildings) & set(lost_buildings))
        near = bool(set(f_buildings) & set(search_buildings))
        if lost_buildings and f_buildings and not near:
            continue
        score = (2 if same else 1 if near else 0)
        score += 2 if f["color"] and f["color"] == lost["color"] else 0
        score += 1 if f["category"] == lost["category"] else 0
        score += max(0, 3 - abs(days)) / 3
        out.append((score, f))
    out.sort(key=lambda x: (-x[0], x[1]["id"]))
    return out[:5]


def search_candidates(lost_id):
    """분실 신고에 맞는 후보를 찾아 공개 정보만 돌려준다."""
    lost_id = _int(lost_id, "lost_id")
    with db() as con:
        lost = _row(con, "lost", lost_id)
        hits = _filter(con, lost)
        con.execute("DELETE FROM candidates WHERE lost_id=?", (lost_id,))
        for score, f in hits:
            con.execute("INSERT INTO candidates (lost_id, found_id, score, created_at) VALUES (?,?,?,?)",
                        (lost_id, f["id"], score, now()))
        if lost["status"] in ("접수", "후보있음"):
            con.execute("UPDATE lost SET status=? WHERE id=?", ("후보있음" if hits else "접수", lost_id))
        result = [_public(f) for _, f in hits]
    note = ""
    if lost["category"] in kb.RESTRICTED:
        note = "신분증·카드류는 자동 매칭을 하지 않습니다. 관리자에게 직접 확인하라고 안내하세요."
    elif not result:
        note = "지금은 조건이 맞는 습득물이 없습니다. 새 습득물이 등록되면 다시 찾습니다."
    return {"lost_id": lost_id, "candidates": result, "note": note}


def _notify_waiting(con, found_id):
    """새 습득물이 들어오면, 후보가 없어 기다리던 분실 신고에 알림을 남긴다."""
    notified = []
    for lost in con.execute("SELECT * FROM lost WHERE status='접수'").fetchall():
        if any(f["id"] == found_id for _, f in _filter(con, lost)):
            con.execute("INSERT INTO messages (lost_id, sender, text, created_at) VALUES (?,?,?,?)",
                        (lost["id"], "서비스",
                         "새로 등록된 습득물 중에 조건이 맞는 물건이 있습니다. '다시 찾기'를 눌러 주세요.", now()))
            notified.append(lost["id"])
    return notified


# ---------------------------------------------------------------- 비공개 특징과 주인 확인

def get_secret_features(found_id):
    """습득물의 비공개 특징. 분실자에게 그대로 전하면 안 된다."""
    found_id = _int(found_id, "found_id")
    with db() as con:
        f = _row(con, "found", found_id)
    return {
        "found_id": found_id, "secret_desc": f["secret_desc"],
        "warning": "이 내용은 주인 확인에만 씁니다. 분실자에게 보내는 답변에 낱말 하나도 넣지 마세요.",
    }


def _candidate_keywords(con, lost_id):
    rows = con.execute(
        "SELECT f.secret_keywords FROM candidates c JOIN found f ON f.id=c.found_id WHERE c.lost_id=?",
        (lost_id,)).fetchall()
    out = []
    for r in rows:
        for k in json.loads(r["secret_keywords"] or "[]"):
            if k not in out:
                out.append(k)
    return out


def _fail_count(con, lost_id):
    return con.execute("SELECT COUNT(*) FROM verifications WHERE lost_id=? AND passed=0", (lost_id,)).fetchone()[0]


def _pass(con, lost_id, found_id, answer, admin=None):
    code = f"{secrets.randbelow(10000):04d}"
    con.execute("INSERT INTO verifications (lost_id, found_id, answer, passed, by_admin, created_at) VALUES (?,?,?,?,?,?)",
                (lost_id, found_id, answer, 1, admin, now()))
    con.execute("UPDATE lost SET status='확인통과', verified_found_id=?, pickup_code=? WHERE id=?",
                (found_id, code, lost_id))
    return code


def record_verification(lost_id, found_id, answer):
    """분실자의 확인 답변을 비공개 특징과 대조한다. 판정은 코드가 한다."""
    lost_id, found_id = _int(lost_id, "lost_id"), _int(found_id, "found_id")
    with db() as con:
        lost = _row(con, "lost", lost_id)
        found = _row(con, "found", found_id)
        if lost["status"] == "잠김":
            raise KitError("확인 답변을 세 번 틀려 잠긴 신고입니다. 관리자가 직접 확인해야 합니다.")
        if lost["status"] in ("확인통과", "승인됨", "반환완료"):
            raise KitError("이미 확인을 통과한 신고입니다.")
        if found["status"] != "보관중":
            raise KitError("이미 반환된 물건입니다.")
        if not con.execute("SELECT 1 FROM candidates WHERE lost_id=? AND found_id=?", (lost_id, found_id)).fetchone():
            raise KitError("이 신고의 후보에 없는 물건입니다.")
        keywords = json.loads(found["secret_keywords"] or "[]")
        if not keywords:
            return {"passed": False, "manual_required": True,
                    "message": "등록된 비공개 특징이 없어 자동 확인을 할 수 없습니다. 관리자가 직접 확인합니다."}
        need = min(2, len(keywords))
        if kb.matched_count(answer, keywords) >= need:
            code = _pass(con, lost_id, found_id, answer)
            return {"passed": True, "pickup_code": code,
                    "message": "확인을 통과했습니다. 수령 코드를 관리자에게 보여 주세요."}
        con.execute("INSERT INTO verifications (lost_id, found_id, answer, passed, created_at) VALUES (?,?,?,?,?)",
                    (lost_id, found_id, answer, 0, now()))
        left = MAX_FAILS - _fail_count(con, lost_id)
        if left <= 0:
            con.execute("UPDATE lost SET status='잠김' WHERE id=?", (lost_id,))
            return {"passed": False, "attempts_left": 0, "locked": True,
                    "message": "세 번 틀려 신고를 잠갔습니다. 관리자가 직접 확인합니다."}
        return {"passed": False, "attempts_left": left,
                "message": f"등록된 특징과 맞지 않습니다. 남은 기회 {left}번."}


def manual_verify(lost_id, found_id, admin):
    """관리자가 물건과 사람을 직접 보고 확인을 통과시킨다. (잠긴 신고, 비공개 특징이 없는 물건)"""
    lost_id, found_id = _int(lost_id, "lost_id"), _int(found_id, "found_id")
    with db() as con:
        lost = _row(con, "lost", lost_id)
        found = _row(con, "found", found_id)
        if lost["status"] in ("확인통과", "승인됨", "반환완료"):
            raise KitError("이미 확인을 통과한 신고입니다.")
        if found["status"] != "보관중":
            raise KitError("이미 반환된 물건입니다.")
        code = _pass(con, lost_id, found_id, "(관리자 직접 확인)", admin)
    return {"passed": True, "pickup_code": code}


def approve_return(lost_id, found_id, admin, pickup_code):
    """관리자가 수령 코드를 확인하고 반환을 승인한다."""
    lost_id, found_id = _int(lost_id, "lost_id"), _int(found_id, "found_id")
    with db() as con:
        lost = _row(con, "lost", lost_id)
        _row(con, "found", found_id)
        if lost["verified_found_id"] != found_id or lost["status"] not in ("확인통과", "승인됨"):
            raise KitError("주인 확인을 통과하지 않아 승인할 수 없습니다.")
        if str(pickup_code).strip() != str(lost["pickup_code"]):
            raise KitError("수령 코드가 맞지 않습니다.")
        con.execute("INSERT INTO approvals (lost_id, found_id, admin, created_at) VALUES (?,?,?,?)",
                    (lost_id, found_id, admin, now()))
        con.execute("UPDATE lost SET status='승인됨' WHERE id=?", (lost_id,))
    return {"approved": True, "lost_id": lost_id, "found_id": found_id}


def return_blockers(lost_id, found_id):
    """반환을 기록하면 안 되는 이유 목록. 비어 있으면 기록해도 된다. (반환 Hook이 쓴다)"""
    try:
        lost_id, found_id = int(lost_id), int(found_id)
    except (TypeError, ValueError):
        return ["lost_id와 found_id가 숫자가 아님"]
    reasons = []
    with db() as con:
        lost = con.execute("SELECT * FROM lost WHERE id=?", (lost_id,)).fetchone()
        found = con.execute("SELECT * FROM found WHERE id=?", (found_id,)).fetchone()
        if lost is None:
            reasons.append(f"분실 신고 #{lost_id} 없음")
        if found is None:
            reasons.append(f"습득물 #{found_id} 없음")
        if lost is None or found is None:
            return reasons
        if found["status"] == "반환완료":
            reasons.append("이미 반환된 물건")
        if not con.execute("SELECT 1 FROM verifications WHERE lost_id=? AND found_id=? AND passed=1",
                           (lost_id, found_id)).fetchone():
            reasons.append("소유자 확인 미통과")
        if not con.execute("SELECT 1 FROM approvals WHERE lost_id=? AND found_id=?", (lost_id, found_id)).fetchone():
            reasons.append("관리자 승인 없음")
    return reasons


def mark_returned(lost_id, found_id, note=""):
    """반환을 기록한다. 조건 검사는 이 도구가 아니라 반환 Hook이 실행 직전에 한다."""
    lost_id, found_id = _int(lost_id, "lost_id"), _int(found_id, "found_id")
    with db() as con:
        _row(con, "lost", lost_id)
        _row(con, "found", found_id)
        con.execute("UPDATE found SET status='반환완료' WHERE id=?", (found_id,))
        con.execute("UPDATE lost SET status='반환완료' WHERE id=?", (lost_id,))
        con.execute("INSERT INTO returns (lost_id, found_id, note, created_at) VALUES (?,?,?,?)",
                    (lost_id, found_id, note, now()))
        con.execute("DELETE FROM candidates WHERE found_id=? AND lost_id<>?", (found_id, lost_id))
    return {"returned": True, "lost_id": lost_id, "found_id": found_id}


# ---------------------------------------------------------------- 대화

def send_reply(lost_id, text, ranked_found_ids=None):
    """분실자 화면에 답변을 올린다. 유출 검사는 답변 Hook이 실행 직전에 한다."""
    lost_id = _int(lost_id, "lost_id")
    text = (text or "").strip()
    if not text:
        raise KitError("보낼 내용이 비어 있습니다.")
    with db() as con:
        _row(con, "lost", lost_id)
        con.execute("INSERT INTO messages (lost_id, sender, text, created_at) VALUES (?,?,?,?)",
                    (lost_id, "서비스", text, now()))
        for rank, fid in enumerate(ranked_found_ids or [], start=1):
            try:
                con.execute("UPDATE candidates SET model_rank=? WHERE lost_id=? AND found_id=?",
                            (rank, lost_id, int(fid)))
            except (TypeError, ValueError):
                pass
    return {"sent": True, "lost_id": lost_id}


def add_user_message(lost_id, text):
    with db() as con:
        con.execute("INSERT INTO messages (lost_id, sender, text, created_at) VALUES (?,?,?,?)",
                    (lost_id, "분실자", text.strip(), now()))


def reply_leaks(lost_id, text):
    """답변에 들어 있는, 이 신고 후보들의 비공개 핵심 낱말. (답변 Hook이 쓴다)"""
    with db() as con:
        keywords = _candidate_keywords(con, int(lost_id))
    return kb.leaked_keywords(text, keywords)


def get_history(lost_id):
    """분실 신고 한 건의 상태, 후보(공개 정보), 대화, 확인·승인·반환 기록."""
    lost_id = _int(lost_id, "lost_id")
    with db() as con:
        lost = _row(con, "lost", lost_id)
        cands = con.execute(
            "SELECT f.*, c.model_rank, c.score FROM candidates c JOIN found f ON f.id=c.found_id"
            " WHERE c.lost_id=? ORDER BY c.model_rank IS NULL, c.model_rank, c.score DESC", (lost_id,)).fetchall()
        msgs = con.execute("SELECT sender, text, created_at FROM messages WHERE lost_id=? ORDER BY id",
                           (lost_id,)).fetchall()
        fails = _fail_count(con, lost_id)
        approved = con.execute("SELECT 1 FROM approvals WHERE lost_id=?", (lost_id,)).fetchone() is not None
    return {
        "lost_id": lost_id, "owner": lost["owner"], "status": lost["status"],
        "category": lost["category"], "color": lost["color"],
        "buildings": json.loads(lost["buildings"] or "[]"), "lost_date": lost["lost_date"],
        "description": lost["description"],
        "candidates": [dict(_public(c), model_rank=c["model_rank"]) for c in cands],
        "messages": [dict(m) for m in msgs],
        "verification": {"passed": lost["status"] in ("확인통과", "승인됨", "반환완료"),
                         "verified_found_id": lost["verified_found_id"], "failed_attempts": fails,
                         "locked": lost["status"] == "잠김"},
        "approved": approved, "returned": lost["status"] == "반환완료",
    }


# ---------------------------------------------------------------- 기록과 화면용 조회

def log_hook(hook, decision, reason, detail=""):
    with db() as con:
        con.execute("INSERT INTO hook_log (created_at, hook, decision, reason, detail) VALUES (?,?,?,?,?)",
                    (now(), hook, decision, reason, detail))


def log_run(skill, ok, seconds, summary):
    with db() as con:
        con.execute("INSERT INTO runs (created_at, skill, ok, seconds, summary) VALUES (?,?,?,?,?)",
                    (now(), skill, 1 if ok else 0, seconds, (summary or "")[:2000]))


def rows(table, where="", args=(), order="id DESC", limit=200):
    if table not in TABLES:
        raise KitError("없는 표입니다.")
    sql = f"SELECT * FROM {table} {('WHERE ' + where) if where else ''} ORDER BY {order} LIMIT {int(limit)}"
    with db() as con:
        return [dict(r) for r in con.execute(sql, args).fetchall()]


def pickup_code(lost_id):
    with db() as con:
        return _row(con, "lost", int(lost_id))["pickup_code"]


def reset():
    with db() as con:
        for t in TABLES:
            con.execute(f"DELETE FROM {t}")
        con.execute("DELETE FROM sqlite_sequence")


def seed():
    """samples/seed_found.json의 가상 습득물을 넣는다."""
    items = json.loads((ROOT / "samples" / "seed_found.json").read_text(encoding="utf-8"))
    return [register_found(finder="시연", **item)["found_id"] for item in items]
