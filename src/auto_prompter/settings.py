from dataclasses import dataclass


@dataclass
class Settings:
    model: str = "mlx-community/whisper-small.en-mlx-4bit"
    language: str = "en"
    threshold: int = 75
    vad_aggressiveness: int = 2
    silence_ms_to_chunk: int = 500
    interim_chunk_ms: int = 2000
    buffer_window_sec: int = 30
    sample_rate: int = 16000
    frame_ms: int = 30
    beam_size: int = 1
    temperature: float = 0.0
