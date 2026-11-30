# 변경 이력

## v2.0 작업 브랜치

- Gateway 전체 deadline, SSE 완료 검증, 요청 ID, 첫 생성 delta 지표와 선택적 요청 크기·출력 예산 제한.
- 정적 제한을 기본으로 유지하고 vLLM 압력 기반 동적 모드 및 가중 순환 우선순위 요청 큐 추가.
- 안전 하네스 연동 closed-loop GPU sweep, 세 seed의 open-loop CPU mock 정책 비교, CPU mock 시연 지원.
- 다섯 Grafana 대시보드, Prometheus 경보, 선택적 mock CPU HPA, 신호 기반 백엔드 복구 검증, CI 검증 자료.
- GPU 실측과 릴리스 판정은 [최종 보고서](docs/v2/FINAL-REPORT.md)를 참조한다.
