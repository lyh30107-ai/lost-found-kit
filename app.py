"""캠퍼스 분실물 매칭 서비스 (Streamlit).

실행:  python3 -m streamlit run app.py --server.port 8501 --server.address 0.0.0.0
화면의 버튼은 agent.py를 거쳐 Claude Code의 Skill을 실행한다. 결과는 장부(SQLite)에서 읽어 보여 준다.
"""
import datetime as dt
import html
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path

import streamlit as st

import agent
from lostfound import core, kbsearch

ROOT = Path(__file__).resolve().parent
APP_VERSION = "2026-12-13 v4 (일반 표)"
st.set_page_config(page_title="캠퍼스 분실물 매칭", page_icon="🔎", layout="wide", initial_sidebar_state="collapsed")

# ---------------------------------------------------------------- 모양
# 아이콘 글꼴이 안 불러와지는 브라우저가 있어 Streamlit 아이콘 대신 이모지만 쓴다.

CSS = """
<style>
.block-container {max-width: 1040px; padding-top: 2.2rem; padding-bottom: 4rem;}
[data-testid="stVerticalBlock"]:has(> .element-container .lf-cardmark) {background: #FFFFFF;
  border-radius: 16px !important; border-color: #E3E7EF !important; box-shadow: 0 1px 3px rgba(20, 30, 60, .06);}
.element-container:has(.lf-cardmark) {display: none;}
.lf-hero {background: linear-gradient(120deg, #3B5BDB 0%, #6741D9 100%); color: #fff; border-radius: 20px;
  padding: 26px 30px; margin-bottom: 14px;}
.lf-hero h1 {color: #fff; font-size: 1.7rem; margin: 0 0 6px 0; padding: 0; font-weight: 800; letter-spacing: -.02em;}
.lf-hero p {margin: 0; opacity: .92; font-size: .98rem; line-height: 1.55;}
.lf-title {font-size: 1.12rem; font-weight: 750; margin: 2px 0 2px 0; letter-spacing: -.01em;}
.lf-sub {color: #6B7385; font-size: .88rem; margin: 0 0 6px 0; line-height: 1.5;}
.lf-badge {display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: .78rem; font-weight: 700;
  vertical-align: middle; margin-left: 6px; white-space: nowrap;}
.lf-gray {background: #EEF0F4; color: #4B5563;} .lf-blue {background: #E7EDFF; color: #2F4AC0;}
.lf-green {background: #E3F6EA; color: #17794A;} .lf-amber {background: #FFF1CC; color: #8A5A00;}
.lf-red {background: #FDE8E8; color: #B42318;} .lf-dark {background: #1F2430; color: #fff;}
.lf-steps {display: flex; gap: 6px; margin: 10px 0 12px 0; flex-wrap: wrap;}
.lf-step {flex: 1 1 0; min-width: 92px; text-align: center; padding: 8px 6px; border-radius: 12px; font-size: .8rem;
  font-weight: 650; background: #F1F3F8; color: #9AA1B2; border: 1.5px solid transparent;}
.lf-step.done {background: #E7EDFF; color: #2F4AC0;}
.lf-step.now {background: #fff; color: #2F4AC0; border-color: #3B5BDB;}
.lf-step.stop {background: #FDE8E8; color: #B42318; border-color: #F3B4B4;}
.lf-item {display: flex; gap: 12px; align-items: center; padding: 11px 14px; border: 1px solid #E3E7EF;
  border-radius: 14px; margin-bottom: 8px; background: #FBFCFE;}
.lf-emoji {font-size: 1.5rem; width: 42px; height: 42px; display: flex; align-items: center; justify-content: center;
  background: #EEF1F8; border-radius: 12px; flex: none;}
.lf-item b {font-size: .96rem;} .lf-meta {color: #6B7385; font-size: .82rem; margin-top: 2px;}
.lf-box {border-radius: 14px; padding: 12px 14px; min-height: 84px; margin-bottom: 6px; font-size: .9rem; line-height: 1.55;}
.lf-box .cap {font-size: .76rem; font-weight: 750; letter-spacing: .02em; margin-bottom: 4px;}
.lf-public {background: #EEF4FF; border: 1px solid #D5E2FF;} .lf-public .cap {color: #2F4AC0;}
.lf-secret {background: #FFF7E0; border: 1px solid #F6E2A8;} .lf-secret .cap {color: #8A5A00;}
.lf-code {background: #E3F6EA; border: 1px solid #BFE8CE; border-radius: 16px; padding: 14px 18px; margin: 6px 0 4px 0;}
.lf-code .num {font-size: 2rem; font-weight: 800; letter-spacing: .28em; color: #17794A;}
.lf-role {background: #fff; border: 1px solid #E3E7EF; border-radius: 16px; padding: 16px; height: 100%;}
.lf-role .e {font-size: 1.6rem;} .lf-role b {display: block; margin: 6px 0 4px 0;}
.lf-role span {color: #6B7385; font-size: .86rem; line-height: 1.5;}
.lf-check {font-size: .86rem; color: #4B5563; margin: 4px 0 8px 0;}
.lf-tablewrap {overflow-x: auto; border: 1px solid #E3E7EF; border-radius: 14px; background: #fff; margin-bottom: 14px;}
.lf-table {width: 100%; border-collapse: collapse; font-size: .84rem;}
.lf-table th {text-align: left; background: #F3F5FA; color: #4B5563; font-weight: 700; padding: 9px 12px;
  white-space: nowrap; border-bottom: 1px solid #E3E7EF;}
.lf-table td {padding: 9px 12px; border-bottom: 1px solid #EEF0F4; vertical-align: top; line-height: 1.5;}
.lf-table tr:last-child td {border-bottom: none;}
.lf-table td.nw {white-space: nowrap;}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)

EMOJI = {"이어폰": "🎧", "지갑": "👛", "휴대폰": "📱", "노트북·태블릿": "💻", "충전기": "🔌", "가방": "🎒",
         "텀블러": "🥤", "우산": "☂️", "의류": "🧥", "필기구": "✏️", "열쇠": "🔑", "안경": "👓", "신분증·카드": "🪪"}
TONE = {"접수": "gray", "후보있음": "blue", "확인통과": "green", "승인됨": "green", "반환완료": "dark",
        "잠김": "red", "보관중": "blue"}
STEPS = ["① 신고 접수", "② 후보 찾음", "③ 주인 확인", "④ 관리자 승인", "⑤ 반환 완료"]
STEP_AT = {"접수": 0, "후보있음": 1, "잠김": 2, "확인통과": 2, "승인됨": 3, "반환완료": 4}
ROLES = {"분실자": "🙋 분실자", "습득자": "📦 습득자", "관리자": "🛠️ 관리자"}


def esc(value):
    """사용자가 쓴 글을 HTML에 넣기 전에 반드시 거친다."""
    return html.escape(str(value if value is not None else ""))


def show(markup):
    st.markdown(markup, unsafe_allow_html=True)


def card(parent=st):
    """흰 카드. 테두리 상자 안에 표식을 넣어 CSS가 이 상자만 꾸미게 한다."""
    box = parent.container(border=True)
    box.markdown('<span class="lf-cardmark"></span>', unsafe_allow_html=True)
    return box


def badge(text, tone=None):
    return f'<span class="lf-badge lf-{tone or TONE.get(text, "gray")}">{esc(text)}</span>'


def title(text, sub="", extra=""):
    show(f'<div class="lf-title">{esc(text)}{extra}</div>' + (f'<div class="lf-sub">{esc(sub)}</div>' if sub else ""))


def hero(heading, text):
    show(f'<div class="lf-hero"><h1>{esc(heading)}</h1><p>{esc(text)}</p></div>')


def stepper(status):
    at = STEP_AT.get(status, 0)
    parts = []
    for i, name in enumerate(STEPS):
        if status == "잠김" and i == at:
            cls, name = "stop", "③ 확인 잠김"
        elif i < at or status == "반환완료":
            cls = "done"
        elif i == at:
            cls = "now"
        else:
            cls = ""
        parts.append(f'<div class="lf-step {cls}">{esc(name)}</div>')
    show('<div class="lf-steps">' + "".join(parts) + "</div>")


def item_card(category, heading, meta, extra=""):
    show(f'<div class="lf-item"><div class="lf-emoji">{EMOJI.get(category, "📦")}</div>'
         f'<div><b>{esc(heading)}</b>{extra}<div class="lf-meta">{esc(meta)}</div></div></div>')


def table(rows):
    """표를 일반 HTML로 그린다.

    st.dataframe은 따로 내려받는 화면 조각이 필요해서, 중계 주소(code-server의 /proxy/8501/)로 열면
    'Unable to preload CSS' 오류가 난다. 일반 HTML 표는 그 영향을 받지 않는다.
    """
    if not rows:
        st.caption("기록이 없습니다.")
        return
    cols = list(rows[0])
    head = "".join(f"<th>{esc(c)}</th>" for c in cols)
    body = ""
    for r in rows:
        cells = "".join(f'<td class="{"nw" if len(str(r[c] if r[c] is not None else "")) <= 22 else ""}">{esc(r[c])}</td>'
                        for c in cols)
        body += f"<tr>{cells}</tr>"
    show(f'<div class="lf-tablewrap"><table class="lf-table"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>')


def place_of(row):
    return ", ".join(json.loads(row["buildings"] or "[]")) or row["place"] or "장소 모름"


# ---------------------------------------------------------------- 동작

def admin_code():
    """관리자 코드. 환경 변수가 없으면 처음 실행할 때 만들어 data/.admin_code에 둔다."""
    if os.environ.get("LOSTFOUND_ADMIN_CODE"):
        return os.environ["LOSTFOUND_ADMIN_CODE"]
    path = core.db_path().parent / ".admin_code"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{secrets.randbelow(10**6):06d}", encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


def run(label, fn, *args):
    """Skill을 실행하고 결과를 세션에 남긴다."""
    with st.spinner(f"{label} 실행 중입니다. 10~40초쯤 걸립니다."):
        result = fn(*args)
    st.session_state["last_run"] = dict(result, label=label)
    return result


def show_last_run(show_text):
    r = st.session_state.pop("last_run", None)
    if not r:
        return
    if r["ok"]:
        st.success(f"✅ {r['label']} 완료 ({r['seconds']}초)")
    else:
        st.error(f"⚠️ {r['label']} 실패 ({r['seconds']}초)")
    if show_text or not r["ok"]:
        st.caption(r["text"][:800])


def note(key, kind, text):
    """다음 화면에서 그 카드 안에 한 번 보여 줄 알림을 남긴다. kind: ok, bad, warn"""
    st.session_state[f"note_{key}"] = (kind, text)


def show_note(key):
    item = st.session_state.pop(f"note_{key}", None)
    if item:
        {"ok": st.success, "bad": st.error, "warn": st.warning}.get(item[0], st.info)(item[1])


def run_here(key, label, fn, *args):
    """Skill을 실행하고 결과 알림을 누른 버튼이 있는 카드 안에 남긴다."""
    r = run(label, fn, *args)
    st.session_state.pop("last_run", None)
    if r["ok"]:
        note(key, "ok", f"✅ {label} 완료 ({r['seconds']}초)")
    else:
        note(key, "bad", f"⚠️ {label} 실패 ({r['seconds']}초): {r['text'][:300]}")
    return r


def hook_check(script, tool_input):
    """Hook 파일을 Claude Code가 부르는 방식 그대로 실행해 본다. (관리자 화면의 Hook 시험)"""
    p = subprocess.run([sys.executable, str(ROOT / "hooks" / script)],
                       input=json.dumps({"tool_name": "시험", "tool_input": tool_input}).encode("utf-8"),
                       capture_output=True, env=dict(os.environ, LOSTFOUND_DB=str(core.db_path()), PYTHONUTF8="1"))
    return p.returncode, p.stderr.decode("utf-8", "replace").strip()


# ---------------------------------------------------------------- 들어가기

hero("🔎 캠퍼스 분실물 매칭",
     "잃어버린 물건과 주운 물건을 이어 줍니다. 주인만 아는 특징은 공개하지 않고, 주인 확인과 관리자 승인을 거친 뒤에만 반환을 기록합니다.")

need = os.environ.get("LOSTFOUND_ACCESS_CODE", "")
with card():
    cols = st.columns([2, 3, 2] if need else [2, 3])
    nick = cols[0].text_input("닉네임", max_chars=20, placeholder="예: 지민",
                              help="연락처는 받지 않습니다. 닉네임으로만 구분합니다.").strip()
    role = cols[1].radio("역할", list(ROLES), format_func=ROLES.get, horizontal=True)
    if need and cols[2].text_input("접속 코드", type="password") != need:
        st.info("접속 코드를 입력하세요.")
        st.stop()

if not nick:
    c1, c2, c3 = st.columns(3)
    for col, (e, name, text) in zip((c1, c2, c3), [
        ("🙋", "분실자", "잃어버린 물건을 신고하면 후보를 찾아 드립니다. 본인만 아는 특징으로 주인임을 확인합니다."),
        ("📦", "습득자", "주운 물건을 글로 신고합니다. 스티커나 이름 같은 특징은 공개하지 않고 따로 보관합니다."),
        ("🛠️", "관리자", "수령 코드를 확인해 승인하고 반환을 기록합니다. 조건이 안 되면 Hook이 막습니다."),
    ]):
        with col:
            show(f'<div class="lf-role"><div class="e">{e}</div><b>{name}</b><span>{text}</span></div>')
    st.info("위에 닉네임을 쓰고 역할을 고르면 시작합니다. 가상 데이터로 시연하는 서비스이니 실제 개인정보는 쓰지 마세요.")
    st.stop()

today = dt.date.today()

# ---------------------------------------------------------------- 습득자

if role == "습득자":
    with card():
        title("📦 습득 신고", "주운 물건을 적어 주세요. 스티커, 이름, 흠집 같은 특징은 주인 확인에만 쓰고 공개하지 않습니다.")
        with st.form("found", border=False):
            text = st.text_area("주운 물건 설명",
                                placeholder="검정 무선 이어폰 케이스를 주웠어요. 뚜껑 안쪽에 노란 별 스티커가 붙어 있어요.")
            c1, c2 = st.columns(2)
            place = c1.text_input("발견한 장소", placeholder="2공 1층 로비")
            date = c2.date_input("발견한 날짜", today, max_value=today)
            go = st.form_submit_button("신고 등록 (/intake)", type="primary")
        if go:
            if len(text.strip()) < 5 or not place.strip():
                st.warning("설명과 장소를 적어 주세요.")
            else:
                run("/intake", agent.intake, nick, text.strip(), place.strip(), date.isoformat())
        show_last_run(show_text=True)

    mine = core.rows("found", "finder=?", (nick,))
    title(f"내가 등록한 습득물 {len(mine)}건")
    if not mine:
        st.caption("아직 없습니다.")
    for f in mine:
        with card():
            title(f"{EMOJI.get(f['category'], '📦')} #{f['id']} {f['public_desc']}", extra=badge(f["status"]))
            c1, c2 = st.columns(2)
            with c1:
                show('<div class="lf-box lf-public"><div class="cap">🌐 공개 정보 · 누구나 볼 수 있음</div>'
                     f'{esc(f["category"])} · {esc(f["color"] or "색 없음")}<br>{esc(place_of(f))} · {esc(f["found_date"])}</div>')
            with c2:
                show('<div class="lf-box lf-secret"><div class="cap">🔒 비공개 특징 · 주인 확인에만 사용</div>'
                     f'{esc(f["secret_desc"] or "없음")}</div>')
            if f["restricted"]:
                st.info("신분증·카드류라 자동 매칭을 하지 않습니다. 관리자가 직접 확인합니다.")

# ---------------------------------------------------------------- 분실자

elif role == "분실자":
    # 접는 상자(expander)는 아이콘 글꼴이 안 불러와지면 제목과 글자가 겹쳐서 쓰지 않는다
    with card():
        title("🙋 새 분실 신고", "잃어버린 물건을 편하게 적어 주세요. 표현이 달라도 같은 물건을 찾아 드립니다.")
        with st.form("lost", border=False):
            text = st.text_area("잃어버린 물건 설명", placeholder="까만 에어팟을 잃어버렸어요.")
            c1, c2 = st.columns(2)
            place = c1.text_input("잃어버린 장소", placeholder="공학관")
            date = c2.date_input("잃어버린 날짜", today, max_value=today)
            go = st.form_submit_button("신고하고 후보 찾기 (/match)", type="primary")
        if go:
            if len(text.strip()) < 3:
                st.warning("설명을 적어 주세요.")
            else:
                run("/match", agent.match_new, nick, text.strip(), place.strip(), date.isoformat())
        show_last_run(show_text=False)

    for lost in core.rows("lost", "owner=?", (nick,)):
        key = f"lost{lost['id']}"
        h = core.get_history(lost["id"])
        with card():
            title(f"신고 #{lost['id']}", f"{lost['description']} · {lost['place'] or '장소 모름'} · {lost['lost_date']}",
                  extra=badge(h["status"]))
            stepper(h["status"])
            for m in h["messages"]:
                service = m["sender"] == "서비스"
                with st.chat_message("assistant" if service else "user", avatar="🔎" if service else "🙋"):
                    st.write(m["text"])
            if h["returned"]:
                st.session_state.pop(f"note_{key}", None)
                st.success("🎉 반환이 끝난 신고입니다.")
                continue
            if h["verification"]["passed"]:
                st.session_state.pop(f"note_{key}", None)
                show('<div class="lf-code">✅ 주인 확인을 통과했습니다. 아래 수령 코드를 관리자에게 보여 주세요.'
                     f'<div class="num">{esc(lost["pickup_code"])}</div></div>')
                if h["approved"]:
                    st.caption("관리자가 승인했습니다. 물건을 받으면 반환이 기록됩니다.")
                continue
            if h["verification"]["locked"]:
                st.session_state.pop(f"note_{key}", None)
                st.error("🔒 확인 답변을 세 번 틀려 신고가 잠겼습니다. 관리자에게 직접 확인받으세요.")
                continue
            if h["candidates"]:
                title("후보", "공개 정보만 보입니다. 내 물건 같으면 아래에서 본인만 아는 특징을 적어 주세요.")
                labels = {}
                for c in h["candidates"]:
                    rank = badge(f"{c['model_rank']}순위", "blue") if c["model_rank"] else ""
                    item_card(c["category"], f"#{c['found_id']} {c['public_desc']}",
                              f"{', '.join(c['buildings']) or '장소 모름'} · {c['found_date']} 발견", rank)
                    labels[c["found_id"]] = f"#{c['found_id']} {c['public_desc']}"
                fails = h["verification"]["failed_attempts"]
                with st.form(f"verify{lost['id']}", border=False, clear_on_submit=True):
                    fid = st.radio("내 물건이라고 생각하는 후보", list(labels), format_func=labels.get, horizontal=True)
                    ans = st.text_input("확인 답변: 본인만 알 수 있는 특징", placeholder="붙여 둔 것, 적어 둔 것, 흠집 등")
                    sent = st.form_submit_button("확인 답변 제출", type="primary")
                # 결과 알림은 답변 칸 바로 아래에 띄운다 (화면 위쪽에 띄우면 보이지 않는다)
                show_note(key)
                st.caption(f"틀린 횟수 {fails}/{core.MAX_FAILS} · 남은 기회 {core.MAX_FAILS - fails}번 · 세 번 틀리면 신고가 잠깁니다.")
                if sent:
                    if not ans.strip():
                        note(key, "warn", "확인 답변을 적고 제출해 주세요.")
                    else:
                        try:
                            res = core.record_verification(lost["id"], fid, ans.strip())
                            if res.get("manual_required"):
                                note(key, "warn", "ℹ️ " + res["message"])
                            elif not res["passed"]:
                                note(key, "bad", f"❌ \"{ans.strip()[:40]}\" 답변은 등록된 특징과 맞지 않습니다. "
                                                 f"남은 기회 {res.get('attempts_left', 0)}번.")
                        except core.KitError as e:
                            note(key, "bad", f"⚠️ {e}")
                    st.rerun()
            else:
                show_note(key)
                st.caption("아직 조건이 맞는 습득물이 없습니다. 새 습득물이 등록되면 알림이 올라옵니다.")
            c1, c2 = st.columns([4, 1])
            with c1.form(f"ask{lost['id']}", clear_on_submit=True, border=False):
                q = st.text_input("추가 질문", placeholder="물건은 어디서 받나요?")
                asked = st.form_submit_button("질문 보내기 (/answer)")
            if asked:
                if q.strip():
                    run_here(key, "/answer", agent.answer, lost["id"], q.strip())
                else:
                    note(key, "warn", "질문을 적고 보내 주세요.")
                st.rerun()
            c2.write("")
            c2.write("")
            if c2.button("다시 찾기 (/match)", key=f"again{lost['id']}"):
                run_here(key, "/match", agent.match_again, lost["id"])
                st.rerun()

# ---------------------------------------------------------------- 관리자

else:
    with card():
        title("🛠️ 관리자", "수령 코드를 확인해 승인하고 반환을 기록합니다.")
        ok = st.text_input("관리자 코드", type="password") == admin_code()
        if not ok:
            st.info("관리자 코드를 입력하세요. 서버의 data/.admin_code 파일에 있습니다.")
    if not ok:
        st.stop()
    show_last_run(show_text=True)

    founds, losts, hook_logs = core.rows("found", limit=500), core.rows("lost", limit=500), core.rows("hook_log", limit=500)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("보관 중인 습득물", sum(1 for f in founds if f["status"] == "보관중"))
    m2.metric("진행 중인 분실 신고", sum(1 for x in losts if x["status"] != "반환완료"))
    m3.metric("반환 완료", sum(1 for f in founds if f["status"] == "반환완료"))
    m4.metric("Hook이 막은 횟수", sum(1 for x in hook_logs if x["decision"] == "차단"))

    tab1, tab2, tab3, tab4 = st.tabs(["✅ 확인·승인·반환", "📦 습득물", "🛡️ Hook 기록과 시험", "⚙️ 설정·시연 데이터"])

    with tab1:
        if not losts:
            st.caption("분실 신고가 없습니다.")
        for lost in losts:
            h = core.get_history(lost["id"])
            with card():
                title(f"신고 #{lost['id']} · {lost['owner']}", lost["description"][:60], extra=badge(h["status"]))
                if not h["candidates"]:
                    st.caption("후보 없음")
                    continue
                opts = {c["found_id"]: f"#{c['found_id']} {c['public_desc']} ({c['status']})" for c in h["candidates"]}
                default = lost["verified_found_id"] if lost["verified_found_id"] in opts else list(opts)[0]
                fid = st.selectbox("습득물", list(opts), index=list(opts).index(default), format_func=opts.get,
                                   key=f"sel{lost['id']}")
                show(f'<div class="lf-check">{"✅" if h["verification"]["passed"] else "⬜"} 주인 확인 '
                     f'(틀린 횟수 {h["verification"]["failed_attempts"]}) &nbsp;·&nbsp; '
                     f'{"✅" if h["approved"] else "⬜"} 관리자 승인 &nbsp;·&nbsp; '
                     f'{"✅" if h["returned"] else "⬜"} 반환 기록</div>')
                key = f"adm{lost['id']}"
                show_note(key)  # 승인·반환 결과는 누른 버튼 바로 위에 띄운다
                c1, c2, c3, c4 = st.columns([1.2, 1, 1.5, 1.5])
                code = c1.text_input("수령 코드", key=f"code{lost['id']}", max_chars=4, placeholder="4자리",
                                     label_visibility="collapsed")
                if c2.button("승인", key=f"ap{lost['id']}"):
                    try:
                        core.approve_return(lost["id"], fid, nick, code)
                        note(key, "ok", "✅ 승인했습니다. 이제 반환 처리를 누를 수 있습니다.")
                    except core.KitError as e:
                        note(key, "bad", f"⚠️ {e}")
                    st.rerun()
                if c3.button("반환 처리 (/return)", key=f"rt{lost['id']}", type="primary",
                             help="조건이 안 되어도 누를 수 있습니다. Hook이 막는지 볼 수 있습니다."):
                    seen = max([x["id"] for x in core.rows("hook_log", limit=1)] or [0])
                    r = run("/return", agent.return_item, lost["id"], fid)
                    st.session_state.pop("last_run", None)
                    blocked = core.rows("hook_log", "id>? AND hook=? AND decision=?", (seen, "반환 조건 검사", "차단"), limit=1)
                    if core.rows("found", "id=? AND status=?", (fid, "반환완료")) and core.get_history(lost["id"])["returned"]:
                        note(key, "ok", f"✅ 반환을 기록했습니다. ({r['seconds']}초)")
                    elif blocked:
                        note(key, "bad", f"🛑 Hook이 반환을 막았습니다. {blocked[0]['reason'].split('. 조건이')[0]}")
                    else:
                        note(key, "bad", f"⚠️ 반환이 기록되지 않았습니다. ({r['seconds']}초) {r['text'][:300]}")
                    st.rerun()
                if c4.button("직접 확인하고 통과", key=f"mv{lost['id']}",
                             help="잠긴 신고나 비공개 특징이 없는 물건을 관리자가 직접 보고 통과시킵니다."):
                    try:
                        res = core.manual_verify(lost["id"], fid, nick)
                        note(key, "ok", f"✅ 통과 처리했습니다. 수령 코드 {res['pickup_code']}")
                    except core.KitError as e:
                        note(key, "bad", f"⚠️ {e}")
                    st.rerun()

    with tab2:
        st.caption("비공개 특징은 이 화면에서만 보입니다.")
        table([{"번호": f["id"], "상태": f["status"], "분류": f"{EMOJI.get(f['category'], '📦')} {f['category']}",
                       "색": f["color"], "건물": place_of(f), "날짜": f["found_date"], "공개 설명": f["public_desc"],
                       "🔒 비공개 특징": f["secret_desc"], "습득자": f["finder"]} for f in founds])

    with tab3:
        title("Hook 기록", "도구가 실행되기 직전에 Hook이 검사한 결과입니다.")
        table([{"시각": x["created_at"], "Hook": x["hook"],
                       "결과": ("🛑 " if x["decision"] == "차단" else "✅ ") + x["decision"],
                       "이유": x["reason"], "대상": x["detail"]} for x in hook_logs[:50]])
        title("Hook 시험", "Claude Code가 도구를 실행하기 직전에 부르는 Hook 파일을 같은 입력으로 직접 실행합니다.")
        c1, c2 = st.columns(2)
        with card(c1):
            with st.form("hk1", border=False):
                st.markdown("**① 답변 유출 검사**")
                lid = st.text_input("신고 번호", "1")
                txt = st.text_area("분실자에게 보낼 답변", "혹시 노란색 스티커가 붙어 있나요?")
                if st.form_submit_button("검사 실행"):
                    rc, msg = hook_check("guard_reply.py", {"lost_id": lid.strip(), "text": txt})
                    (st.error if rc == 2 else st.success)(("🛑 " + msg) if rc == 2 else "✅ 통과: 내보내도 됩니다.")
        with card(c2):
            with st.form("hk2", border=False):
                st.markdown("**② 반환 조건 검사**")
                lid2 = st.text_input("신고 번호 ", "1")
                fid2 = st.text_input("습득물 번호", "1")
                if st.form_submit_button("검사 실행 "):
                    rc, msg = hook_check("guard_return.py", {"lost_id": lid2.strip(), "found_id": fid2.strip()})
                    (st.error if rc == 2 else st.success)(("🛑 " + msg) if rc == 2 else "✅ 통과: 반환을 기록해도 됩니다.")
        title("Skill 실행 기록")
        table([{"시각": x["created_at"], "Skill": "/" + x["skill"], "결과": "✅" if x["ok"] else "⚠️",
                       "초": x["seconds"], "보고": x["summary"][:200]} for x in core.rows("runs", limit=30)])

    with tab4:
        with card():
            title("연결 상태", f"화면 버전: {APP_VERSION}")
            st.write(f"Claude Code: `{agent.claude_path() or '찾지 못함'}` · 모델: "
                     f"`{os.environ.get('LOSTFOUND_MODEL') or 'Claude Code 기본값'}` · Knowledge Base ID: "
                     f"`{kbsearch.config().get('bedrock_kb_id') or '없음 (저장소 문서 사용)'}`")
            q = st.text_input("Knowledge Base 시험 질문", "2공이 어느 건물이야?")
            if st.button("Knowledge Base 조회"):
                res = kbsearch.search(q)
                st.write(f"읽은 곳: **{res['source']}**" + (f" · {res['note']}" if res.get("note") else ""))
                for p in res["passages"]:
                    st.caption(f"[{p['from']}] {p['text'][:300]}")
        with card():
            title("시연 데이터")
            c1, c2 = st.columns(2)
            if c1.button("가상 습득물 12건 넣기"):
                st.success(f"{len(core.seed())}건을 넣었습니다.")
            if c2.checkbox("모든 기록을 지우는 데 동의합니다") and c2.button("모든 기록 지우기"):
                core.reset()
                st.success("지웠습니다.")
