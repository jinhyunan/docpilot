# Windows 오프라인 패키징

`app/` 트리 전용. 외부 인터넷 없이 `app/wheelhouse/`의 wheel만으로 PyInstaller 단일 폴더 실행본을 만듭니다.

## 요구사항

1. Windows 64-bit
2. 64-bit CPython **3.11.x** 또는 **3.12.x**가 `python` 명령으로 PATH에 노출
3. Node.js + npm(프론트엔드 빌드 용). 인터넷 필요(최초 `npm install` 1회).

## 절차

### 1. 프론트엔드 빌드 (최초 1회 또는 UI 변경 시)

```bat
cd app\frontend
npm install
npm run build
```

산출물은 `app\backend\static\index.html`입니다. PyInstaller가 이 파일을 exe에 번들합니다.

### 2. 백엔드/실행본 빌드

```bat
cd app
build_windows.bat
```

(또는 PowerShell에서 직접: `powershell -NoProfile -ExecutionPolicy Bypass -File .\build_windows.ps1`)

스크립트가 수행하는 단계:

1. **Python 탐지·검증**: PATH에서 `python`을 찾고 64-bit/AMD64/3.11 또는 3.12인지 확인.
2. **Wheelhouse 선택**: Python 3.11 → `wheelhouse\py311-win_amd64`, 3.12 → `wheelhouse\py312-win_amd64`.
3. **프런트 산출물 확인**: `app\backend\static\index.html` 부재 시 중단하며 프론트 빌드 절차 안내.
4. **런타임 폴더 예비 생성**: `app\backend\data\{config,projects,logs,temp}` (실행 시 자동 생성되지만 빌드 시 로컬 테스트 편의용).
5. **venv 재생성**: `app\backend\.venv\`를 삭제하고 새로 생성.
6. **Wheel 호환성 검증**: wheelhouse 전체 파일 태그가 현재 Python에 맞는지 `pip._internal` API로 검증. 실패 시 불일치 파일 목록 출력 후 중단.
7. **오프라인 설치**: `pip install --no-index --find-links <wheelhouse> -r requirements.txt` + `pyinstaller`.
8. **PyInstaller 빌드**: `app\backend\DocPilot.spec` 기반. 기존 `build\`, `dist\` 정리 후 재생성.
9. **출력 확인**: `app\backend\dist\DocPilot\DocPilot.exe` 존재 검증.

## 결과물

- 폴더: `app\backend\dist\DocPilot\`
- 실행 파일: `app\backend\dist\DocPilot\DocPilot.exe`

실행하면 자동으로 빈 포트(17580~17589)에 서버를 띄우고 기본 브라우저를 엽니다. 런타임 데이터(`data\docpilot.db`, 암호화된 `secrets.enc`, 프로젝트별 입출력)는 exe와 같은 폴더의 `data\` 아래에 생성됩니다.

## 자주 발생하는 문제

| 증상 | 원인/해결 |
|---|---|
| `python command not found on PATH.` | `python --version`이 먹지 않음. Python 설치 시 "Add python.exe to PATH" 옵션 활성화 또는 시스템 환경변수에 추가. |
| `Unsupported Python version: 3.13.x` | 3.13은 wheelhouse에 없음. 3.11 또는 3.12 사용. |
| `Incompatible wheels detected ...` | 잘못된 wheelhouse가 선택됨(설치된 Python과 불일치). Python 버전 또는 비트수 확인. |
| `Frontend static assets missing: ...\static\index.html` | 프론트엔드 빌드를 먼저 수행할 것. 위 절차의 1번. |
| `pyinstaller DocPilot.spec failed` | `.venv` 재생성 후에도 문제면 Python 재설치 또는 관리자 권한 실행. Antivirus가 PyInstaller 생성물을 격리하는 케이스도 있음. |
| `Remove-Item ... access denied` on `.venv` | 이전 프로세스가 `.venv\Scripts\python.exe`를 잡고 있음. 관련 프로세스 종료 후 재시도. 스크립트는 읽기전용 속성을 자동으로 해제. |
