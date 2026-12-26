from pathlib import Path
import logging
import sys
import threading
from audio.hinglish import romanize_hindi

logger = logging.getLogger(__name__)
_MODEL = None
_MODEL_LOCK = threading.Lock()


def warm_up():
    """Load already downloaded weights while the user is speaking."""
    if _MODEL is not None or _MODEL_LOCK.locked():
        return

    def load_cached():
        try:
            _get_model(local_only=True)
        except Exception:
            # A first-run download still happens only at transcription time.
            logger.debug("No cached speech model available for warm-up")

    threading.Thread(target=load_cached, name="SpeechWarmup", daemon=True).start()


def _get_model(local_only=False):
    with _MODEL_LOCK:
        return _load_model(local_only)


def _load_model(local_only):
    global _MODEL
    if _MODEL is None:
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError(
                "Local transcription dependencies are missing. Run "
                "'python -m pip install -r requirements-audio-windows.txt'."
            ) from exc

        # The model downloads on first use and is cached by Hugging Face.
        # CPU int8 is the baseline for broad compatibility with Windows PCs.
        logger.info("Loading local faster-whisper base model (first run may download it)")
        options = {"local_files_only": local_only}
        if (getattr(sys, "frozen", False) or getattr(sys, "assistant_portable", False)):
            cache = Path(sys.executable).resolve().parent / "models"
            cache.mkdir(parents=True, exist_ok=True)
            options["download_root"] = str(cache)
        _MODEL = WhisperModel("base", device="cpu", compute_type="int8", **options)
    return _MODEL


def transcribe_local(audio_path):
    path = Path(audio_path)
    if not path.exists():
        raise FileNotFoundError(f"Audio file not found: {path}")

    model = _get_model()
    segments, info = model.transcribe(
        str(path),
        language=None,
        task="transcribe",
        multilingual=True,
        vad_filter=True,
        beam_size=5,
    )
    text = " ".join(
        segment.text.strip() for segment in segments if segment.text.strip()
    )
    logger.info(
        "Transcription finished: language=%s, duration=%.1fs",
        getattr(info, "language", "unknown"),
        getattr(info, "duration", 0.0) or 0.0,
    )
    return romanize_hindi(text.strip())
