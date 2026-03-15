import pyttsx3
import subprocess
import platform
import os


class RubyTTS:
    """Text-to-Speech module powered by local pyttsx3 engine."""

    def __init__(
        self,
        language: str = "en-IN",
        speaking_rate: float | None = None,
    ):
        self.language_config = {
            "en-IN": {"speaking_rate": 160},
            "ml-IN": {"speaking_rate": 155},
            "ta-IN": {"speaking_rate": 155},
        }

        self.language_code = language if language in self.language_config else "en-IN"
        self.engine = None
        self.voice_id = None
        preferred_backend = os.getenv("RUBY_TTS_BACKEND", "").strip().lower()
        if preferred_backend in {"powershell", "pyttsx3"}:
            self.backend = preferred_backend
        else:
            # Windows default set to System.Speech for stability in threaded apps.
            self.backend = "powershell" if platform.system().lower() == "windows" else "pyttsx3"

        if self.backend == "pyttsx3":
            self.engine = pyttsx3.init()
            # Default to max volume for clearer playback.
            self.engine.setProperty("volume", 1.0)

        if speaking_rate is not None:
            self.speaking_rate = speaking_rate
        else:
            self.speaking_rate = self.language_config[self.language_code]["speaking_rate"]

        if self.backend == "pyttsx3":
            self.engine.setProperty("rate", int(self.speaking_rate))
            self._apply_voice_for_language(self.language_code)

        print(f"TTS backend: {self.backend}")

    def _normalize_for_speech(self, text: str) -> str:
        """Expand common abbreviations to improve pronunciation quality."""
        normalized = text
        replacements = {
            " dr ": " doctor ",
            " ms ": " miss ",
            " mr ": " mister ",
            " prof ": " professor ",
            " dept ": " department ",
        }
        padded = f" {normalized} "
        lower_padded = padded.lower()
        for old, new in replacements.items():
            lower_padded = lower_padded.replace(old, new)
        return " ".join(lower_padded.split())

    def _new_engine(self):
        """Create and configure a fresh pyttsx3 engine instance."""
        engine = pyttsx3.init()
        engine.setProperty("volume", 1.0)
        engine.setProperty("rate", int(self.speaking_rate))
        return engine

    def _sanitize_for_tts(self, text: str) -> str:
        """Strip tool markup that should not be spoken aloud."""
        if not isinstance(text, str):
            return ""

        cleaned = text
        # Remove inline tool-call payloads seen in model output.
        while "<function=" in cleaned and "</function>" in cleaned:
            start = cleaned.find("<function=")
            end = cleaned.find("</function>", start)
            if end == -1:
                break
            cleaned = cleaned[:start] + cleaned[end + len("</function>"):]

        cleaned = " ".join(cleaned.split())
        return cleaned.strip()

    def _speak_with_windows_fallback(self, text: str) -> bool:
        """Use Windows System.Speech as a last-resort TTS fallback."""
        if platform.system().lower() != "windows":
            return False

        language_prefix = (self.language_code.split("-")[0] if self.language_code else "en").lower()
        escaped = text.replace("'", "''")
        ps_script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$voices=$s.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo }; "
            f"$pref=$voices | Where-Object {{ $_.Gender -eq 'Female' -and $_.Culture.Name -like '{language_prefix}*' }} | Select-Object -First 1; "
            "if(-not $pref){ $pref=$voices | Where-Object { $_.Gender -eq 'Female' } | Select-Object -First 1 }; "
            "if($pref){ $s.SelectVoice($pref.Name) }; "
            "$s.Rate=-1; "
            f"$s.Speak('{escaped}')"
        )

        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_script],
                check=True,
                capture_output=True,
                text=True,
                timeout=30,
            )
            return True
        except Exception as e:
            print(f"Windows TTS fallback failed: {e}")
            return False

    def _apply_voice_for_language(self, language_code: str):
        """Try to map a pyttsx3 voice to the requested language; fallback gracefully."""
        if self.engine is None:
            return

        target = language_code.split("-")[0].lower()

        try:
            voices = self.engine.getProperty("voices") or []
        except Exception:
            voices = []

        selected_voice_id = None
        for voice in voices:
            # languages can be bytes or strings depending on driver/backend.
            languages = getattr(voice, "languages", []) or []
            language_tokens: list[str] = []
            for lang in languages:
                if isinstance(lang, bytes):
                    language_tokens.append(lang.decode(errors="ignore").lower())
                else:
                    language_tokens.append(str(lang).lower())

            voice_text = " ".join(language_tokens) + " " + getattr(voice, "name", "").lower()
            if target in voice_text:
                selected_voice_id = getattr(voice, "id", None)
                break

        if selected_voice_id:
            self.engine.setProperty("voice", selected_voice_id)
            self.voice_id = selected_voice_id
        else:
            # Keep current default voice if no matching localized voice exists.
            self.voice_id = self.engine.getProperty("voice")

    def update_language(self, language: str, speaking_rate: float | None = None):
        """Switch TTS language dynamically (best effort with installed system voices)."""
        if language not in self.language_config:
            print(f"Language {language} not supported. Using default language: en-IN")
            language = "en-IN"

        self.language_code = language

        if speaking_rate is not None:
            self.speaking_rate = speaking_rate
        else:
            self.speaking_rate = self.language_config[language]["speaking_rate"]

        if self.engine is not None:
            self.engine.setProperty("rate", int(self.speaking_rate))
            self._apply_voice_for_language(language)

    def update_speaking_rate(self, speaking_rate):
        """Adjust the speech rate without changing language."""
        self.speaking_rate = speaking_rate
        if self.engine is not None:
            self.engine.setProperty("rate", int(speaking_rate))

    def get_current_language(self):
        """Return the currently active BCP-47 language code."""
        return self.language_code

    def get_supported_languages(self):
        """Return supported language IDs used by Ruby tools."""
        return list(self.language_config.keys())

    def text_to_speech(self, text):
        """Convert text to speech and play it with pyttsx3."""
        if not text or not isinstance(text, str) or not text.strip():
            print("No valid text provided for synthesis.")
            return None

        speak_text = self._sanitize_for_tts(text)
        if not speak_text:
            print("No valid text to speak after sanitization.")
            return None
        speak_text = self._normalize_for_speech(speak_text)

        if self.backend == "powershell":
            if self._speak_with_windows_fallback(speak_text):
                return None
            print("PowerShell TTS backend failed. Falling back to pyttsx3.")
            if self.engine is None:
                self.engine = self._new_engine()
                self._apply_voice_for_language(self.language_code)

        try:
            self.engine.say(speak_text)
            self.engine.runAndWait()
        except RuntimeError as e:
            print(f"TTS runtime error: {e}. Retrying with fresh engine.")
            try:
                self.engine.stop()
            except Exception:
                pass
            self.engine = self._new_engine()
            self._apply_voice_for_language(self.language_code)
            self.engine.say(speak_text)
            self.engine.runAndWait()
        except Exception as e:
            print(f"Critical error in text_to_speech: {e}. Retrying with fresh engine.")
            try:
                self.engine.stop()
            except Exception:
                pass
            try:
                self.engine = self._new_engine()
                self._apply_voice_for_language(self.language_code)
                self.engine.say(speak_text)
                self.engine.runAndWait()
            except Exception as retry_error:
                print(f"TTS retry failed: {retry_error}")
                if not self._speak_with_windows_fallback(speak_text):
                    print("No available TTS backend could play audio.")

    def stop(self):
        """Immediately stop any currently playing speech."""
        try:
            if self.engine is not None:
                self.engine.stop()
        except Exception:
            pass
