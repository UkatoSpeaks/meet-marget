# Meet Margaret

Practise the conversation before the care.

A one-page web prototype for aged care students. You talk, by voice, with Margaret, a fictional 82-year-old resident with mild memory loss who doesn't want a shower this morning. She answers out loud, remembers what you said, and reacts differently to a patient, respectful student than to a rushed or forceful one. If you seem genuinely distressed, the role-play stops and points you to your trainer. At the end you get short feedback on communication, consent and dignity.

Everything about Margaret is invented. No real student or resident data is used.

**Live:** https://meet-marget.vercel.app

The first load can take up to a minute, because the free server sleeps when nobody is using it.

![A conversation with Margaret: her name in crossword squares, her latest line in large type, an illustrated Margaret, the hold-to-talk key, and the conversation so far](docs/screenshot.png)

## Run it locally

You need [uv](https://docs.astral.sh/uv/) (Python 3.12+), Node.js 20.9+ and npm, plus API keys for Deepgram and Gemini. Groq (backup LLM) and Cartesia (Margaret's production voice) are optional.

```bash
# backend: http://localhost:8000
cd backend
cp .env.example .env   # add DEEPGRAM_API_KEY and GEMINI_API_KEY at least
uv sync
uv run uvicorn app.main:app --reload

# frontend: http://localhost:3000, in a second terminal
cd frontend
npm install
echo "NEXT_PUBLIC_API_URL=http://localhost:8000" > .env.local
npm run dev
```

Open http://localhost:3000 in Chrome and allow the microphone. Hold the big key (or the space bar) while you speak, and let go to send.

Margaret's voice is Deepgram by default. Set `TTS_PROVIDER=cartesia` with `CARTESIA_API_KEY` to use Cartesia's Suzanne voice, as the deployed app does. Every setting is listed in `backend/.env.example`; defaults are in `backend/app/config.py`.

## How one turn works

1. You hold the key, speak and let go. The browser records with `MediaRecorder` and sends the audio, with the whole session so far, to `POST /api/turn`. The server keeps no session state.
2. Deepgram Nova-3 turns the audio into text with word timings, which give your speaking speed.
3. Gemini Flash-Lite labels your turn (for example `introduced_self`, `offered_choice`, `ordered_or_threatened`) and checks for distress. A phrase list in code runs alongside it.
4. If you seem distressed, the turn stops there. A fixed message in a different voice and a blue "not Margaret" screen replace her reply.
5. Code, not the LLM, updates Margaret's trust and agitation from the labels (`backend/app/state_rules.py`). That decides how warm she is, and which of her real reasons for refusing she will share.
6. Gemini writes her reply in character from her profile, the conversation and her current state. Groq GPT-OSS 120B takes over if Gemini is slow or fails.
7. Text-to-speech starts at once on the server. The browser plays the audio as it streams, writes her words out in time with her voice, and moves the illustrated Margaret's lips with them.

Ending the session sends the transcript to `POST /api/feedback`, which returns three short sections with a rating, a quote from you, and one thing to try next. Code checks every quote really appears in what you said.

## Tests

```bash
cd backend
uv run pytest            # offline tests, no network
uv run pytest -m live    # scripted students against the real LLMs; uses free-tier quota
```

The offline tests cover the trust rules, the distress checks, the feedback quote check, cost estimates and the usage limits. The live tests run about 15 scripted students (patient, rushed, forceful, dishonest, distressed and so on) and check behaviour, such as "trust ends lower than it started", not exact wording.

```bash
cd frontend
npm run lint && npm run build
```

## Debug view

Add `?debug=1` to the URL for a collapsed "Debug" panel at the bottom of the page. It shows each turn's labels, distress result, words per minute, trust and agitation, the facts Margaret remembers, the delay of each step (including release to first audio), the estimated session cost by service at paid prices, and the remaining provider credit. None of this is shown to students otherwise.

## Known limits

- It is a prototype, tested in Chrome on a laptop. Safari, phones and screen readers have not been tested by hand.
- Everything runs on free tiers and free credit. The backend on Render's free plan sleeps when idle, so the first visit can take up to a minute while it wakes.
- Usage is capped at 60 turns an hour per IP and 200 turns a day for the whole app (`MAX_TURNS_PER_DAY`), and feedback reports at 10 an hour per IP. The counts are in memory, so they reset when the server restarts. Render's docs don't say whether its proxy overwrites a client-sent `X-Forwarded-For`; until that is confirmed on the deployed service, the per-IP limit may be avoidable, and the daily cap is the real safeguard.
- Sessions are limited to 25 turns, and each recording to 30 seconds.
- Nothing is saved. Refreshing the page ends the session.
- Recordings are sent to outside AI services (Deepgram, Google Gemini, Groq, Cartesia) to be transcribed and answered.
- Margaret's lip movements and on-screen words follow an estimate of word timing, not the audio signal, so they can drift slightly from her voice.
- The feedback is practice feedback from an AI, not a formal assessment.
- One resident and English only.

## Credits

Illustration of Margaret: a stock illustration, not my own work. The layers and animation were made for this project.

Built with Next.js, FastAPI, Deepgram, Gemini, Groq and Cartesia. Typeface: Atkinson Hyperlegible Next by the Braille Institute.
