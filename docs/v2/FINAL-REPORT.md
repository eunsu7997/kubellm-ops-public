# KubeLLM-Ops v2.0 최종 작업 보고서

2026-11-30 11:08 KST에 공개 저장소와 로컬 GPU/WSL 환경 확인으로 작업을 시작했다. 11:44 KST에 Linux 회귀·시연·HPA 및 의존성 검수를 완료했다. 결과는 [공개 작업 브랜치](https://github.com/eunsu7997/kubellm-ops-public/tree/upgrade/v2.0)와 [Draft PR #4](https://github.com/eunsu7997/kubellm-ops-public/pull/4)에 있다. 새 GPU 실측과 장시간 안정성이 남아 안정 버전은 보류했다.

**후속 검수.** 실제 Alertmanager 전달과 해제, 이미지 검사, GPU 시작 전 점검 및 10분 CPU mock 안정성 결과를 [후속 검수 보고서](FOLLOW-UP-AUDIT.md)에 추가했다.

## 목적과 기준선

기존 공개 main `7e3f3c1`의 FastAPI Gateway, vLLM·mock 프로파일, Kubernetes 설정과 운영 실험을 기반으로, 요청이 몰리는 환경에서 완료를 정확히 측정하고 제어 정책을 비교할 수 있게 했다. 실제 배포와 과거 GPU 증거의 차이는 [기준선 보고서](00-baseline-audit.md)에 기록했다.

## 기술 변경 및 해결한 문제

| 영역 | 구현 및 판단 |
| --- | --- |
| 요청 수명 | 본문 읽기부터 백엔드 응답까지 전체 deadline을 적용한다. 응답 헤더 이전에는 적절한 502/503/504를 반환하고, 헤더 전송 이후 SSE 실패는 지표에 남긴다. 연결 중단 시 슬롯과 업스트림 응답을 닫는다. |
| SSE | 생성 delta와 [DONE] 모두 확인해야 성공한다. keepalive, role, usage 때문에 첫 바이트를 첫 토큰으로 오인하지 않도록 Gateway 생성 delta와 vLLM TTFT 시계열을 따로 표시한다. |
| 동적 제어 | vLLM 대기열과 KV 캐시, Gateway의 최근 오류율 및 지연을 사용해 AIMD 방식으로 조절한다. 신호 수명과 복귀 지연을 둔 뒤 수집 장애에는 정적 한도를 사용한다. |
| 우선순위 | 가중 순환으로 우선순위를 적용하며 동시 실행 중인 작업은 선점하지 않는다. 큐 길이와 대기 시간을 제한하고 종료한 연결의 대기를 제거한다. |
| 운영 | Prometheus/Grafana 데이터 경로, 경보 규칙, 격리된 장애 시나리오, 종료 유예 및 기존 단일 GPU 자원 요청을 확인했다. mock HPA는 CPU 지표를 사용한다. |
| 보안 | Gateway와 mock Starlette 버전을 갱신했다. 요청 로그와 지표의 민감 정보 노출을 제한하고 Gateway 고정 의존성에서 알려진 취약점 재검출이 없는 것을 확인했다. |

## 실험과 검증 결과

| 항목 | 결과 |
| --- | --- |
| 성능 | CPU mock 3 seed, 정책당 174개 도착. SLO 충족률 기존 무제한 4.6%, 정적 34.5%, 동적 26.4%, 우선순위 큐 12.1%. 큐는 정적 대비 완료 60→82건과 더 긴 대기를 보였다. |
| 회귀 | Ubuntu/Python 3.12, 385 PASS, 1 SKIP, 0 FAIL. 로컬 Windows에서는 독립 검증 79개 통과. |
| 장애 | mock backend 중지부터 추론 복귀까지 0.999초, 격리 kind에서 Pod 교체 및 추론 후속 검수 7초. |
| 확장 | CPU 부하로 kind Gateway 준비 replica 2→4. GPU 복제본 확장은 범위 밖으로 남았다. |
| 관측 | 걸러낸 실패 원인, Gateway scrape UP, Grafana 5개, promtool 규칙 검사 통과. |
| 실제 GPU | RTX 4060 8,188 MiB 감지. WSL·Docker Linux 엔진 접근 문제로 현재 vLLM 실행, GPU 포화점·실험 및 장시간 안정성 미검증. |

동적 정책은 이 CPU mock 부하에서 정적 2보다 SLO를 덜 충족했다. 시작 fallback 4, 감지 간격, synthetic 용량에 따른 결과이며 GPU에 같은 값을 그대로 권장하지 않는다. 상세 수치, 실패 분모, 원시 근거는 [벤치마크 보고서](BENCHMARK-REPORT.md)에 있다.

[최종 기능 CI 실행](https://github.com/eunsu7997/kubellm-ops-public/actions/runs/46342404528) · [원시 요청 CSV, JUnit, 복구 JSON, 시연 PNG](https://github.com/eunsu7997/kubellm-ops-public/actions/runs/46342404528/artifacts/15343200225)

## GitHub 반영 기록

| 커밋 | 변경 |
| --- | --- |
| [`644b6bb`](https://github.com/eunsu7997/kubellm-ops-public/commit/644b6bbdcf6e34dd0348053efb172cde50c94756) | docs(audit): establish v2 baseline and engineering roadmap |
| [`b0b5dec`](https://github.com/eunsu7997/kubellm-ops-public/commit/b0b5decf912468547e7107c95d3a5c6e57289c26) | fix(gateway): enforce deadlines and account for SSE completion |
| [`8161ec3`](https://github.com/eunsu7997/kubellm-ops-public/commit/8161ec3f6b9c7052df7f8d110d37bcd9a325f27c) | feat(admission): adapt concurrency to vLLM pressure |
| [`44b0245`](https://github.com/eunsu7997/kubellm-ops-public/commit/44b0245846d9c69405b5429f03b076251228e280) | feat(scheduler): add bounded fair priority admission |
| [`8208d45`](https://github.com/eunsu7997/kubellm-ops-public/commit/8208d45ca83c7e2c21093d5d80405a7beebef956) | test(benchmark): measure four serving policies on the mock stack |
| [`9057fe5`](https://github.com/eunsu7997/kubellm-ops-public/commit/9057fe51b6c288d725a2693c239ffd608a4b3952) | test(admission): parse the archived vLLM response body |
| [`8f83bef`](https://github.com/eunsu7997/kubellm-ops-public/commit/8f83bef46f9a6eaa7faf6a796b4cc546ac19104b) | feat(operations): verify recovery and provision serving observability |
| [`a3d655b`](https://github.com/eunsu7997/kubellm-ops-public/commit/a3d655bf8ce58437cbde3c882d75f09dc5f42039) | feat(demo): rehearse mock streaming and supervise GPU sweeps |
| [`9938b6b`](https://github.com/eunsu7997/kubellm-ops-public/commit/9938b6b7bceebce69917e66430ff240288d74bb0) | fix(ci): forward the Kubernetes Service port and expose audit results |
| [`63ba6b8`](https://github.com/eunsu7997/kubellm-ops-public/commit/63ba6b82091d06dee8e69d2bb9e5237c2c4afc02) | fix(security): update Starlette and its FastAPI dependency |
| [`5173719`](https://github.com/eunsu7997/kubellm-ops-public/commit/5173719a3502a5a180c11f42cd1c10a4619c11c4) | fix(security): apply the remaining Starlette advisory fix |
| [`39852f7`](https://github.com/eunsu7997/kubellm-ops-public/commit/39852f749a14d9db88e9ef8d9fd9b6e89a6d2091) | test(k8s): check CPU autoscaling with trusted kubelet telemetry |
| [`3f99190`](https://github.com/eunsu7997/kubellm-ops-public/commit/3f9919012dfb64d657c7527c0246aa1b24f30d05) | 빈 커밋. 이후 `0bbdbca`가 해당 변경을 포함 |
| [`0bbdbca`](https://github.com/eunsu7997/kubellm-ops-public/commit/0bbdbca6ae3c4aa04e9ad9e083be5dc68984e2c7) | fix(gateway): cancel idle SSE streams on client disconnect |
| [`eb86625`](https://github.com/eunsu7997/kubellm-ops-public/commit/eb86625faf82338122a88ee86a57d2d9758a8a2f) | fix(k8s): sign the test kubelet before using its API |
| 최종 문서 커밋 | 보고서, 검증 체크리스트, README 및 캡스톤 가이드 |

직접 Git HTTPS의 DNS 제한 때문에 인증된 GitHub Git API로 커밋과 브랜치 fast-forward를 적용했다. 각 커밋 트리 SHA를 로컬과 비교하고 결과를 읽어 확인했다. GitHub 프로필의 기여도 반영 여부는 별개이며 검증하지 않았다.

## 최종 검수와 남은 작업

[변경별 파일 목록](CHANGE-REPORT.md) · [테스트 전체 근거](TEST-REPORT.md) · [보안 범위](SECURITY-REPORT.md) · [품질 판정](FINAL-CHECKLIST.md)

코드는 [사용자 가이드](USER-GUIDE.md)의 브랜치 checkout, `python -m pytest -q`, `docker compose up -d --build`로 CPU 경로부터 확인한다. 캡스톤은 [3분 시연과 5분 대본](CAPSTONE-DEMO.md), [면접 예상 질문](INTERVIEW-QA.md)을 사용한다.

남은 항목은 현재 vLLM 버전 및 GPU 추론, GPU 포화 측정, Kubernetes GPU 배포, 실시간 DCGM 시계열과 실제 GPU의 10/30/60/120분 감독형 부하다. vLLM 이미지의 잔존 취약점도 안정 릴리스를 막는다. GPU runbook과 기존 120분 실패 기록은 유지한다.
