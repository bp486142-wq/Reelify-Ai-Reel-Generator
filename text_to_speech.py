"""
Reelify — text_to_speech.py
Converts text to speech using ElevenLabs SDK.
"""
import os
from elevenlabs import VoiceSettings
from elevenlabs.client import ElevenLabs
from config import ELEVENLABS_API_KEY

client = ElevenLabs(api_key=ELEVENLABS_API_KEY)

UPLOAD_DIR = "user_uploads"


LANGUAGE_FALLBACKS = {
    "mr": "hi",  # ElevenLabs multilingual model has no direct Marathi support; use Hindi fallback.
}


def text_to_speech_file(text: str, folder: str, voice_id: str = "pNInz6obpgDQGcFmaJgB", language: str = "en") -> str | None:
    """
    Convert text to speech and save to user_uploads/<folder>/audio.mp3.
    Supports multiple script languages such as English, Hindi, and Marathi.
    Returns the save path, or None on failure.
    """
    if not text or not text.strip():
        return None

    requested_language = language
    model_id = "eleven_multilingual_v2"

    language_code = LANGUAGE_FALLBACKS.get(language, language)
    if language_code != requested_language:
        print(f"[TTS] ⚠️ Using fallback language_code '{language_code}' for requested language '{requested_language}'")

    try:
        response = client.text_to_speech.convert(
            voice_id=voice_id,
            output_format="mp3_22050_32",
            text=text,
            model_id=model_id,
            language_code=language_code,
            voice_settings=VoiceSettings(
                stability=0.4,
                similarity_boost=0.85,
                style=0.0,
                use_speaker_boost=True,
                speed=1.0,
            ),
        )

        save_dir = os.path.join(UPLOAD_DIR, folder)
        os.makedirs(save_dir, exist_ok=True)
        save_path = os.path.join(save_dir, "audio.mp3")

        with open(save_path, "wb") as f:
            for chunk in response:
                if chunk:
                    f.write(chunk)

        print(f"[TTS] ✅ Audio saved: {save_path}")
        return save_path

    except Exception as e:
        print(f"[TTS] ❌ Error: {e}")
        return None
