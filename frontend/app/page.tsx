"use client";

import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { DebugPanel, type TurnDebug } from "@/components/DebugPanel";
import { FeedbackReport } from "@/components/FeedbackReport";
import { TalkButton, type Phase } from "@/components/TalkButton";
import { TrainerMessage, trainerButton } from "@/components/TrainerMessage";
import { Room } from "@/components/Room";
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
import { playReply, unlockAudio } from "@/lib/audio";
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
  // Bumped when a session ends, so a turn still in flight can't speak over the feedback screen.
  const sessionId = useRef(0);
  const firstScreen = useRef(true);

  // Screen readers announce the new screen when its heading takes focus. Not on first load.
  useEffect(() => {
    if (firstScreen.current) {
      firstScreen.current = false;
      return;
    }
    document.querySelector<HTMLElement>("[data-screen-heading]")?.focus();
  }, [screen]);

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
    setNotice(null);
    try {
      recorder.current = new Recorder(await openMic());
    } catch (err) {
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

  const notices = notice && <NoticeBox notice={notice} />;

  return (
    <>
      <audio ref={audio} hidden />
      {screen === "conversation" ? (
        // Fixed to the viewport so the talk button never scrolls away; only the transcript scrolls.
        <main className="mx-auto flex h-dvh w-full max-w-5xl flex-col px-4 py-3 sm:px-6 sm:py-5">
          <header className="flex items-center justify-between gap-2 pb-3">
            <h1 tabIndex={-1} data-screen-heading className="text-base font-bold sm:text-xl">
              Talking with Margaret
            </h1>
            <button type="button" onClick={finish} className={quietLink}>
              End session
            </button>
          </header>
          <div className="flex min-h-0 flex-1 flex-col gap-3 lg:flex-row lg:gap-6">
            <Room
              className={`mx-auto h-24 w-auto shrink-0 rounded-lg sm:h-40 ${pause ? "hidden lg:block" : ""} lg:mx-0 lg:h-auto lg:w-2/5 lg:self-start`}
            />
            <div className="flex min-h-0 flex-1 flex-col gap-3">
              <div
                tabIndex={0}
                aria-label="Conversation"
                className="min-h-0 flex-1 overflow-y-auto rounded-lg bg-surface p-4 sm:p-5"
              >
                <Transcript lines={lines} />
              </div>
              {notices}
              {pause ? (
                <TrainerMessage title="Role-play paused" text={pause}>
                  <div className="flex flex-wrap gap-3">
                    <button type="button" onClick={continueSession} className={`${trainerButton} bg-trainer text-white`}>
                      Continue with Margaret
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setStoppedText(STOPPED_TEXT);
                        setDanger(false);
                        end("stopped");
                      }}
                      className={`${trainerButton} border-2 border-trainer`}
                    >
                      Stop here
                    </button>
                  </div>
                </TrainerMessage>
              ) : (
                <div className="flex justify-center pt-4 pb-5">
                  <TalkButton phase={phase} onPress={press} onRelease={release} />
                </div>
              )}
            </div>
          </div>
        </main>
      ) : screen === "stopped" ? (
        <main className="mx-auto w-full max-w-2xl px-4 py-8 sm:py-16">
          <TrainerMessage title="Role-play stopped" text={stoppedText}>
            {danger && (
              <a
                href="tel:000"
                aria-label="Call 000, emergency services"
                className="flex flex-col items-center self-start rounded-lg bg-trainer px-10 py-3 text-white"
              >
                <span className="text-lg">Call</span>
                <span className="font-[system-ui] text-6xl leading-tight font-bold tracking-wider">000</span>
              </a>
            )}
            <button
              type="button"
              onClick={() => end("start")}
              className={
                danger
                  ? "self-start rounded-lg px-1 py-1 text-lg underline underline-offset-4"
                  : `${trainerButton} self-start bg-trainer text-white`
              }
            >
              Back to start
            </button>
          </TrainerMessage>
        </main>
      ) : screen === "feedback" ? (
        <main className="mx-auto flex w-full max-w-3xl flex-col gap-6 px-4 py-8 sm:px-6 sm:py-12">
          <h1 tabIndex={-1} data-screen-heading className="text-3xl font-bold">
            Your feedback
          </h1>
          <div aria-live="polite">
            {report ? (
              <FeedbackReport report={report} />
            ) : (
              !notice && <p className="rounded-lg bg-surface p-5">Writing your feedback. This takes a few seconds.</p>
            )}
          </div>
          {notices}
          <button type="button" onClick={start} className={`${mainButton} self-start`}>
            Talk with Margaret again
          </button>
        </main>
      ) : (
        <main className="mx-auto w-full max-w-5xl px-4 py-8 sm:px-6 sm:py-12">
          <div className="grid gap-8 lg:grid-cols-[2fr_3fr] lg:items-start lg:gap-12">
            <Room className="mx-auto h-44 w-auto rounded-lg sm:h-56 lg:sticky lg:top-12 lg:h-auto lg:w-full" />
            <div className="flex flex-col gap-6">
              <div>
                <h1 tabIndex={-1} data-screen-heading className="text-4xl font-bold">
                  Meet Margaret
                </h1>
                <p className="mt-2 text-xl text-muted">Practise the conversation before the care.</p>
              </div>
              <div className="flex flex-col gap-6 rounded-lg bg-surface p-5 leading-relaxed sm:p-7">
                <Block title="Who she is">
                  Margaret Ellis is 82 and lives in an aged care home in Victoria. She was a primary school librarian,
                  and she loves roses, crosswords and a good cup of tea. She has mild memory loss. This morning, she
                  doesn&apos;t want a shower.
                </Block>
                <Block title="What to practise">
                  You&apos;re on the morning shift, and Margaret is due for a shower. Talk with her about it.
                  Afterwards you&apos;ll get short feedback on communication, consent and dignity.
                </Block>
                <Block title="How to talk">
                  Hold the big button, or the space bar, while you speak. Let go when you&apos;ve finished. Margaret
                  answers out loud, and her words appear on screen. End the session whenever you like to get short
                  feedback.
                </Block>
                <Block title="Privacy">
                  Margaret is an AI character. Please use a made-up name for yourself, and don&apos;t mention real
                  residents. Your voice is sent to outside AI services to be turned into text and answered. This app
                  does not save your recordings.
                </Block>
                <p className="border-t border-line/50 pt-5">
                  You can stop at any time. If anything here upsets you, talk to your trainer.
                </p>
              </div>
              <ServerStatus
                server={server}
                onRetry={() => {
                  setServer("checking");
                  wake();
                }}
              />
              {notices}
              <button
                type="button"
                onClick={start}
                disabled={server !== "ready"}
                className={`${mainButton} self-start`}
              >
                {server === "ready" ? "Start" : "Getting ready…"}
              </button>
            </div>
          </div>
        </main>
      )}

      {debug && <DebugPanel last={lastTurn} state={state} cost={sessionCost} credits={credits} />}
    </>
  );
}

