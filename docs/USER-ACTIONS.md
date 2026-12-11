# 사용자만 할 수 있는 단계 (Twilio 실계정·전화·영상·제출)

이 문서는 **김진규 님만 할 수 있는 일**만 모았습니다. 코드·테스트·문서는 이미 완료되어
`contest-board/projects/twilio-voice-ai-2026/`에 커밋되어 있으므로, 아래는 계정·전화번호·녹화·제출
단계입니다.

- 마감: **2027-01-25 17:00 PST = 2027-01-26 10:00 KST** (Devpost Rules §1, 2026-12-11 조회)
- 트랙: **Track 1 — The Voice AI Agent**
- 예상 소요: 계정·번호 세팅 40~60분(승인 대기 별도), 배포 20분, 통화 테스트 20분, 녹화·편집 60분, 제출 15분.

> ⚠️ **가장 먼저 할 일**: Twilio 무료 트라이얼에는 **Conversation Relay가 없습니다.** $25 프로모션
> 코드를 신청해야 하고, **12/23~1/4는 처리 휴무**입니다. 오늘(12/11) 신청하면 3영업일 내 도착
> 예정이지만, 늦어도 **12/22 이전**에 신청하는 것이 안전합니다. 코드 신청 마감은
> 2027-01-22 12:00 PST입니다.

---

## 1. Twilio 계정 + 프로모션 코드 (필수, 30분 + 대기)

1. <https://www.twilio.com/try-twilio> 에서 무료 가입 (신용카드 불필요, 30일 체험, 통화 75분).
2. Devpost에서 **Join Hackathon** 을 먼저 눌러 등록합니다(등록자만 코드 신청 가능):
   <https://twilio.devpost.com/>
3. 프로모션 코드 신청 폼: <https://forms.gle/31np6HKwna7f36hx7>
   - 금액 $25, 1인 1회, 선착순·수량 한정, 처리 3영업일.
   - 신청 후 **12/23~1/4는 처리 안 됨**.
4. 코드 도착 후 Console → **Billing → Add more funds → Redeem promo code** 에서 등록.
   (이미 업그레이드된 계정이면 Billing → Add Funds → Promo Code)
5. 코드 만료: **2027-01-25 17:00 PST**. 그 전에 데모 통화를 끝내야 합니다.

체크: ☐ 가입 ☐ Devpost Join ☐ 코드 신청 ☐ 코드 등록

## 2. 전화번호 발급 (10분)

1. Console → **Phone Numbers → Buy a number** → Voice 지원 번호, 지역번호 선택.
2. 무료 크레딧/프로모션으로 결제되는지 Console 잔액에서 확인. (번호 발급에 소액 결제가 필요할 수
   있음 — 실제 금액은 계정 상태에 따라 다르므로 **미검증**)
3. 번호를 메모: `+1 __________`

체크: ☐ 번호 발급 ☐ 번호 확인

## 3. 배포 (20분)

Twilio는 **공인 HTTPS** 주소가 필요하고, WebSocket 업그레이드가 막히면 안 됩니다.

### 가장 빠른 방법 — ngrok (데모용)

```bash
cd contest-board/projects/twilio-voice-ai-2026
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
# 다른 터미널
ngrok http 8000
```

- ngrok이 준 `https://xxxx.ngrok-free.app` 주소를 `.env`의 `PUBLIC_BASE_URL`에 넣고 서버 재시작.
- ngrok 무료 주소는 재시작하면 바뀝니다. 녹화 전에 고정하거나 유료 도메인을 쓰세요.

### 안정적인 방법 — Docker 호스팅 (Fly.io / Render / Railway)

```bash
docker build -t skylog .
docker run -p 8000:8000 --env-file .env skylog
```

배포 후 `.env` 값:

```
PUBLIC_BASE_URL=https://<배포 주소>
TWILIO_ACCOUNT_SID=AC...
TWILIO_AUTH_TOKEN=...
TWILIO_FROM_NUMBER=+1...
DUTY_PHONE=+8210...          # 요약 SMS를 받을 번호(본인 휴대폰 가능)
VALIDATE_SIGNATURES=true     # 주소가 고정된 뒤에만
LLM_MODE=offline             # 키가 없으면 그대로. 아래 4번 참고
```

체크: ☐ 서버 실행 ☐ `https://<주소>/healthz` 에서 `"ok": true` 확인

## 4. Twilio 번호를 앱에 연결 (5분)

Console → **Phone Numbers → Manage → Active numbers → (번호)** →

- **Voice Configuration → A call comes in**: `Webhook`, `https://<주소>/twiml/inbound`, `HTTP POST`
- 저장.

그다음 본인 휴대폰으로 번호에 전화해서:

1. "N one two three alpha bravo, preflight" 라고 말해 보기
2. 체크리스트 한 항목에 "yes"만 말해 보기 → read-back을 요구하는지 확인
3. "there is smoke in the cockpit" 이라고 말해 보기 → 체크리스트 중단·에스컬레이션 확인
4. 말로 방해(인터럽트)해 보기 → 에이전트가 멈추는지 확인

