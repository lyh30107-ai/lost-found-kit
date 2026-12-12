"""Knowledge Base 검색.

kit_config.json에 Bedrock Knowledge Base ID가 있으면 AWS에 질문을 보낸다.
ID가 없거나 AWS 조회가 실패하면 저장소의 kb/docs 문서에서 찾는다.
어느 쪽에서 읽었는지는 결과의 source에 적는다.
"""
import json
import os
import re
from pathlib import Path

from . import kb

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "kb" / "docs"


def config():
    """kit_config.json을 읽는다. 같은 이름의 환경 변수가 있으면 그것을 쓴다."""
    cfg = {"bedrock_kb_id": "", "aws_region": "us-east-1", "kb_s3_prefix": "lostfound/"}
    path = ROOT / "kit_config.json"
    if path.exists():
        try:
            cfg.update(json.loads(path.read_text(encoding="utf-8")))
        except ValueError:
            pass
    for key, env in (("bedrock_kb_id", "LOSTFOUND_BEDROCK_KB_ID"), ("aws_region", "LOSTFOUND_AWS_REGION"),
                     ("kb_s3_prefix", "LOSTFOUND_KB_S3_PREFIX")):
        if os.environ.get(env) is not None:
            cfg[key] = os.environ[env]
    return cfg


def _bedrock(query, cfg, top):
    import boto3  # AWS를 쓸 때만 필요하다

    client = boto3.client("bedrock-agent-runtime", region_name=cfg["aws_region"])
    res = client.retrieve(
        knowledgeBaseId=cfg["bedrock_kb_id"],
        retrievalQuery={"text": query},
        retrievalConfiguration={"vectorSearchConfiguration": {"numberOfResults": 20}},
    )
    prefix = cfg.get("kb_s3_prefix") or ""
    out = []
    for r in res.get("retrievalResults", []):
        uri = ((r.get("location") or {}).get("s3Location") or {}).get("uri", "")
        # 같은 버킷의 다른 문서(수업 자료 등)는 쓰지 않는다
        if prefix and f"/{prefix.strip('/')}/" not in uri:
            continue
        out.append({"text": (r.get("content") or {}).get("text", ""), "from": uri.rsplit("/", 1)[-1],
                    "score": round(r.get("score") or 0, 3)})
    return out[:top]


def _local(query, top):
    # 조사가 붙어도 찾도록 두 글자씩 잘라 겹치는 수를 센다
    grams = set()
    for word in re.findall(r"[0-9A-Za-z가-힣]+", query.lower()):
        grams.update(word[i:i + 2] for i in range(len(word) - 1))
    sections = []  # 문서를 '## 제목' 단위로 나눈다
    for path in sorted(DOCS.glob("*.md")):
        for block in re.split(r"\n(?=## )", path.read_text(encoding="utf-8")):
            block = block.strip()
            if block.startswith("## "):
                head = kb.squash(block.split("\n", 1)[0])
                sections.append((block, path.name, kb.squash(block), head))
    # 여러 단락에 다 나오는 말(예: '건물')은 가볍게, 드문 말(예: '2공')은 무겁게, 제목에 있으면 더 무겁게 센다
    weight = {g: 1 / n for g in grams if (n := sum(1 for s in sections if g in s[2]))}
    scored = []
    for block, name, flat, head in sections:
        score = sum(w * (6 if g in head else 1) for g, w in weight.items() if g in flat)
        if score:
            scored.append((score, block, name))
    scored.sort(key=lambda x: -x[0])
    return [{"text": b, "from": n, "score": round(s, 2)} for s, b, n in scored[:top]]


def search(query, top=4):
    """질문에 맞는 Knowledge Base 내용을 찾는다."""
    query = (query or "").strip()
    if not query:
        return {"source": "없음", "passages": [], "note": "질문이 비어 있습니다."}
    cfg = config()
    note = ""
    if cfg.get("bedrock_kb_id"):
        try:
            passages = _bedrock(query, cfg, top)
            if passages:
                return {"source": "Amazon Bedrock Knowledge Base", "kb_id": cfg["bedrock_kb_id"],
                        "passages": passages}
            note = "Knowledge Base에서 분실물 문서를 찾지 못했습니다(S3 업로드와 Sync 확인). 저장소 문서를 읽었습니다."
        except Exception as e:
            note = f"AWS 조회 실패({type(e).__name__}: {str(e)[:150]}). 저장소 문서를 읽었습니다."
    return {"source": "저장소의 kb/docs 문서", "passages": _local(query, top), "note": note}
