# 변경 보고서

기준 공개 main은 `7e3f3c1`이다. 코드 변경별 목적, 검사 및 관련 커밋을 표에 기록했다.

| 파일 | 변경 전후 및 이유 | 관련 검증 | 커밋 |
| --- | --- | --- | --- |
| `gateway/app/main.py` | 기존 FastAPI 중계 → 전체 deadline과 구조화 로그, SSE 수명 관리, 정적·동적·큐 admission 통합 | SSE 회귀 및 실제 loopback disconnect | `b0b5dec, 0bbdbca` |
| `gateway/app/config.py` | 기본 Gateway 설정 → deadline, 본문/출력 제한과 제어·큐 설정 검증 | SSE 회귀 및 실제 loopback disconnect | `b0b5dec, 0bbdbca` |
| `gateway/app/metrics.py` | 요청·readiness 지표 → 생성 delta, SSE 실패, 동적 제어와 우선순위 지표 | SSE 회귀 및 실제 loopback disconnect | `b0b5dec, 0bbdbca` |
| `gateway/app/sse.py` | 신규 → 제한된 SSE 파서, 안전한 연결 종료의 공통 구현 | SSE 회귀 및 실제 loopback disconnect | `b0b5dec, 0bbdbca` |
| `tests/test_gateway_streaming.py` | 정상 SSE 위주 → 불완전·비정상 이벤트, 느린 스트림 및 연결 정리 검증 | SSE 회귀 및 실제 loopback disconnect | `b0b5dec, 0bbdbca` |
| `scripts/ops/http_admission.py` | 기존 실험용 admission → 중계가 중단될 때 실험 lease 반환 | SSE 회귀 및 실제 loopback disconnect | `b0b5dec, 0bbdbca` |
| `tests/test_http_admission.py` | 기존 네트워크 통합 시험 → 새 의존성과 동일한 명시적 ASGI 수신 감시로 지연 upstream 재현 | SSE 회귀 및 실제 loopback disconnect | `b0b5dec, 0bbdbca` |
| `gateway/app/admission.py` | 신규 → vLLM 압력 수집, AIMD, 표본 하한·지표 수명·fallback | 제어 상태 및 큐 단위·모의 통합 검증 | `8161ec3, 44b0245, 9057fe5` |
| `gateway/app/priority_queue.py` | 신규 → 요청 거절 및 복귀, 가중 순환 큐, 예약 슬롯 회수 | 제어 상태 및 큐 단위·모의 통합 검증 | `8161ec3, 44b0245, 9057fe5` |
| `tests/test_gateway_guard.py` | 신규 → 실제 기록 지표 파싱, 지표 누락·복구·하한 검증 | 제어 상태 및 큐 단위·모의 통합 검증 | `8161ec3, 44b0245, 9057fe5` |
| `tests/test_gateway_priority.py` | 신규 → 신뢰 헤더, 큐 포화·만료·disconnect 및 공정성 | 제어 상태 및 큐 단위·모의 통합 검증 | `8161ec3, 44b0245, 9057fe5` |
| `mock-backend/app/main.py` | CPU mock → 선택적 가상 압력 지표와 스트리밍 usage | 세 seed 모의 실험과 sweep dry-run | `8208d45, 8f83bef, a3d655b, 63ba6b8` |
| `scripts/load-test/compare_v2_mock.py` | 신규 → 네 정책 비교, baseline 격리, 원시 요청 검산과 drain 포함 처리량 | 세 seed 모의 실험과 sweep dry-run | `8208d45, 8f83bef, a3d655b, 63ba6b8` |
| `scripts/load-test/concurrency_sweep.py` | 기존 폐쇄형 sweep → warmup, 완료 토큰 usage, 출력 예산·감독 저널 보강 | 세 seed 모의 실험과 sweep dry-run | `8208d45, 8f83bef, a3d655b, 63ba6b8` |
| `scripts/load-test/open_loop.py` | 기존 개방형 부하 → 승인된 loopback Gateway에만 선택적으로 신뢰 토큰 연결 | 세 seed 모의 실험과 sweep dry-run | `8208d45, 8f83bef, a3d655b, 63ba6b8` |
| `scripts/load-test/supervised_sweep.py` | 신규 → 기존 안전 하네스와 sweep 연결, GPU 센서 기반 부하 자동 정지 | 세 seed 모의 실험과 sweep dry-run | `8208d45, 8f83bef, a3d655b, 63ba6b8` |
| `scripts/failure-tests/scenario2_backend_unavailable.py` | 장애 감지 중심 → 재기동·추론 복귀·시각 기록, 결과에 따른 종료 코드 | 세 seed 모의 실험과 sweep dry-run | `8208d45, 8f83bef, a3d655b, 63ba6b8` |
| `scripts/ops/chat_demo.html` | GPU 화면 → mock 모드의 출처 표시 및 응답 완주 표시 | 세 seed 모의 실험과 sweep dry-run | `8208d45, 8f83bef, a3d655b, 63ba6b8` |
| `scripts/ops/chat_demo.py` | GPU 전용 로컬 시연 → mock·GPU 선택, 기존 기본 실행 보존 | 세 seed 모의 실험과 sweep dry-run | `8208d45, 8f83bef, a3d655b, 63ba6b8` |
| `docker-compose.v2.yml` | 신규 → 기존 Compose 스택 위에 선택적인 Gateway 운영 정책 | Kustomize, Grafana provisioning, Prometheus rule 및 kind | `8f83bef, 39852f7, eb86625` |
| `k8s/gateway/configmap.yaml` | Gateway 설정 → v2 기능의 정적 기본값 | Kustomize, Grafana provisioning, Prometheus rule 및 kind | `8f83bef, 39852f7, eb86625` |
| `k8s/gateway/deployment.yaml` | 기존 rollout → 종료 유예와 선택적 Secret 참조 | Kustomize, Grafana provisioning, Prometheus rule 및 kind | `8f83bef, 39852f7, eb86625` |
| `k8s/overlays/mock-autoscale/kustomization.yaml` | 신규 → mock 배포의 CPU HPA 변형 | Kustomize, Grafana provisioning, Prometheus rule 및 kind | `8f83bef, 39852f7, eb86625` |
| `k8s/overlays/mock-autoscale/gateway-hpa.yaml` | 신규 → CPU 기반 2∼4개 Gateway replica | Kustomize, Grafana provisioning, Prometheus rule 및 kind | `8f83bef, 39852f7, eb86625` |
| `monitoring/operations/alerts.yml` | 기존 readiness 경보 → 과부하·SLO·지표 수명·GPU 경보 | Kustomize, Grafana provisioning, Prometheus rule 및 kind | `8f83bef, 39852f7, eb86625` |
| `monitoring/operations/alerts.test.yml` | 기존 readiness 테스트 → 지표 수집 비활성 및 유효기간 조건 | Kustomize, Grafana provisioning, Prometheus rule 및 kind | `8f83bef, 39852f7, eb86625` |
| `monitoring/grafana/dashboards/kubellm-v2-service.json` | 신규 → 서비스 처리량·성공·생성 지연·TTFT | Kustomize, Grafana provisioning, Prometheus rule 및 kind | `8f83bef, 39852f7, eb86625` |
| `monitoring/grafana/dashboards/kubellm-v2-gpu.json` | 신규 → VRAM·온도·전력·KV 캐시와 수집 상태 | Kustomize, Grafana provisioning, Prometheus rule 및 kind | `8f83bef, 39852f7, eb86625` |
| `monitoring/grafana/dashboards/kubellm-v2-admission.json` | 신규 → 제어 상태·한도·백엔드 큐·판단 사유 | Kustomize, Grafana provisioning, Prometheus rule 및 kind | `8f83bef, 39852f7, eb86625` |
| `monitoring/grafana/dashboards/kubellm-v2-recovery.json` | 신규 → 장애·readiness·재시작·활성 경보 | Kustomize, Grafana provisioning, Prometheus rule 및 kind | `8f83bef, 39852f7, eb86625` |
| `monitoring/grafana/dashboards/kubellm-v2-priority.json` | 신규 → 우선순위별 결과·대기·지연 | Kustomize, Grafana provisioning, Prometheus rule 및 kind | `8f83bef, 39852f7, eb86625` |
| `tests/test_v2_infrastructure.py` | 신규 → CPU HPA와 대시보드 JSON 구조 검증 | Kustomize, Grafana provisioning, Prometheus rule 및 kind | `8f83bef, 39852f7, eb86625` |
| `gateway/requirements.txt` | FastAPI 0.115.0 → 0.136.1, Starlette 1.3.1 명시 | pip-audit와 회귀 테스트 | `63ba6b8, 5173719` |
| `gateway/requirements.lock.txt` | Gateway 고정 종속성 → FastAPI·Starlette와 annotated-doc 업데이트 | pip-audit와 회귀 테스트 | `63ba6b8, 5173719` |
| `mock-backend/requirements.txt` | mock 웹 스택 → 동일 FastAPI/Starlette 수정 버전 | pip-audit와 회귀 테스트 | `63ba6b8, 5173719` |
| `.github/workflows/ci.yml` | 기존 lint·테스트·정적 Kustomize → 위 작업 외 규칙, Docker, mock 성능·복구·시연, 의존성 검사 및 격리 kind | 공개 GitHub Actions 증거 ZIP | `8208d45, a3d655b, 9938b6b, 39852f7, eb86625` |
| `.github/kind-v2-ci.yaml` | 신규 → 테스트용 kubelet 서명 부트스트랩 | 공개 GitHub Actions 증거 ZIP | `8208d45, a3d655b, 9938b6b, 39852f7, eb86625` |
| `.github/scripts/capture_mock_demo.cjs` | 신규 → 실제 CPU mock 응답을 받은 시연 화면 캡처 | 공개 GitHub Actions 증거 ZIP | `8208d45, a3d655b, 9938b6b, 39852f7, eb86625` |

