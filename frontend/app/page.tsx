"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { DebugPanel, type TurnDebug } from "@/components/DebugPanel";
import { TalkButton, type Phase } from "@/components/TalkButton";
import { Transcript } from "@/components/Transcript";
import { audioUrl, health, OPENING_AUDIO, OPENING_LINE, sendTurn, TurnError, type Line, type State } from "@/lib/api";
import { playReply, unlockAudio } from "@/lib/audio";
import { micErrorMessage, MIN_RECORDING_MS, openMic, Recorder, type Recording } from "@/lib/recorder";

type Server = "checking" | "waking" | "ready" | "offline";
type Notice = { text: string; retry?: () => void };

// Timing helpers live outside the component; they only ever run in event handlers.
const now = () => performance.now();
const since = (t: number) => Math.round(now() - t);
const noSubscribe = () => () => {};
const readDebug = () => new URLSearchParams(window.location.search).get("debug") === "1";

export default function Home() {
  const [screen, setScreen] = useState<"start" | "conversation">("start");
  const [server, setServer] = useState<Server>("checking");
  const [phase, setPhase] = useState<Phase>("idle");
  const [lines, setLines] = useState<Line[]>([]);
  const [state, setState] = useState<State | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const debug = useSyncExternalStore(noSubscribe, readDebug, () => false);
  const [lastTurn, setLastTurn] = useState<TurnDebug | null>(null);

  const recorder = useRef<Recorder | null>(null);
  const audio = useRef<HTMLAudioElement>(null);
  const releasedAt = useRef(0);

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
    setState(null);
    setLastTurn(null);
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

  const end = () => {
    recorder.current?.close();
    recorder.current = null;
    audio.current?.pause();
    setPhase("idle");
    setNotice(null);
    setScreen("start");
  };

  const press = () => {
    setNotice(null);
    recorder.current?.start(release); // auto-send at the 30 s limit
    setPhase("listening");
  };

  const release = async () => {
    const rec = await recorder.current?.stop();
    if (!rec) return;
    if (rec.ms < MIN_RECORDING_MS) {
      setPhase("idle");
      return setNotice({ text: "That was too short. Hold the button down the whole time you're speaking." });
    }
    releasedAt.current = now();
    submit(rec);
  };

  // `lines` is read at call time, and only updated on success, so a retry never repeats the student's line.
  const submit = async (rec: Recording) => {
    setPhase("thinking");
    setNotice(null);
    try {
      const result = await sendTurn(rec.blob, { ...state, transcript: lines });
      if (result.status === "empty") {
        setPhase("idle");
        return setNotice({ text: "I didn't catch that. Hold the button and try again." });
      }
      setLines((prev) => [
        ...prev,
        { role: "student", text: result.student_text },
        { role: "margaret", text: result.reply },
      ]);
      if (result.state) setState(result.state);
      // Her words are on screen now; the voice follows as it streams in.
      setLastTurn({
        ...result.timings,
        provider: result.llm_provider,
        memory_slip: result.memory_slip,
        labels: result.check_ok ? result.labels.join(", ") || "none" : "turn check failed",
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
      setPhase("idle");
      const e = err instanceof TurnError ? err : new TurnError("Something went wrong. Try again.");
      setNotice({ text: e.message, retry: e.retryable ? () => submit(rec) : undefined });
    }
  };

  return (
    <main className="mx-auto flex w-full max-w-2xl flex-1 flex-col gap-6 px-5 py-8 text-lg text-stone-900">
      <audio ref={audio} hidden />
      <h1 className="text-3xl font-semibold">Meet Margaret</h1>

      {screen === "start" ? (
        <section className="flex flex-col gap-4">
          <p>
            Margaret Ellis is 82 and lives in an aged care home. She has mild memory loss, and today she does not want
            a shower. Talk with her as you would on a shift.
          </p>
          <p>
            Hold the button (or the space bar) while you speak, then let go. Margaret will answer out loud.
          </p>
          <p className="text-base text-stone-700">
            Margaret is fictional. Your recordings are sent to outside AI services to be transcribed and answered, and
            are not saved.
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
            className="self-start rounded-lg bg-amber-800 px-8 py-4 text-xl font-semibold text-white hover:bg-amber-900 focus-visible:outline-4 focus-visible:outline-offset-4 focus-visible:outline-amber-800 disabled:bg-stone-300 disabled:text-stone-700"
          >
            Start
          </button>
        </section>
      ) : (
        <section className="flex flex-1 flex-col gap-6">
          <div className="min-h-48 flex-1 overflow-y-auto rounded-lg border border-stone-300 p-4">
            <Transcript lines={lines} />
          </div>
          <div className="flex flex-col items-center gap-4">
            <TalkButton phase={phase} onPress={press} onRelease={release} />
            <button
              type="button"
              onClick={end}
              className="rounded-lg border-2 border-stone-700 px-5 py-2 focus-visible:outline-4 focus-visible:outline-offset-4 focus-visible:outline-amber-800"
            >
              End session
            </button>
          </div>
        </section>
      )}

      {notice && (
        <div role="alert" className="flex flex-wrap items-center gap-4 rounded-lg border-2 border-red-800 bg-red-50 p-4">
          <p className="flex-1">{notice.text}</p>
          {notice.retry && (
            <button
              type="button"
              onClick={notice.retry}
              className="rounded-lg bg-stone-800 px-5 py-2 text-white focus-visible:outline-4 focus-visible:outline-offset-4 focus-visible:outline-amber-800"
            >
              Try again
            </button>
          )}
        </div>
      )}

      {debug && <DebugPanel last={lastTurn} state={state} />}
    </main>
  );
}

function ServerStatus({ server, onRetry }: { server: Server; onRetry: () => void }) {
  if (server === "ready") return null;
  if (server === "offline")
    return (
      <div role="alert" className="flex items-center gap-4">
        <p>{"The server isn't responding."}</p>
        <button type="button" onClick={onRetry} className="underline focus-visible:outline-4 focus-visible:outline-amber-800">
          Try again
        </button>
      </div>
    );
  return <p aria-live="polite">{server === "waking" ? "Waking the server, this can take up to a minute…" : "Connecting…"}</p>;
}
