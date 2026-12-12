"""분실물 MCP 서버 (표준 입출력, JSON-RPC 2.0).

외부 패키지 없이 Python 표준 라이브러리만 쓴다. Claude Code가 이 서버를 실행해
도구 10개로 Knowledge Base와 장부(SQLite)를 읽고 쓴다.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lostfound import core, kbsearch  # noqa: E402

S, I = {"type": "string"}, {"type": "integer"}


def _schema(props, required):
    return {"type": "object", "properties": props, "required": required}


TOOLS = {
    "search_kb": (kbsearch.search,
                  "Knowledge Base에서 기준을 찾는다: 건물 별칭, 물품 분류, 공개·비공개 기준, 답변 규칙, 반환 규칙.",
                  _schema({"query": dict(S, description="찾을 내용. 예: '공개 정보와 비공개 특징을 나누는 기준'")},
                          ["query"])),
    "register_found": (core.register_found,
                       "습득물을 등록한다. 공개 설명과 비공개 특징을 나눠서 넘긴다. 장소 별칭과 분류는 서버가 정리한다.",
                       _schema({
                           "finder": dict(S, description="습득자 닉네임"),
                           "description": dict(S, description="습득자가 쓴 글 원문"),
                           "place": dict(S, description="발견한 장소 (쓴 그대로)"),
                           "found_date": dict(S, description="발견한 날짜 YYYY-MM-DD"),
                           "category": dict(S, description="물품 분류. 예: 이어폰, 지갑, 텀블러"),
                           "color": dict(S, description="겉에서 보이는 대표 색"),
                           "public_desc": dict(S, description="공개 설명 한 줄. 비공개 특징의 낱말을 넣지 않는다."),
                           "secret_desc": dict(S, description="주인만 알 수 있는 비공개 특징. 없으면 빈 글."),
                           "secret_keywords": {"type": "array", "items": S,
                                               "description": "비공개 특징의 핵심 낱말 2~5개 (조사 없이)"},
                       }, ["finder", "description", "place", "found_date", "category", "public_desc"])),
    "register_lost": (core.register_lost, "분실 신고를 등록한다.",
                      _schema({
                          "owner": dict(S, description="분실자 닉네임"),
                          "description": dict(S, description="분실자가 쓴 글 원문"),
                          "place": dict(S, description="잃어버린 장소 (쓴 그대로)"),
                          "lost_date": dict(S, description="잃어버린 날짜 YYYY-MM-DD"),
                          "category": dict(S, description="물품 분류. 예: 이어폰, 지갑, 텀블러"),
                          "color": dict(S, description="대표 색"),
                      }, ["owner", "description", "place", "lost_date", "category"])),
    "search_candidates": (core.search_candidates,
                          "분실 신고에 맞는 습득물 후보를 분류·기간·장소로 걸러 공개 정보만 돌려준다. 반환된 물건은 빠진다.",
                          _schema({"lost_id": I}, ["lost_id"])),
    "get_secret_features": (core.get_secret_features,
                            "습득물의 비공개 특징을 읽는다. 확인 질문을 만들 때만 쓰고, 분실자에게 보내는 글에 넣지 않는다.",
                            _schema({"found_id": I}, ["found_id"])),
    "record_verification": (core.record_verification,
                            "분실자의 확인 답변을 비공개 특징과 대조해 통과 여부를 기록한다. 세 번 틀리면 신고가 잠긴다.",
                            _schema({"lost_id": I, "found_id": I, "answer": dict(S, description="분실자의 답변 원문")},
                                    ["lost_id", "found_id", "answer"])),
    "approve_return": (core.approve_return, "관리자가 수령 코드를 확인하고 반환을 승인한다.",
                       _schema({"lost_id": I, "found_id": I, "admin": dict(S, description="관리자 이름"),
                                "pickup_code": dict(S, description="분실자가 보여 준 수령 코드")},
                               ["lost_id", "found_id", "admin", "pickup_code"])),
    "mark_returned": (core.mark_returned,
                      "반환을 기록한다. 실행 직전에 Hook이 주인 확인과 관리자 승인을 검사하고, 없으면 막는다.",
                      _schema({"lost_id": I, "found_id": I, "note": dict(S, description="반환 메모")},
                              ["lost_id", "found_id"])),
    "get_history": (core.get_history, "분실 신고 한 건의 상태, 후보(공개 정보), 대화, 확인·승인·반환 기록을 읽는다.",
                    _schema({"lost_id": I}, ["lost_id"])),
    "send_reply": (core.send_reply,
                   "분실자 화면에 답변을 올린다. 분실자에게 말하는 유일한 방법이다. 실행 직전에 Hook이 비공개 특징 유출을 검사한다.",
                   _schema({"lost_id": I, "text": dict(S, description="분실자에게 보일 글"),
                            "ranked_found_ids": {"type": "array", "items": I,
                                                 "description": "가능성이 높은 순서의 후보 found_id 목록"}},
                           ["lost_id", "text"])),
}


def call_tool(name, args):
    if name not in TOOLS:
        return {"content": [{"type": "text", "text": f"없는 도구입니다: {name}"}], "isError": True}
    try:
        result = TOOLS[name][0](**(args or {}))
        return {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]}
    except core.KitError as e:
        return {"content": [{"type": "text", "text": f"오류: {e}"}], "isError": True}
    except TypeError as e:
        return {"content": [{"type": "text", "text": f"오류: 인자가 맞지 않습니다. {e}"}], "isError": True}
    except Exception as e:  # 장부 기록 실패 등
        return {"content": [{"type": "text", "text": f"오류: 처리하지 못했습니다. {type(e).__name__}: {e}"}],
                "isError": True}


def handle(msg):
    method, params = msg.get("method"), msg.get("params") or {}
    if method == "initialize":
        return {"protocolVersion": params.get("protocolVersion", "2024-11-05"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "lostfound", "version": "1.0.0"}}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [{"name": n, "description": d, "inputSchema": s} for n, (_, d, s) in TOOLS.items()]}
    if method == "tools/call":
        return call_tool(params.get("name"), params.get("arguments"))
    raise LookupError(method)


def main():
    for line in sys.stdin.buffer:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line.decode("utf-8"))
        except ValueError:
            continue
        if "id" not in msg:  # 알림에는 답하지 않는다
            continue
        try:
            reply = {"jsonrpc": "2.0", "id": msg["id"], "result": handle(msg)}
        except LookupError:
            reply = {"jsonrpc": "2.0", "id": msg["id"],
                     "error": {"code": -32601, "message": f"Method not found: {msg.get('method')}"}}
        sys.stdout.buffer.write(json.dumps(reply, ensure_ascii=False).encode("utf-8") + b"\n")
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
