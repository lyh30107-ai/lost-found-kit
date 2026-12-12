"""kb/의 원본(places.json, categories.json, rules.md)으로 Knowledge Base에 올릴 문서를 만든다.

결과는 kb/docs/ 아래의 마크다운 세 개다. 이 세 파일을 S3 버킷의 lostfound/ 폴더에 올리고
Bedrock Knowledge Base에서 Sync를 누른다. 원본을 고치면 이 파일을 다시 실행한다.

    python3 tools/make_kb_docs.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KB = ROOT / "kb"
OUT = KB / "docs"


def places_doc():
    data = json.loads((KB / "places.json").read_text(encoding="utf-8"))
    parts = ["# 분실물 키트: 캠퍼스 건물과 별칭",
             "분실물 신고에 적힌 장소를 건물 이름으로 바꿀 때 쓰는 자료다."]
    for b in data["buildings"]:
        aliases = ", ".join(f"'{a}'" for a in b.get("aliases", []))
        near = ", ".join(b.get("near", []))
        parts.append(f"## {b['name']}\n{b['name']}을(를) 학생들은 {aliases}(이)라고도 부른다. "
                     f"신고에 이 말이 나오면 {b['name']}으로 본다. "
                     f"{b['name']}에서 걸어서 가까운 건물은 {near}이다. "
                     f"{b['name']}에서 잃어버린 물건은 {near}에서 발견될 수도 있다.")
    for group, members in data.get("groups", {}).items():
        parts.append(f"## '{group}'이라고만 쓴 경우\n신고에 '{group}'이라고만 적혀 있으면 "
                     f"{', '.join(members)} 모두를 찾아본다.")
    return "\n\n".join(parts) + "\n"


def categories_doc():
    data = json.loads((KB / "categories.json").read_text(encoding="utf-8"))
    parts = ["# 분실물 키트: 물품 분류와 색 표현",
             "분실물 신고의 물건을 분류할 때 쓰는 자료다. 표현이 달라도 같은 분류면 같은 물건일 수 있다."]
    for c in data["categories"]:
        text = (f"## 분류: {c['name']}\n{', '.join(c['synonyms'])}은(는) 모두 '{c['name']}' 분류다.")
        if c.get("restricted"):
            text += (f" '{c['name']}' 분류는 개인정보가 들어 있어 자동 매칭을 하지 않는다. "
                     "관리자가 신분을 직접 확인하고 돌려준다.")
        parts.append(text)
    lines = [f"- {canon}: {', '.join(variants)}" for canon, variants in data["colors"].items()]
    parts.append("## 색 표현\n같은 색을 다르게 쓴 표현이다. 왼쪽이 대표 이름이다.\n" + "\n".join(lines))
    return "\n\n".join(parts) + "\n"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    docs = {
        "lostfound_places.md": places_doc(),
        "lostfound_categories.md": categories_doc(),
        "lostfound_rules.md": (KB / "rules.md").read_text(encoding="utf-8").replace(
            "# 분실물 처리 기준", "# 분실물 키트: 처리 기준", 1),
    }
    for name, text in docs.items():
        (OUT / name).write_text(text, encoding="utf-8", newline="\n")
        print("작성:", (OUT / name).relative_to(ROOT), f"({len(text)}자)")


if __name__ == "__main__":
    main()
