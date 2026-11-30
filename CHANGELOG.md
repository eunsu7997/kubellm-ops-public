# 변경 이력

## v2.0 작업 브랜치

- Gateway 전체 deadline, SSE 완료 검증, 요청 ID, 첫 생성 delta 지표와 선택적 요청 크기·출력 예산 제한.
- 정적 제한을 기본으로 유지하고 vLLM 압력 기반 동적 모드 및 가중 순환 우선순위 요청 큐 추가.
- 안전 하네스 연동 closed-loop GPU sweep, 세 seed의 open-loop CPU mock 정책 비교, CPU mock 시연 지원.
- 다섯 Grafana 대시보드, Prometheus 경보, 선택적 mock CPU HPA, 신호 기반 백엔드 복구 검증, CI 검증 자료.
- GPU 실측과 릴리스 판정은 [최종 보고서](docs/v2/FINAL-REPORT.md)를 참조한다.

### 후속 검증과 보안 수정

- 실제 Prometheus 경보가 Alertmanager를 거쳐 프로젝트 내부 webhook으로 전달되고 복구 시 해제되는 격리 테스트를 추가했다.
- Gateway와 mock의 Debian 베이스를 동일 digest로 맞추고, libzstd 보안 업데이트를 적용했다. Debian 이미지 및 운영·후보 vLLM 이미지 스캔을 검증했다.
- GPU 모델 시작 전 VRAM·Docker 점검과 측정 CSV 검산 및 GPU 그래프 생성 명령을 추가했다. secure Compose와 GPU Kubernetes에서 같은 모델 revision을 사용한다.
- 추가 결과와 환경으로 인해 미검증인 항목은 [후속 보고서](docs/v2/FOLLOW-UP-AUDIT.md)에 기록했다.
