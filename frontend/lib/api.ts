const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

// Student lines keep their turn labels so the feedback report can use them.
export type Line = { role: "student" | "margaret"; text: string; labels?: string[] };
/** Code-owned state the server returns each turn. Sent back as-is; never shown to the student. */
export type State = {
  trust: number;
  agitation: number;
  label_counts: Record<string, number>;
  facts: string[];
  last_slip_turn: number;
  reasons_shared: number;
};
// Before the first turn there is no state yet: the server starts from its own defaults.
export type Session = Partial<State> & { transcript: Line[] };

export type Timings = { stt_ms: number; check_ms: number; llm_ms: number; total_ms: number };

export type TurnResult = {
  status: "ok" | "empty" | "distress";
  student_text: string;
  reply: string;
  audio_id: string;
  llm_provider: string;
  labels: string[];
  check_ok: boolean;
  memory_slip: string;
  words_per_minute: number | null;
  distress: "none" | "possible" | "clear";
  distress_source: string;
  trainer_message: string; // fixed text, shown instead of Margaret's reply
  trainer_audio: string; // pre-recorded, served from public/, so it plays even if TTS is down
  cost?: Record<string, number>; // estimated USD by service at paid prices; debug only
  state: State | null;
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

export type Section = {
  rating: "Strong" | "Developing" | "Needs work" | "Not enough to judge";
  done_well: string;
  try_next: string;
  quote: string;
  quote_for: "done_well" | "try_next" | ""; // the quote is shown under the point it supports
};

export type Report = {
  enough: boolean;
  message: string;
  communication: Section | null;
  consent: Section | null;
  dignity: Section | null;
  disclaimer: string;
  cost?: Record<string, number>;
};

export type Credit = {
  service: "Deepgram" | "Cartesia";
  left: number;
  units: "USD" | "credits";
  percent: number;
  sessions: number;
  source: "api" | "estimate";
  warning: number | null;
};
export type CreditStatus = { checked: boolean; credits: Credit[]; cartesia_switched: boolean };

/** The server's last background credit check (every 10 minutes). Debug only. */
export async function getCredits(): Promise<CreditStatus | null> {
  try {
    const r = await fetch(`${API}/api/credits`, { cache: "no-store" });
    return r.ok ? r.json() : null;
  } catch {
    return null;
  }
}

export async function getFeedback(session: Session): Promise<Report> {
  let r: Response;
  try {
    r = await fetch(`${API}/api/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(session),
    });
  } catch {
    throw new TurnError("Can't reach the server. Wait a moment and try again.");
  }
  if (r.ok) return r.json();
  if (r.status === 429) {
    const detail = await r.json().then((b) => b?.detail).catch(() => null);
    if (detail === "usage_limit") throw new TurnError("Limit reached. Please try again later.", false);
    throw new TurnError("The AI service's free usage limit has been reached. Wait a minute, then try again.");
  }
  throw new TurnError("Something went wrong writing your feedback. Try again.");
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
  if (r.status === 429) {
    // Our own turn limits (per hour per IP, per day for the app) vs a provider's rate limit.
    const detail = await r.json().then((b) => b?.detail).catch(() => null);
    if (detail === "usage_limit") throw new TurnError("Limit reached. Please try again later.", false);
    throw new TurnError("The AI service's free usage limit has been reached. Wait a minute, then try again.");
  }
  if (r.status === 409)
    throw new TurnError("This session has reached its 25-turn limit. End the session to start again.", false);
  if (r.status === 413) throw new TurnError("That recording was too long. Keep each turn under 30 seconds.", false);
  throw new TurnError("Something went wrong getting Margaret's reply. Try again.");
}
