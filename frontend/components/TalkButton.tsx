"use client";

import { useEffect, useRef } from "react";

export type Phase = "idle" | "listening" | "thinking" | "speaking";

/** Words for each phase: the status under her name, the key's label and its hint. */
export const COPY: Record<Phase, [string, string, string]> = {
  idle: ["Your turn", "Hold to talk", "or hold the space bar"],
  listening: ["Listening to you", "Let go to send", ""],
  thinking: ["Margaret is thinking", "One moment", ""],
  speaking: ["Margaret is speaking", "Wait for her to finish", ""],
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
      style={{ WebkitTouchCallout: "none" }} // long-press must hold the key, not open a menu
      className={`mb-[7px] min-h-[5.4rem] w-full max-w-[46rem] touch-none rounded-[10px] text-[1.45rem] font-bold transition-[transform,box-shadow] duration-[80ms] select-none ${
        phase === "idle"
          ? "bg-rose text-white shadow-[0_7px_0_var(--color-rose-dark)]"
          : phase === "listening"
            ? "translate-y-[7px] bg-rose-dark text-white"
            : "translate-y-[7px] cursor-default bg-transparent text-ink shadow-[inset_0_0_0_2px_var(--color-ink)]"
      }`}
    >
      {COPY[phase][1]}
      {COPY[phase][2] && <small className="block text-[.95rem] font-medium pointer-coarse:hidden">{COPY[phase][2]}</small>}
    </button>
  );
}