## 문서와 검수 주의점

- `README.md`와 `CHANGELOG.md`는 캡스톤 범위와 현재 검증 결과의 진입점이다.
- `docs/v2/`는 기준선, 구현 계획, 진행 상태와 최종 검수 자료를 제공한다. 보고서에는 공개 가능한 측정 자료만 포함했다.
- `REQUEST_TIMEOUT`이 전체 deadline의 기본값으로도 적용된다. 정적 admission과 API 모델 전달 방식은 기본으로 유지된다.
- 검증용 mock 및 실험용 admission을 런타임 GPU 서버와 구분한다. 실제 GPU 모델 구성은 기존 운영 프로필을 사용한다.
- `3f99190`은 Windows 작업본 패치 실패 후 커밋 생성이 이어져 생긴 빈 커밋이다. 실제 수정은 `0bbdbca`에 있고 이후 빈 트리 차이를 차단했다.

## 후속 변경 파일

| 파일 | 변경 | 근거 |
| --- | --- | --- |
| .github/workflows/operations-validation.yml | 알림 실배달, 이미지 패키지 취약점 분석, 10분 CPU mock 안정성 | Operations validation |
| scripts/failure-tests/alert-delivery.compose.yml | 운영 설정을 쓰는 별도 CPU mock Compose | firing 및 resolved |
| scripts/failure-tests/verify_alert_delivery.py | 실제 추론 복구와 webhook 수신 검증 | alert-delivery.json |
| scripts/ops/gpu_preflight.py | Docker 엔진·GPU 모델 기동 여유 검증 | 호스트 실행 및 단위 테스트 |
| tests/test_gpu_preflight.py | 메모리 경계값 및 고정 모델 검증 | Linux CI |
| scripts/load-test/plot_gpu_sweep.py | GPU CSV 원시 분모 검산 및 그래프 생성 | 렌더 fixture와 불일치 차단 확인 |
| k8s/vllm/deployment.yaml | secure Compose의 모델 revision과 동일하게 고정 | GPU Kustomize 렌더 |
| gateway/Dockerfile | Debian 베이스와 libzstd 보안 패치 | 이미지 빌드·Trivy |
| mock-backend/Dockerfile | Debian 베이스와 libzstd 보안 패치 | 이미지 빌드·Trivy |

[후속 단계별 판정과 증거](FOLLOW-UP-AUDIT.md)
