import { useEffect, useRef, type ReactNode } from "react";

type Props = { title: string; text: string; children: ReactNode };

/**
 * Out-of-character message. Cool slate-blue with a heavy border, so it never looks like Margaret
 * (warm sage and rose). Focus moves to the heading so keyboard and screen reader users meet it at once.
 */
export function TrainerMessage({ title, text, children }: Props) {
  const ref = useRef<HTMLHeadingElement>(null);
  useEffect(() => ref.current?.focus(), []);
  return (
    <section
      role="alertdialog"
      aria-labelledby="trainer-title"
      aria-describedby="trainer-text"
      className="flex flex-col gap-4 rounded-lg border-4 border-trainer bg-trainer-bg p-5 text-trainer-ink sm:p-7"
    >
      <p className="text-base font-bold tracking-wide uppercase">Not Margaret: a message for you</p>
      <h2 ref={ref} id="trainer-title" tabIndex={-1} data-screen-heading className="text-2xl font-bold">
        {title}
      </h2>
      <p id="trainer-text" className="text-lg leading-relaxed">
        {text}
      </p>
      {children}
    </section>
  );
}

export const trainerButton = "rounded-lg px-6 py-3 text-lg font-bold";
