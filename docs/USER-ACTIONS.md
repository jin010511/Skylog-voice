# 김진규 님이 직접 해야 하는 단계 (Twilio 실계정·번호·녹화·제출)

**2026-12-15 22:00 기준.** 코드·테스트·문서·랜딩페이지·배포 설정은 끝났습니다
(`docs/REVIEW-2026-12-15.md`에 자체 심사 기록). 남은 것은 **계정·번호·녹화**입니다.

- 마감: **2027-01-26 10:00 KST** (Devpost Rules §1, 2026-12-15 재확인) · 지금 41일 남음
- 트랙: **Track 1 — The Voice AI Agent**
- 참가자 4,220명 · 상 10개(트랙1 1위 $7,500 / 2위 $3,000 / 우수상 $1,500 × 6)

> **이미 하신 것**: Devpost Join, `$25` 프로모션 코드 신청 → 2026-12-14 메일에
> "eligibility 통과, 다음 단계는 Didit 본인인증"이라고 왔습니다.
> **본인인증은 제출 조건이 아니라 코드 수령 조건입니다.** 제출 자체는 인증 없이도 됩니다.

---

## 1. Didit 본인인증 (5분, 폰) ★먼저

메일(2026-12-14, `credits@devpost.com`)의 **Complete your identity verification** 링크를 엽니다.
또는 요청 페이지에서 이어서: <https://twilio.devpost.com/code_request/10928996/5db4a7e0ed01f19ae092dee664cd613d>

- **Devpost 프로필 이름이 신분증과 같아야** 합니다. 여권이 있으면 여권 영문 표기 그대로
  (성=Kim, 이름=Jingyu 또는 여권 표기). 지금 프로필은 `jin010511`이라 **먼저 이름을 고쳐야** 합니다:
  <https://devpost.com/settings>
- 유효한 정부 발급 사진 신분증 + 밝은 곳에서 얼굴 전체가 나오는 셀피. 시도 3회.
- 통과하면 코드가 메일로 옵니다(영업일 3일, **12/23~1/4는 처리 휴무** → 오늘 할수록 좋음).

체크: ☐ 프로필 이름 수정 ☐ Didit 통과 ☐ 코드 메일 수령

## 2. Twilio 계정에 코드 등록 + 번호 구매 (15분)

1. <https://www.twilio.com/try-twilio> 계정(이미 있으면 로그인). 트라이얼은 Conversation Relay가
   **안 되므로** 코드를 등록해 업그레이드해야 합니다.
2. Console → **Billing → Add Funds → Promo Code** 에 코드 입력($25).
3. **Phone Numbers → Buy a number** → Voice 지원 번호 1개(월 $1.15 정도, 크레딧에서 차감).
4. 번호를 적어 둡니다: `+1 __________`

체크: ☐ 코드 등록 ☐ 번호 구매 ☐ 번호 기록

## 3. 배포 (15분, 카드 불필요)

`docs/DEPLOY-NOW.md` 그대로: Render → GitHub로 로그인 → **New → Blueprint** →
`Skylog-voice` 선택 → Apply → 환경변수 6개 입력 → `/healthz` 확인.

그다음 Twilio Console에서 그 번호의 **Voice Configuration → A call comes in** 을
`https://<주소>/twiml/inbound` (HTTP POST)로 저장합니다.

> ⚠️ Render 무료 플랜은 15분 놀면 잠듭니다. 심사위원이 전화했을 때 안 받으면 0점입니다.
> **Starter($7/월)로 올리거나** cron-job.org에서 `https://<주소>/healthz`를 10분마다 찌르게
> 걸어 두세요(2027-02-16까지).

체크: ☐ 배포 ☐ `/healthz` ok:true ☐ 웹훅 저장 ☐ 깨어 있게 설정

## 4. 실통화 3회 + 녹화 (30분)

번호로 직접 전화해서 `docs/DEMO-SCRIPT.md` 순서대로:

1. "N one two three alpha bravo, preflight" → 기체 브리핑
2. "Yeah, it's fine" → read-back 요구(핵심 장면)
3. "No, the landing light is out" → MEL 조건 낭독 → "acknowledged, day VFR works" → 초안 생성·미출고
4. (두 번째 통화) "I'm airborne and I smell smoke" → 체크리스트 중단·에스컬레이션

- 폰 화면(스피커폰) + 화면 오른쪽에 노트북/터미널의 `/metrics`를 같이 찍으면 좋습니다.
- **실통화가 안 되면** `python tools/simulate_call.py --scenario critical`로 찍고 화면에
  "simulated call, real protocol"이라고 표시하세요. 실통화인 척하면 안 됩니다.

체크: ☐ 실통화 3회 ☐ 녹화 ☐ 문자 수신 확인

## 5. YouTube 공개 업로드 (10분)

3분 미만, **Public**. 제목: `SkyLog Voice — hands-free preflight hotline (Twilio Voice AI Hackathon)`
링크를 보내 주시면 Devpost 제출을 제가 채웁니다.

체크: ☐ 업로드 ☐ 링크 전달

## 6. Devpost 제출 (내가 함, 10분)

제출물: 본문(`SUBMISSION.md`) · 공개 저장소 <https://github.com/jin010511/Skylog-voice> (MIT) ·
아키텍처 그림(`docs/architecture.png`) · 영상 · **번호**. 번호만 들어오면 제가 제출합니다.

체크: ☐ 제출 ☐ 확인 메일

---

## 이미 되어 있어 다시 안 해도 되는 것

- `app/` 구현(프로토콜·툴 9종·가드레일), `data/` 데모 데이터, **테스트 154개 통과**
- 랜딩 페이지(심사위원용: 번호·4단계·안전규칙·최근 통화 기록), `/metrics`
- `docs/ARCHITECTURE.md`, `docs/architecture.png`, `docs/TESTING.md`, `docs/DEPLOY-NOW.md`,
  `render.yaml`, `Dockerfile`, MIT `LICENSE`, CI, `SUBMISSION.md`
- 공개 저장소 푸시

## 주의

- 데모 기체·MEL은 가상 데이터입니다. 실제 운항 데이터가 아닙니다.
- `/call`은 인증이 없어 아무 번호로나 전화를 걸 수 있습니다. 심사 기간에만 열고 끝나면 내리세요.
- 코드·번호 발급 비용은 계정 상태에 따라 다릅니다(Console에 보이는 값이 정확).
