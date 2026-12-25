import { useEffect, useRef } from "react";
import type { Line } from "@/lib/api";

/** Plain lines with the speaker's name, not chat bubbles: it should read like a conversation, not an app. */
export function Transcript({ lines }: { lines: Line[] }) {
  const end = useRef<HTMLDivElement>(null);
  // Braces matter: newer Chrome returns a Promise from scrollIntoView, and React would call it as a cleanup.
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [lines.length]);

  return (
    <ol className="flex flex-col gap-4" aria-label="Conversation transcript">
      {lines.map((l, i) => (
        <li key={i} className={l.role === "margaret" ? "border-l-4 border-rose pl-3" : "pl-4"}>
          <span className="block text-base font-bold text-muted">{l.role === "student" ? "You" : "Margaret"}</span>
          <span className="block">{l.text}</span>
        </li>
      ))}
      <div ref={end} />
    </ol>
  );
}
