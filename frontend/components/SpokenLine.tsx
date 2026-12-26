"use client";

import { useEffect, useState, type RefObject } from "react";
import { wordsSpoken, wordStarts } from "@/lib/wordTiming";

type Props = {
  text: string; // her latest line
  id: number; // which line this is, so a repeated sentence still counts as new
  audio: RefObject<HTMLAudioElement | null>; // the page's one <audio> element
  speaking: boolean; // false once her audio has ended or failed: then the whole line shows
  className?: string;
};

/**
 * Her large line, written out word by word in time with her voice.
 * A new line stays hidden (her previous line stays up) until its audio really starts playing.
 * The whole line is laid out from the start with unspoken words invisible, so nothing re-wraps.
 */
export function SpokenLine({ text, id, audio, speaking, className }: Props) {
  const [line, setLine] = useState({ id: -1, text: "" }); // the line whose audio has started
  const [shown, setShown] = useState(0); // words revealed so far; only ever grows

  // Wait for the new line's audio to start. Audio that is already playing counts too.
  useEffect(() => {
    const el = audio.current;
    if (!speaking || !el || line.id === id) return;
    const begin = () => {
      setShown(0);
      setLine({ id, text });
    };
    if (!el.paused && el.currentTime > 0) {
      const id = requestAnimationFrame(begin);
      return () => cancelAnimationFrame(id);
    }
    el.addEventListener("playing", begin);
    return () => el.removeEventListener("playing", begin);
  }, [audio, speaking, id, text, line.id]);

  // Follow the audio's clock, so words stop if the audio stalls or is paused.
  const live = speaking && line.id === id;
  useEffect(() => {
    const el = audio.current;
    if (!live || !el) return;
    const words = splitWords(text);
    let frame = 0;
    const step = () => {
      const n = wordsSpoken(wordStarts(words, el.duration), el.currentTime);
      setShown((prev) => Math.max(prev, n));
      if (n < words.length) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [live, text, audio]);

  // Not speaking (ended, failed, or before a turn): the whole current line.
  // Speaking but its audio not started yet: her previous line, whole.
  const onScreen = !speaking ? text : line.text;
  const visible = live ? shown : Infinity;
  const onScreenWords = splitWords(onScreen);

  return (
    <p className={className}>
      {/* Screen readers get the whole line once, when it first appears. */}
      <span className="sr-only" aria-live="polite">
        {onScreen}
      </span>
      <span aria-hidden="true">
        {onScreenWords.map((w, i) => (
          <span key={i} className={i < visible ? undefined : "invisible"}>
            {w}
            {i < onScreenWords.length - 1 && " "}
          </span>
        ))}
      </span>
    </p>
  );
}

const splitWords = (text: string) => text.split(/\s+/).filter(Boolean);
