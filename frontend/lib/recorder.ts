// Chrome/Edge/Firefox record WebM/Opus, Safari records MP4/AAC. Deepgram accepts both as-is.
const TYPES = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"];

export const MAX_RECORDING_MS = 30_000;
export const MIN_RECORDING_MS = 400;

export type Recording = { blob: Blob; ms: number };

export async function openMic(): Promise<MediaStream> {
  return navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true },
  });
}

export function micErrorMessage(err: unknown): string {
  const name = err instanceof DOMException ? err.name : "";
  if (name === "NotAllowedError" || name === "SecurityError")
    return "Microphone access is blocked. Allow the microphone for this site in your browser's address bar, then press Start again.";
  if (name === "NotFoundError")
    return "No microphone was found. Plug one in, then press Start again.";
  return "The microphone could not be started. Check it is not in use by another app, then press Start again.";
}

/** One recording at a time over a stream that stays open for the whole session. */
export class Recorder {
  private rec: MediaRecorder | null = null;
  private chunks: Blob[] = [];
  private startedAt = 0;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private done: ((r: Recording) => void) | null = null;

  constructor(private stream: MediaStream) {}

  get recording(): boolean {
    return this.rec?.state === "recording";
  }

  /** onLimit fires if the student is still holding at 30 s. */
  start(onLimit: () => void): void {
    if (this.recording) return;
    const mimeType = TYPES.find((t) => MediaRecorder.isTypeSupported(t));
    this.rec = new MediaRecorder(this.stream, mimeType ? { mimeType } : undefined);
    this.chunks = [];
    this.rec.ondataavailable = (e) => e.data.size && this.chunks.push(e.data);
    this.rec.onstop = () => {
      const blob = new Blob(this.chunks, { type: this.rec?.mimeType || mimeType || "audio/webm" });
      this.done?.({ blob, ms: performance.now() - this.startedAt });
      this.done = null;
    };
    this.startedAt = performance.now();
    this.rec.start();
    this.timer = setTimeout(onLimit, MAX_RECORDING_MS);
  }

  stop(): Promise<Recording | null> {
    if (this.timer) clearTimeout(this.timer);
    if (!this.recording) return Promise.resolve(null);
    return new Promise((resolve) => {
      this.done = resolve;
      this.rec!.stop();
    });
  }

  close(): void {
    if (this.recording) this.rec!.stop();
    this.stream.getTracks().forEach((t) => t.stop());
  }
}
