"use client";

import { useEffect, useRef, useState, type RefObject } from "react";
import { preload } from "react-dom";
import type { Phase } from "@/components/TalkButton";
import type { State } from "@/lib/api";
import { mouthAt } from "@/lib/mouth";

type Props = {
  text: string; // her latest line, for the lip movements
  audio: RefObject<HTMLAudioElement | null>;
  phase: Phase;
  state: State | null; // sets her expression only; the numbers are never shown
  className?: string;
};

const LAYERS = ["/margaret/body.webp", "/margaret/head.webp", "/margaret/lids.webp"];

/** Fetch her pictures early (the start screen calls this), so she is there when the conversation opens. */
export function preloadAvatar(): void {
  LAYERS.forEach((src) => preload(src, { as: "image" }));
}

/** How much she smiles (1) or frowns (below 0). Before the first turn she is polite but unsure. */
function smileFor(state: State | null): number {
  if (!state) return 0.6;
  if (state.trust < 25 || state.agitation > 60) return -0.6;
  return state.trust >= 55 ? 1 : 0.4;
}

/**
 * Margaret, drawn from three layers (body, head, closed eyelids) with a mouth on top.
 * One animation loop writes straight to the SVG, so React does not re-render every frame.
 * Decorative: her words and status are already on the page for screen readers.
 */
