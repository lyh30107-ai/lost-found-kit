#!/bin/sh
# 프로젝트 폴더 기준 경로의 Python 파일을 실행한다. python3가 없으면 python을 쓴다.
# 사용: sh hooks/py.sh hooks/guard_reply.py
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if python3 -c "" >/dev/null 2>&1; then PY=python3; else PY=python; fi
exec "$PY" "$ROOT/$1"
