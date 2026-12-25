import type { CreditStatus, State, Timings } from "@/lib/api";

export type TurnDebug = Timings & {
  provider: string;
  memory_slip: string;
  labels: string;
  distress: string;
  wpm: number | null;
  playback: "stream" | "full" | "";
  text_ms: number;
  first_audio_ms: number;
  done_ms: number;
};

/** Shown only with ?debug=1. Times from release are what the student feels; "first audio" is the 3 s target. */
type Props = {
  last: TurnDebug | null;
  state: State | null;
  cost: Record<string, number>;
  credits: CreditStatus | null;
};

const usd = (n: number) => "$" + n.toFixed(4);

export function DebugPanel({ last, state, cost, credits }: Props) {
  const costRows = Object.entries(cost);
  const total = costRows.reduce((sum, [, v]) => sum + v, 0);
  const rows: [string, number | string][] = last
    ? [
        ["Labels", last.labels],
        ["Distress", last.distress],
        ["Words per minute", last.wpm ?? "–"],
        ["Trust / agitation", state ? `${state.trust} / ${state.agitation}` : "–"],
        ["Speech to text", `${last.stt_ms} ms`],
        ["Turn check", `${last.check_ms} ms`],
        [`Margaret reply (${last.provider})`, `${last.llm_ms} ms`],
        ["Memory slip", last.memory_slip || "none"],
        ["Server, to reply text", `${last.total_ms} ms`],
        ["Release to text shown", `${last.text_ms} ms`],
        [`Release to first audio (${last.playback || "…"})`, last.first_audio_ms ? `${last.first_audio_ms} ms` : "…"],
        ["Release to end of reply (total)", last.done_ms ? `${last.done_ms} ms` : "…"],
      ]
    : [];
  return (
    <details className="mx-auto w-full max-w-5xl px-4 pb-4 font-mono text-sm text-muted">
      <summary className="cursor-pointer">Debug</summary>
      <h2 className="mt-2 mb-2 font-semibold">Last turn</h2>
      {last ? (
        <dl className="grid grid-cols-2 gap-1">
          {rows.map(([k, v]) => (
            <div key={k} className="contents">
              <dt>{k}</dt>
              <dd className="text-right">{v}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <p>No turns yet.</p>
      )}
      {costRows.length > 0 && (
        <>
          <h3 className="mt-3 font-semibold">Session cost (estimate, paid prices)</h3>
          <dl className="grid grid-cols-2 gap-1">
            {costRows.map(([k, v]) => (
              <div key={k} className="contents">
                <dt>{k}</dt>
                <dd className="text-right">{usd(v)}</dd>
              </div>
            ))}
            <dt className="font-semibold">Total</dt>
            <dd className="text-right font-semibold">{usd(total)}</dd>
          </dl>
        </>
      )}
      {credits?.checked && (
        <>
          <h3 className="mt-3 font-semibold">Credit left (checked every 10 min)</h3>
          <ul>
            {credits.credits.map((c) => (
              <li key={c.service}>
                {c.service}: {c.units === "USD" ? "$" + c.left.toFixed(2) : Math.round(c.left) + " credits"} ({c.percent}%),
                about {c.sessions} sessions{c.source === "estimate" ? ", estimate" : ""}
                {c.warning !== null && <strong> – at or below {c.warning}%</strong>}
              </li>
            ))}
          </ul>
          {credits.cartesia_switched && <p>Cartesia is low: Margaret is using Deepgram (unless switched off).</p>}
        </>
      )}
      {state && state.facts.length > 0 && (
        <>
          <h3 className="mt-3 font-semibold">Facts</h3>
          <ul className="list-disc pl-5">
            {state.facts.map((f) => (
              <li key={f}>{f}</li>
            ))}
          </ul>
        </>
      )}
    </details>
  );
}
