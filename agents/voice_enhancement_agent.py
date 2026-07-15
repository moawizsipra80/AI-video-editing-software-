"""
Agent 4: Voice Enhancement Agent
Applies FFmpeg audio filters to normalize loudness and reduce background noise.
Uses denoising, speech-band cleanup, dynamic leveling, and EBU R128 normalization.
"""
import logging
import subprocess
import shutil

logger = logging.getLogger("VoiceEnhancementAgent")


class VoiceEnhancementAgent:
    """
    Enhances voice-over audio using:
    - afftdn: Reduce steady broadband background noise
    - highpass/lowpass: Keep the useful speech band
    - dynaudnorm: Level quiet and loud passages over time
    - loudnorm: Enforce final -16 LUFS program loudness
    """
    name = "Voice Enhancement"

    def run(self, job_id: str, input_path: str, output_path: str, db) -> dict:
        db.upsert_agent_step(job_id, self.name, "RUNNING", 20,
                             "Removing background noise and leveling speech volume...")
        logger.info("[VoiceAgent] Running denoise + speech leveling + loudness normalization...")

        try:
            cmd = [
                "ffmpeg", "-y", "-i", input_path,
                "-af", (
                    "highpass=f=80,lowpass=f=12000,"
                    "afftdn=nr=14:nf=-28:tn=1,"
                    "dynaudnorm=f=250:g=15:p=0.90:m=8,"
                    "loudnorm=I=-16:TP=-1.5:LRA=7,alimiter=limit=0.92"
                ),
                "-c:v", "copy",
                output_path
            ]
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode != 0:
                raise RuntimeError(result.stderr[-400:])

            db.upsert_agent_step(job_id, self.name, "DONE", 100,
                                 "Voice enhanced: background noise reduced and speech leveled to -16 LUFS.")
            return {"output_path": output_path, "skipped": False}

        except Exception as e:
            logger.warning(f"[VoiceAgent] Enhancement failed or skipped, passing through: {e}")
            shutil.copy2(input_path, output_path)
            msg = "Voice enhancement skipped (FFmpeg missing)." if "ffmpeg" in str(e).lower() or isinstance(e, FileNotFoundError) else f"Voice enhancement failed: {e}"
            db.upsert_agent_step(job_id, self.name, "SKIPPED", 100, msg)
            return {"output_path": output_path, "skipped": True}
