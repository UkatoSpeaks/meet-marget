import type { Timings } from "@/lib/api";

export type TurnDebug = Timings & {
  provider: string;
  memory_slip: string;
  playback: "stream" | "full" | "";
  text_ms: number;
  first_audio_ms: number;
  done_ms: number;
};

/** Shown only with ?debug=1. Times from release are what the student feels; "first audio" is the 3 s target. */
export function DebugPanel({ last }: { last: TurnDebug | null }) {
  const rows: [string, number | string][] = last
    ? [
        ["Speech to text", `${last.stt_ms} ms`],
        [`LLM (${last.provider})`, `${last.llm_ms} ms`],
        ["Memory slip", last.memory_slip || "none"],
        ["Server, to reply text", `${last.total_ms} ms`],
        ["Release to text shown", `${last.text_ms} ms`],
        [`Release to first audio (${last.playback || "…"})`, last.first_audio_ms ? `${last.first_audio_ms} ms` : "…"],
        ["Release to end of reply (total)", last.done_ms ? `${last.done_ms} ms` : "…"],
      ]
    : [];
  return (
    <aside className="rounded-lg border border-stone-400 p-4 font-mono text-sm" aria-label="Debug timings">
      <h2 className="mb-2 font-semibold">Debug: last turn</h2>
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
    </aside>
  );
}
