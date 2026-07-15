import subprocess
import os
import logging
from backend.schemas import EditPlan
from backend.metadata_extractor import extract_metadata

logger = logging.getLogger("FFmpegRenderingService")

class RenderingError(Exception):
    pass

class FFmpegRenderingService:
    @staticmethod
    def build_ffmpeg_command(edit_plan: EditPlan, output_path: str) -> list:
        """
        Builds the FFmpeg command line list based on the EditPlan and output path.
        Supports:
          - Crop & Scale
          - Blurred Background overlay (vertical to landscape)
          - Simple Scale (matching orientations)
        """
        crop = edit_plan.crop
        out_settings = edit_plan.output_settings
        
        if edit_plan.blurred_background:
            # Blurred background vertical-to-landscape overlay
            try:
                meta = extract_metadata(edit_plan.video_path)
                fg_h = out_settings.height # e.g. 720
                fg_w = int(fg_h * (meta.width / meta.height))
                # Ensure width is divisible by 2 for H.264 encoder
                if fg_w % 2 != 0:
                    fg_w += 1
            except Exception as e:
                logger.warning(f"Failed to extract metadata for blurred overlay, falling back to dynamic scaling: {e}")
                # Fallback to dynamic scale where ffplay/ffmpeg handles it, though division by 2 might warn
                fg_w = -1
                fg_h = out_settings.height
            
            filter_str = (
                f"split=2[bg_src][fg_src];"
                f"[bg_src]scale={out_settings.width}:{out_settings.height},boxblur=40[bg];"
                f"[fg_src]scale={fg_w}:{fg_h}[fg];"
                f"[bg][fg]overlay=(W-w)/2:(H-h)/2"
            )
        elif crop:
            # Crop then scale
            filter_str = (
                f"crop={crop.width}:{crop.height}:{crop.x_offset}:{crop.y_offset},"
                f"scale={out_settings.width}:{out_settings.height}"
            )
        else:
            # Simple scale
            filter_str = f"scale={out_settings.width}:{out_settings.height}"
        
        cmd = [
            "ffmpeg",
            "-y", # Overwrite output
            "-i", edit_plan.video_path,
            "-vf", filter_str,
            "-c:v", "libx264",
            "-c:a", "aac",
            output_path
        ]
        return cmd

    @classmethod
    def render(cls, edit_plan: EditPlan, output_path: str, update_progress_cb=None):
        """
        Executes FFmpeg to render the edited video.
        Invokes update_progress_cb(progress_percentage) to report progress.
        """
        # Ensure output directory exists
        out_dir = os.path.dirname(output_path)
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
            
        if update_progress_cb:
            update_progress_cb(10)
            
        cmd = cls.build_ffmpeg_command(edit_plan, output_path)
        logger.info(f"Running FFmpeg command: {' '.join(cmd)}")
        
        if update_progress_cb:
            update_progress_cb(30)
            
        try:
            if update_progress_cb:
                update_progress_cb(50)
            result = subprocess.run(cmd, capture_output=True, text=True, check=True)
            logger.info("FFmpeg render completed successfully.")
            if update_progress_cb:
                update_progress_cb(100)
        except FileNotFoundError:
            raise RenderingError("ffmpeg executable not found in system PATH.")
        except subprocess.CalledProcessError as e:
            raise RenderingError(f"FFmpeg execution failed: {e.stderr}")
        except Exception as e:
            raise RenderingError(f"Unexpected rendering error: {e}")
