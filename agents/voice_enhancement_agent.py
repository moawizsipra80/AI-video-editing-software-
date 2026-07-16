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

    def run(self, job_id: str, input_path: str, output_path: str, db, volume: float = 1.0) -> dict:
        db.upsert_agent_step(job_id, self.name, "RUNNING", 20,
                             "Removing background noise and leveling speech volume...")
        # Preserve the user's chosen loudness after leveling. The range keeps
        # quiet settings audible and maximum settings safely below clipping.
        safe_volume = max(0.25, min(2.0, float(volume)))
        target_lufs = -22.0 + ((safe_volume - 0.25) / 1.75) * 10.0
        logger.info(
            "[VoiceAgent] Running denoise + consistent speech leveling at %.1f LUFS...",
            target_lufs,
        )

        try:
            cmd = [
                "ffmpeg", "-y", "-i", input_path,
                "-af", (
                    "highpass=f=80,lowpass=f=12000,"
                    "afftdn=nr=14:nf=-28:tn=1,"
                    # Compression and speech normalization reduce phrase-to-
                    # phrase jumps before the final integrated loudness pass.
                    "acompressor=threshold=0.08:ratio=3:attack=15:release=250:makeup=1.8,"
                    "speechnorm=e=6.25:r=0.00001:l=1,"
                    f"loudnorm=I={target_lufs:.1f}:TP=-1.0:LRA=3,alimiter=limit=0.95"
                ),
                "-c:v", "copy",
                output_path
            ]
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode != 0:
                raise RuntimeError(result.stderr[-400:])

            db.upsert_agent_step(job_id, self.name, "DONE", 100,
                                 f"Voice enhanced and held consistently at {target_lufs:.1f} LUFS.")
            return {"output_path": output_path, "skipped": False}

        except Exception as e:
            logger.warning(f"[VoiceAgent] Enhancement failed or skipped, passing through: {e}")
            shutil.copy2(input_path, output_path)
            msg = "Voice enhancement skipped (FFmpeg missing)." if "ffmpeg" in str(e).lower() or isinstance(e, FileNotFoundError) else f"Voice enhancement failed: {e}"
            db.upsert_agent_step(job_id, self.name, "SKIPPED", 100, msg)
            return {"output_path": output_path, "skipped": True}
