/** Speaking rate used until the audio's real length is known (a stream reports Infinity until it ends). */
const CHARS_PER_SECOND = 13;

/** Extra time after a word: speakers pause at commas and longer at the end of a sentence. */
function pauseAfter(word: string): number {
  if (/[.?!…]["'”’)]*$/.test(word)) return 0.5;
  if (/,["'”’)]*$/.test(word)) return 0.25;
  return 0;
}

/**
 * When each word starts, in seconds from the start of the audio. Each word takes time for its
 * length plus the pause after it. Scaled to fit `duration` when that is a real number.
 */
export function wordStarts(words: string[], duration?: number): number[] {
  const starts: number[] = [];
  let t = 0;
  for (const w of words) {
    starts.push(t);
    t += w.length / CHARS_PER_SECOND + pauseAfter(w);
  }
  const total = t - (words.length ? pauseAfter(words[words.length - 1]) : 0); // the last word's pause is trailing silence
  if (duration !== undefined && Number.isFinite(duration) && duration > 0 && total > 0)
    return starts.map((s) => (s * duration) / total);
  return starts;
}

/** How many words have started by `time`. */
export function wordsSpoken(starts: number[], time: number): number {
  let n = 0;
  while (n < starts.length && starts[n] <= time) n++;
  return n;
}
