# 최종 검수 체크리스트

| 항목 | 상태 | 근거 |
| --- | --- | --- |
| 기존 API 기능 | PASS | Linux API·TCP 회귀 |
| 정상 SSE | PASS | 원본 바이트 릴레이와 브라우저 시연 |
| 불완전 SSE 실패 계측 | PASS | 생성 데이터, DONE 및 비정상 EOF 회귀 |
| timeout과 disconnect | PASS | 응답 전·후 deadline, TCP 취소 |
| 슬롯 누수 방지 | PASS | 단위 테스트 및 12번의 mock 실행 직후 in-flight·queue 0 |
| GPU 모델 추론 | 미검증 | 현재 WSL/Docker Linux 경로 접근 제한 |
| GPU 성능 측정 | 미검증 | 새 GPU 원시 데이터 없음 |
| GPU 포화점 | 미검증 | 감독형 sweep dry-run만 확인 |
| 동적 요청 제한 | PASS | mock 실시간 지표 및 누락·만료 회귀 |
| 우선순위 스케줄링 | PASS | 지표 분리, 인증 확인 및 mock 연동 |
| starvation 방지 | PASS | 높은 우선순위 수요가 지속되는 테스트에서 낮은 순위 처리 |
| VRAM 및 KV 캐시 실시간 지표 | 미검증 | KV 파서와 과거 공개 원천 파일 대조는 PASS |
| 장애 감지 | PASS | 격리된 mock timeout과 backend 실패 |
| 장애 복구 | PASS | process, Kubernetes Gateway Pod 및 후속 mock 추론 |
| Prometheus 수집 | PASS | mock Gateway scrape UP |
| Grafana 대시보드 | PASS | 공유 datasource에서 v2 dashboard 5개 provisioning |
| Alertmanager 배달 | PASS (CPU mock) | 실제 Prometheus → Alertmanager → 내부 receiver의 firing·resolved |
| Kubernetes 배포 | PASS (CPU mock) | CI kind. GPU overlay 렌더 PASS, live GPU 배포 미검증 |
| CPU mock 자동 확장 | PASS | Metrics Server / HPA, 준비 replica 2→4 및 후속 추론 |
| 보안 점검 | 부분 PASS · vLLM 이미지 FAIL | 서비스 이미지 검사와 Debian 조치 후 수정 버전이 있는 HIGH·CRITICAL 0, 기존 vLLM 이미지 CRITICAL 83개 기록 |
| 장시간 안정성 | PASS (CPU mock 10분) · GPU 미검증 | 실제 GPU의 10/30/60/120분은 실행 환경과 시작 VRAM에서 차단됨 |
| 전체 회귀 | PASS | Linux 후속 387 PASS, 1 SKIP, 0 FAIL |
| CI | PASS (검증 SHA) | `ad41292` 회귀와 운영 검증 |
| 문서 재현성 | PASS (CPU) | CI CPU mock·Docker·kind 및 정적 렌더. 실제 GPU 재현 미검증 |
| 캡스톤 시연 | PASS (CPU) | 실제 SSE 응답·스크린샷·복구 기록 |
| GitHub 원격 반영 | PASS | `upgrade/v2.0`, [Draft PR #4](https://github.com/eunsu7997/kubellm-ops-public/pull/4) |
| 보고서 업로드 | PASS | `docs/v2/` 및 CI 증거 링크 |
| v2.0.0 안정 릴리스 | 보류 | 실제 GPU 및 장시간 운영 검증, vLLM 이미지 보안 판단 필요 |

[검증 실행](https://github.com/eunsu7997/kubellm-ops-public/actions/runs/46342404528) · [상세 테스트 보고서](TEST-REPORT.md)

[미검증 항목 재점검과 추가 증거](FOLLOW-UP-AUDIT.md)
