import { LetterSquares } from "@/components/LetterSquares";
import type { Report, Section } from "@/lib/api";

const SECTIONS: [keyof Pick<Report, "communication" | "consent" | "dignity">, string][] = [
  ["communication", "COMMUNICATION"],
  ["consent", "CONSENT"],
  ["dignity", "DIGNITY"],
];

/** Shared padding for every band of the feedback page. */
export const band = "px-[clamp(1.1rem,6vw,6rem)] py-[clamp(1.8rem,3.4vw,3rem)]";

/** The end-of-session report. Every rating looks the same: the word carries the meaning, never colour. */
export function FeedbackReport({ report }: { report: Report }) {
  if (!report.enough) return <p className={`${band} max-w-[38em] text-[1.15rem]`}>{report.message}</p>;
  return SECTIONS.map(([key, word]) => {
    const s = report[key];
    return s ? <ReportSection key={key} word={word} section={s} /> : null;
  });
}

function Quote({ text }: { text: string }) {
  return (
    <blockquote className="mt-[.35rem] text-[1.35rem] leading-[1.28] font-semibold text-rose">“{text}”</blockquote>
  );
}

function ReportSection({ word, section }: { word: string; section: Section }) {
  const notes: [string, string, boolean][] = [
    ["What worked", section.done_well, section.quote_for === "done_well"],
    ["Next time", section.try_next, section.quote_for === "try_next"],
  ];
  return (
    <section
      className={`grid grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)] gap-x-[clamp(2rem,5vw,5rem)] gap-y-4 border-b-2 border-ink narrow:grid-cols-1 ${band}`}
    >
      <div>
        <h2>
          <LetterSquares word={word} label={word.toLowerCase()} className="[--s:clamp(1.45rem,2.75vw,2.5rem)]" />
        </h2>
        <p className="mt-[.7rem] text-[1.35rem] font-bold">{section.rating}</p>
      </div>
      <div className="flex flex-col gap-[1.3rem]">
        {/* An empty "What worked" is left out: praise is never invented. */}
        {notes.map(
          ([title, text, quoted]) =>
            text && (
              <div key={title}>
                <h3 className="text-base leading-[1.4] tracking-normal">{title}</h3>
                <p>{text}</p>
                {quoted && section.quote && <Quote text={section.quote} />}
              </div>
            ),
        )}
      </div>
    </section>
  );
}
