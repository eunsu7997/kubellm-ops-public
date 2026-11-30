# 보안 검수

## 수행한 점검과 수정

| 항목 | 결과 |
| --- | --- |
| Gateway 고정 Python 의존성 | 최초 `pip-audit`에서 Starlette 0.38.6 한 패키지에 취약 결과 14개가 보고됐다. 중복 advisory 레코드가 있다. FastAPI 0.136.1 및 Starlette 1.3.1로 올리고 idle SSE 연결 취소 회귀를 수정했다. 재감사에서 알려진 취약점 0건이다. |
| 공개 diff | 비밀 키 헤더, GitHub 토큰, AWS·OpenAI 키 형식 및 사용자 로컬 경로 패턴 0건. 변경 코드의 자료 출처와 테스트 설정을 함께 검토했다. |
| 요청과 로깅 | Gateway 요청 ID는 새로 생성하고 로그·HTTP 헤더로 전달한다. 메트릭 label은 유한 priority·결과·상태·실패 원인만 사용한다. 프롬프트와 인증 토큰은 로그나 label에 기록하지 않는다. |
| 우선순위 신뢰 경계 | 공유 토큰이 있는 신뢰된 로컬 요청만 priority를 적용한다. Kubernetes는 선택적 Secret 참조를 사용한다. 일반적인 API 인증은 별도의 운영 계층이 담당해야 한다. |
| 요청 자원 | 전체 deadline, 선택적 본문 크기 및 출력 토큰 상한, admission/큐 한도. 200 이후 중단된 응답은 실패로 남기고 자동 재전송하지 않는다. |
| 운영 배포 | Docker 이미지 build, localhost 포트, 기존 비root Gateway와 RBAC 접근 검토. CI의 kind 인증서 서명은 요청 주체와 테스트 노드 내부 주소를 확인한 뒤 수행했다. |

[검사 실행](https://github.com/eunsu7997/kubellm-ops-public/actions/runs/46342404528) · [Gateway 의존성 검사 JSON 포함 ZIP](https://github.com/eunsu7997/kubellm-ops-public/actions/runs/46342404528/artifacts/15343200225) · [Starlette 보안 공지](https://github.com/Kludex/starlette/security/advisories)

## 검증 범위

Gateway lock 감사는 명시적 고정 Python 패키지 범위다. 후속 검수에서 서비스 컨테이너 OS 및 vLLM 이미지에 대한 Trivy 검사를 완료했다. Alertmanager 발화·해제는 CPU mock에서 실제 내부 receiver를 통해 검증했다. 실서버 네트워크 정책 및 멀티테넌트 인증·감사는 미검증이다. 비공개 원본, 외부 서비스 노출과 실제 사용자의 GPU 작업에는 변경을 가하지 않았다.

## 후속 이미지 보안 판정

Gateway, mock, alert-receiver는 Debian 보안 업데이트를 적용했고, 수정 버전이 있는 HIGH·CRITICAL 레코드가 재스캔에서 0이었다. 이미지마다 HIGH 레코드 53건이 남았다. 기존 vLLM 이미지에는 CRITICAL 83건, 공식 0.34.0 후보에는 18건이 남았다. vLLM 이미지의 안정 릴리스 보안 판정은 FAIL이다. [실측 원본과 상세 집계](FOLLOW-UP-AUDIT.md)
