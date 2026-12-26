import { useEffect, useRef } from "react";
import type { Line } from "@/lib/api";

/** "So far": earlier lines only. Her latest line is shown large on the stage instead. */
export function Transcript({ lines }: { lines: Line[] }) {
  const list = useRef<HTMLOListElement>(null);
  useEffect(() => {
    if (list.current) list.current.scrollTop = list.current.scrollHeight;
  }, [lines.length]);

  return (
    <ol
      ref={list}
      className="list-none overflow-auto px-6 pt-[.4rem] pb-6 narrow:max-h-[22dvh] narrow:px-[1.1rem] narrow:pt-[.2rem] narrow:pb-[.8rem] narrow:text-[1rem]"
    >
      {lines.map((l, i) => (
        <li key={i} className="mb-[1.05rem]">
          <b className={`block text-[.92rem] ${l.role === "margaret" ? "text-rose" : ""}`}>
            {l.role === "margaret" ? "Margaret" : "You"}
          </b>
          {l.text}
        </li>
      ))}
    </ol>
  );
}
