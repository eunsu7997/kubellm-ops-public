# v2 진행 기록

| 단계 | 상태 및 근거 |
| --- | --- |
| 00 기준선 | 공개 `7e3f3c1`의 전체 트리 일치. 로컬 원본과 별도 작업 사본 사용 |
| 01 Gateway | 엔드포인트, SSE 수명, 오류, 자원 제한 및 TCP 회귀 구현 |
| 02·11 성능 | CPU mock 4개 정책 × 3 seed 및 원시 요청 검산. GPU 실측 미검증 |
| 03·04 admission | 선택적 vLLM 압력 피드백, stale fallback, 공정 큐·인증 검증 |
| 05 GPU | KV/VRAM 관측 및 안전 기준 연결, 감독형 sweep 드라이런. 현재 GPU 런타임 미검증 |
| 06 복구 | 격리 mock process, kind Gateway Pod 교체와 후속 추론 |
| 07 관측성 | promtool, Gateway scrape UP, Grafana 5개 provisioning. Alertmanager 전달 미검증 |
| 08 Kubernetes | 기본·GPU·mock HPA 정적 렌더, live kind CPU 배포·복구·HPA 2→4 |
| 09 보안·soak | Starlette 수정과 Gateway lock 재감사, 공개 diff 검수. GPU soak 미검증 |
| 10 CI | 검증 SHA `eb86625`, 385 PASS/1 SKIP, Docker build 및 증거 ZIP |
| 12·13 시연·보고서 | CPU mock UI 실동작, 실제 캡처 및 [최종 보고서](FINAL-REPORT.md) |
| 14 Git | 공개 작업 브랜치·Draft PR #4. GPU 검증 후 안정 릴리스 재판정 |

검증 실행은 [Actions](https://github.com/eunsu7997/kubellm-ops-public/actions/runs/46342404528)와 [테스트 보고서](TEST-REPORT.md)를 참조한다. 후속 작업은 준비된 GPU 환경의 vLLM 추론, GPU overlay, 포화점과 10/30/60/120분 감독형 부하 검증이다.

후속 점검에서 Alertmanager 실제 전달과 컨테이너 이미지 스캔을 완료했다. Debian 보안 패치를 적용했고 CPU mock의 10분 안정성을 확인했다. 최신 증거와 남은 GPU 조건은 [후속 검수 보고서](FOLLOW-UP-AUDIT.md)에 있다.
