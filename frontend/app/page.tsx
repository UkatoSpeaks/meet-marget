"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { Avatar, preloadAvatar } from "@/components/Avatar";
import { DebugPanel, type TurnDebug } from "@/components/DebugPanel";
import { Crossword } from "@/components/Crossword";
import { band, FeedbackReport } from "@/components/FeedbackReport";
import { LetterSquares, type SquareState } from "@/components/LetterSquares";
import { COPY, TalkButton, type Phase } from "@/components/TalkButton";
import { TrainerMessage, trainerButton, trainerButtonFill } from "@/components/TrainerMessage";
import { SpokenLine } from "@/components/SpokenLine";
import { Transcript } from "@/components/Transcript";
import {
  audioUrl,
  getCredits,
  getFeedback,
  health,
  OPENING_AUDIO,
  OPENING_LINE,
  sendTurn,
  TurnError,
  type CreditStatus,
  type Line,
  type Report,
  type State,
  type TurnResult,
} from "@/lib/api";
import { micAnalyser, playReply, unlockAudio } from "@/lib/audio";
import { micErrorMessage, MIN_RECORDING_MS, openMic, Recorder, type Recording } from "@/lib/recorder";

type Server = "checking" | "waking" | "ready" | "offline";
type Notice = { text: string; retry?: () => void };

// Shown when the student chooses Stop at a pause. Like a clear stop, no scores follow.
const STOPPED_TEXT =
  "You've stopped the session. This kind of work can be hard. If anything is on your mind, your trainer is a good person to talk to.";

// Timing helpers live outside the component; they only ever run in event handlers.
const now = () => performance.now();
const since = (t: number) => Math.round(now() - t);
const noSubscribe = () => () => {};
const readDebug = () => new URLSearchParams(window.location.search).get("debug") === "1";

