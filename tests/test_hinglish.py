from types import SimpleNamespace
from audio.hinglish import romanize_hindi
from audio import transcriber


def test_hinglish_preserves_english_and_numbers():
    assert romanize_hindi("मुझे SQL समझना है।") == "mujhe SQL samajhna hai."
    assert romanize_hindi("Explain BigQuery and Python 3.12") == "Explain BigQuery and Python 3.12"
    assert romanize_hindi("आपको डेटा पाइपलाइन कैसे बनानी है?") == "aapko data pipeline kaise banani hai?"
    assert romanize_hindi("१२३") == "123"


def test_transcription_does_not_force_english(tmp_path, monkeypatch):
    recording = tmp_path / "voice.wav"
    recording.touch()
    def transcribe(path, **options):
        assert options["language"] is None
        assert options["task"] == "transcribe"
        assert options["multilingual"] is True
        return [SimpleNamespace(text="मुझे GCP चाहिए।")], SimpleNamespace(language="hi", duration=1)
    monkeypatch.setattr(transcriber, "_get_model", lambda: SimpleNamespace(transcribe=transcribe))
    assert transcriber.transcribe_local(recording) == "mujhe GCP chahiye."
