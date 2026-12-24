import type { Timings } from "@/lib/api";

export type TurnDebug = Timings & { provider: string; round_trip_ms: number; to_audio_ms: number };

/** Shown only with ?debug=1. "To audio" is release → Margaret's voice starting, the 3 s target. */
export function DebugPanel({ last }: { last: TurnDebug | null }) {
  const rows: [string, number | string][] = last
    ? [
        ["Speech to text", `${last.stt_ms} ms`],
        [`LLM (${last.provider})`, `${last.llm_ms} ms`],
        ["Text to speech", `${last.tts_ms} ms`],
        ["Server total", `${last.total_ms} ms`],
        ["Round trip", `${last.round_trip_ms} ms`],
        ["Release to audio", `${last.to_audio_ms} ms`],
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