체크: ☐ 웹훅 저장 ☐ 실제 통화 3회 이상 ☐ 문자 수신 확인

> 실제 통화·SMS는 이 저장소에서 **검증하지 못한 항목**입니다(계정 필요). 통화가 안 되면
> `/healthz` → Twilio Console의 **Monitor → Logs → Errors** 순서로 확인하세요.

## 5. LLM 연결 (선택, 10분)

키가 없어도 동작합니다(오프라인 정책 엔진). 실 LLM으로 돌리려면 `.env`에:

```
LLM_MODE=openai        # 또는 anthropic, gemini
LLM_MODEL=gpt-4o-mini  # 또는 claude-3-5-haiku-latest 등
LLM_API_KEY=sk-...
```

- OpenAI·Anthropic·Gemini 각각의 키가 필요합니다(비용은 사용자 부담).
- 키를 넣은 뒤 같은 통화 시나리오를 다시 돌려 **응답이 안전 규칙을 지키는지** 확인하세요.
- LLM이 실패하면 자동으로 오프라인 정책으로 넘어갑니다(`/metrics`의 `llm.failover`).

체크: ☐ 키 설정 ☐ LLM 모드로 통화 1회 ☐ `/metrics` 확인

## 6. GitHub 공개 저장소 (10분)

심사 요건: **공개 저장소 + 오픈소스 라이선스가 저장소 페이지 상단(About)에 보여야 함**.

```bash
cd contest-board/projects/twilio-voice-ai-2026
git remote add origin https://github.com/<아이디>/skylog-voice.git
git push -u origin main
```

GitHub 저장소 → **About(오른쪽 위 톱니)** → Description 입력, **License: MIT** 선택.
저장소 첫 화면에 "MIT license" 배지가 보이면 충족입니다.

체크: ☐ 공개 저장소 ☐ About에 MIT 표시 ☐ README에 전화번호·영상 링크 반영

## 7. 데모 영상 (60분)

`docs/DEMO-SCRIPT.md`를 그대로 따라가면 2:40 분량입니다.

- 3분 미만, **YouTube 공개(Public)**, 첫 10~15초 안에 실제 통화 소리.
- 촬영 전 `rm -f var/skylog.db` 로 D-1부터 시작.
- 실 통화가 실패하면 시뮬레이터(`python tools/simulate_call.py`)로 찍고 화면에 "simulated call,
  real protocol"이라고 표시하세요. 실제 PSTN 통화인 척하면 안 됩니다.

체크: ☐ 녹화 ☐ 편집(3분 미만) ☐ YouTube Public 업로드 ☐ 링크 복사

## 8. Devpost 제출 (15분)

<https://twilio.devpost.com/> → **Submit project**. `SUBMISSION.md`를 그대로 붙여넣고
`[PHONE NUMBER]`, `[PUBLIC REPO URL]`, `[VIDEO URL]`, `[HOST]` 네 곳만 채우세요.

제출물 체크리스트 (Rules §4 기준):

- ☐ 동작하는 음성 에이전트 (Conversation Relay 사용)
- ☐ 설명 텍스트 (무엇을, 누구를 위해, Twilio를 어떻게 쓰는지)
- ☐ 공개 코드 저장소 + 오픈소스 라이선스(상단 노출)
- ☐ 3분 미만 공개 YouTube 영상
- ☐ 심사위원이 걸 번호 **또는** 발신 트리거(`POST https://<주소>/call`) + 필요 시 로그인 정보
- ☐ (선택) 아키텍처 문서 — `docs/ARCHITECTURE.md` 링크

시상: 트랙별 1위 $7,500, 2위 $3,000, 우수 $1,500×6. 발표 2027-02-19.

체크: ☐ 초안 저장 ☐ 4개 링크 교체 ☐ 최종 Submit ☐ 확인 메일 보관

---

## 참고: 이미 되어 있는 것 (사용자가 다시 할 필요 없음)

- `app/` 전체 구현, `data/` 데모 데이터, `tests/` 147개 테스트 통과
- `README.md`, `SUBMISSION.md`, `docs/DEMO-SCRIPT.md`, `docs/ARCHITECTURE.md`
- MIT `LICENSE`, `Dockerfile`, CI 워크플로, `pyproject.toml`
- `git init` + 커밋

## 주의

- 이 저장소는 **데모용 가상 항공기 데이터**를 씁니다. 실제 항공사/비행학교 데이터를 넣으려면
  운영 책임자(chief inspector) 검토가 필요합니다.
- `/call` 엔드포인트에는 인증이 없습니다. 심사 기간에만 공개하고, 끝나면 내리거나 토큰을 붙이세요.
- Twilio 요금·프로모션 처리 기간·번호 발급 비용은 계정 상태에 따라 달라질 수 있어 이 문서에서는
  **미검증**으로 표시했습니다. Console에 표시되는 실제 값을 확인하세요.
