import { square } from "@/components/LetterSquares";

// [word, column, row, across?, Margaret's column?] on a 13-wide grid. Her name crosses the three things the student is assessed on.
const WORDS: [string, number, number, boolean, boolean?][] = [
  ["COMMUNICATION", 0, 2, true],
  ["CONSENT", 5, 0, false],
  ["DIGNITY", 10, 1, false],
  ["MARGARET", 2, 2, false, true],
];

type Cell = { ch: string; x: number; y: number; m: boolean };
const cells = new Map<string, Cell>();
for (const [word, c, r, across, m = false] of WORDS)
  [...word].forEach((ch, i) => {
    const x = across ? c + i : c;
    const y = across ? r : r + i;
    cells.set(`${x},${y}`, { ch, x, y, m }); // later words win where they cross, so Margaret's M is rose
  });

export function Crossword() {
  return (
    <div
      role="img"
      aria-label="A crossword. Margaret's name crosses the word communication, along with consent and dignity."
      className="grid w-full grid-cols-13"
    >
      {[...cells.values()].map(({ ch, x, y, m }) => (
        <span
          key={`${x},${y}`}
          style={{ gridArea: `${y + 1} / ${x + 1}` }}
          className={`${square} -mr-[2px] -mb-[2px] aspect-square text-[clamp(.8rem,2.1vw,1.75rem)] narrow:text-[4vw] ${
            m ? "bg-rose text-white" : "bg-white"
          }`}
        >
          <span>{ch}</span>
        </span>
      ))}
    </div>
  );
}
