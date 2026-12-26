/**
 * Safari only lets an <audio> element play later if it first played during a user gesture.
 * Playing a short silent WAV on the Start click unlocks the element for the whole session.
 */
export function unlockAudio(el: HTMLAudioElement): void {
  const samples = 800; // 0.1 s at 8 kHz, 8-bit mono
  const buf = new DataView(new ArrayBuffer(44 + samples));
  const str = (o: number, s: string) => [...s].forEach((c, i) => buf.setUint8(o + i, c.charCodeAt(0)));
  str(0, "RIFF");
  buf.setUint32(4, 36 + samples, true);
  str(8, "WAVEfmt ");
  buf.setUint32(16, 16, true);
  buf.setUint16(20, 1, true); // PCM
  buf.setUint16(22, 1, true); // mono
  buf.setUint32(24, 8000, true);
  buf.setUint32(28, 8000, true);
  buf.setUint16(32, 1, true);
  buf.setUint16(34, 8, true);
  str(36, "data");
  buf.setUint32(40, samples, true);
  for (let i = 0; i < samples; i++) buf.setUint8(44 + i, 128); // 8-bit silence is 128
  el.src = URL.createObjectURL(new Blob([buf], { type: "audio/wav" }));
  el.play().catch(() => {});
}

/**
 * Play the reply as it streams in. If the browser can't play the stream (older Safari
 * builds can be strict about unsized audio), download the whole mp3 and play that instead.
 * The server keeps the audio for 60 s, so the second request costs no extra TTS.
 */
export async function playReply(el: HTMLAudioElement, url: string): Promise<"stream" | "full"> {
  try {
    el.src = url;
    await el.play();
    return "stream";
  } catch {
    const r = await fetch(url);
    if (!r.ok) throw new Error(`audio ${r.status}`);
    el.src = URL.createObjectURL(await r.blob());
    await el.play();
    return "full";
  }
}

/**
 * Taps the already-open mic stream so the name squares can show the student's level while they talk.
 * Not connected to the speakers, and recording does not go through it.
 */
export function micAnalyser(ctx: AudioContext, stream: MediaStream): AnalyserNode {
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 1024;
  ctx.createMediaStreamSource(stream).connect(analyser);
  return analyser;
}
