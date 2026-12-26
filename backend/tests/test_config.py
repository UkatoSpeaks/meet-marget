from pathlib import Path

from app.config import Settings


def test_blank_values_from_env_example_fall_back_to_defaults(tmp_path: Path, monkeypatch):
    # .env.example with only the two required keys filled in, as a new developer would have it.
    names = [l.split("=")[0] for l in (Path(__file__).parent.parent / ".env.example").read_text().splitlines() if "=" in l]
    lines = [f"{n}=dg" if n == "DEEPGRAM_API_KEY" else f"{n}=gm" if n == "GEMINI_API_KEY" else f"{n}=" for n in names]
    env = tmp_path / ".env"
    env.write_text("\n".join(lines) + "\n")
    for n in names:  # the real environment must not fill the gaps
        monkeypatch.delenv(n, raising=False)

    s = Settings(_env_file=env)
    assert s.deepgram_api_key.get_secret_value() == "dg" and s.gemini_api_key.get_secret_value() == "gm"
    assert s.groq_api_key is None and s.cartesia_api_key is None
    assert s.tts_provider == "deepgram" and s.cartesia_speed == 0.9 and s.max_turns_per_day == 200
    assert s.origins == ["http://localhost:3000"]
