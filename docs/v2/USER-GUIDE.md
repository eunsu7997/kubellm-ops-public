# 사용자 실행 가이드

Python 3.12와 Docker Compose를 사용한다. 브랜치의 CLI는 아래 명령으로 검수할 수 있다.

```bash
git clone --branch upgrade/v2.0 https://github.com/eunsu7997/kubellm-ops-public.git
cd kubellm-ops-public
python -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q
python -m ruff check .
kubectl kustomize k8s/
kubectl kustomize k8s/overlays/gpu
kubectl kustomize k8s/overlays/mock-autoscale
```

Windows에서는 `.\.venv\Scripts\Activate.ps1`을 사용한다. Windows 내부 loopback을 제한하는 실행 환경에서는 Linux CI의 테스트 결과를 확인한다.

## CPU mock 시연

```bash
export KUBELLM_GRAFANA_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')"
docker compose up -d --build
curl -s http://127.0.0.1:8000/readyz
KUBELLM_CHAT_MODE=mock python -m uvicorn scripts.ops.chat_demo:app --port 18004
```

PowerShell에서는 환경변수를 `$env:KUBELLM_CHAT_MODE = 'mock'` 방식으로 설정한다. 채팅 화면은 [로컬 시연](http://127.0.0.1:18004/), 관제는 [Grafana](http://127.0.0.1:3000/), 지표 조회는 [Prometheus](http://127.0.0.1:9090/)를 사용한다. 브라우저에서 질문을 보내면 CPU mock이 질문을 포함한 합성 응답을 SSE로 반환한다. 프로젝트 서비스를 끝낼 때 같은 디렉터리와 Compose 프로젝트에서 `docker compose down`을 사용한다.

## Gateway 설정

| 변수 | 기본값 | 효과 |
| --- | --- | --- |
| `GATEWAY_REQUEST_DEADLINE` | `0` | 전체 요청 수명에 `REQUEST_TIMEOUT`을 사용한다. 양수로 재정의한다. |
| `GATEWAY_MAX_REQUEST_BYTES`, `GATEWAY_MAX_OUTPUT_TOKENS` | `0` | 본문 크기와 출력 토큰 옵션 제한을 켠다. 0은 해당 기능을 끈다. |
| `GATEWAY_MAX_INFLIGHT` | `0` | 프로세스당 정적 동시 실행 한도다. 0은 무제한이다. |
| `GATEWAY_ADMISSION_MODE` | `static` | `adaptive`에서 vLLM 대기/KV 지표로 동시 실행 한도를 조절한다. 양수 fallback과 `GATEWAY_GUARD_MAX` 범위가 필요하다. |
| `GATEWAY_QUEUE_SIZE`, `GATEWAY_QUEUE_TIMEOUT` | `0`, `2`초 | 제한 큐와 대기 예산을 제어한다. |
| `GATEWAY_PRIORITY_TOKEN` | 비어 있음 | 16자 이상의 로컬 공용 비밀에 맞는 요청만 `x-priority`를 사용할 수 있다. |

Compose에서 설정을 쓰려면 환경변수를 설정하고 `docker compose -f docker-compose.yml -f docker-compose.v2.yml up -d --build`를 사용한다. Kubernetes에서는 ConfigMap과 선택적 `gateway-priority` Secret의 `GATEWAY_PRIORITY_TOKEN` 키를 사용한다. 토큰을 매니페스트나 제출 자료에 넣지 않는다. 큐와 제어 값은 Gateway 프로세스 단위이며 replica 사이에 공유되지 않는다. admission의 429는 `Retry-After`를 포함한다. 스트림 전송 중 실패하면 HTTP 상태는 유지되고 `gateway_stream_failures_total`에 원인이 기록된다.

## 실제 GPU 경로

실제 GPU 모델을 시작하기 전에 아래 읽기 전용 점검으로 secure Compose 프로필과 Docker 엔진, GPU 여유 메모리를 확인한다. 모델 초기화용 가용 VRAM 기준은 프로필이 설정한 GPU 메모리 비율로 계산한다. 이미 실행 중인 모델로 부하를 시험할 때는 기존 감독기의 실행 중 중단 기준을 사용한다.

```bash
python scripts/ops/gpu_preflight.py
```

종료 코드 2이면 출력된 사유를 해소한 뒤 다시 점검한다. 0은 시작 전 점검을 통과했다는 뜻이다. 실제 vLLM 버전, CUDA 응답과 첫 추론은 서빙 런타임에서 확인한다. 작업 브랜치의 GPU 이미지 보안 및 실기동 판정은 [후속 검수 보고서](FOLLOW-UP-AUDIT.md)를 참조한다.

과거 운영 환경의 이미지와 모델 정보는 [GPU 운영 절차](../RUN-LOCAL.md)에 있다. 실제 드라이버, vLLM 버전과 `/metrics`, 모델 revision, 장비 점유를 시작 전에 확인한다. GPU 안전 기준은 기존 80°C 또는 가용 VRAM 512 MiB 미만이다. 모델을 바꾸거나 이전 증거를 덮어쓰지 않고 새 출력 폴더로 기록한다.

```bash
# HOST와 revision을 검증한 다음 dry run
python scripts/load-test/supervised_sweep.py --model Qwen/Qwen2.5-0.5B-Instruct \
  --revision 7ae557604adf67be50417f59c2c2f167def9a775 --out results/v2-gpu-dry
# 승인된 로컬 GPU 서비스에서 동일 플랜에 --execute 추가
```

완료된 요청 CSV와 센서 자료를 검산하고 PNG를 만들려면 아래 명령을 사용한다.

```bash
python -m pip install matplotlib
python scripts/load-test/plot_gpu_sweep.py --run results/v2-gpu-run --out results/v2-gpu-sweep.png
```

`--run`에는 `--execute`로 실제 실행하고 결과를 저장한 디렉터리를 지정한다. 완료 측정이 없거나 원시 요청 수가 요약과 다르면 그래프를 생성하지 않는다.

GPU 시연 UI는 포트 18003의 Gateway가 사용 가능할 때 `python -m uvicorn scripts.ops.chat_demo:app --port 18004`로 연다. 장시간 테스트는 [기존 supervised soak](../../scripts/load-test/supervised-soak.py)를 사용한다. 10/30/60/120분은 앞 단계 성공 후에만 별도 디렉터리에서 진행하고, 첫 phase의 warmup 제외와 실제 경과 시간을 기록한다.


### VRAM 또는 KV 캐시 압박 대응

1. 대기 요청·KV 캐시·가용 VRAM과 온도를 동시에 확인하고 벤치마크 부하를 중지한다. 온도와 가용 VRAM이 하네스 기준을 벗어나면 센서가 부하 프로세스를 정지한다.
2. 지표가 오래됐다면 Gateway의 정적 fallback과 스크레이프 상태를 확인한다. VRAM이 높아도 대기열·KV 사용이 낮다면 vLLM 사전 할당 상태를 먼저 확인한다.
3. 모델 준비 실패나 OOM이면 기존 vLLM 로그에서 모델 revision, 문맥 제한, GPU free memory를 확인하고 이전에 검증한 프로필에서 한 번의 실제 추론으로 복구를 확인한다. 같은 부하를 즉시 다시 걸거나 다른 GPU 작업을 종료하지 않는다.
