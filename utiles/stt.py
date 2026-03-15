import speech_recognition as sr
import audioop
import time
import os


class STTConfigurationError(RuntimeError):
    """Raised when local STT dependencies or microphone setup are invalid."""


class RubySTT:
    """Speech-to-Text module powered by SpeechRecognition + PyAudio."""

    def __init__(
        self,
        language_code: str = "en-IN",
        timeout: int = 4,
        phrase_time_limit: int = 10,
        ambient_noise_duration: float = 0.5,
    ):
        self.language_code = language_code
        self.timeout = timeout
        self.phrase_time_limit = phrase_time_limit
        self.ambient_noise_duration = ambient_noise_duration

        self.recognizer = sr.Recognizer()
        # Tuned to keep latency low while avoiding early cut-offs on short pauses.
        self.recognizer.dynamic_energy_threshold = True
        self.recognizer.pause_threshold = 1.0
        self.recognizer.non_speaking_duration = 0.4
        self.recognizer.phrase_threshold = 0.25
        self.recognizer.energy_threshold = 220
        self.recognizer.dynamic_energy_adjustment_damping = 0.15
        self.recognizer.dynamic_energy_ratio = 1.5
        self.recognizer.operation_timeout = 3

        self._supported_languages = ["en-IN", "ta-IN", "ml-IN"]
        self._fallback_order = ["en-IN", "ta-IN", "ml-IN"]
        self._min_audio_seconds = 0.35
        self._min_rms = 70
        self._last_calibration_at = 0.0
        self._calibration_interval = 15.0
        self._consecutive_failures = 0
        self._mic_device_index = self._load_mic_device_index()

    def _load_mic_device_index(self) -> int | None:
        raw = os.getenv("RUBY_MIC_DEVICE", "").strip()
        if not raw:
            return None
        try:
            return int(raw)
        except ValueError:
            print(f"Invalid RUBY_MIC_DEVICE value: {raw}. Using default microphone.")
            return None

    def update_language(self, language_code: str):
        if language_code not in self._supported_languages:
            print(
                f"Language '{language_code}' is not supported for STT. "
                f"Keeping {self.language_code}."
            )
            return
        self.language_code = language_code

    def _audio_duration_seconds(self, audio: sr.AudioData) -> float:
        """Estimate audio duration from raw frame data."""
        frame_data = getattr(audio, "frame_data", b"") or b""
        sample_rate = getattr(audio, "sample_rate", 0) or 0
        sample_width = getattr(audio, "sample_width", 0) or 0
        if sample_rate <= 0 or sample_width <= 0:
            return 0.0
        return len(frame_data) / float(sample_rate * sample_width)

    def _audio_rms(self, audio: sr.AudioData) -> int:
        """Measure raw audio energy to filter low-amplitude noise clips."""
        frame_data = getattr(audio, "frame_data", b"") or b""
        sample_width = getattr(audio, "sample_width", 0) or 0
        if not frame_data or sample_width <= 0:
            return 0

        try:
            return audioop.rms(frame_data, sample_width)
        except Exception:
            return 0

    def _needs_calibration(self) -> bool:
        return (time.monotonic() - self._last_calibration_at) >= self._calibration_interval

    def _calibrate(self, source: sr.AudioSource, duration: float):
        self.recognizer.adjust_for_ambient_noise(source, duration=duration)
        self._last_calibration_at = time.monotonic()

    def _recognize_with_fallback(self, audio: sr.AudioData) -> str | None:
        """Try recognition in en-IN, then ta-IN, then ml-IN."""
        for idx, code in enumerate(self._fallback_order):
            try:
                result = self.recognizer.recognize_google(audio, language=code, show_all=True)
                text = None

                if isinstance(result, dict):
                    alternatives = result.get("alternative", [])
                    if alternatives:
                        # Pick the highest-confidence/first alternative.
                        text = alternatives[0].get("transcript")

                if not text:
                    text = self.recognizer.recognize_google(audio, language=code)

                if idx > 0:
                    print(f"Recognized with fallback language: {code}")
                cleaned = text.strip()
                return cleaned if cleaned else None
            except sr.UnknownValueError:
                continue
            except sr.RequestError as exc:
                print(f"Speech recognition service error: {exc}")
                return None
            except TimeoutError:
                return None
            except Exception as exc:
                print(f"Recognition error: {exc}")
                return None

        print("Could not understand the audio.")
        return None

    def listen(self) -> str | None:
        """Listen via microphone and return recognized text."""
        print("Listening...")

        try:
            with sr.Microphone(device_index=self._mic_device_index) as source:
                # Calibrate periodically instead of every loop to reduce latency jitter.
                if self._needs_calibration():
                    self._calibrate(source, self.ambient_noise_duration)

                audio = self.recognizer.listen(
                    source,
                    timeout=self.timeout,
                    phrase_time_limit=self.phrase_time_limit,
                )

            audio_seconds = self._audio_duration_seconds(audio)
            audio_rms = self._audio_rms(audio)

            if audio_seconds < self._min_audio_seconds:
                print("Ignoring short/noise audio.")
                return None

            if audio_rms < self._min_rms:
                print("Ignoring low-volume/noise audio.")
                return None

            transcript = self._recognize_with_fallback(audio)
            if transcript:
                self._consecutive_failures = 0
                return transcript

            self._consecutive_failures += 1
            # If multiple misses happen, recalibrate once with a slightly longer window.
            if self._consecutive_failures >= 3:
                with sr.Microphone(device_index=self._mic_device_index) as source:
                    self._calibrate(source, 0.8)
                self._consecutive_failures = 0

            return None

        except sr.WaitTimeoutError:
            print("No speech detected within timeout window.")
            return None
        except AttributeError as exc:
            # SpeechRecognition can raise this when PyAudio backend is missing.
            if "Could not find PyAudio" in str(exc):
                raise STTConfigurationError(
                    "PyAudio is not installed in the active environment. "
                    "Install it with: uv pip install pyaudio"
                ) from exc
            raise STTConfigurationError(f"Microphone setup error: {exc}") from exc
        except OSError as exc:
            raise STTConfigurationError(
                f"Microphone device error: {exc}. "
                "Check microphone permissions and active input device."
            ) from exc
        except sr.RequestError as exc:
            print(f"Speech recognition service error: {exc}")
            return None
        except Exception as exc:
            # Keep loop alive for pygame worker thread.
            print(f"Unexpected STT error: {exc}")
            return None
