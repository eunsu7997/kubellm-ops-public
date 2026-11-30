# v2 진행 기록

| 단계 | 결과 |
| --- | --- |
| 00 기준선 | 공개 Git 트리 대조 PASS, 과거 공개 CI 성공 확인. 현행 GPU 추론, WSL, Docker 엔진 및 Kubernetes API 미검증 |
| 01 Gateway | deadline, SSE 완료 조건 및 회귀 테스트 구현 후 CI 검증 진행 |
| 02–14 | 후속 진행 |

공개 기준 SHA는 `7e3f3c1`이다. 정적 검증 명령은 `python -m ruff check .`, `kubectl kustomize k8s/`, `kubectl kustomize k8s/overlays/gpu`이다. 전체 Python 회귀는 Linux에서 `python -m pytest -q`로 수행한다.
