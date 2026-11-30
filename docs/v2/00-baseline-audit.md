# KubeLLM-Ops v2 기준선

2026-11-30 · 공개 main `7e3f3c130b8c67d76295f3849b699d495df1cb15`

## 원본과 작업본

- 공개 저장소와 로컬의 비공개 원본은 별도 이력을 가진다. 작업은 공개 내보내기의 `26951bc`에서 출발해 공개 main의 변경을 덮어쓴 뒤, 모든 Git blob과 트리 `3a44519310ee5a40c0e1714239ae6b9c0938b120`를 대조한 격리 사본에서 진행했다. 원본 작업 디렉터리에는 쓰지 않았다.
- 공개 커밋 `2370534`와 `7e3f3c1`은 load-test 클라이언트의 deadline 및 회귀 테스트다. Gateway는 별도 SSE 실행 경로를 가지며 깨끗한 EOF를 성공으로 집계했다.
- 공개 main의 기존 [GitHub Actions](https://github.com/eunsu7997/kubellm-ops-public/actions/runs/46337778008)는 성공했다. 로컬 전체 pytest는 Windows asyncio의 내부 loopback 소켓 생성에서 정지하는 것을 확인했다. 같은 테스트를 리눅스 CI에서 재실행한다.

## 실행 환경

| 항목 | 확인 |
| --- | --- |
| GPU | RTX 4060, 총 8,188 MiB, 드라이버 616.92. 점검 시 VRAM 5,843 MiB 사용, 60°C |
| Python | 3.14.7, 기존 개발 가상환경에 FastAPI 0.115.0, httpx 0.27.2, pytest 8.3.3, Ruff 0.6.9 |
| Docker | CLI 29.8.0. Linux 엔진 파이프 연결 불가 |
| WSL | `wsl --list --quiet` 접근 거부 |
| Kubernetes | kubectl 1.36.1, Kustomize 5.8.1. 기존 컨텍스트의 API 연결 거부 |
| vLLM | 현재 실행 버전·GPU 추론 미검증. 기존 공개 증거에 running, waiting, KV 캐시 및 TTFT 시계열 존재 |
| GitHub | 작업 브랜치 전송과 Actions 검증에 인증된 GitHub API 사용. 로컬 Git HTTPS는 DNS 해석 불가 |

## 기존 기능과 변경 범위

| 영역 | 기존 | v2 대상 |
| --- | --- | --- |
| Gateway | 정적 동시성, 상태 코드 매핑, readiness, SSE 프록시 | 요청 deadline, 완료 분류, 생성 delta 지연, 자원 제한, 슬롯 정리 |
| 성능 | 동시성 sweep, open-loop, 실패 포함 SLO 집계, mock rehearsal | 동일 부하 비교, 원시 결과 검산, GPU 실행 가능 시 현행 기준선 |
| 요청 제어 | 정적 한도와 오프라인 운영 도구 | 실시간 KV 캐시·대기량 기반 한도와 선택적 공정 큐 |
| 모니터링 | Grafana, Prometheus 설정, 일부 경보 테스트 | 제어 근거, 큐, 생성 지연, 실패 표시 |
| Kubernetes | mock/GPU Kustomize, probes, NetworkPolicy, capacity preview | 종료·운영 정책 점검과 재현 가능한 검증 |

신규 GPU 기준선 및 포화점은 미검증이다. [기존 결과](../RESULTS.md)와 [기존 Kubernetes 실험](../KUBERNETES-LIVE-VALIDATION.md)은 과거 조건의 근거로 참고한다. 실측 가능한 장비에서만 safety harness와 기존 중단 기준을 적용한다.