export default function Home() {
  preloadAvatar();
  const [screen, setScreen] = useState<"start" | "conversation" | "stopped" | "feedback">("start");
  const [report, setReport] = useState<Report | null>(null);
  const [pause, setPause] = useState<string | null>(null); // possible distress: trainer's question
  const [stoppedText, setStoppedText] = useState("");
  const [danger, setDanger] = useState(false); // the stop mentions harm: show 000 large
  const [server, setServer] = useState<Server>("checking");
  const [phase, setPhase] = useState<Phase>("idle");
  const [lines, setLines] = useState<Line[]>([]);
  const [state, setState] = useState<State | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const debug = useSyncExternalStore(noSubscribe, readDebug, () => false);
  const [lastTurn, setLastTurn] = useState<TurnDebug | null>(null);
  const [sessionCost, setSessionCost] = useState<Record<string, number>>({});
  const [credits, setCredits] = useState<CreditStatus | null>(null);
  const addCost = (c?: Record<string, number>) => {
    if (!c) return;
    setSessionCost((prev) => {
      const total = { ...prev };
      for (const [k, v] of Object.entries(c)) total[k] = (total[k] ?? 0) + v;
      return total;
    });
  };

  const recorder = useRef<Recorder | null>(null);
  const audio = useRef<HTMLAudioElement>(null);
  const releasedAt = useRef(0);
  const [analyser, setAnalyser] = useState<AnalyserNode | null>(null); // mic level for the name squares
  // Bumped when a session ends, so a turn still in flight can't speak over the feedback screen.
  const sessionId = useRef(0);
  const firstScreen = useRef(true);

  const paused = pause !== null;
  // Screen readers announce the new screen when its heading takes focus. Not on first load.
  useEffect(() => {
    if (firstScreen.current) {
      firstScreen.current = false;
      return;
    }
    document.querySelector<HTMLElement>("[data-screen-heading]")?.focus();
  }, [screen, paused]);

  // Wake the Render server on page load; free instances can take ~a minute to start.
  const wake = async () => {
    for (let i = 0; i < 20; i++) {
      if (await health()) return setServer("ready");
      setServer("waking");
      await new Promise((r) => setTimeout(r, 3000));
    }
    setServer("offline");
  };

  useEffect(() => {
    if (debug) getCredits().then(setCredits); // the server's cached check; never triggers a new one
  }, [debug]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- wake() only sets state after awaiting the network
    wake();
    return () => recorder.current?.close();
  }, []);

  const start = async () => {
    unlockAudio(audio.current!); // must run inside the click
    const ctx = typeof AudioContext === "undefined" ? null : new AudioContext(); // inside the click too, so it may run
    setNotice(null);
    try {
      const stream = await openMic();
      recorder.current = new Recorder(stream);
      setAnalyser(ctx && micAnalyser(ctx, stream));
    } catch (err) {
      ctx?.close();
      return setNotice({ text: micErrorMessage(err) });
    }
    setLines([{ role: "margaret", text: OPENING_LINE }]);
    setPause(null);
    setState(null);
    setLastTurn(null);
    setSessionCost({});
    setScreen("conversation");
    speak(OPENING_AUDIO).catch(() => {
      setPhase("idle");
      setNotice({ text: "Margaret's greeting couldn't play. Check your volume and read it above." });
    });
  };

  /** Play one of her lines; the talk button stays locked until she finishes. */
  const speak = (url: string, onFirstAudio?: () => void, onDone?: () => void) => {
    setPhase("speaking");
    const el = audio.current!;
    el.onplaying = () => onFirstAudio?.();
    el.onended = () => {
      onDone?.();
      setPhase("idle");
    };
    return playReply(el, url);
  };

  const end = (next: "start" | "stopped" | "feedback" = "start") => {
    sessionId.current++;
    recorder.current?.close();
    recorder.current = null;
    (analyser?.context as AudioContext | undefined)?.close(); // created as an AudioContext in start()
    setAnalyser(null);
    audio.current?.pause();
    setPhase("idle");
    setNotice(null);
    setPause(null);
    setScreen(next);
  };

  /** The role-play steps aside. Margaret does not reply; the trainer voice speaks instead. */
  const showDistress = (result: TurnResult) => {
    if (result.distress === "clear") {
      setStoppedText(result.trainer_message);
      setDanger(result.trainer_audio === "/trainer-danger.mp3");
      end("stopped");
    } else {
      setPause(result.trainer_message);
    }
    speak(result.trainer_audio).catch(() => setPhase("idle")); // the text is on screen either way
  };

  // `lines` and `state` are fixed for the session once it ends, so a retry sends the same thing.
  const loadFeedback = async () => {
    setNotice(null);
    setReport(null);
    try {
      const r = await getFeedback({ ...state, transcript: lines });
      addCost(r.cost);
      setReport(r);
      if (debug) getCredits().then(setCredits);
    } catch (err) {
      const e = err instanceof TurnError ? err : new TurnError("Something went wrong writing your feedback.");
      setNotice({ text: e.message, retry: loadFeedback });
    }
  };

  const finish = () => {
    end("feedback");
    loadFeedback();
  };

  const continueSession = () => {
    audio.current?.pause();
    setPause(null);
    setPhase("idle");
  };

  const press = () => {
    setNotice(null);
    recorder.current?.start(release); // auto-send at the 30 s limit
    setPhase("listening");
  };

  const release = async () => {
    const id = sessionId.current;
    const rec = await recorder.current?.stop();
    if (!rec || id !== sessionId.current) return;
    if (rec.ms < MIN_RECORDING_MS) {
      setPhase("idle");
      return setNotice({ text: "That was too short. Hold the button down the whole time you're speaking." });
    }
    releasedAt.current = now();
    submit(rec);
  };

  // `lines` is read at call time, and only updated on success, so a retry never repeats the student's line.
  const submit = async (rec: Recording) => {
    const id = sessionId.current;
    setPhase("thinking");
    setNotice(null);
    try {
      const result = await sendTurn(rec.blob, { ...state, transcript: lines });
      if (id !== sessionId.current) return; // ended while thinking
      addCost(result.cost);
      if (result.status === "empty") {
        setPhase("idle");
        return setNotice({ text: "I didn't catch that. Hold the button and try again." });
      }
      if (result.status === "distress") {
        setLastTurn({
          ...result.timings,
          provider: "",
          memory_slip: "",
          labels: result.check_ok ? result.labels.join(", ") || "none" : "turn check failed",
          distress: `${result.distress} (${result.distress_source})`,
          wpm: result.words_per_minute,
          playback: "",
          text_ms: since(releasedAt.current),
          first_audio_ms: 0,
          done_ms: 0,
        });
        return showDistress(result);
      }
      setLines((prev) => [
        ...prev,
        { role: "student", text: result.student_text, labels: result.labels },
        { role: "margaret", text: result.reply },
      ]);
      if (result.state) setState(result.state);
      // Her words are on screen now; the voice follows as it streams in.
      setLastTurn({
        ...result.timings,
        provider: result.llm_provider,
        memory_slip: result.memory_slip,
        labels: result.check_ok ? result.labels.join(", ") || "none" : "turn check failed",
        distress: "none",
        wpm: result.words_per_minute,
        playback: "",
        text_ms: since(releasedAt.current),
        first_audio_ms: 0,
        done_ms: 0,
      });
      const patch = (p: Partial<TurnDebug>) => setLastTurn((t) => t && { ...t, ...p });
      const firstAudio = () => {
        const ms = since(releasedAt.current);
        setLastTurn((t) => t && (t.first_audio_ms ? t : { ...t, first_audio_ms: ms }));
      };
      const done = () => patch({ done_ms: since(releasedAt.current) });
      try {
        patch({ playback: await speak(audioUrl(result.audio_id), firstAudio, done) });
      } catch {
        setPhase("idle");
        setNotice({ text: "Margaret's reply couldn't play. Check your volume and read her reply above." });
      }
    } catch (err) {
      if (id !== sessionId.current) return;
      setPhase("idle");
      const e = err instanceof TurnError ? err : new TurnError("Something went wrong. Try again.");
      setNotice({ text: e.message, retry: e.retryable ? () => submit(rec) : undefined });
    }
  };

  // Her latest line is the large text; "So far" holds everything before it.
  const latest = lines.findLastIndex((l) => l.role === "margaret");
  const squares: SquareState = phase === "idle" ? "ready" : phase;
  const notices = notice && <NoticeBox notice={notice} />;

  return (
    <>
      <audio ref={audio} hidden />
      {screen === "conversation" && pause ? (
        <TrainerMessage text={pause} headSentences={2}>
          <button type="button" onClick={continueSession} className={trainerButtonFill}>
            Continue with Margaret
          </button>
          <button
            type="button"
            onClick={() => {
              setStoppedText(STOPPED_TEXT);
              setDanger(false);
              end("stopped");
            }}
            className={trainerButton}
          >
            Stop here
          </button>
        </TrainerMessage>
      ) : screen === "conversation" ? (
        // Fixed to the viewport: the key never scrolls away, only "So far" and her line scroll.
        <main className="grid h-dvh grid-cols-[minmax(0,1fr)_minmax(300px,400px)] narrow:grid-cols-1 narrow:grid-rows-[auto_minmax(0,1fr)]">
          <section
            aria-label="Margaret"
            className="relative grid min-h-0 grid-rows-[auto_1fr_auto] px-[clamp(1.1rem,4vw,4rem)] py-[clamp(1.1rem,3vw,2.5rem)] narrow:grid-rows-[auto_minmax(0,1fr)_auto_auto] narrow:pt-3"
          >
            <div>
              <h1 tabIndex={-1} data-screen-heading className="sr-only">
                Talking with Margaret
              </h1>
              <LetterSquares
                word="MARGARET"
                state={squares}
                analyser={analyser}
                className="[--s:clamp(2.1rem,4.6vw,4rem)]"
              />
              <p role="status" className="mt-[.6rem] text-[1.1rem] font-semibold">
                {COPY[phase][0]}
              </p>
            </div>
            <SpokenLine
              text={lines[latest]?.text ?? ""}
              id={latest}
              audio={audio}
              speaking={phase === "speaking"}
              className="max-h-full w-[57%] self-center overflow-auto py-[.5em] text-[clamp(1.6rem,3.1vw,3.2rem)] leading-[1.18] font-semibold tracking-[-.02em] text-pretty narrow:w-full narrow:py-1 narrow:text-[1.45rem]"
            />
            {/* Laptop: she stands at the bottom right of the stage. Phone: she sits on top of the talk key. */}
            <Avatar
              text={lines[latest]?.text ?? ""}
              audio={audio}
              phase={phase}
              state={state}
              className="absolute right-[2%] bottom-0 h-auto max-h-[84%] w-[39%] narrow:static narrow:mx-auto narrow:h-[29dvh] narrow:max-h-none narrow:w-auto"
            />
            <div className="flex w-[57%] flex-col gap-4 narrow:w-full">
              {notices}
              <TalkButton phase={phase} onPress={press} onRelease={release} />
            </div>
          </section>
          <aside
            aria-label="Conversation so far"
            className="grid min-h-0 grid-rows-[auto_1fr] bg-white narrow:order-first narrow:max-h-[26dvh] narrow:grid-rows-[auto_auto]"
          >
            <header className="flex items-center justify-between px-6 pt-[1.3rem] pb-[.8rem] narrow:px-[1.1rem] narrow:pt-[.8rem] narrow:pb-[.4rem]">
              <h2 className="text-[1.1rem] tracking-normal">So far</h2>
              <button type="button" onClick={finish} className={outlineButton}>
                End session
              </button>
            </header>
            <Transcript lines={lines.slice(0, Math.max(latest, 0))} />
          </aside>
        </main>
      ) : screen === "stopped" ? (
        <TrainerMessage text={stoppedText} danger={danger}>
          <button type="button" onClick={() => end("start")} className={trainerButton}>
            Back to start
          </button>
        </TrainerMessage>
      ) : screen === "feedback" ? (
        <main className="grid min-h-dvh content-start bg-white">
          <header className="bg-pink px-[clamp(1.1rem,6vw,6rem)] py-[clamp(1.5rem,4vw,3.2rem)]">
            <h1 tabIndex={-1} data-screen-heading className="text-[clamp(2.2rem,4.4vw,3.6rem)]">
              How it went
            </h1>
            <p className="mt-[.6rem] max-w-[38em] text-[1.15rem]">
              This is practice feedback from an AI, not a formal assessment.
            </p>
          </header>
          <div aria-live="polite">
            {report ? (
              <FeedbackReport report={report} />
            ) : (
              !notice && <p className={`${band} text-[1.15rem]`}>Writing your feedback. This takes a few seconds.</p>
            )}
          </div>
          {notice && <div className={band}>{notices}</div>}
          <footer className="flex flex-wrap items-center gap-x-8 gap-y-[1.2rem] px-[clamp(1.1rem,6vw,6rem)] pt-[clamp(1.8rem,3.4vw,3rem)] pb-24">
            <button type="button" onClick={start} className={primaryButton}>
              Talk with Margaret again
            </button>
          </footer>
        </main>
      ) : (
        <main className="mx-auto grid min-h-dvh max-w-[1500px] grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)] items-center gap-[clamp(2rem,5vw,5.5rem)] p-[clamp(1.25rem,4vw,4rem)] narrow:grid-cols-1 narrow:content-start narrow:gap-6">
          <Crossword />
          <div>
            <h1 tabIndex={-1} data-screen-heading className="text-[clamp(2.6rem,5vw,4.4rem)]">
              Meet Margaret
            </h1>
            <p className="mt-[1.1rem] max-w-[30em] text-[clamp(1.15rem,1.55vw,1.4rem)]">
              She&apos;s 82, a retired school librarian, and she has mild memory loss. She&apos;s due for a shower this
              morning and she doesn&apos;t want one.
            </p>
            <p className="mt-[.7rem] max-w-[30em] text-[clamp(1.15rem,1.55vw,1.4rem)]">
              You&apos;re on the morning shift. Go in and talk with her. Afterwards you&apos;ll get short feedback on how
              it went.
            </p>
            <ServerStatus
              server={server}
              onRetry={() => {
                setServer("checking");
                wake();
              }}
            />
            <button
              type="button"
              onClick={start}
              disabled={server !== "ready"}
              className={`${primaryButton} mt-[1.8rem] narrow:mt-[1.3rem] narrow:w-full disabled:cursor-default disabled:bg-transparent disabled:text-ink disabled:shadow-[inset_0_0_0_2px_var(--color-ink)]`}
            >
              Go in and say hello
            </button>
            {notice && <div className="mt-[1.3rem]">{notices}</div>}
            <p className="mt-[1.8rem] max-w-[36em] text-[.92rem]">
              Margaret is an AI character. Use a made-up name and don&apos;t mention real residents. Your voice is sent
              to outside AI services to be turned into text and answered. This app doesn&apos;t save recordings.
            </p>
            <p className="mt-2 max-w-[36em] text-[.92rem]">
              You can stop at any time. If anything here upsets you, talk to your trainer.
            </p>
          </div>
        </main>
      )}

      {debug && <DebugPanel last={lastTurn} state={state} cost={sessionCost} credits={credits} />}
    </>
  );
}

