"""Automated second-pass sticker and overlay enhancement."""

from __future__ import annotations

import logging
import os
import subprocess

logger = logging.getLogger("AdvancedEffectsAgent")


class AdvancedEffectsAgent:
    name = "Advanced Stickers & Overlays"

    def run(self, job_id: str, input_path: str, output_path: str, db, ffmpeg: str = "ffmpeg") -> None:
        """Add animated badges at the start, middle, and end of a centered video."""
        from backend.worker import extract_metadata

        meta = extract_metadata(input_path)
        width = int(meta["width"])
        height = int(meta["height"])
        duration = float(meta["duration"])
        middle = max(3.0, duration / 2.0 - 1.5)
        ending = max(middle + 3.0, duration - 4.0)

        db.upsert_agent_step(
            job_id, self.name, "RUNNING", 15,
            "Analyzing the completed video for start, middle, and ending overlays...",
        )

        font_size = max(28, round(width * 0.052))
        box_height = max(74, round(height * 0.085))
        margin = max(24, round(width * 0.05))
        windows_font = "C\\:/Windows/Fonts/arial.ttf"
        # Keep the original picture centered, then animate three tasteful
        # sticker-style badges into safe-title areas. Expressions are escaped
        # for FFmpeg's filter parser.
        center = (
            f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black"
        )
        overlays = [
            (0.6, min(duration, 4.0), "AI EDITED", "0x14b8a6@0.92", "white", "top"),
            (middle, min(duration, middle + 3.5), "KEY MOMENT", "0x7c3aed@0.92", "white", "middle"),
            (ending, min(duration, ending + 3.5), "READY TO SHARE", "0x10b981@0.92", "white", "bottom"),
        ]

        filters = [center]
        for start, end, text, box_color, font_color, position in overlays:
            if end <= start:
                continue
            if position == "top":
                y = str(margin)
                x = f"if(lt(t-{start},0.45),-tw+(t-{start})/0.45*({margin}+tw),{margin})"
            elif position == "middle":
                y = f"(h-{box_height})/2"
                x = f"(w-tw)/2+sin((t-{start})*3)*8"
            else:
                y = f"h-{box_height}-{margin}"
                x = f"if(lt(t-{start},0.45),w-(t-{start})/0.45*(w-{margin}),w-tw-{margin})"
            filters.append(
                "drawtext="
                f"fontfile='{windows_font}':text='{text}':fontcolor={font_color}:fontsize={font_size}:"
                f"box=1:boxcolor={box_color}:boxborderw={round(font_size * 0.5)}:"
                f"x='{x}':y='{y}':enable='between(t,{start},{end})'"
            )

        db.upsert_agent_step(
            job_id, self.name, "RUNNING", 55,
            "Rendering animated stickers and overlays while preserving centered framing...",
        )
        command = [
            ffmpeg, "-y", "-i", input_path,
            "-vf", ",".join(filters),
            "-map", "0:v:0", "-map", "0:a:0?",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-c:a", "copy", "-movflags", "+faststart", output_path,
        ]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode != 0 or not os.path.isfile(output_path):
            raise RuntimeError(f"Advanced overlay render failed: {result.stderr[-1200:]}")

        db.upsert_agent_step(
            job_id, self.name, "DONE", 100,
            "Added animated overlays at the start, middle, and end; video framing remains centered.",
            {"placements": [round(item[0], 2) for item in overlays]},
        )