const mainButton =
  "rounded-lg bg-rose px-7 py-4 text-xl sm:px-10 font-bold text-white hover:bg-rose-dark disabled:bg-surface disabled:text-muted";
const quietButton = "rounded-lg border-2 border-ink px-5 py-2 font-bold";
const quietLink = "shrink-0 whitespace-nowrap rounded-lg px-1 py-1 text-base sm:px-2 sm:text-lg underline underline-offset-4 hover:text-rose-dark";

function Block({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="mb-1 text-xl font-bold">{title}</h2>
      <p>{children}</p>
    </section>
  );
}

/** Calm, not alarming: a dark border on the surface colour, and at most one action. */
function NoticeBox({ notice }: { notice: Notice }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-4 rounded-lg border-2 border-ink bg-surface p-4">
      <p className="min-w-48 flex-1">{notice.text}</p>
      {notice.retry && (
        <button type="button" onClick={notice.retry} className={quietButton}>
          Try again
        </button>
      )}
    </div>
  );
}

function ServerStatus({ server, onRetry }: { server: Server; onRetry: () => void }) {
  if (server === "ready") return null;
  if (server === "offline")
    return <NoticeBox notice={{ text: "We can't reach the server right now.", retry: onRetry }} />;
  return (
    <p aria-live="polite" className="text-muted">
      {server === "waking" ? "Getting ready. On a first visit this can take up to a minute." : "Connecting…"}
    </p>
  );
}
