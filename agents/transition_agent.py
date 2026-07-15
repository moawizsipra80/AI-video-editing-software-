"""
Agent 8: Transition & Fade Agent
Applies cinematic fade-in at the start and fade-out at the end of the video track
to ensure smooth visual cut boundaries.
"""
import logging
import subprocess
import shutil

logger = logging.getLogger("TransitionAgent")


class TransitionAgent:
    """
    Applies fade-in at the video start and fade-out at the video end.
    Calculates duration automatically to position the fade-out.
    """
    name = "Visual Transitions"

    def run(self, job_id: str, input_path: str, output_path: str, duration: float, db,
            fade_duration: float = 0.5) -> dict:
        db.upsert_agent_step(job_id, self.name, "RUNNING", 10,
                             "Applying visual fade-in and fade-out transitions...")
        logger.info(f"[TransitionAgent] Setting up fade effects (duration: {duration}s)")

        if duration <= 1.0:
            logger.warning("[TransitionAgent] Video too short. Skipping transitions.")
            shutil.copy2(input_path, output_path)
            db.upsert_agent_step(job_id, self.name, "SKIPPED", 100,
                                 "Video too short to apply transitions.")
            return {"output_path": output_path, "skipped": True}

        try:
            # Calculate start frame/timestamp of fade-out
            fade_out_start = max(0.0, duration - fade_duration)
            
            # visual fade filter chain
            vf = f"fade=t=in:st=0:d={fade_duration},fade=t=out:st={fade_out_start}:d={fade_duration}"
            cmd = [
                "ffmpeg", "-y", "-i", input_path,
                # Visual transitions must not change narration loudness.
                "-vf", vf,
                "-c:v", "libx264", "-c:a", "copy",
                output_path
            ]
            
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode != 0:
                raise RuntimeError(result.stderr[-400:])

            db.upsert_agent_step(job_id, self.name, "DONE", 100,
                                 f"Applied {fade_duration}s visual fade-in/fade-out without changing voice volume.")
            return {"output_path": output_path, "skipped": False}

        except Exception as e:
            logger.warning(f"[TransitionAgent] Failed or skipped: {e}")
            shutil.copy2(input_path, output_path)
            msg = "Transitions skipped (FFmpeg missing)." if "ffmpeg" in str(e).lower() or isinstance(e, FileNotFoundError) else f"Transitions failed: {e}"
            db.upsert_agent_step(job_id, self.name, "SKIPPED", 100, msg)
            return {"output_path": output_path, "skipped": True}
