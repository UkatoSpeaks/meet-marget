"use client";

import { useEffect, useRef, useState } from "react";

export type SquareState = "ready" | "listening" | "thinking" | "speaking";

/** One crossword square: ink outline, bold letter; the caller sets its fill. Shared with the start screen crossword. */
export const square = "grid place-items-center border-2 border-ink leading-none font-[750] select-none";

type Props = {
  word: string;
  state?: SquareState;
  analyser?: AnalyserNode | null; // listening: the fill follows this mic level
  className?: string; // sets --s, the square size
  label?: string; // when set, the word is read as one image; otherwise it is hidden from screen readers
};

/**
 * A word in crossword squares that doubles as the voice indicator:
 * listening fills the squares with the mic level, thinking writes the letters in one by one,
 * speaking turns them rose with an ink square moving along.
 */
export function LetterSquares(props: Props) {
  // Remount on a state change, so each state starts from its first frame.
  return <Squares key={props.state ?? "ready"} {...props} />;
}

function Squares({ word, state = "ready", analyser, className = "", label }: Props) {
  const letters = [...word];
  const [still] = useState(() => typeof window !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches);
  const [tick, setTick] = useState(-1);
  const [levels, setLevels] = useState<number[]>(() => letters.map(() => (still ? 50 : 0)));
  const buf = useRef<Float32Array<ArrayBuffer> | null>(null);

  useEffect(() => {
    if (state === "ready" || still) return;
    if (state === "listening") {
      if (!analyser) return;
      buf.current ??= new Float32Array(analyser.fftSize);
      const t = setInterval(() => {
        const level = micLevel(analyser, buf.current!);
        // Newest level enters on the left and moves along, so speech shows as a wave through her name.
        setLevels((prev) => [level, ...prev.slice(0, -1)]);
      }, 120);
      return () => clearInterval(t);
    }
    const t = setInterval(() => setTick((i) => i + 1), 220);
    return () => clearInterval(t);
  }, [state, analyser, still]);

  const n = letters.length;
  const lit = (j: number) =>
    tick >= 0 && (state === "thinking" ? j <= (tick % (n + 1)) - 1 : state === "speaking" && j === tick % n);

  return (
    <span
      className={`flex ${className}`}
      {...(label ? { role: "img", "aria-label": label } : { "aria-hidden": true })}
    >
      {letters.map((ch, j) => (
        <span
          key={j}
          className={`${square} -ml-[2px] size-(--s) text-[calc(var(--s)*.58)] first:ml-0 ${
            state === "speaking" ? (lit(j) ? "bg-ink text-white" : "bg-rose text-white") : "bg-white"
          }`}
          style={
            state === "listening"
              ? {
                  background: `linear-gradient(to top, var(--color-rose-mid) ${levels[j]}%, white ${levels[j]}%)`,
                }
              : undefined
          }
        >
          <span className={state === "thinking" && !lit(j) ? "invisible" : undefined}>{ch}</span>
        </span>
      ))}
    </span>
  );
}

/** Loudness as 0–100: about -50 dB (quiet room) is empty, -10 dB (close, clear speech) is full. */
function micLevel(analyser: AnalyserNode, buf: Float32Array<ArrayBuffer>): number {
  analyser.getFloatTimeDomainData(buf);
  let sum = 0;
  for (const v of buf) sum += v * v;
  const db = 20 * Math.log10(Math.sqrt(sum / buf.length) || 1e-8);
  return Math.round(Math.min(100, Math.max(0, ((db + 50) / 40) * 100)));
}
