"""모델 없이 도는 부분의 테스트: 장부, Knowledge Base, Hook 두 개, MCP 서버.

    python3 -m unittest discover -s tests -v
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_tmp = tempfile.mkdtemp()
os.environ["LOSTFOUND_DB"] = str(Path(_tmp) / "test.db")
os.environ["LOSTFOUND_BEDROCK_KB_ID"] = ""  # 테스트는 저장소 문서만 쓴다

from lostfound import core, kb, kbsearch  # noqa: E402

ENV = dict(os.environ, PYTHONUTF8="1")


def hook(script, tool_input):
    p = subprocess.run([sys.executable, str(ROOT / "hooks" / script)],
                       input=json.dumps({"tool_name": "t", "tool_input": tool_input}).encode("utf-8"),
                       capture_output=True, env=ENV)
    return p.returncode, p.stderr.decode("utf-8", "replace")


class KitTest(unittest.TestCase):
    def setUp(self):
        core.reset()
        core.seed()
        self.found = core.register_found(
            "하준", "검정 무선 이어폰 케이스를 주웠어요. 뚜껑 안쪽에 노란 별 스티커가 있어요.", "2공 1층 로비", "2026-12-10",
            "이어폰", "검정", "검정 무선 이어폰 충전 케이스", "뚜껑 안쪽에 노란 별 스티커", ["노란", "별", "스티커"])["found_id"]
        self.lost = core.register_lost("지민", "까만 에어팟을 잃어버렸어요", "공학관", "2026-12-10", "에어팟", "까만")["lost_id"]
        self.cands = core.search_candidates(self.lost)["candidates"]

    def test_place_alias(self):
        self.assertEqual(kb.resolve_buildings("2공 1층"), ["제2공학관"])
        self.assertEqual(kb.resolve_buildings("제2공학관 1층"), ["제2공학관"])
        self.assertEqual(kb.resolve_buildings("공학관 앞"), ["제1공학관", "제2공학관"])
        self.assertEqual(kb.resolve_buildings("중도 열람실"), ["중앙도서관"])
        self.assertEqual(kb.resolve_buildings("학관"), ["학생회관"])

    def test_different_words_same_item(self):
        self.assertEqual(kb.norm_category("에어팟"), "이어폰")
        self.assertEqual(kb.norm_color("까만"), "검정")
        self.assertIn(self.found, [c["found_id"] for c in self.cands])

    def test_candidates_hide_secret(self):
        dumped = json.dumps(self.cands, ensure_ascii=False) + json.dumps(core.get_history(self.lost), ensure_ascii=False)
        for word in ("노란", "스티커", "KH", "경첩", "secret"):
            self.assertNotIn(word, dumped)

    def test_restricted_category_not_matched(self):
        lost = core.register_lost("유나", "학생증을 잃어버렸어요", "제2공학관", "2026-12-10", "학생증")
        self.assertTrue(lost["restricted"])
        self.assertEqual(core.search_candidates(lost["lost_id"])["candidates"], [])

    def test_hook_blocks_secret_in_reply(self):
        rc, msg = hook("guard_reply.py", {"lost_id": self.lost, "text": "혹시 노란색 스티커가 붙어 있나요?"})
        self.assertEqual(rc, 2)
        self.assertIn("차단", msg)
        rc, _ = hook("guard_reply.py", {"lost_id": self.lost, "text": "검정 이어폰 케이스가 제2공학관에서 발견됐습니다."})
        self.assertEqual(rc, 0)
        rc, _ = hook("guard_reply.py", {"text": "신고 번호가 없는 답변"})
        self.assertEqual(rc, 2)  # 검사를 못 하면 내보내지 않는다

    def test_hook_blocks_return_until_verified_and_approved(self):
        args = {"lost_id": self.lost, "found_id": self.found}
        rc, msg = hook("guard_return.py", args)
        self.assertEqual(rc, 2)
        self.assertIn("소유자 확인 미통과", msg)
        self.assertIn("관리자 승인 없음", msg)
        self.assertFalse(core.record_verification(self.lost, self.found, "그냥 검정색이에요")["passed"])
        res = core.record_verification(self.lost, self.found, "뚜껑 안에 노랑 별 모양 스티커를 붙였어요")
        self.assertTrue(res["passed"])
        rc, msg = hook("guard_return.py", args)
        self.assertEqual(rc, 2)
        self.assertNotIn("소유자 확인 미통과", msg)
        with self.assertRaises(core.KitError):
            core.approve_return(self.lost, self.found, "관리자", "틀린코드")
        core.approve_return(self.lost, self.found, "관리자", res["pickup_code"])
        self.assertEqual(hook("guard_return.py", args)[0], 0)
        core.mark_returned(self.lost, self.found)
        rc, msg = hook("guard_return.py", args)
        self.assertEqual(rc, 2)
        self.assertIn("이미 반환된 물건", msg)

    def test_returned_item_not_recommended_again(self):
        res = core.record_verification(self.lost, self.found, "노란 별 스티커")
        core.approve_return(self.lost, self.found, "관리자", res["pickup_code"])
        core.mark_returned(self.lost, self.found)
        again = core.register_lost("서연", "검정 에어팟 케이스", "2공", "2026-12-10", "이어폰", "검정")
        self.assertNotIn(self.found, [c["found_id"] for c in core.search_candidates(again["lost_id"])["candidates"]])

    def test_three_wrong_answers_lock(self):
        for _ in range(core.MAX_FAILS):
            res = core.record_verification(self.lost, self.found, "모르겠어요")
        self.assertTrue(res["locked"])
        with self.assertRaises(core.KitError):
            core.record_verification(self.lost, self.found, "노란 별 스티커")

    def test_waiting_report_notified_on_new_item(self):
        lost = core.register_lost("도윤", "빨간 목도리를 잃어버렸어요", "인문관", "2026-12-10", "의류", "빨강")["lost_id"]
        self.assertEqual(core.search_candidates(lost)["candidates"], [])
        new = core.register_found("하준", "빨간 목도리", "인문대 1층", "2026-12-11", "의류", "빨강", "빨간 목도리", "", [])
        self.assertIn(lost, new["notified_lost_ids"])

    def test_kb_search_local(self):
        res = kbsearch.search("2공이 어느 건물이야")
        self.assertTrue(any(p["text"].startswith("## 제2공학관") for p in res["passages"][:2]))
        self.assertTrue(kbsearch.search("반환 규칙")["passages"][0]["text"].startswith("## 반환 규칙"))

    def test_mcp_server_speaks_protocol(self):
        lines = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "search_candidates", "arguments": {"lost_id": self.lost}}},
        ]
        p = subprocess.run([sys.executable, str(ROOT / "mcp_server.py")],
                           input="\n".join(json.dumps(x) for x in lines).encode("utf-8") + b"\n",
                           capture_output=True, env=ENV)
        out = [json.loads(x) for x in p.stdout.decode("utf-8").splitlines()]
        self.assertEqual([o["id"] for o in out], [1, 2, 3])
        self.assertEqual(len(out[1]["result"]["tools"]), 10)
        self.assertIn(str(self.found), out[2]["result"]["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
