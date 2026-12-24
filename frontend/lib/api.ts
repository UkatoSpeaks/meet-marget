const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Line = { role: "student" | "margaret"; text: string };
export type Session = { transcript: Line[]; last_slip_turn: number };

export type Timings = { stt_ms: number; llm_ms: number; total_ms: number };

export type TurnResult = {
  status: "ok" | "empty";
  student_text: string;
  reply: string;
  audio_id: string;
  llm_provider: string;
  memory_slip: string;
  last_slip_turn: number;
  timings: Timings;
};

/** Her fixed first line, pre-recorded (backend: scripts/voice_samples.py opening) so starting costs nothing. */
export const OPENING_LINE = "Oh, hello dear. Are you the new one?";
export const OPENING_AUDIO = "/margaret-opening.mp3";

/** Margaret's reply audio. Only a random id goes in the URL, never her words. */
export const audioUrl = (id: string) => `${API}/api/audio/${encodeURIComponent(id)}`;

/** Error with a message that is safe and plain enough to show the student. */
export class TurnError extends Error {
  constructor(message: string, public retryable = true) {
    super(message);
  }
}

export async function health(): Promise<boolean> {
  try {
    const r = await fetch(`${API}/health`, { cache: "no-store" });
    return r.ok;
  } catch {
    return false;
  }
}

export async function sendTurn(audio: Blob, session: Session): Promise<TurnResult> {
  const ext = audio.type.includes("mp4") ? "m4a" : "webm";
  const form = new FormData();
  form.append("audio", audio, `turn.${ext}`);
  form.append("session", JSON.stringify(session));

  let r: Response;
  try {
    r = await fetch(`${API}/api/turn`, { method: "POST", body: form });
  } catch {
    throw new TurnError("Can't reach the server. It may be waking up. Wait a moment and try again.");
  }
  if (r.ok) return r.json();
  if (r.status === 429)
    throw new TurnError("The AI service's free usage limit has been reached. Wait a minute, then try again.");
  if (r.status === 409)
    throw new TurnError("This session has reached its 25-turn limit. End the session to start again.", false);
  if (r.status === 413) throw new TurnError("That recording was too long. Keep each turn under 30 seconds.", false);
  throw new TurnError("Something went wrong getting Margaret's reply. Try again.");
}