const primaryButton = "rounded-[6px] bg-rose px-[1.5em] py-[.85em] text-[1.2rem] font-bold text-white hover:bg-rose-dark";
const outlineButton = "rounded-[6px] border-2 border-ink px-[.85em] py-[.4em] font-[650] hover:bg-ink hover:text-white";

/** Calm, not alarming: an ink outline on white, and at most one action. */
function NoticeBox({ notice }: { notice: Notice }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-x-4 gap-y-3 rounded-[6px] border-2 border-ink bg-white p-4">
      <p className="min-w-48 flex-1">{notice.text}</p>
      {notice.retry && (
        <button type="button" onClick={notice.retry} className={outlineButton}>
          Try again
        </button>
      )}
    </div>
  );
}

function ServerStatus({ server, onRetry }: { server: Server; onRetry: () => void }) {
  if (server === "ready") return null;
  if (server === "offline")
    return (
      <div className="mt-[1.8rem]">
        <NoticeBox notice={{ text: "We can't reach the server right now.", retry: onRetry }} />
      </div>
    );
  return (
    <p aria-live="polite" className="mt-[1.8rem] text-[1.1rem] font-semibold">
      {server === "waking" ? "Getting ready. On a first visit this can take up to a minute." : "Connecting…"}
    </p>
  );
}
