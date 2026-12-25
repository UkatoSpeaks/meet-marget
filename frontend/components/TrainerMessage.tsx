import { useEffect, useRef, type ReactNode } from "react";

type Props = { title: string; text: string; children: ReactNode };

/**
 * Out-of-character message. Cool slate-blue with a heavy border, so it never looks like Margaret
 * (warm stone and amber). Focus moves here so keyboard and screen reader users meet it at once.
 */
export function TrainerMessage({ title, text, children }: Props) {
  const ref = useRef<HTMLElement>(null);
  useEffect(() => ref.current?.focus(), []);
  return (
    <section
      ref={ref}
      tabIndex={-1}
      role="alertdialog"
      aria-labelledby="trainer-title"
      aria-describedby="trainer-text"
      className="flex flex-col gap-4 rounded-lg border-4 border-sky-900 bg-sky-50 p-6 text-sky-950 outline-none"
    >
      <p className="text-sm font-semibold uppercase tracking-wide">Not Margaret: a message about you</p>
      <h2 id="trainer-title" className="text-2xl font-semibold">
        {title}
      </h2>
      <p id="trainer-text">{text}</p>
      <div className="flex flex-wrap gap-4">{children}</div>
    </section>
  );
}

export const trainerButton =
  "rounded-lg px-6 py-3 font-semibold focus-visible:outline-4 focus-visible:outline-offset-4 focus-visible:outline-sky-900";
