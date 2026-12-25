import type { Report, Section } from "@/lib/api";

const SECTIONS: [keyof Pick<Report, "communication" | "consent" | "dignity">, string][] = [
  ["communication", "Communication"],
  ["consent", "Consent"],
  ["dignity", "Dignity"],
];

/** The end-of-session report. Every rating looks the same: words carry the meaning, never colour. */
export function FeedbackReport({ report }: { report: Report }) {
  if (!report.enough) return <p className="rounded-lg bg-surface p-5 sm:p-7">{report.message}</p>;
  return (
    <div className="flex flex-col gap-5">
      <div className="divide-y divide-line/50 rounded-lg bg-surface px-5 sm:px-7">
        {SECTIONS.map(([key, title]) => {
          const s = report[key];
          return s ? <ReportSection key={key} title={title} section={s} /> : null;
        })}
      </div>
      <p className="text-muted">{report.disclaimer}</p>
    </div>
  );
}

function Quote({ text }: { text: string }) {
  return (
    <blockquote className="border-l-4 border-line pl-3">
      You said: <q className="italic">{text}</q>
    </blockquote>
  );
}

function ReportSection({ title, section }: { title: string; section: Section }) {
  return (
    <section className="flex flex-col gap-3 py-6">
      <h3 className="flex flex-wrap items-baseline justify-between gap-2 text-xl font-bold">
        {title}
        <span className="rounded-md border-2 border-ink px-2 py-0.5 text-base">{section.rating}</span>
      </h3>
      {section.done_well && (
        <p>
          <span className="font-bold">Done well: </span>
          {section.done_well}
        </p>
      )}
      {section.quote_for === "done_well" && section.quote && <Quote text={section.quote} />}
      {section.try_next && (
        <p>
          <span className="font-bold">Try next: </span>
          {section.try_next}
        </p>
      )}
      {section.quote_for === "try_next" && section.quote && <Quote text={section.quote} />}
    </section>
  );
}
