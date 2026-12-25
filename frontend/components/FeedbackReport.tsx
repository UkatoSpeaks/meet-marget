import type { Report, Section } from "@/lib/api";

const SECTIONS: [keyof Pick<Report, "communication" | "consent" | "dignity">, string][] = [
  ["communication", "Communication"],
  ["consent", "Consent"],
  ["dignity", "Dignity"],
];

/** The end-of-session report. Ratings are words, not scores or colours alone. */
export function FeedbackReport({ report }: { report: Report }) {
  if (!report.enough) return <p>{report.message}</p>;
  return (
    <div className="flex flex-col gap-5">
      {SECTIONS.map(([key, title]) => {
        const s = report[key];
        return s ? <SectionCard key={key} title={title} section={s} /> : null;
      })}
      <p className="text-base text-stone-700">{report.disclaimer}</p>
    </div>
  );
}

function Quote({ text }: { text: string }) {
  return <blockquote className="border-l-4 border-stone-400 pl-3 italic">“{text}”</blockquote>;
}

function SectionCard({ title, section }: { title: string; section: Section }) {
  return (
    <section className="flex flex-col gap-2 rounded-lg border border-stone-300 p-4">
      <h2 className="flex flex-wrap items-baseline justify-between gap-2 text-xl font-semibold">
        {title}
        <span className="rounded-md border-2 border-amber-800 px-2 py-0.5 text-base">{section.rating}</span>
      </h2>
      {section.done_well && (
        <p>
          <span className="font-semibold">Done well: </span>
          {section.done_well}
        </p>
      )}
      {section.quote_for === "done_well" && section.quote && <Quote text={section.quote} />}
      {section.try_next && (
        <p>
          <span className="font-semibold">Try next: </span>
          {section.try_next}
        </p>
      )}
      {section.quote_for === "try_next" && section.quote && <Quote text={section.quote} />}
    </section>
  );
}
