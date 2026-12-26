import { wordStarts } from "@/lib/wordTiming";

/** A mouth shape: how far open (0 closed, 1 wide) and how wide (1 is at rest, less is rounded). */
export type Mouth = { open: number; width: number };

const REST: Mouth = { open: 0, width: 1 };

/** Rough shape for each letter. Enough to read as speech; not a phonetic model. */
function shape(letter: string): Mouth {
  if ("a".includes(letter)) return { open: 0.9, width: 0.95 };
  if ("eiy".includes(letter)) return { open: 0.5, width: 1.05 };
  if ("o".includes(letter)) return { open: 0.75, width: 0.62 };
  if ("uw".includes(letter)) return { open: 0.4, width: 0.5 };
  if ("mbp".includes(letter)) return { open: 0, width: 0.92 }; // lips meet
  if ("fv".includes(letter)) return { open: 0.12, width: 0.95 };
  return { open: 0.28, width: 0.9 };
}

/**
 * Margaret's mouth at `time` seconds into her line. Uses the same word timing as SpokenLine, so
 * lips and words move together, and needs no access to the audio signal itself.
 */
export function mouthAt(words: string[], duration: number | undefined, time: number): Mouth {
  const starts = wordStarts(words, duration);
  let i = starts.length - 1;
  while (i >= 0 && starts[i] > time) i--;
  if (i < 0) return REST;
  // Same scale as wordStarts: about 13 letters a second, stretched to fit the real duration.
  const plain = wordStarts(words);
  const last = words.length - 1;
  const scale = last > 0 ? starts[last] / plain[last] : 1;
  const letters = words[i].toLowerCase().replace(/[^a-z]/g, "");
  const at = Math.floor(((time - starts[i]) / scale) * 13);
  return at < letters.length ? shape(letters[at]) : REST; // the pause after a word closes her mouth
}
