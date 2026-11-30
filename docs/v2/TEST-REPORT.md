# 테스트 및 실행 보고서

검증 시각 2026-11-30 11:41–11:44 KST. 환경 GitHub Actions Ubuntu 24.04, Python 3.12, 격리 kind, CUDA 없는 CPU runner. 아래 결과의 검증 SHA는 `eb86625faf82338122a88ee86a57d2d9758a8a2f`이다.

| 실제 실행 | 종료 및 결과 |
| --- | --- |
| `ruff check .` | 0 · PASS |
| `pytest -q --junitxml=.runtime/pytest.xml` | 0 · 385 PASS, 0 FAIL, 1 SKIP. Linux에서 Windows taskkill용 테스트가 건너뛰어졌다. |
| 전체 YAML parse 및 `kubectl kustomize` 기본·GPU·mock HPA | 0 · PASS |
| `promtool test rules alerts.test.yml` | 0 · PASS |
| Gateway와 mock 각각 Docker build | 0 · PASS |
| `compare_v2_mock.py --baseline-root … --baseline-python … --out .runtime/v2-mock` | 0 · 네 정책 × 3 seed, 요청 중복·누락과 지표 검산 PASS |
| `scenario2_backend_unavailable.py` | 0 · 504, 502, 추론 복귀 검증. 장애 발생 추정 시점부터 정상 추론까지 0.999초 |
| Docker Compose 및 Grafana API | 0 · 5개 대시보드 provisioning, Prometheus Gateway scrape UP |
| 브라우저 시연 | 0 · 실제 mock SSE 요청 완료 확인 후 `mock-chat-demo.png` 캡처 |
| `pip-audit` Gateway lock | 0 · 검사 시점에 알려진 취약점 0건 |
| kind 기본 배포, Gateway Pod 교체, mock 추론 | 0 · 기본 배포와 교체 후 추론 PASS. Pod 삭제 시점부터 후속 검수까지 7초 |
| kind HPA 및 Metrics Server | 0 · 격리된 Gateway에 제한된 CPU 부하, 준비된 replica 2→4, 후속 mock 추론 PASS |

[GitHub Actions 작업](https://github.com/eunsu7997/kubellm-ops-public/actions/runs/46342404528) · [JUnit·원시 부하·복구·시연 자료 ZIP](https://github.com/eunsu7997/kubellm-ops-public/actions/runs/46342404528/artifacts/15343200225)

별도 Windows 로컬 검사에서 선택한 79개 테스트가 통과했다. 로컬 전체 실행은 asyncio 자체 loopback 초기화 권한에서 중단됐으며, 전체 회귀와 실시간 네트워크는 GitHub Actions에서 실행했다.

## 실패와 재검증

- 보관된 vLLM 파일은 본문 앞에 HTTP 실행 기록을 포함했다. 실제 응답 본문으로 분리한 뒤 압력 지표 파서 검사를 통과했다.
- kind 첫 검증의 Service 포트가 컨테이너 포트를 가리켜 port-forward에 실패했다. Service의 80번을 지정해 Pod 복구를 확인했다.
- FastAPI/Starlette 수정 후보에서 idle SSE 연결 취소 회귀가 생겼다. 명시적 ASGI 수신 감시를 추가한 뒤 실제 TCP 회귀가 통과했다.
- HPA 준비 중 kubelet 인증서 서명이 포트 포워딩 뒤로 배치돼 TLS 연결이 실패했다. 격리 노드 CSR 주체와 주소를 확인하고 서비스 검사 전에 서명하여 검증을 통과했다.

신규 GPU 및 DCGM 실시간 수집, GPU Kubernetes 배포, GPU 장시간 안정성, GPU replica 확장은 미검증이다. CPU mock Alertmanager 실제 배달과 10분 mock 안정성 결과는 [후속 검수 보고서](FOLLOW-UP-AUDIT.md)에 추가했다.

후속 변경의 회귀는 [CI 실행](https://github.com/eunsu7997/kubellm-ops-public/actions/runs/46345746759)에서 387 PASS, 0 FAIL, 1 SKIP이다. GPU 시작 전 점검과 GPU 차트 입력 검증은 호스트에서 별도로 실행했다.
