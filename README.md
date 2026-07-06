# DocPilot — 오프라인 AI 엔지니어링 문서 툴킷

엔지니어링 문서(사양·계약·기술 검토)를 다루는 **오프라인/폐쇄망 지향 풀스택 데스크톱
웹앱**입니다. FastAPI + React로 구현하고 **PyInstaller 단일 실행파일(exe)**로 패키징하여,
인터넷이 차단된 현장에서도 브라우저 하나로 동작합니다. LLM은 OpenAI 호환 엔드포인트
(기본 **OpenRouter**)로 호출하며, 4개의 문서 처리 모듈이 서로 연결됩니다.

> 사내 경진대회 출품작을 **익명화하여 공개한 포트폴리오 버전**입니다. 실제 프로덕션
> 시크릿·사내 게이트웨이·고객 데이터는 제외했고, 누구나 OpenRouter 키만 넣으면
> 그대로 실행할 수 있습니다.

## 핵심 특징

- **4개 문서 모듈 체이닝** — Translate · Analyze · Review · Write. Analyze 결과를 그대로
  Write(Deviation List 작성)로 흘려보내는 파이프라인 구성.
- **tools over tokens** — 숫자·검증은 결정론적 코드가 담당하고 LLM은 오케스트레이션·설명만.
  오류 허용치가 낮은 산업 도메인에서 신뢰할 수 있는 자동화를 지향합니다.
- **오프라인 배포** — PyInstaller onedir로 빌드한 `DocPilot.exe`가 로컬 FastAPI 서버를
  띄우고 기본 브라우저를 자동으로 엽니다. 시크릿은 Fernet으로 암호화 저장.
- **현업 신뢰성** — 전역 동시성 세마포어, 지수 백오프 재시도, 타입드 에러 taxonomy,
  브라우저 새로고침 후에도 진행 중인 배치를 복원하는 active-run 재개.
- **선언적 LangGraph 에이전트** — `agents/`에 사양 deviation 검토 에이전트를 별도로 수록.
  YAML로 워크플로를 선언하고 `langgraph`로 컴파일하며, 애매 케이스 분기·LLM 자가보정·
  결정론 검증을 실제로 실행합니다. → [`agents/README.md`](agents/README.md)

## 모듈별 특징

| 모듈 | 하는 일 |
| --- | --- |
| **Translate** | 컬럼 번역 · 전체 파일 번역(시트/구조 보존) · 단문 즉시 번역의 3가지 모드, 실패 행만 재시도 |
| **Analyze** | 행 전체를 JSON으로 LLM에 투입, 프롬프트 템플릿에 `{context}`/`{item_data}` 플레이스홀더로 도메인 컨텍스트 주입 |
| **Review** | 분석 결과 페이지네이션 브라우징·검색·필터, 선택 레코드를 **Excel/PDF로 내보내기** |
| **Write** | "Lead Proposal Engineer" 역할로 Deviation List(제안·사유·수정문안) 생성, Analyze 결과에서 직접 체이닝 |

## 아키텍처

```
docpilot/
├── backend/     # FastAPI + SQLite + Fernet. routers/ services/ models/ utils/, PyInstaller DocPilot.spec
├── frontend/    # React 18 + Vite + TypeScript + Ant Design → 빌드 산출물이 backend/static/ 로 번들
├── agents/      # 독립 LangGraph 에이전트 쇼케이스 (앱 본체와 분리, langgraph는 여기에만 의존)
├── build_windows.ps1 / .bat   # 오프라인 Windows 빌드(onedir exe)
└── PACKAGING_WINDOWS.md        # 패키징 가이드
```

- **Backend**: 라우터 → 서비스(모듈별 배치 실행기) → 공용 BatchRunner(세마포어·진행률·취소) 3계층.
  LLM 진입점은 `services/llm_client.py` 하나로, OpenAI 호환 스키마(`/chat/completions`, Bearer).
- **Frontend**: React Query로 데이터, Zustand로 전역 상태. 빌드 결과를 FastAPI가 정적 서빙.
- **Packaging**: PyInstaller onedir → 시스템 브라우저로 로컬 SPA 오픈(Electron/Tauri 없이).

## 진화 타임라인

한 프로젝트를 계속 다듬어 온 흐름입니다.

- **2025.11** — 사내 경진대회 출품작 원본 (PyQt5 데스크톱 프로토타입, 4개 도구).
- **2026.04** — 풀스택으로 rebuild: FastAPI + React + SQLite, PyInstaller exe 배포, 모듈 체이닝·신뢰성 계층.
- **2026.07** — `agents/`에 선언적 **LangGraph/YAML 에이전트**(사양 deviation 검토) 추가.

## 실행

**개발 모드**

```bash
# 프론트엔드 빌드 (→ backend/static)
cd frontend && npm install && npm run build && cd ..

# 백엔드 실행
cd backend
python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt
./.venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 17580
# 브라우저에서 http://127.0.0.1:17580 → Settings에 OpenRouter API Key 입력
```

OpenRouter 키는 <https://openrouter.ai/keys>에서 발급받아 앱의 **Settings("OpenRouter API Key")**에
입력합니다(암호화 저장). `env.example`은 로컬 스모크 테스트용 변수만 문서화합니다.

**Windows exe 빌드** — `build_windows.bat` 실행(오프라인 wheelhouse 기반). 자세한 내용은
[`PACKAGING_WINDOWS.md`](PACKAGING_WINDOWS.md).

## LangGraph 에이전트 쇼케이스

`agents/`는 앱 본체와 **완전히 분리**된 독립 패키지로, EPC 사양 조항의 **deviation 검토**를
자동화합니다. 선언적 YAML 워크플로 → `langgraph.StateGraph` 컴파일, 애매 케이스 분기,
LLM 자가보정, 결정론 도구 검증("tools over tokens")을 OpenRouter 위에서 실행합니다.
배포 앱은 `langgraph` 없이 동작하며, 에이전트는 격리된 역량 쇼케이스입니다.

```bash
.venv/bin/python -m agents.run --all-samples   # 각 분기를 자극하는 4개 샘플 실행
.venv/bin/python -m pytest agents/tests -v      # 결정론 부분 단위 테스트(네트워크 없음)
```

자세한 그래프 구조와 실행법은 [`agents/README.md`](agents/README.md).

## 기술 스택

Python · FastAPI · SQLite · cryptography(Fernet) · httpx · PyInstaller · React 18 · TypeScript ·
Vite · Ant Design · langgraph · OpenRouter(OpenAI 호환).
