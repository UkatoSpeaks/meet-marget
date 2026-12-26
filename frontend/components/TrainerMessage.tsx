import { useEffect, useRef, type ReactNode } from "react";

type Props = { text: string; headSentences?: number; danger?: boolean; children: ReactNode };

/**
 * Out of character: a full blue screen, so it never looks like Margaret (pink and rose).
 * The text is the backend's fixed message, which matches the recorded audio; its first
 * sentence(s) become the heading. Focus moves to the heading so screen readers announce it.
 */
export function TrainerMessage({ text, headSentences = 1, danger = false, children }: Props) {
  const ref = useRef<HTMLHeadingElement>(null);
  useEffect(() => ref.current?.focus(), []);
  const sentences = text.match(/[^.?!]+[.?!]+/g)?.map((s) => s.trim()) ?? [text];
  const heading = sentences.slice(0, headSentences).join(" ").replace(/\.$/, "");
  const body = sentences.slice(headSentences).join(" ");
  return (
    <main className="grid min-h-dvh content-center gap-6 bg-blue p-[clamp(1.5rem,7vw,7rem)] text-white [&_:focus-visible]:outline-white">
      <h1 ref={ref} tabIndex={-1} data-screen-heading className="max-w-[14em] text-[clamp(2.3rem,5vw,4.2rem)]">
        {heading}
      </h1>
      <p className="max-w-[33em] text-[clamp(1.15rem,1.8vw,1.5rem)]">
        This isn&apos;t Margaret. <PlainZeros text={body} />
      </p>
      {danger && (
        <a
          href="tel:000"
          aria-label="Call 000"
          className="justify-self-start font-[Arial,Helvetica,sans-serif] text-[clamp(3.5rem,9vw,7rem)] leading-none font-extrabold tracking-[-.03em] text-white underline decoration-4 underline-offset-[.12em]"
        >
          000
        </a>
      )}
      <div className="mt-[.6rem] flex flex-wrap gap-[.9rem]">{children}</div>
    </main>
  );
}

/** The main font slashes its zeros; 000 must read plainly. */
function PlainZeros({ text }: { text: string }) {
  return text.split("000").map((part, i) => (
    <span key={i}>
      {i > 0 && <span className="font-[Arial,Helvetica,sans-serif]">000</span>}
      {part}
    </span>
  ));
}

export const trainerButton = "rounded-[6px] border-2 border-white px-[1.3em] py-[.75em] text-[1.1rem] font-bold";
export const trainerButtonFill = `${trainerButton} bg-white text-blue`;
