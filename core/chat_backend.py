import base64
import json
import os
import threading

import pyperclip
from fastllm import Agent, JSONChatStorage, run_bash
from fastllm.tools.math_solver import solve_math

import settings
from core.agents.autopilot import computer_use
from core.prompts import get_melvin_prompt
from core.screenshot import capture_screen_as_bytes
from core.tts import StreamingTTS, speak
from core.window_manager import (
    focus_window,
    get_focused_window,
    launch_app,
    list_windows,
)

try:
    import whisper_cpp_python as whisper_cpp

    WHISPER_AVAILABLE = True
except ImportError:
    WHISPER_AVAILABLE = False


try:
    import pyaudio

    PYAUDIO_AVAILABLE = True
except ImportError:
    PYAUDIO_AVAILABLE = False


def _vad_filter_audio(
    frames, speech_threshold=0.8, silence_frames=40, min_speech_frames=16
):
    """Energy-based VAD filter. Returns (speech_chunks, has_speech)."""
    import struct

    if not frames:
        return [], False

    energies = []
    for frame in frames:
        samples = struct.unpack(f"{len(frame) // 2}h", frame)
        energy = sum(s * s for s in samples[:200]) / min(len(samples), 200)
        energies.append(energy)

    max_energy = max(energies) if energies else 1.0
    threshold = max(max_energy * speech_threshold, 100.0)

    # Find transitions from silence to speech (speech starts)
    speech_starts = []
    in_silence = True
    for i, e in enumerate(energies):
        if e > threshold and in_silence:
            speech_starts.append(i)
            in_silence = False
        elif e <= threshold:
            in_silence = True

    # If no high-energy segments found, try lower threshold
    if not speech_starts:
        alt_threshold = max(max_energy * 0.3, 50.0)
        for i, e in enumerate(energies):
            if e > alt_threshold and in_silence:
                speech_starts.append(i)
                in_silence = False
            elif e <= alt_threshold:
                in_silence = True

    # Extract speech segments from starts
    speech_chunks = []
    for start_idx in speech_starts:
        # Find end of this speech segment (run of silence after speech)
        chunk_end = min(start_idx + len(energies), len(energies))
        for j in range(start_idx + 30, chunk_end):
            if energies[j] <= max(max_energy * 0.15, 30.0):
                silence_count = 0
                for k in range(j, min(j + 40, len(energies))):
                    if energies[k] <= max(max_energy * 0.15, 30.0):
                        silence_count += 1
                    else:
                        break
                if silence_count >= silence_frames // 4:
                    chunk_end = j
                    break

        chunk_subset = frames[start_idx:chunk_end]
        if len(chunk_subset) >= min_speech_frames:
            speech_chunks.extend(chunk_subset)

    has_speech = len(speech_chunks) >= min_speech_frames * 3
    return speech_chunks, has_speech


