# KubeLLM-Ops v2 후속 검수

2026-11-30 KST. 원 요청의 단계별 조건을 `87b8dec` 당시 보고서 및 CI와 대조했다. 알림은 격리된 내부 수신기로 전달했다.

## 단계별 재검수

| 원 요청 단계 | 후속 검증 | 남은 항목 |
| --- | --- | --- |
| 00 전수 조사 | 현재 이 세션의 WSL, Docker Linux 엔진, Kubernetes API와 GPU 샘플을 다시 확인 | 실행 중인 vLLM 버전·CUDA 런타임 검증 |
| 01 Gateway | 교체한 베이스에서 API·SSE 회귀를 재확인 | 실제 GPU 업스트림 SSE |
| 02, 11 벤치마크·독립 검수 | 완료한 GPU 결과의 원본 CSV를 독립 검산하고 네 그래프를 그리는 명령 추가. 테스트 데이터로 생성·불일치 차단 검증 | 기존·v2 GPU 실측, cold/warm 비교, 실제 포화점·증거 |
| 03, 04 요청 제어 | CPU mock에서 확인한 SLO Guard, 우선순위 및 공정성 회귀 유지 | 실제 vLLM 입력 신호·정적과 동적 성능 비교 |
| 05 GPU VRAM·KV | 실제 호스트 GPU 샘플 및 고정 모델 프로필 확인. Compose와 Kubernetes 모델 revision 일치 | 새 GPU 부하에서 VRAM, DCGM, KV 캐시 압력과 가용량 |
| 06 장애 복구 | 실제 Prometheus 경보가 Alertmanager를 거쳐 webhook에 도착하고 Gateway 재기동 후 해제됨 | 신규 GPU 프로세스 장애·모델 로드 실패·cold start |
| 07 관제 | 실제 CPU mock 알림 발화·해제 PASS. 기존 Grafana/Prometheus·promtool 검증 유지 | 실시간 GPU exporter 및 GPU 기반 경보 |
| 08 Kubernetes | CPU kind·HPA 회귀, 새 GPU 프로필 렌더. GPU 1개 capacity preview가 두 번째 replica를 `CAPACITY_BLOCKED`로 판정 | 실제 GPU Kubernetes 배포와 다중 GPU 확장 |
| 09 보안·안정성 | Debian 보안 패치 및 이미지 재스캔. vLLM 보안 기준 FAIL. CPU mock 10분 3회 PASS. | 실제 GPU 10·30·60·120분 실험과 vLLM 이미지 개선 |
| 10 CI | 코드 검증 SHA `ad41292`에서 387 PASS · 1 SKIP. [회귀 CI](https://github.com/eunsu7997/kubellm-ops-public/actions/runs/46345746759) · [운영 검증](https://github.com/eunsu7997/kubellm-ops-public/actions/runs/46345746724). | 최종 안정 릴리스 조건 |
| 12, 13 시연·문서 | 기존 CPU 시연 증거, 후속 알림 및 보안·안정성 기록 확인 | GPU 시연 실물 증거 |
| 14 Git·릴리스 | 작업 브랜치와 Draft PR #4에 커밋·보고서 반영 | GPU 검증과 이미지 보안 판정을 거쳐 안정 릴리스 재검토 |

## 알림 발화와 해제

**PASS.** 실제 Gateway를 앞에 둔 CPU mock Compose를 띄웠다. 운영 Prometheus 및 Alertmanager 설정 파일을 그대로 마운트하고 프로젝트 내부 webhook receiver를 사용했다. 사고 전 추론과 healthy scrape를 먼저 확인한 뒤 이 검증에서 생성한 Gateway만 정지했다.

| 실제 측정 | 결과 |
| --- | --- |
| 이벤트 | `GatewayScrapeMissing`의 `firing → resolved` 각 1건 |
| 정지 뒤 firing 전달 | 36.623초 |
| 재기동 뒤 resolved 전달 | 5.036초 |
| 재기동 후 실제 CPU mock 응답 및 scrape | PASS |

[알림 원본 JSON](https://github.com/eunsu7997/kubellm-ops-public/actions/runs/46345746724/artifacts/15343723344)

## 컨테이너 이미지 검사

**검사 수행 PASS. vLLM 이미지 보안 판정 FAIL.** Trivy 0.76.2 바이너리를 공식 릴리스 체크섬으로 검증했다. 서비스 이미지 3종을 직접 빌드해 OS·라이브러리를 검사했고, vLLM 이미지는 레지스트리에서 읽어 실행 없이 검사했다.

| 이미지 | CRITICAL 기록 | HIGH 기록 | 수정 버전이 있는 HIGH·CRITICAL 기록 |
| --- | ---: | ---: | ---: |
| Gateway · mock · alert-receiver 각각 | 0 | 53 | 0 |
| 현재 사용 중인 고정 vLLM 이미지 | 83 | 1,248 | 1,133 |
| 공식 후보 vLLM 0.34.0 | 18 | 334 | 154 |

집계 단위는 스캔의 패키지·취약점 레코드다. 설치된 소프트웨어의 검사 결과이며 실제 Gateway 호출 경로의 영향 판정은 별도다. 0.34.0 후보의 스캔 digest는 `sha256:20fdb089454afbb324efa4110a2c025ff7b27cc1a086e07aa580b18df8ad1ce1`이다. 잔존 위험과 GPU 호환성 미검증으로 서빙 프로필은 기존 고정 digest를 유지했다.

Gateway와 mock의 Python 3.12 베이스를 같은 Debian 13.8 digest로 맞췄다. 이후 Debian DSA-6657-1의 `libzstd1` 최소 수정 버전 `1.5.7+dfsg-1+deb13u1`을 빌드에서 검사했다. 세 서비스 이미지에 남아 있던 수정 가능한 HIGH 기록은 재스캔에서 사라졌다.

[서비스 이미지 원본](https://github.com/eunsu7997/kubellm-ops-public/actions/runs/46345746724/artifacts/15343504824) · [기존 vLLM 이미지 원본](https://github.com/eunsu7997/kubellm-ops-public/actions/runs/46345746724/artifacts/15343234444) · [0.34.0 후보 원본](https://github.com/eunsu7997/kubellm-ops-public/actions/runs/46345746724/artifacts/15344022391) · [Debian 공지](https://security-tracker.debian.org/tracker/DSA-6657-1)

## 안정성

**PASS (CPU mock 10분).** 같은 seed 1130, 도착률 1 RPS, warmup 30초, 최대 동시 요청 4 조건으로 세 차례 실행했다. 보안 패치가 적용된 최신 이미지의 측정 구간에서 581건 모두 완료됐고, timeout과 429는 0건이다. 종료 시 Gateway in-flight는 0이었다.

| 검증 | 완료 | 첫 생성 콘텐츠 P95 |
| --- | ---: | ---: |
| 기존 베이스 | 581건 | 6.18 ms |
| Debian 13.8 베이스 정렬 | 581건 | 4.90 ms |
| Debian 보안 패치 적용 | 581건 | 4.97 ms |

최신 실행의 Gateway RSS는 56.168 → 56.293 MiB였다. 시작과 종료의 두 관측점이다. 위 측정은 CPU mock 안정성에 대한 판정이다. GPU의 10·30·60·120분과 온도·VRAM 장시간 추세는 미검증이다.

[패치 적용 후 10분 실행 CSV·JSON·메트릭](https://github.com/eunsu7997/kubellm-ops-public/actions/runs/46345746724/artifacts/15344118436) · [첫 10분 실행 원본](https://github.com/eunsu7997/kubellm-ops-public/actions/runs/46345116534/artifacts/15343494542)

## 실제 GPU 실행 조건

`python scripts/ops/gpu_preflight.py`를 실행했다. 검사는 서비스를 기동하거나 기존 GPU 작업을 변경하지 않는다.

| 관측 | 재검수 결과 |
| --- | --- |
| GPU · 드라이버 | RTX 4060, 616.92 |
| 총량 · 가용 · 온도 | 8,188 MiB · 2,215 MiB · 65°C. 12:23 KST 재실행은 2,222 MiB · 64°C |
| 현재 모델 시작 예산 | 프로필 GPU 메모리 비율 0.4 기준 3,276 MiB |
| WSL 및 Docker Linux 엔진 | `Wsl/E_ACCESSDENIED`, Docker Linux 엔진 연결 불가 |
| 현재 세션 Kubernetes API | loopback 연결 권한 오류 |
| 실행 결정 | preflight 종료 코드 2. 새 모델 기동 및 GPU 부하 실험 미실행 |

GPU 검증 재개 조건은 접근 가능한 Docker/WSL 런타임, 고정된 모델 프로필에 맞는 가용 VRAM, 보안 후보의 승인된 사용 경로다. 실제 GPU 추론·포화·성능 비교·장시간 안정성·Kubernetes GPU 경로는 미검증이다. 실제 센서 및 원시 CSV가 생기면 [사용자 가이드](USER-GUIDE.md)의 방식으로 그래프를 생성한다.

## 반영

신규 스크립트, Dockerfile, GPU 매니페스트와 경보·스캔·mock 안정성 증거를 [Draft PR #4](https://github.com/eunsu7997/kubellm-ops-public/pull/4)에 반영했다. 실제 GPU 및 vLLM 이미지 보안 문제로 안정 릴리스는 보류한다.
