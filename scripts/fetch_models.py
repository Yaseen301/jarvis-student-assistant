"""Download the voice models from their upstream projects."""

import hashlib
from pathlib import Path
import shutil
from urllib.request import Request, urlopen

import truststore

TARGET = Path(__file__).resolve().parents[1] / ".runtime" / "models" / "voice"
WAKE = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1"
PIPER = (
    "https://huggingface.co/rhasspy/piper-voices/resolve/5512791644e2148e4be301d4c7fc2a4bf51a5057"
    "/en/en_GB/alan/medium"
)
FILES = {
    "embedding_model.onnx": (WAKE, "70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f"),
    "melspectrogram.onnx": (WAKE, "ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f"),
    "hey_jarvis_v0.1.onnx": (WAKE, "94a13cfe60075b132f6a472e7e462e8123ee70861bc3fb58434a73712ee0d2cb"),
    "silero_vad.onnx": (WAKE, "a35ebf52fd3ce5f1469b2a36158dba761bc47b973ea3382b3186ca15b1f5af28"),
    "en_GB-alan-medium.onnx": (PIPER, "0a309668932205e762801f1efc2736cd4b0120329622adf62be09e56339d3330"),
    "en_GB-alan-medium.onnx.json": (PIPER, "c0f0d124e5895c00e7c03b35dcc8287f319a6998a365b182deb5c8e752ee8c1e"),
}


def checksum(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def main():
    # Use Windows certificate validation for both urllib and Hugging Face downloads.
    truststore.inject_into_ssl()
    from faster_whisper.utils import download_model

    TARGET.mkdir(parents=True, exist_ok=True)
    for name, (base, expected) in FILES.items():
        target = TARGET / name
        if target.is_file() and checksum(target) == expected:
            continue
        print(f"Downloading {name}", flush=True)
        partial = target.with_suffix(target.suffix + ".part")
        try:
            request = Request(f"{base}/{name}", headers={"User-Agent": "JarvisStudentAssistant"})
            with urlopen(request, timeout=90) as response, partial.open("wb") as output:
                shutil.copyfileobj(response, output)
            if checksum(partial) != expected:
                raise RuntimeError(f"Checksum failed for {name}.")
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)

    print("Preparing the Faster Whisper base model.", flush=True)
    download_model(
        "base",
        output_dir=str(TARGET / "whisper-base"),
        revision="ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66",
    )


if __name__ == "__main__":
    main()