export function Avatar({ text, audio, phase, state, className = "" }: Props) {
  // Hidden until every layer has loaded; otherwise her mouth would appear before her face.
  const [ready, setReady] = useState(false);
  useEffect(() => {
    let mounted = true;
    const load = (src: string) => {
      const img = new Image();
      img.src = src;
      return img.decode();
    };
    Promise.allSettled(LAYERS.map(load)).then(() => mounted && setReady(true));
    return () => {
      mounted = false;
    };
  }, []);

  const head = useRef<SVGGElement>(null);
  const body = useRef<SVGImageElement>(null);
  const lips = useRef<SVGPathElement>(null);
  const inside = useRef<SVGPathElement>(null);
  const clip = useRef<SVGPathElement>(null);
  const teeth = useRef<SVGPathElement>(null);
  const tongue = useRef<SVGEllipseElement>(null);
  const lids = useRef<SVGPathElement>(null);
  const lashes = useRef<SVGPathElement>(null);

  // The loop reads the latest props from here, so it runs once instead of restarting on each change.
  const smile = smileFor(state);
  const live = useRef({ words: [] as string[], phase, smile });
  useEffect(() => {
    live.current = { words: text.split(/\s+/).filter(Boolean), phase, smile };
  }, [text, phase, smile]);

  useEffect(() => {
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const now = { open: 0, width: 1, smile: live.current.smile, tilt: 0, lid: 0 };
    let nextBlink = performance.now() + 1500;
    let prev = performance.now();
    let frame = 0;

    const draw = (t: number) => {
      const { words, phase, smile } = live.current;
      const dt = Math.min(0.1, (t - prev) / 1000);
      prev = t;
      const ease = (from: number, to: number, speed: number) => from + (to - from) * (1 - Math.exp(-speed * dt));

      const el = audio.current;
      const talking = phase === "speaking" && el && !el.paused && !el.ended && el.currentTime > 0;
      const mouth = talking ? mouthAt(words, el.duration, el.currentTime) : { open: 0, width: 1 };
      now.open = ease(now.open, mouth.open, 24);
      now.width = ease(now.width, mouth.width, 20);
      now.smile = ease(now.smile, smile, 3);

      // Head: a slow sway, leaning in to listen, tipped the other way to think.
      const lean = phase === "listening" ? 2 : phase === "thinking" ? -2.4 : 0;
      const sway = Math.sin(t / 1700) * 0.7 + (talking ? Math.sin(t / 430) * 0.7 : 0);
      now.tilt = still ? 0 : ease(now.tilt, lean + sway, 4);
      const breath = still ? 0 : Math.sin(t / 1150) * 2;
      head.current?.setAttribute("transform", `translate(0 ${(breath + now.open * -2).toFixed(2)}) rotate(${now.tilt.toFixed(2)} 450 622)`);
      body.current?.setAttribute("transform", `translate(0 ${(1004 - 1004 * (1 - breath / 900)).toFixed(2)}) scale(1 ${(1 - breath / 900).toFixed(5)})`);

      // Eyelids: a blink every few seconds; slightly lowered when she is upset.
      const since = t - nextBlink;
      if (since > 190) nextBlink = t + 2200 + Math.random() * 3200;
      const blink = still || since < 0 ? 0 : since < 80 ? since / 80 : Math.max(0, 1 - (since - 80) / 110);
      now.lid = Math.max(blink, smile < 0 ? 0.24 : 0);
      lids.current?.setAttribute("d", eyelid(270, 420, 340, 446, now.lid) + eyelid(488, 628, 330, 434, now.lid));
      lashes.current?.setAttribute("d", lash(288, 398, 352, 440, now.lid) + lash(504, 598, 344, 426, now.lid));
      lashes.current?.setAttribute("opacity", String(Math.min(1, now.lid * 6)));

      // Mouth, following the slight tilt of her face.
      const half = 88 * now.width;
      const s = now.smile;
      const l = [452 - half, 508 - 7 * s];
      const r = [452 + half, 500 - 7 * s];
      const top = 505 + 26 * s;
      const edge = (l[1] + r[1]) / 2;
      const floor = (edge + top) / 2 + 42 * now.open; // lowest point of the lower lip
      const pull = (floor - edge / 4) / 0.75; // control height that makes the curve reach it
      const upper = `M${l[0]} ${l[1]}Q452 ${top} ${r[0]} ${r[1]}`;
      const shape = `${upper}C${452 + half * 0.62} ${pull} ${452 - half * 0.62} ${pull} ${l[0]} ${l[1]}Z`;
      const whole = now.open < 0.03 ? upper : shape;
      lips.current?.setAttribute("d", whole);
      inside.current?.setAttribute("d", now.open < 0.03 ? "" : shape);
      clip.current?.setAttribute("d", shape);
      teeth.current?.setAttribute("d", upper);
      teeth.current?.setAttribute("opacity", now.open > 0.2 ? "1" : "0");
      tongue.current?.setAttribute("cy", String(floor + 3));
      tongue.current?.setAttribute("opacity", now.open > 0.2 ? "1" : "0");

      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [audio]);

  return (
    <svg viewBox="0 0 750 1004" aria-hidden="true" className={`pointer-events-none select-none ${ready ? "" : "invisible"} ${className}`}>
      <defs>
        <clipPath id="margaret-lids">
          <path ref={lids} />
        </clipPath>
        <clipPath id="margaret-mouth">
          <path ref={clip} />
        </clipPath>
      </defs>
      <image ref={body} href={LAYERS[0]} width="750" height="1004" />
      <g ref={head}>
        <image href={LAYERS[1]} width="750" height="1004" />
        <image href={LAYERS[2]} width="750" height="1004" clipPath="url(#margaret-lids)" />
        <path ref={lashes} fill="none" stroke="#6b3a2a" strokeWidth="5" strokeLinecap="round" />
        <path ref={inside} fill="#5c1519" />
        <g clipPath="url(#margaret-mouth)">
          <ellipse ref={tongue} cx="452" rx="46" ry="17" fill="#c9545c" />
          <path ref={teeth} fill="none" stroke="#fff6ea" strokeWidth="20" />
        </g>
        <path ref={lips} fill="none" stroke="#a4402f" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
      </g>
    </svg>
  );
}

/** The part of one eye covered by its lid: from the top of the lens down to a curved edge. */
function eyelid(x1: number, x2: number, top: number, bottom: number, closed: number): string {
  if (closed <= 0) return "";
  const y = top + (bottom - top) * closed;
  return `M${x1} ${top - 14}H${x2}V${y - 6}Q${(x1 + x2) / 2} ${y + 14} ${x1} ${y - 6}Z`;
}

function lash(x1: number, x2: number, top: number, bottom: number, closed: number): string {
  const y = top + (bottom - top) * closed;
  return `M${x1} ${y - 4}Q${(x1 + x2) / 2} ${y + 10} ${x2} ${y - 4}`;
}
