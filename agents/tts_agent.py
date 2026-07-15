"""
Agent 0: Text-to-Speech (TTS) Agent
Generates spoken voiceover audio from a written script.
Supports edge-tts (ultra-high-quality Microsoft Azure voices), gTTS (Google TTS) and falls back offline to pyttsx3.
"""
import os
import logging
import subprocess
import shutil
import asyncio

logger = logging.getLogger("TTSAgent")


class TTSAgent:
    """
    Generates voiceover audio from a script and overlays it onto the video stream.
    """
    name = "Text-to-Speech Voiceover"

    VOICES = {
        "aria": "en-US-AriaNeural", "jenny": "en-US-JennyNeural",
        "michelle": "en-US-MichelleNeural", "ana": "en-US-AnaNeural",
        "guy": "en-US-GuyNeural", "christopher": "en-US-ChristopherNeural",
        "eric": "en-US-EricNeural",
    }

    CLONED_VOICE = "cloned"

    def __init__(self):
        self.last_error = ""
        self.used_fallback_voice = False

    def _generate_cloned_voice(self, script: str, output_audio_path: str) -> bool:
        """Generate speech conditioned on the user's saved voice reference."""
        project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        reference = os.getenv(
            "CLONED_VOICE_REFERENCE",
            os.path.join(project_root, "assets", "voices", "user_voice_reference.wav"),
        )
        python_exe = os.getenv(
            "POCKET_TTS_PYTHON",
            os.path.join(project_root, ".voice-venv", "Scripts", "python.exe"),
        )
        if not os.path.isfile(reference):
            self.last_error = "Cloned voice reference recording is missing."
            logger.error("[TTSAgent] Cloned voice reference is missing: %s", reference)
            return False
        if not os.path.isfile(python_exe):
            self.last_error = "Pocket TTS is not installed."
            logger.error("[TTSAgent] Pocket TTS environment is missing: %s", python_exe)
            return False

        cmd = [
            python_exe, "-m", "pocket_tts", "generate",
            "--text", script,
            "--voice", reference,
            "--output-path", output_audio_path,
            "--device", os.getenv("POCKET_TTS_DEVICE", "cpu"),
            "--quiet",
        ]
        try:
            result = subprocess.run(
                cmd, cwd=project_root, capture_output=True, text=True,
                timeout=int(os.getenv("POCKET_TTS_TIMEOUT_SECONDS", "900")),
            )
            if result.returncode != 0:
                if "accept the terms" in result.stderr.lower() or "voice_cloning_unsupported" in result.stderr.lower():
                    self.last_error = (
                        "Voice cloning needs Hugging Face access to kyutai/pocket-tts; "
                        "accept the model terms and log in on this machine."
                    )
                else:
                    self.last_error = "Pocket TTS voice cloning failed."
                logger.error("[TTSAgent] Pocket TTS failed: %s", result.stderr[-1000:])
                return False
            return os.path.isfile(output_audio_path) and os.path.getsize(output_audio_path) > 0
        except (OSError, subprocess.TimeoutExpired) as exc:
            self.last_error = f"Pocket TTS could not run: {exc}"
            logger.error("[TTSAgent] Pocket TTS could not run: %s", exc)
            return False

    def generate_audio(self, script: str, output_audio_path: str,
                       voice: str = "aria", speed: float = 1.0,
                       volume: float = 1.0) -> bool:
        """
        Synthesizes the written script into an audio file (e.g. MP3).
        """
        success = False
        self.last_error = ""
        self.used_fallback_voice = False

        # A local, consented reference recording is used only when explicitly selected.
        if voice == self.CLONED_VOICE:
            logger.info("[TTSAgent] Synthesizing with the user's cloned voice...")
            if self._generate_cloned_voice(script, output_audio_path):
                return True
            logger.warning("[TTSAgent] Clone unavailable; using Christopher so narration is not lost.")
            self.used_fallback_voice = True
            voice = "christopher"
        
        # Method A: Try high-quality Microsoft Edge TTS (Azure Neural voices)
        try:
            logger.info("[TTSAgent] Attempting synthesis with edge-tts...")
            import edge_tts
            
            async def generate_edge_tts():
                voice_name = self.VOICES.get(voice, self.VOICES["aria"])
                rate_pct = max(-50, min(100, round((speed - 1.0) * 100)))
                volume_pct = max(-90, min(100, round((volume - 1.0) * 100)))
                communicate = edge_tts.Communicate(
                    script, voice_name,
                    rate=f"{rate_pct:+d}%", volume=f"{volume_pct:+d}%",
                )
                await communicate.save(output_audio_path)
                
            asyncio.run(generate_edge_tts())
            if os.path.exists(output_audio_path) and os.path.getsize(output_audio_path) > 0:
                success = True
                logger.info("[TTSAgent] Synthesized successfully using edge-tts.")
        except Exception as e:
            logger.warning(f"[TTSAgent] edge-tts failed: {e}")

        # Method B: Fall back to Google TTS
        if not success:
            try:
                logger.info("[TTSAgent] Attempting synthesis with gTTS...")
                from gtts import gTTS
                tts = gTTS(text=script, lang="en", slow=False)
                tts.save(output_audio_path)
                success = True
                logger.info("[TTSAgent] Synthesized using gTTS.")
            except Exception as e:
                logger.warning(f"[TTSAgent] gTTS failed: {e}")

        # Method C: Offline pyttsx3 fallback
        if not success:
            try:
                logger.info("[TTSAgent] Attempting synthesis with pyttsx3...")
                import pyttsx3
                engine = pyttsx3.init()
                engine.setProperty('rate', 150)
                
                # Try to set English voice
                voices = engine.getProperty('voices')
                selected_voice = None
                for voice in voices:
                    if "zira" in voice.name.lower() or "female" in voice.name.lower():
                        selected_voice = voice.id
                        break
                if not selected_voice:
                    for voice in voices:
                        if "en" in voice.id.lower() or "english" in voice.name.lower():
                            selected_voice = voice.id
                            break
                if selected_voice:
                    engine.setProperty('voice', selected_voice)
                    logger.info(f"[TTSAgent] Selecting pyttsx3 voice: {selected_voice}")
                
                engine.save_to_file(script, output_audio_path)
                engine.runAndWait()
                # Wait briefly for file to write completely
                import time
                time.sleep(1)
                if os.path.exists(output_audio_path) and os.path.getsize(output_audio_path) > 0:
                    success = True
                    logger.info("[TTSAgent] Synthesized using offline pyttsx3.")
            except Exception as ex:
                logger.error(f"[TTSAgent] pyttsx3 fallback failed: {ex}")

        return success

    def run(self, job_id: str, input_path: str, output_path: str, script: str, db) -> dict:
        """
        Legacy runner method that generates audio and overlays it onto the input video.
        """
        db.upsert_agent_step(job_id, self.name, "RUNNING", 10,
                             "Synthesizing voiceover from script...")
        
        temp_audio = input_path.replace(".mp4", "_tts.mp3")
        success = self.generate_audio(script, temp_audio)

        if not success:
            logger.error("[TTSAgent] All TTS engines failed. Copying input without voiceover.")
            db.upsert_agent_step(job_id, self.name, "SKIPPED", 100,
                                 "TTS synthesis failed. Proceeding with original audio.")
            shutil.copy2(input_path, output_path)
            return {"output_path": output_path, "skipped": True}

        db.upsert_agent_step(job_id, self.name, "RUNNING", 60,
                             "Merging generated voiceover with video frames...")
        try:
            cmd = [
                "ffmpeg", "-y",
                "-stream_loop", "-1", "-i", input_path,
                "-i", temp_audio,
                "-map", "0:v", "-map", "1:a",
                "-c:v", "libx264", "-c:a", "aac", "-shortest",
                output_path
            ]
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode != 0:
                raise RuntimeError(result.stderr[-300:])

            db.upsert_agent_step(job_id, self.name, "DONE", 100,
                                 "Voiceover generated and successfully merged with video track.")
            return {"output_path": output_path, "skipped": False}

        except Exception as e:
            logger.warning(f"[TTSAgent] Failed to merge audio or skipped: {e}")
            shutil.copy2(input_path, output_path)
            msg = "Voiceover merge skipped (FFmpeg missing)." if "ffmpeg" in str(e).lower() or isinstance(e, FileNotFoundError) else f"Failed to merge voiceover: {e}"
            db.upsert_agent_step(job_id, self.name, "SKIPPED", 100, msg)
            return {"output_path": output_path, "skipped": True}
        finally:
            if os.path.exists(temp_audio):
                try:
                    os.remove(temp_audio)
                except Exception:
                    pass
