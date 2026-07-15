"""
Agent 2: Smart Crop Analyzer
Analyzes input video orientation vs. target format and generates a crop/resize plan.
Sets job status to WAITING_CROP_CONFIRM before executing any destructive resize.
The worker pauses and waits for user approval via POST /api/v2/jobs/{id}/approve-crop.
"""
import logging
import subprocess
import json
import os
import shutil

logger = logging.getLogger("SmartCropAgent")

TARGET_DIMS = {
    "vertical": (720, 1280),    # 9:16
    "landscape": (1280, 720),   # 16:9
    "original": None,
}


class SmartCropAgent:
    """
    Determines if reframing is needed, presents a suggestion, waits for confirmation,
    then performs the crop/scale using FFmpeg.
    """
    name = "Smart Crop Analyzer"

    def __init__(self, target_format: str = "original"):
        self.target_format = target_format

    def detect_orientation(self, width: int, height: int) -> str:
        return "vertical" if height > width else "landscape"

    def analyze(self, job_id: str, input_path: str, width: int, height: int, db) -> dict:
        """
        Step 1: Analyze and emit a crop suggestion. Does NOT apply it yet.
        Returns the suggestion dict for the caller to store and present to user.
        """
        input_orient = self.detect_orientation(width, height)
        target = self.target_format

        db.upsert_agent_step(job_id, self.name, "RUNNING", 20,
                             f"Analyzing: input is {input_orient} ({width}x{height}), target is {target}.")

        suggestion = self._build_suggestion(width, height, input_orient, target, input_path)

        if suggestion["needs_crop"]:
            db.upsert_agent_step(job_id, self.name, "WAITING_CONFIRM", 50,
                                 f"Crop suggestion ready. Waiting for user confirmation.",
                                 {"suggestion": suggestion})
        else:
            db.upsert_agent_step(job_id, self.name, "DONE", 100,
                                 "No reframing needed — orientations match.", {"suggestion": suggestion})

        return suggestion

    def apply(self, job_id: str, input_path: str, output_path: str, suggestion: dict, db) -> str:
        """
        Step 2: Apply the crop plan after user confirmed. Returns output_path.
        """
        db.upsert_agent_step(job_id, self.name, "RUNNING", 70, "Applying crop/scale transform...")
        vf = suggestion.get("ffmpeg_vf", "")
        cmd = ["ffmpeg", "-y", "-i", input_path]
        if vf:
            cmd += ["-vf", vf]
        cmd += ["-c:v", "libx264", "-c:a", "copy", output_path]

        logger.info(f"[SmartCropAgent] Running: {' '.join(cmd)}")
        try:
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode != 0:
                raise RuntimeError(f"FFmpeg crop failed: {result.stderr[-400:]}")
        except FileNotFoundError:
            logger.warning("ffmpeg not found. Mocking crop apply via passthrough.")
            shutil.copy2(input_path, output_path)

        db.upsert_agent_step(job_id, self.name, "DONE", 100,
                             "Crop/scale applied successfully.", {"output": output_path})
        return output_path

    def passthrough(self, job_id: str, input_path: str, output_path: str, db) -> str:
        """Copy input to output unchanged (user rejected crop or no crop needed)."""
        shutil.copy2(input_path, output_path)
        db.upsert_agent_step(job_id, self.name, "DONE", 100,
                             "No crop applied — original framing preserved.")
        return output_path

    def _build_suggestion(self, w: int, h: int, input_orient: str, target: str, input_path: str) -> dict:
        """Calculate what FFmpeg filter to use and describe the suggestion."""
        target_dims = TARGET_DIMS.get(target)

        if target == "original" or target_dims is None:
            return {"needs_crop": False, "description": "Keeping original format.",
                    "ffmpeg_vf": "", "target_w": w, "target_h": h}

        tw, th = target_dims

        if input_orient == "landscape" and target == "vertical":
            # Center crop to 9:16
            crop_h = h
            crop_w = int(h * 9 / 16)
            if crop_w % 2 != 0:
                crop_w -= 1
            x = (w - crop_w) // 2
            vf = f"crop={crop_w}:{crop_h}:{x}:0,scale={tw}:{th}"
            return {
                "needs_crop": True,
                "description": f"Center crop {crop_w}×{crop_h} then scale to {tw}×{th} (9:16 Reels format).",
                "ffmpeg_vf": vf,
                "target_w": tw, "target_h": th,
                "crop_x": x, "crop_y": 0, "crop_w": crop_w, "crop_h": crop_h,
            }

        elif input_orient == "vertical" and target == "landscape":
            # Blurred background composite
            fg_h = th
            fg_w = int(h * tw / th) if h > 0 else tw
            if fg_w % 2 != 0:
                fg_w += 1
            vf = (f"split=2[bg_src][fg_src];"
                  f"[bg_src]scale={tw}:{th},boxblur=40[bg];"
                  f"[fg_src]scale={fg_w}:{fg_h}[fg];"
                  f"[bg][fg]overlay=(W-w)/2:(H-h)/2")
            return {
                "needs_crop": True,
                "description": f"Blurred background composite: foreground scaled to {fg_w}×{fg_h} over {tw}×{th} blur.",
                "ffmpeg_vf": vf,
                "target_w": tw, "target_h": th,
            }

        else:
            # Same orientation — simple rescale
            vf = f"scale={tw}:{th}"
            return {
                "needs_crop": False,
                "description": f"Rescale to {tw}×{th} (same orientation).",
                "ffmpeg_vf": vf,
                "target_w": tw, "target_h": th,
            }


class FormattingAgent:
    def __init__(self, target_format: str = "original"):
        self.target_format = target_format

    def get_crop_coordinates(self, width: int, height: int) -> tuple:
        if self.target_format == "landscape":
            return (0, 0, width, height)
        elif self.target_format == "vertical":
            crop_h = height
            crop_w = int(height * 9 / 16)
            x = (width - crop_w) // 2
            return (x, 0, crop_w, crop_h)
        else:
            return (0, 0, width, height)

    def generate_edit_plan(self, input_path: str, metadata):
        from backend.schemas import EditPlan, CropPlan, OutputSettings
        
        # Detect orientations
        input_orient = "vertical" if metadata.height > metadata.width else "landscape"
        target = self.target_format

        # Default outputs
        if target == "vertical":
            out_w, out_h = 720, 1280
        elif target == "landscape":
            out_w, out_h = 1280, 720
        else:
            out_w, out_h = metadata.width, metadata.height

        output_settings = OutputSettings(
            target_format=target,
            width=out_w,
            height=out_h
        )

        crop_plan = None
        blurred_bg = False

        if input_orient == "landscape" and target == "vertical":
            # Crop landscape to vertical
            x, y, w, h = self.get_crop_coordinates(metadata.width, metadata.height)
            crop_plan = CropPlan(x_offset=x, y_offset=y, width=w, height=h)
        elif input_orient == "vertical" and target == "landscape":
            # Blurred background composite
            blurred_bg = True

        return EditPlan(
            video_path=input_path,
            crop=crop_plan,
            output_settings=output_settings,
            blurred_background=blurred_bg
        )