class ChatBackend:
    def __init__(self):
        self.window = None
        self.whisper_context = None
        self.whisper_model = None
        self.streaming_tts = None
        self.streaming_tts_enabled = False

        # Push-to-listen state
        self.push_to_listen_thread = None
        self.push_to_listen_stop_event = threading.Event()
        self.push_to_listen_audio_chunks = []
        self.is_recording_audio = False
        self.pending_transcription_text = None
        self._pending_result_event = threading.Event()

        json_storage_file = os.path.join(settings.MELVIN_HOME, "chat_history.json")
        chat_storage = JSONChatStorage(json_storage_file)
        self.agent = Agent(
            base_url=settings.OPENAI_BASE_URL,
            model=settings.OPENAI_MODEL,
            api_key=settings.OPENAI_API_KEY,
            store=chat_storage,
            tools=[run_bash, solve_math, computer_use, focus_window],
            mcp_config_path=settings.MCP_PATH,
            system_prompt=get_melvin_prompt(),
        )
        self._load_whisper_model()

    def _load_whisper_model(self):
        """Loads the Whisper model for speech recognition"""
        if not WHISPER_AVAILABLE:
            print("⚠ Warning: whisper-cpp not available. Voice features will not work.")
            return

        if not os.path.exists(settings.WHISPER_MODEL_PATH):
            print(
                "⚠ Warning: Whisper model not found at " + settings.WHISPER_MODEL_PATH
            )
            print("Run 'python main.py' to download the model automatically.")
            return

        try:
            print(f"Loading Whisper model from {settings.WHISPER_MODEL_PATH}...")

            import multiprocessing

            n_threads = multiprocessing.cpu_count()

            self.whisper_model = whisper_cpp.Whisper(
                model_path=settings.WHISPER_MODEL_PATH, strategy=0, n_threads=n_threads
            )
            print("✓ Whisper model loaded successfully")
        except Exception as e:
            print("\n⚠ Error loading Whisper model: " + str(e))
            print("\nVoice features will be disabled.")
            print("\nTo fix this, try:")
            print("  pip install whisper-cpp-python==0.2.0 --no-binary :all:")
            self.whisper_model = None

    def _run_audio_recording_and_transcription(self):
        """Thread target: record audio while running, then transcribe."""
        if not PYAUDIO_AVAILABLE or self.whisper_model is None:
            print("PYAUDIO unavailable or Whisper model not loaded — cannot record.")
            return

        audio = None
        stream = None
        try:
            audio = pyaudio.PyAudio()
            sample_rate = 16000
            channels = 1
            chunk_size = 512

            stream = audio.open(
                format=pyaudio.paInt16,
                channels=channels,
                rate=sample_rate,
                input=True,
                frames_per_buffer=chunk_size,
            )

            self.is_recording_audio = True
            all_frames = []

            while not self.push_to_listen_stop_event.is_set():
                try:
                    data = stream.read(chunk_size, exception_on_overflow=False)
                    all_frames.append(data)
                except Exception:
                    import time

                    time.sleep(0.01)

            self.is_recording_audio = False
            print(f"Push-to-listen: Captured {len(all_frames)} audio frames")

            # Apply energy-based VAD to find speech segments
            speech_chunks, has_speech = _vad_filter_audio(all_frames)

            if not has_speech or len(speech_chunks) < 100:
                print(
                    "Push-to-listen: No significant speech detected (too short or silent)"
                )
                return

            raw_audio = b"".join(speech_chunks)
            self.pending_transcription_text = self.transcribe_audio(raw_audio)
            if self.pending_transcription_text:
                print(
                    f"Push-to-listen: Transcribed in worker: '{self.pending_transcription_text}'"
                )
            self._pending_result_event.set()

        except Exception as e:
            print(f"Audio recording error: {e}")
        finally:
            if stream:
                try:
                    stream.stop_stream()
                    stream.close()
                except Exception:
                    pass
            if audio:
                try:
                    audio.terminate()
                except Exception:
                    pass
            self.is_recording_audio = False

    def on_hotkey_press(self):
        """Called when user starts holding the push-to-listen hotkey."""
        if not PYAUDIO_AVAILABLE:
            print("Push-to-listen: PyAudio not available")
            self.window.evaluate_js(
                'alert("Microfone n\u00e3o dispon\u00edvel. Instale o pyaudio.")'
            )
            return

        if self.whisper_model is None:
            print("Push-to-listen: Whisper model not loaded")
            self.window.evaluate_js('alert("Modelo de voz n\u00e3o carregado.")')
            return

        if self.is_recording_audio or (
            self.push_to_listen_thread and self.push_to_listen_thread.is_alive()
        ):
            print("Push-to-listen: Already recording, ignoring press")
            return

        # Show the listening overlay
        if self.window:
            self.window.evaluate_js("showListeningUI();")

        print("Push-to-listen: Started")
        self.pending_transcription_text = None
        self._pending_result_event.clear()
        self.push_to_listen_stop_event.clear()
        self.push_to_listen_thread = threading.Thread(
            target=self._run_audio_recording_and_transcription, daemon=True
        )
        self.push_to_listen_thread.start()

    def on_hotkey_release(self):
        """Called when user releases the push-to-listen hotkey — triggers processing."""
        if not self.is_recording_audio and not (
            self.push_to_listen_thread and self.push_to_listen_thread.is_alive()
        ):
            # Ensure overlay is hidden even if nothing was recording
            if self.window:
                self.window.evaluate_js("hideListeningOverlay();")
            return

        print("Push-to-listen: Releasing, stopping recording...")
        self.push_to_listen_stop_event.set()

        # Wait for the worker thread to finish (record + transcribe)
        if self.push_to_listen_thread and self.push_to_listen_thread.is_alive():
            self.push_to_listen_thread.join(timeout=10.0)

        # Always hide overlay after recording stops
        if self.window:
            self.window.evaluate_js("hideListeningOverlay();")

        text = self.pending_transcription_text
        if not text or len(text.strip()) < 2:
            print("Push-to-listen: No speech detected or transcription failed")
            return

        self._process_voice_text(text)

    def set_window(self, window):
        self.window = window

    def send_message(self, message_data):
        """Recebe mensagens do frontend e processa com o agente FastLLM"""
        image_bytes = None
        if message_data.get("image"):
            try:
                if "," in message_data["image"]:
                    _, encoded = message_data["image"].split(",", 1)
                else:
                    encoded = message_data["image"]
                image_bytes = base64.b64decode(encoded)
            except Exception as e:
                print(f"Error decoding image: {e}")

        # Check if auto_screenshot is explicitly false, otherwise default to true for backward compatibility
        auto_screenshot = message_data.get("auto_screenshot", True)

        # Check if streaming TTS is enabled
        self.streaming_tts_enabled = message_data.get("streaming_tts", False)

        if image_bytes is None and auto_screenshot:
            screenshot = capture_screen_as_bytes()
            image_bytes = screenshot
            print("usando screenshot")
        elif image_bytes is not None:
            print("usando imagem enviada")
        else:
            print("sem imagem e sem screenshot")

        # Initialize streaming TTS if enabled
        if self.streaming_tts_enabled:
            self.streaming_tts = StreamingTTS()
            print("Streaming TTS enabled")

        # Generate response with streaming
        full_response = ""
        for chunk in self.agent.generate(
            message=message_data["text"], stream=True, image=image_bytes
        ):
            partial_content = chunk.get("partial_content", "")
            if self.window and partial_content:
                content_json = json.dumps(partial_content)
                self.window.evaluate_js(f"appendStreamChunk({content_json});")

                # Add chunk to streaming TTS if enabled
                if self.streaming_tts_enabled and self.streaming_tts:
                    self.streaming_tts.add_chunk(partial_content)
                    full_response += partial_content

        # Finish streaming TTS if enabled
        if self.streaming_tts_enabled and self.streaming_tts:
            self.streaming_tts.finish()
            self.streaming_tts = None

        # Signal completion
        if self.window:
            self.window.evaluate_js(
                "completeStream(); hideListeningOverlay(); stopListeningUI();"
            )

    def get_chat_history(self):
        """Retorna o histórico do chat"""
        messages = self.agent.store.get_all()
        return messages

    def load_chat_history(self):
        """Carrega o histórico do chat para o frontend"""
        return self.get_chat_history()

    def clear_chat_history(self):
        """Limpa o histórico do chat"""
        self.agent.store.del_all_sessions()

    def get_mcp_config(self):
        """Lê e retorna o conteúdo do arquivo de configuração MCP"""
        try:
            with open(settings.MCP_PATH, "r") as f:
                return f.read()
        except Exception as e:
            return str(e)

    def save_mcp_config(self, config_json):
        """Salva o conteúdo no arquivo de configuração MCP após validação"""
        try:
            # Validate JSON
            json.loads(config_json)

            with open(settings.MCP_PATH, "w") as f:
                f.write(config_json)
            return "success"
        except json.JSONDecodeError as e:
            return f"Erro de validação JSON: {e}"
        except Exception as e:
            return f"Erro ao salvar arquivo: {e}"

    def get_api_config(self):
        """Retorna as configurações atuais da API"""
        try:
            api_config_path = os.path.join(settings.MELVIN_HOME, "api.json")

            if os.path.exists(api_config_path):
                with open(api_config_path, "r", encoding="utf-8") as f:
                    config = json.load(f)
                    return json.dumps(
                        {
                            "base_url": config.get(
                                "base_url", settings.OPENAI_BASE_URL or ""
                            ),
                            "api_key": config.get(
                                "api_key", settings.OPENAI_API_KEY or ""
                            ),
                            "model": config.get("model", settings.OPENAI_MODEL or ""),
                        }
                    )

            # Fallback to settings if no api.json exists
            config = {
                "base_url": settings.OPENAI_BASE_URL or "",
                "api_key": settings.OPENAI_API_KEY or "",
                "model": settings.OPENAI_MODEL or "",
            }
            return json.dumps(config)
        except Exception as e:
            return str(e)

    def save_api_config(self, config_json):
        """Salva as configurações da API em MELVIN_HOME/api.json"""
        try:
            config = json.loads(config_json)

            # Validate required fields if provided
            base_url = config.get("base_url", "") or ""
            api_key = config.get("api_key", "") or ""
            model = config.get("model", "") or ""

            # Save to api.json in MELVIN_HOME first
            api_config_path = os.path.join(settings.MELVIN_HOME, "api.json")

            config_data = {"base_url": base_url, "api_key": api_key, "model": model}

            with open(api_config_path, "w", encoding="utf-8") as f:
                json.dump(config_data, f, indent=4, ensure_ascii=False)

            # Reload settings module to pick up new config
            import sys

            if "settings" in sys.modules:
                del sys.modules["settings"]

            # Re-import settings with new config
            import importlib

            import settings as settings_module

            importlib.reload(settings_module)

            # Update self.agent with new settings
            try:
                json_storage_file = os.path.join(
                    settings_module.MELVIN_HOME, "chat_history.json"
                )
                chat_storage = JSONChatStorage(json_storage_file)

                self.agent = Agent(
                    base_url=settings_module.OPENAI_BASE_URL,
                    model=settings_module.OPENAI_MODEL,
                    api_key=settings_module.OPENAI_API_KEY,
                    store=chat_storage,
                    tools=[
                        run_bash,
                        solve_math,
                        computer_use,
                        list_windows,
                        focus_window,
                        launch_app,
                        get_focused_window,
                    ],
                    mcp_config_path=settings_module.MCP_PATH,
                    system_prompt=get_melvin_prompt(),
                )
            except Exception as reload_error:
                print(f"Warning: Could not reload agent: {reload_error}")

            return "success"
        except json.JSONDecodeError as e:
            return f"Erro de validação JSON: {e}"
        except Exception as e:
            return f"Erro ao salvar configurações: {e}"

    def tts_speak(self, text):
        """Reproduz texto usando TTS (Text-to-Speech)"""
        try:
            # Wait for any active streaming TTS to finish
            if self.streaming_tts and self.streaming_tts.is_active():
                import time

                max_wait = 5
                wait_time = 0
                while self.streaming_tts.is_active() and wait_time < max_wait:
                    time.sleep(0.1)
                    wait_time += 0.1

            # Clean text before speaking
            from core.tts import _clean_text_for_tts

            text = _clean_text_for_tts(text)

            speak(text)
            return "success"
        except Exception as e:
            return f"Erro no TTS: {e}"

    def copy_to_clipboard(self, text):
        """Copia um texto para a área de transferência do sistema operativo"""
        try:
            print(text)
            pyperclip.copy(text)
            return True
        except Exception as e:
            print(f"Erro ao copiar para clipboard: {e}")
            return False

    def trigger_voice_assistant(self):
        """Inicia o processo de escuta e resposta em uma thread separada"""
        threading.Thread(target=self._voice_logic, daemon=True).start()

    def transcribe_audio(self, audio_bytes):
        """Transcreve áudio usando o modelo Whisper"""
        if not WHISPER_AVAILABLE or self.whisper_model is None:
            return None

        try:
            result = self.whisper_model.transcribe(audio_bytes)
            return result.text.strip()
        except Exception as e:
            print(f"Erro na transcrição: {e}")
            return None

    def _process_voice_text(self, text):
        """Processa o texto transcrito da voz e envia ao agente"""
        text = text.strip()
        if not text:
            return

        print(f"Push-to-listen: Transcribed: '{text}'")

        if self.window:
            escaped_text = text.replace("'", "\\'")
            stream_id = f"stream-{int(__import__('time').time() * 1000)}"
            self.window.evaluate_js(
                f"addMessage('user', '{escaped_text}'); "
                f"var el = addMessage('agent', '', true); el.id = '{stream_id}'; "
                f"currentStreamId = '{stream_id}'; currentStreamContent = '';"
            )

        try:
            screenshot = capture_screen_as_bytes()
        except Exception:
            screenshot = None

        self.send_message({"text": text, "image": screenshot})
