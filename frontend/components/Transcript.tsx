import { useEffect, useRef } from "react";
import type { Line } from "@/lib/api";

export function Transcript({ lines }: { lines: Line[] }) {
  const end = useRef<HTMLDivElement>(null);
  // Braces matter: newer Chrome returns a Promise from scrollIntoView, and React would call it as a cleanup.
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [lines.length]);

  if (!lines.length)
    return <p className="text-stone-600">Your conversation will appear here. Start by introducing yourself.</p>;

  return (
    <ol className="flex flex-col gap-3" aria-label="Conversation transcript">
      {lines.map((l, i) => (
        <li key={i} className={l.role === "student" ? "self-end text-right" : "self-start"}>
          <span className="block text-sm font-semibold text-stone-600">{l.role === "student" ? "You" : "Margaret"}</span>
          <span
            className={`inline-block rounded-lg px-4 py-2 ${l.role === "student" ? "bg-stone-200" : "bg-amber-100"}`}
          >
            {l.text}
          </span>
        </li>
      ))}
      <div ref={end} />
    </ol>
  );
}
