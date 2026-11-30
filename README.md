# KubeLLM-Ops

**GPU 한 장(RTX 4060 8GB)에서 vLLM 서빙을 운영할 때 생기는 문제를 직접 만들고, 관측하고, 복구한 기록입니다.**
배포 전 검사부터 부하 제한, SLO 판정, 장애 분석까지 한 번의 실행으로 연결했습니다.

[![CI](https://github.com/eunsu7997/kubellm-ops-public/actions/workflows/ci.yml/badge.svg)](https://github.com/eunsu7997/kubellm-ops-public/actions/workflows/ci.yml)


## v2.0 캡스톤 작업 브랜치

**vLLM 요청이 몰릴 때 응답 지연과 실패를 확인하고, 새 요청의 진입량을 조절하는 AI 인프라 운영 프로젝트.** FastAPI Gateway에서 SSE 완료를 검증하고, vLLM의 대기·KV 캐시 지표를 바탕으로 동시성 한도를 선택적으로 조절합니다. vLLM 또는 CPU mock을 백엔드로 실행할 수 있습니다.

| 검수 항목 | 자료 |
| --- | --- |
| 최종 변경 및 현재 검증 범위 | [최종 보고서](docs/v2/FINAL-REPORT.md) · [후속 검수](docs/v2/FOLLOW-UP-AUDIT.md) · [체크리스트](docs/v2/FINAL-CHECKLIST.md) |
| 같은 부하에서 네 가지 정책 비교 | [벤치마크 보고서](docs/v2/BENCHMARK-REPORT.md) |
| 실행·캡스톤 발표 | [사용자 가이드](docs/v2/USER-GUIDE.md) · [시연](docs/v2/CAPSTONE-DEMO.md) |

v2에서 새로 수행한 정책 비교는 CPU mock 실험입니다. 아래 GPU 결과는 2026-10-22의 공개 측정 기록입니다.

**English.** KubeLLM-Ops is a local vLLM serving and operations portfolio. The v2 branch adds request deadlines, SSE completion accounting, adaptive admission, fair queues, and reproducible CPU-mock evidence. See the reports for the status of hardware and Kubernetes validation.


## 처음 보는 순서

1. [핵심 결과와 한계](docs/RESULTS.md)를 읽습니다.
2. 아래 GPU 없는 실행 예제로 Mock API 연결을 시험합니다.
3. [문서 안내](docs/README.md) · [스크립트 안내](scripts/README.md)에서 실제 GPU·Kubernetes·운영 실험을 찾습니다.

공개 선별본으로, 작업본의 전체 Git 이력과 원시 로그는 포함하지 않습니다. [출처와 manifest의 의미](docs/reports/2026-10-23-public-snapshot.md)

## 해결하려는 문제

GPU가 한 장뿐인 LLM 서버는 요청이 몰리면 바로 느려지거나 실패합니다. 그런데 `/health`는 계속 200을 돌려줄 수 있어서 "살아 있는데 쓸 수 없는" 상태를 놓치기 쉽습니다.
이 프로젝트는 세 가지를 확인합니다.

1. 서빙이 실제로 응답하는지 어떻게 판단할 것인가 (liveness와 readiness 분리, 실제 추론 기반 readiness)
2. 과부하를 어떻게 막고, 막았을 때 사용자 경험은 어떻게 달라지는가 (admission 제어와 재시도)
3. 성능을 어떻게 공정하게 판정할 것인가 (실패한 요청을 분모에 포함한 SLO 계산)

## 구조

```mermaid
flowchart LR
    C[Client] -->|SSE| G[Gateway<br/>FastAPI · 선택적 동시성 제한]
    G --> V[vLLM<br/>Qwen2.5-0.5B · RTX 4060]
    G -. /metrics .-> P[Prometheus]
    V -. /metrics .-> P
    D[DCGM exporter] -. GPU 지표 .-> P
    P --> GF[Grafana]
    P --> AM[Alertmanager]
    subgraph Pipeline[통합 실행 파이프라인]
        direction TB
        S1[1. 배포 전 정적 검사] --> S2[2. GPU batch 점유 확인]
        S2 --> S3[3. 실제 SSE 부하]
        S3 --> S4[4. SLO 판정]
        S4 --> S5[5. 장애 근거 정리·LLM 초안 검증]
    end
    Pipeline -.-> G
```

| 구성 요소 | 위치 | 역할 |
| --- | --- | --- |
| Gateway | `gateway/` | OpenAI 호환 프록시. SSE 중계, 오류 분류, 지표, 선택적 동시성 제한(429 + `Retry-After`) |
| Mock backend | `mock-backend/` | GPU 없이 API·장애 경로를 시험하는 CPU echo 서버 |
| Kubernetes 매니페스트 | `k8s/` | Kustomize. 기본(mock)과 `overlays/gpu`(vLLM·DCGM), NetworkPolicy. [설명](k8s/README.md) |
| 모니터링 | `monitoring/` | Prometheus 규칙(단위 테스트 포함), Alertmanager, Grafana 대시보드 |
| 부하·SLO 도구 | `scripts/load-test/` | open-loop 부하, 동시성 sweep, SLO 평가기 |
| 운영 실험 | `scripts/ops/`, `scripts/failure-tests/` | 장애 주입·복구·안전 하네스(GPU 온도·VRAM 감시) |

## 과거 GPU 운영 결과

Qwen2.5-0.5B-Instruct, vLLM, RTX 4060, 2026-10-22 실행 (`d93e1bff…`). 목표는 실행 전에 고정했습니다: 전체 SSE E2E P99 ≤ 2.5초, 최종 오류율 0%.

| 지표 | 기준 token-budget 정책 (재시도 없음) | 429만 제한 재시도 (최대 2회) |
| --- | ---: | ---: |
| 최종 완료 / 요청 | 30 / 40 | 40 / 40 |
| 최종 오류율 | 25% | 0% |
| 성공 요청 E2E P99 (재시도 대기 포함) | 0.65초 | 1.34초 |
| 목표 판정 | FAIL | PASS |

별도의 20회 phase·320요청 비교에서도 성공은 120/160 → 160/160이었고, 그 대가로 HTTP 시도가 1.25배 늘었습니다. 1초 TTFT 달성률은 두 정책 모두 75%로 같았습니다.
즉 **재시도는 성공률을 올리지만 지연을 늘립니다.** 실패를 분모에서 빼면 재시도 없는 쪽이 더 빨라 보이는 함정이 있어, 오류율과 지연을 함께 판정했습니다.

### 운영하며 찾은 것

- **cold start**: vLLM을 새로 띄운 직후 첫 부하에서만 readiness 503과 TTFT P99 4~9초가 나타났고, 같은 프로세스의 다음 구간에서는 0.1초 미만으로 돌아왔습니다. 그 구간에 추론 커널 JIT 컴파일이 집중된 것을 확인했습니다. 재시작 후 warmup이 필요한 근거입니다.
- **제한은 포화 지점을 알고 걸어야 한다**: 96요청 비교에서는 제한 없음이 24/24 성공, P99 91ms로 가장 좋았습니다. 포화 전 부하에서 admission을 걸면 지연과 429만 늘어납니다. 그래서 다음 단계는 동시성 sweep입니다.
- **liveness와 readiness 분리**: GPU 엔진을 멈추면 `/health`는 계속 200이지만 실제 추론은 실패합니다. 추론 기반 readiness로 k3s EndpointSlice에서 Pod가 빠지고 돌아오는 것을 확인했습니다.

자세한 내용: [문서 안내](docs/README.md) · [최신 결과](docs/RESULTS.md) · [실행 증거](evidence/public-integration-20261023/README.md)

## 바로 실행해 보기 (GPU 없이)

```bash
docker compose up -d --build
curl -s localhost:8000/readyz
curl -s localhost:8000/v1/chat/completions \
  -H 'content-type: application/json' \
  -d '{"messages":[{"role":"user","content":"hello"}]}'
# Prometheus http://localhost:9090 · Grafana http://localhost:3000
```

테스트와 lint:

```bash
python -m venv .venv && . .venv/bin/activate   # Windows: .\.venv\Scripts\activate
pip install -r requirements-dev.txt
pytest -q && ruff check .
```

실제 GPU 모델 실행은 [로컬 실행 가이드](docs/RUN-LOCAL.md)와 [Docker GPU 보안 구성](docs/docker-gpu-security-migration.md)을 참고하세요.

## 검증 범위

| 항목 | 상태 | 근거 |
| --- | --- | --- |
| Docker에서 vLLM 실제 추론·SSE·복구 | 검증 | [운영 마감 기록](docs/OPERATIONAL-CLOSURE.md) |
| WSL k3s에서 GPU Pod·vLLM·Gateway·DCGM 수집 | 검증 | [Kubernetes 실측](docs/KUBERNETES-LIVE-VALIDATION.md) |
| Pod 삭제·모델 로드 실패·GPU 부족 Pending 복구 | 검증 | 같은 문서, `scripts/failure-tests/` |
| 120분 장시간 관측 | 부분 실패(기록 보존) | [야간 관측](docs/reports/2026-10-22-overnight-observation.md) |
| Gateway 단위·계약 테스트, 경보 규칙 테스트 | CI에서 매 push | `tests/`, `monitoring/operations/alerts.test.yml` |
| 동시성 sweep으로 찾은 포화 지점 | 미실행 (스크립트 준비) | `scripts/load-test/concurrency_sweep.py` |
| 다중 GPU, 자동 확장(KEDA/HPA), production 운영 | 범위 밖 | — |

## 한계와 다음 단계

- 0.5B 모델과 GPU 한 장, 작은 표본에서 얻은 결과입니다. 일반적인 성능 개선 주장이 아닙니다.
- 다음 실험: 동시성을 1→32로 올리며 처리량–지연 곡선을 그리고, 꺾이는 지점을 근거로 Gateway 동시성 제한값을 정합니다. 더 큰 모델(1.5B~3B, 7B AWQ)로 VRAM과 KV cache 압박을 재현합니다.
- 비공개 원본 저장소의 원시 로그는 개인정보 보호를 위해 일부만 공개했습니다. [공개 범위](docs/reports/2026-10-23-publication-review.md)

## 라이선스

[MIT](LICENSE)
