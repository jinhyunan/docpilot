# DocPilot Agents — LangGraph 사양 deviation 검토 (Phase B-2)

`langgraph`로 EPC 사양·계약 조항의 **deviation(사양 이탈) 검토**를 자동화하는 독립
에이전트 패키지입니다. 선언적 YAML 오케스트레이션, 애매 케이스 분기, LLM 자가보정,
그리고 결정론 도구 검증("tools over tokens")을 OpenRouter 위에서 실제로 실행합니다.

> 이 패키지는 앱 본체(`backend/`)와 **완전히 분리**되어 있습니다. 배포 앱은 `langgraph`
> 없이 설치·기동되며, `agents/`는 격리된 역량 쇼케이스입니다.

## 그래프 구조

```mermaid
flowchart TD
    START([start]) --> extract
    extract -->|ambiguity_route| gate1{ambiguous?}
    clarify -->|ambiguity_route| gate1
    gate1 -->|clarify| clarify
    gate1 -->|validate| validate
    gate1 -->|flag_output| flag_ambiguous
    validate -->|validation_route| gate2{ok?}
    gate2 -->|draft| draft
    gate2 -->|flag_output| output
    draft --> qa_gate
    qa_gate -->|qa_route| output
    flag_ambiguous --> output
    output --> END([end])
```

- **extract** (LLM): 조항 → 구조화 JSON `{is_candidate, deviation_type, standard_ref, key_params, confidence, ambiguity_reasons}`.
- **ambiguity_route** (조건 분기): confidence<threshold, ambiguity_reasons, 또는 필수필드 누락이면 `clarify`; 명확하면 `validate`; clarify 한도 초과면 `flag_ambiguous`.
- **clarify** (LLM 자가보정): 더 엄격한 스키마로 재추출 후 다시 게이트로. 기본 최대 2회.
- **validate** (결정론 도구): `key_params` 완성도 + `standard_ref` 멤버십(`ASME/ASTM/API/ISO/EN/ANSI`) + 수치 sanity. 실패 시 `status=validation_failed`.
- **draft** (LLM): 검증된 추출 → deviation 초안 `{proposed_deviation, reason_for_deviation, revised_wording}`.
- **qa_gate** (결정론 도구): 초안 3필드 non-empty 검사. 실패 시 `status=draft_invalid`.
- **output**: 최종 결과 + `trace`(발화 노드·분기 결정·시도 횟수) emit.

핵심 원칙: **라우터는 상태를 바꾸지 않고 라벨만 반환**하며, 종료 `status`는 항상
결정론 노드가 씁니다. clarify 한도 초과는 전용 노드 `flag_ambiguous`가
`status=needs_human_review`로 플래그합니다 (가짜 확신 금지).

## 실행

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r agents/requirements.txt
export OPENROUTER_API_KEY=...    # https://openrouter.ai/keys

# 단일 조항
.venv/bin/python -m agents.run --workflow deviation_review --input agents/samples/ambiguous_clause.json
# 전체 샘플 (각 분기 자극)
.venv/bin/python -m agents.run --all-samples
```

## 테스트

결정론 부분은 LLM을 목킹하여 전부 단위 테스트합니다(네트워크 없음):

```bash
.venv/bin/python -m pytest agents/tests -v
```

## 구성

| 파일 | 역할 |
| --- | --- |
| `workflows/deviation_review.yaml` | 노드·라우터·엣지·한도 선언 |
| `graph_builder.py` | YAML → langgraph `StateGraph` 컴파일 |
| `nodes.py` | LLM 노드(extract/clarify/draft) + 결정론 게이트 노드 |
| `routers.py` | named 조건 함수(ambiguity/validation/qa) |
| `tools.py` | 결정론 검증 도구(validate_extraction, qa_check) |
| `llm.py` | 동기 OpenRouter 호출 + 관대한 JSON 파서 |
| `state.py` | `ReviewState` 스키마 |
| `run.py` | CLI |
