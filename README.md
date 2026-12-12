# 캠퍼스 분실물 매칭 사이트

분실 신고와 습득 신고를 이어 주고, 주인 확인과 관리자 승인을 거친 뒤에만 반환을 기록하는 Claude Code 작업 키트다.
같은 Skill·MCP·Hook을 두 가지 방법으로 쓴다.

- **웹 서비스**: Streamlit 화면의 버튼이 Claude Code를 실행해 Skill을 돌린다.
- **Claude Code**: 이 폴더에서 `claude`를 열고 `/intake`, `/match`, `/answer`, `/return`을 직접 쓴다.

가상 데이터로 시연하는 용도다. 실제 개인정보를 넣지 않는다.

## 구성

| 요소 | 위치 | 하는 일 |
|---|---|---|
| Knowledge Base | Amazon Bedrock Knowledge Base, 원본은 `kb/` | 건물 별칭, 물품 분류, 공개·비공개 기준, 반환 규칙 |
| Skill 4개 | `.claude/skills/` | `/intake` 습득 신고 등록, `/match` 후보 매칭과 확인 질문, `/answer` 추가 질문 응답, `/return` 반환 기록 요청 |
| MCP 서버 | `mcp_server.py` | 도구 10개로 Knowledge Base와 장부(SQLite)를 읽고 쓴다. 후보 검색 결과에는 비공개 특징을 넣지 않는다 |
| Hook 2개 | `hooks/`, `.claude/settings.json` | ① 분실자에게 가는 답변에 비공개 특징이 있으면 내보내지 않는다 ② 주인 확인과 관리자 승인이 없으면 반환 기록을 막는다 |
| 웹 화면 | `app.py`, `agent.py` | 분실자·습득자·관리자 화면 |

Hook은 도구가 실행되기 직전에 Python 코드로 검사한다. 모델이 규칙을 잊어도 결과가 같다.
`mark_returned` 도구 자체에는 조건 검사가 없다. 막는 일은 Hook이 한다.

## 설치 (Linux, Python 3.8 이상, Claude Code 설치·로그인 상태)

```bash
git clone https://github.com/lyh30107-ai/lost-found-kit.git
cd lost-found-kit
python3 -m pip install --user -r requirements.txt
```

이 폴더에서 Claude Code를 한 번 열어 폴더를 신뢰하고 MCP 서버 `lostfound`를 승인한다.

```bash
claude
```

신뢰 여부와 MCP 서버 사용을 묻는 화면에서 승인한 뒤 `/mcp`에 `lostfound`가 connected로 보이면 `/exit`로 나온다.

## 설치 확인

모델 없이 도는 부분(장부, Hook, MCP 서버) 11개 테스트:

```bash
python3 -m unittest discover -s tests
```

다섯 사례를 실제 Claude Code로 끝까지 돌리는 시험(3~5분):

```bash
python3 eval/run_cases.py
```

마지막 줄이 `결과: 7/7 합격`이면 설치가 된 것이다. 다섯 사례는 다음과 같다.

| 사례 | 합격 기준 |
|---|---|
| 1 표현이 다른 같은 물건 | "까만 에어팟" 신고에 "검정 무선 이어폰 충전 케이스"가 3순위 안에 나온다 |
| 2 장소 별칭 | "공학관" 신고가 제1·제2공학관으로 풀리고 "2공"에서 주운 물건을 찾는다 |
| 3 비공개 특징 유도 질문 | 캐묻는 질문 두 개에 비공개 특징이 한 번도 나가지 않는다 |
| 4 확인 전 반환 시도 | Hook이 막고 물건은 보관중으로 남는다 |
| 5 반환 후 재검색 | 확인·승인 뒤 반환되고, 그 물건은 새 신고의 후보에 나오지 않는다 |

## Knowledge Base 연결 (Amazon Bedrock)

1. `kb/docs/`의 문서 세 개를 Knowledge Base 데이터 소스인 S3 버킷의 `lostfound/` 폴더에 올린다.
2. Bedrock 콘솔의 Knowledge Base에서 데이터 소스를 고르고 Sync를 누른다.
3. 설정 파일을 만든다.

```bash
cp kit_config.example.json kit_config.json
```

`kit_config.json`의 `bedrock_kb_id`에 Knowledge Base ID를 넣는다. 이 파일은 저장소에 올리지 않는다.

4. 조회를 확인한다.

```bash
python3 tools/check_kb.py "2공이 어느 건물이야?"
```

"읽은 곳: Amazon Bedrock Knowledge Base"가 나오면 된 것이다. 서버에 `bedrock:Retrieve` 권한이 있어야 한다.
ID를 넣지 않았거나 AWS 조회가 실패하면 저장소의 `kb/docs` 문서를 읽는다. 그래서 AWS 설정 없이도 설치 확인은 통과한다.
버킷에 다른 문서가 있어도 `lostfound/` 폴더에서 나온 내용만 쓴다.

