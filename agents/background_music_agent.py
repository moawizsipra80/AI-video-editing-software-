"""
Agent 5: Background Music Agent
Mixes a royalty-free background track into the video at a low volume
so it doesn't overpower the voice-over.
"""
import logging
import subprocess
import shutil
import os
import glob
import random

logger = logging.getLogger("BackgroundMusicAgent")

MUSIC_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "music")


class BackgroundMusicAgent:
    """
    Picks a random CC0 background track from assets/music/ and mixes it
    at -20dB relative to the original audio so voice stays dominant.
    """
    name = "Background Music"

    def run(self, job_id: str, input_path: str, output_path: str, db) -> dict:
        db.upsert_agent_step(job_id, self.name, "RUNNING", 10,
                             "Selecting background music track...")
        logger.info("[MusicAgent] Looking for background music tracks...")

        music_files = glob.glob(os.path.join(MUSIC_DIR, "*.mp3")) + \
                      glob.glob(os.path.join(MUSIC_DIR, "*.wav")) + \
                      glob.glob(os.path.join(MUSIC_DIR, "*.ogg"))

        if not music_files:
            logger.warning("[MusicAgent] No music files found in assets/music/. Skipping.")
            db.upsert_agent_step(job_id, self.name, "SKIPPED", 100,
                                 "No music files in assets/music/. Add .mp3/.wav files to enable.")
            shutil.copy2(input_path, output_path)
            return {"output_path": output_path, "skipped": True}

        music_track = random.choice(music_files)
        track_name = os.path.basename(music_track)
        logger.info(f"[MusicAgent] Selected track: {track_name}")
        db.upsert_agent_step(job_id, self.name, "RUNNING", 40,
                             f"Mixing '{track_name}' at -20dB into audio...")

        try:
            # Loop the short bundled track for the full video, keep it clearly
            # audible under speech, then protect the output from clipping.
            cmd = [
                "ffmpeg", "-y",
                "-i", input_path,
                "-stream_loop", "-1", "-i", music_track,
                "-filter_complex",
                "[0:a]volume=1.0[voice];[1:a]volume=0.20[music];"
                "[voice][music]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.92[aout]",
                "-map", "0:v", "-map", "[aout]",
                "-c:v", "copy", "-c:a", "aac", "-shortest",
                output_path
            ]
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode != 0:
                raise RuntimeError(result.stderr[-400:])

            db.upsert_agent_step(job_id, self.name, "DONE", 100,
                                 f"Background music '{track_name}' looped across the full video and mixed under speech.",
                                 {"track": track_name})
            return {"output_path": output_path, "skipped": False, "track": track_name}

        except Exception as e:
            logger.warning(f"[MusicAgent] Failed or skipped: {e}")
            shutil.copy2(input_path, output_path)
            msg = "Background music skipped (FFmpeg missing)." if "ffmpeg" in str(e).lower() or isinstance(e, FileNotFoundError) else f"Music mix failed: {e}"
            db.upsert_agent_step(job_id, self.name, "SKIPPED", 100, msg)
            return {"output_path": output_path, "skipped": True}
