"""Hook 1: 분실자에게 가는 답변에 비공개 특징이 섞이면 내보내지 않는다.

send_reply 도구가 실행되기 직전에 Claude Code가 이 파일을 실행한다.
종료 코드 2로 끝내면 도구 실행이 막히고, 표준 오류의 글이 Claude에게 전달된다.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
NAME = "답변 유출 검사"


def block(reason, detail=""):
    try:
        from lostfound import core
        core.log_hook(NAME, "차단", reason, detail)
    except Exception:
        pass
    sys.stderr.buffer.write(("차단: " + reason + "\n").encode("utf-8"))
    sys.exit(2)


def main():
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        args = data.get("tool_input") or {}
        from lostfound import core
        leaks = core.reply_leaks(args.get("lost_id"), args.get("text", ""))
    except Exception as e:  # 검사를 못 하면 내보내지 않는다
        block(f"유출 검사를 하지 못해 답변을 내보내지 않았습니다. ({type(e).__name__}: {e})")
    if leaks:
        block("답변에 비공개 특징이 들어 있습니다(" + ", ".join(leaks) + "). 이 낱말과 그것을 암시하는 표현을 모두 빼고 "
              "다시 써서 send_reply를 호출하세요. 고쳐 쓰기 어려우면 '본인만 알 수 있는 특징을 한 가지 말씀해 주세요.'라고만 물으세요.",
              f"lost_id={args.get('lost_id')} 낱말={leaks} 글={args.get('text', '')[:200]}")
    core.log_hook(NAME, "통과", "비공개 특징 없음", f"lost_id={args.get('lost_id')}")
    sys.exit(0)


if __name__ == "__main__":
    main()
