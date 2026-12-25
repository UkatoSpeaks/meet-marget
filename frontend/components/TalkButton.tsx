"use client";

import { useEffect, useRef } from "react";

export type Phase = "idle" | "listening" | "thinking" | "speaking";

const LABEL: Record<Phase, string> = {
  idle: "Hold to talk",
  listening: "Listening… let go to send",
  thinking: "Margaret is thinking…",
  speaking: "Margaret is speaking…",
};

type Props = { phase: Phase; onPress: () => void; onRelease: () => void };

/** Hold-to-talk with mouse, touch and the space bar. Losing the pointer or the window ends the hold. */
export function TalkButton({ phase, onPress, onRelease }: Props) {
  const holding = useRef(false);
  const disabled = phase === "thinking" || phase === "speaking";

  const press = () => {
    if (holding.current || disabled) return;
    holding.current = true;
    onPress();
  };
  const release = () => {
    if (!holding.current) return;
    holding.current = false;
    onRelease();
  };

  // Keep the latest handlers for the window listeners without re-binding on every render.
  const handlers = useRef({ press, release });
  useEffect(() => {
    handlers.current = { press, release };
  });

  useEffect(() => {
    const isOtherControl = (t: EventTarget | null) =>
      t instanceof HTMLElement && t.closest("button, a, input, textarea, select") && !t.closest("[data-talk]");
    const down = (e: KeyboardEvent) => {
      if (e.code !== "Space" || isOtherControl(e.target)) return;
      e.preventDefault(); // no page scroll
      if (!e.repeat) handlers.current.press();
    };
    const up = (e: KeyboardEvent) => {
      if (e.code !== "Space" || isOtherControl(e.target)) return;
      e.preventDefault();
      handlers.current.release();
    };
    const lost = () => handlers.current.release();
    const hidden = () => document.hidden && lost();
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    window.addEventListener("blur", lost);
    document.addEventListener("visibilitychange", hidden);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
      window.removeEventListener("blur", lost);
      document.removeEventListener("visibilitychange", hidden);
    };
  }, []);

  return (
    <button
      type="button"
      data-talk
      aria-disabled={disabled}
      aria-pressed={phase === "listening"}
      onPointerDown={(e) => {
        if (e.button !== 0) return;
        e.currentTarget.setPointerCapture(e.pointerId);
        press();
      }}
      onPointerUp={release}
      onPointerCancel={release}
      onLostPointerCapture={release}
      onContextMenu={(e) => e.preventDefault()}
      className={`talk-button flex h-36 w-36 shrink-0 flex-col items-center justify-center gap-1 rounded-full px-4 text-center text-lg leading-snug font-bold sm:h-44 sm:w-44 sm:text-xl ${
        phase === "listening"
          ? "listening-ring bg-rose-deep text-white"
          : phase === "thinking"
            ? "border-4 border-dashed border-dash bg-surface text-ink"
            : phase === "speaking"
              ? "bg-moss text-white"
              : "bg-rose text-white hover:bg-rose-dark"
      }`}
    >
      <span aria-live="polite">{LABEL[phase]}</span>
      {phase === "idle" && <span className="hidden text-base font-normal sm:block">or hold the space bar</span>}
    </button>
  );
}