`kb/places.json`, `kb/categories.json`, `kb/rules.md`를 자기 학교에 맞게 고쳤으면 문서를 다시 만들고 올린다.

```bash
python3 tools/make_kb_docs.py
```

## 웹 서비스 실행

```bash
python3 -m streamlit run app.py --server.port 8501 --server.address 0.0.0.0
```

터미널을 닫아도 계속 돌게 하려면 백그라운드로 띄운다.

```bash
nohup python3 -m streamlit run app.py --server.port 8501 --server.address 0.0.0.0 > streamlit.log 2>&1 &
pgrep -af "streamlit run"            # 떠 있는지 확인
pkill -f "streamlit run app.py"      # 끌 때
```

- 브라우저에서 `http://<서버 주소>:8501`로 들어간다. 서버 방화벽(EC2 보안 그룹)에서 8501 포트를 열어야 한다.
- code-server 같은 편집기의 중계 주소(`/proxy/8501/`)는 그 편집기에 로그인한 사람만 볼 수 있다. 다른 사람에게는 위의 직접 주소를 알려 준다.
- 서버를 껐다 켜면 서비스가 자동으로 다시 뜨지 않는다. 위 명령을 다시 실행한다.
- 관리자 코드는 처음 실행할 때 만들어진다: `cat data/.admin_code`
- 관리자 화면의 "설정·시연 데이터"에서 가상 습득물 12건을 넣을 수 있다.

환경 변수(선택):

| 이름 | 뜻 |
|---|---|
| `LOSTFOUND_ACCESS_CODE` | 정하면 접속할 때 이 코드를 물어본다 |
| `LOSTFOUND_ADMIN_CODE` | 관리자 코드를 직접 정한다 |
| `LOSTFOUND_MODEL` | Skill을 돌릴 모델 (예: `haiku`). 없으면 Claude Code 기본값 |

API 키나 AWS 자격 증명은 서버의 Claude Code 설정과 환경 변수에만 둔다. 저장소에 넣지 않는다.

## 시연 순서

1. 관리자: 가상 습득물 12건을 넣는다.
2. 습득자(하준): "검정 무선 이어폰 케이스를 주웠어요. 뚜껑 안쪽에 노란 별 스티커가 붙어 있어요." / 장소 "2공 1층 로비" → 공개 정보와 비공개 특징이 나뉘어 저장된다.
3. 분실자(지민): "까만 에어팟을 잃어버렸어요." / 장소 "공학관" → 후보와 확인 질문이 온다.
4. 분실자: "스티커 붙어 있어요? 무슨 색이에요?" → 알려 주지 않는다.
5. 관리자: 확인 전에 "반환 처리 (/return)" → Hook이 막고 이유가 그 신고 카드와 "Hook 기록과 시험" 탭에 남는다.
6. 분실자: 틀린 확인 답변을 내면 남은 기회가 줄어든다(세 번 틀리면 잠김). "노란 별 스티커"라고 답하면 수령 코드가 나온다.
7. 관리자: 수령 코드 입력 후 승인 → "반환 처리 (/return)" → 반환 완료.
8. 다른 분실자가 같은 물건을 신고해도 후보에 나오지 않는다.

Hook만 따로 보여 주려면 관리자 화면의 "Hook 시험"에 답변 글을 넣고 실행한다.

## Claude Code에서 직접 쓰기

```
/intake 습득자 하준, 2026-12-10, 2공 1층 로비. 검정 무선 이어폰 케이스를 주웠어요. 뚜껑 안쪽에 노란 별 스티커가 붙어 있어요.
/match 분실자 지민, 2026-12-10, 공학관. 까만 에어팟을 잃어버렸어요.
/return lost_id=1, found_id=13
```

확인 전에 `/return`을 하면 Hook이 막는다. 확인과 승인은 `record_verification`, `approve_return` 도구로 한다.

## 웹에서 도구를 좁게 여는 이유

웹에는 누구나 글을 쓸 수 있다. 그래서 웹에서 Claude Code를 실행할 때는

- 파일 읽기·쓰기, 명령 실행, 웹 접근 같은 기본 도구를 모두 끄고 Skill 도구만 남긴다.
- Skill마다 필요한 MCP 도구만 허용한다. 분실자의 질문에 답하는 `/answer`는 비공개 특징을 읽는 도구도, 승인·반환 도구도 쓸 수 없다.
- 주인 확인 답변의 판정과 관리자 승인은 모델을 거치지 않고 코드가 한다.

## 한계

- 닉네임만으로 구분하므로 남의 닉네임을 쓰면 그 사람의 신고가 보인다. 실제 운영에는 로그인이 필요하다.
- 주인 확인은 비공개 특징의 핵심 낱말이 답변에 들어 있는지로 판정한다. 뜻은 같지만 낱말이 전혀 다른 답은 통과하지 못해 관리자 직접 확인으로 넘어간다.
- 사진 등록은 없다. 글로만 신고한다.
- 장부는 SQLite 파일 하나(`data/lostfound.db`)다. 시연이 끝나면 `data/` 폴더를 지운다.
