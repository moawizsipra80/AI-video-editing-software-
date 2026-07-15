"""
Agent 6: Sound Effects Agent
Detects scene cuts using FFmpeg scene detection and overlays
royalty-free transition sound effects at cut points.
Returns a list of SFX events so the frontend can allow removal.
"""
import logging
import subprocess
import shutil
import os
import glob
import json
import random
import re

logger = logging.getLogger("SFXAgent")

SFX_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "sfx")


class SoundEffectsAgent:
    """
    Analyzes scene transitions in the video and overlays suitable SFX at each cut.
    The SFX events are stored in the agent output so the user can remove individual effects.
    """
    name = "Sound Effects"

    def run(self, job_id: str, input_path: str, output_path: str, db,
            max_sfx: int = 5, fallback_times: list[float] | None = None) -> dict:
        db.upsert_agent_step(job_id, self.name, "RUNNING", 10,
                             "Detecting scene cuts for SFX placement...")
        logger.info("[SFXAgent] Running scene detection...")

        sfx_files = glob.glob(os.path.join(SFX_DIR, "*.mp3")) + \
                    glob.glob(os.path.join(SFX_DIR, "*.wav"))

        if not sfx_files:
            logger.warning("[SFXAgent] No SFX files in assets/sfx/. Skipping.")
            db.upsert_agent_step(job_id, self.name, "SKIPPED", 100,
                                 "No SFX files in assets/sfx/. Add .mp3/.wav files to enable.")
            shutil.copy2(input_path, output_path)
            return {"output_path": output_path, "events": [], "skipped": True}

        try:
            cut_times = self._detect_cuts(input_path)
            if not cut_times and fallback_times:
                cut_times = sorted({float(t) for t in fallback_times if float(t) > 0.5})
                logger.info("[SFXAgent] Using %s known B-roll transition points.", len(cut_times))
            if not cut_times:
                logger.info("[SFXAgent] No real scene cuts detected. Skipping synthetic SFX.")
                db.upsert_agent_step(job_id, self.name, "SKIPPED", 100,
                                     "No video or B-roll transition points detected; no synthetic SFX added.")
                shutil.copy2(input_path, output_path)
                return {"output_path": output_path, "events": [], "skipped": True}

            # Cap at max_sfx
            selected_cuts = cut_times[:max_sfx]
            db.upsert_agent_step(job_id, self.name, "RUNNING", 50,
                                 f"Found {len(cut_times)} cuts. Applying SFX at {len(selected_cuts)} points...")

            events = []
            # Build complex adelay filter to overlay SFX at each cut
            filter_parts = ["[0:a]volume=1.0[main]"]
            inputs = ["-i", input_path]
            sfx_mix_inputs = ["[main]"]

            for i, t in enumerate(selected_cuts):
                sfx_path = random.choice(sfx_files)
                delay_ms = int(t * 1000)
                inputs += ["-i", sfx_path]
                label = f"[sfx{i}]"
                filter_parts.append(f"[{i+1}:a]adelay={delay_ms}|{delay_ms},volume=0.18{label}")
                sfx_mix_inputs.append(label)
                events.append({"time": round(t, 2), "sfx": os.path.basename(sfx_path)})

            n = len(selected_cuts) + 1
            sfx_mix_inputs_str = "".join(sfx_mix_inputs)
            filter_parts.append(f"{sfx_mix_inputs_str}amix=inputs={n}:duration=first:normalize=0,alimiter=limit=0.92[aout]")
            filter_complex = ";".join(filter_parts)

            cmd = ["ffmpeg", "-y"] + inputs + [
                "-filter_complex", filter_complex,
                "-map", "0:v", "-map", "[aout]",
                "-c:v", "copy", "-c:a", "aac",
                output_path
            ]
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode != 0:
                raise RuntimeError(result.stderr[-400:])

            db.upsert_agent_step(job_id, self.name, "DONE", 100,
                                 f"Applied {len(events)} SFX at scene cuts.",
                                 {"events": events})
            return {"output_path": output_path, "events": events, "skipped": False}

        except Exception as e:
            logger.warning(f"[SFXAgent] Failed or skipped: {e}", exc_info=True)
            shutil.copy2(input_path, output_path)
            msg = "SFX overlay skipped (FFmpeg missing)." if "ffmpeg" in str(e).lower() or isinstance(e, FileNotFoundError) else f"SFX overlay failed: {e}"
            db.upsert_agent_step(job_id, self.name, "SKIPPED", 100, msg)
            return {"output_path": output_path, "events": [], "skipped": True}

    def _detect_cuts(self, input_path: str, threshold: float = 0.3) -> list:
        """Use ffmpeg scene detection to find cut timestamps."""
        cmd = [
            "ffmpeg", "-i", input_path,
            "-vf", f"select='gt(scene,{threshold})',metadata=print:file=-",
            "-an", "-f", "null", "-"
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        # Parse timestamps from stderr output
        cuts = []
        for line in result.stderr.split("\n"):
            m = re.search(r"pts_time:([\d.]+)", line)
            if m:
                t = float(m.group(1))
                if t > 0.5:  # ignore very early cuts
                    cuts.append(t)
        return sorted(set(cuts))

    def _get_duration(self, input_path: str) -> float:
        """Extract total duration of video using ffprobe."""
        cmd = [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", input_path
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        try:
            return float(result.stdout.strip())
        except Exception:
            return 10.0
