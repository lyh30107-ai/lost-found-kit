"""Knowledge Base 조회가 되는지 확인한다.

    python3 tools/check_kb.py "2공이 어느 건물이야?"

'읽은 곳'이 Amazon Bedrock Knowledge Base로 나오면 AWS 연동이 된 것이다.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lostfound import kbsearch  # noqa: E402

query = " ".join(sys.argv[1:]) or "2공이 어느 건물이야?"
cfg = kbsearch.config()
print("설정: Knowledge Base ID =", cfg["bedrock_kb_id"] or "(없음)", "/ 리전 =", cfg["aws_region"],
      "/ S3 폴더 =", cfg["kb_s3_prefix"])
res = kbsearch.search(query)
print("질문:", query)
print("읽은 곳:", res["source"])
if res.get("note"):
    print("참고:", res["note"])
for p in res["passages"]:
    print(f"- [{p['from']}] {p['text'][:160]}")
