"""Voice interface module for RubyBot.

Provides:
- listen_to_user(): microphone -> text via Google Speech Recognition
- speak(text): text -> speech via pyttsx3

This module is designed to be easy to import into existing projects and
safe to run on Windows with graceful error handling.
"""

from __future__ import annotations

import speech_recognition as sr
import pyttsx3


class VoiceInterfaceConfigError(RuntimeError):
    """Raised when local voice dependencies or microphone configuration are invalid."""


# Initialize a shared recognizer and TTS engine once for reuse.
recognizer = sr.Recognizer()
_tts_engine = pyttsx3.init()


# Optional TTS tuning for clearer speech on many Windows setups.
_tts_engine.setProperty("rate", 175)
_tts_engine.setProperty("volume", 1.0)


def listen_to_user(timeout: int = 5, phrase_time_limit: int = 10) -> str:
    """Listen to microphone audio and return recognized text.

    Args:
        timeout: Seconds to wait for speech before timing out.
        phrase_time_limit: Max seconds to capture once speech starts.

    Returns:
        Recognized text, or an empty string if recognition fails.
    """
    try:
        with sr.Microphone() as source:
            # Reduce noise impact for better recognition quality.
            recognizer.adjust_for_ambient_noise(source, duration=0.8)
            audio = recognizer.listen(
                source,
                timeout=timeout,
                phrase_time_limit=phrase_time_limit,
            )

        # Uses Google Web Speech API via SpeechRecognition.
        text = recognizer.recognize_google(audio)
        return text.strip()

    except sr.WaitTimeoutError:
        print("No speech detected within timeout window.")
    except AttributeError as exc:
        # SpeechRecognition raises AttributeError when PyAudio backend is missing.
        if "Could not find PyAudio" in str(exc):
            raise VoiceInterfaceConfigError(
                "PyAudio is not installed in the active environment. "
                "Run: python -m pip install pyaudio"
            ) from exc
        print(f"Microphone attribute error: {exc}")
    except sr.UnknownValueError:
        print("Could not understand the audio.")
    except sr.RequestError as exc:
        print(f"Speech recognition service error: {exc}")
    except OSError as exc:
        # Common when microphone device is missing/busy/misconfigured.
        print(f"Microphone error: {exc}")
    except Exception as exc:
        print(f"Unexpected listen error: {exc}")

    return ""


def speak(text: str) -> None:
    """Speak text aloud using pyttsx3.

    Args:
        text: Text to synthesize.
    """
    if not isinstance(text, str) or not text.strip():
        return

    try:
        _tts_engine.say(text)
        _tts_engine.runAndWait()
    except RuntimeError as exc:
        # pyttsx3 can raise runtime issues if the driver/event loop is interrupted.
        print(f"TTS runtime error: {exc}")
    except Exception as exc:
        print(f"Unexpected TTS error: {exc}")


def run_voice_loop() -> None:
    """Simple demo loop for local testing and easy integration."""
    print("RubyBot voice interface started. Press Ctrl+C to stop.")

    try:
        while True:
            print("Listening...")
            try:
                user_text = listen_to_user()
            except VoiceInterfaceConfigError as exc:
                print(f"Voice configuration error: {exc}")
                print("Stopping voice loop. Fix configuration and run again.")
                break

            if not user_text:
                # Recognition failed or no speech; continue without crashing.
                continue

            print(f"You said: {user_text}")
            speak(f"You said: {user_text}")

    except KeyboardInterrupt:
        print("\nVoice loop stopped by user.")


if __name__ == "__main__":
    run_voice_loop()
