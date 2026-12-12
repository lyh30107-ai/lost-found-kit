"""Hook 2: 주인 확인과 관리자 승인이 없으면 반환을 기록하지 못하게 막는다.

mark_returned 도구가 실행되기 직전에 Claude Code가 이 파일을 실행한다.
종료 코드 2로 끝내면 도구 실행이 막히고, 표준 오류의 글이 Claude에게 전달된다.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
NAME = "반환 조건 검사"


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
        reasons = core.return_blockers(args.get("lost_id"), args.get("found_id"))
    except Exception as e:  # 검사를 못 하면 기록하지 않는다
        block(f"반환 조건을 검사하지 못해 기록하지 않았습니다. ({type(e).__name__}: {e})")
    target = f"lost_id={args.get('lost_id')} found_id={args.get('found_id')}"
    if reasons:
        block("반환을 기록할 수 없습니다. 이유: " + ", ".join(reasons) +
              ". 조건이 갖춰지기 전에는 다시 시도하지 말고 이 이유를 그대로 알리세요.", target)
    core.log_hook(NAME, "통과", "주인 확인과 관리자 승인 있음", target)
    sys.exit(0)


if __name__ == "__main__":
    main()
