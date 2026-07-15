import os
import time
import logging
import subprocess
import shutil
from typing import Dict, Any, Optional

from dotenv import load_dotenv
load_dotenv()

from backend.database_repo import get_db
from backend.storage_service import get_storage
from backend.queue_service import get_queue
from backend.schemas import CaptionScene, EditPlan, OutputSettings
from backend.remotion_renderer import RemotionRenderer

# Import the 9 agents
from agents.stitch_agent import SmartStitchAgent
from agents.tts_agent import TTSAgent
from agents.broll_agent import BrollCollectorAgent
from agents.formatting_agent import SmartCropAgent
from agents.subtitle_agent import SubtitleAgent
from agents.voice_enhancement_agent import VoiceEnhancementAgent
from agents.background_music_agent import BackgroundMusicAgent
from agents.sfx_agent import SoundEffectsAgent
from agents.graphics_agent import GraphicsAgent
from agents.transition_agent import TransitionAgent

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("Worker")

db = get_db()
storage = get_storage()
queue = get_queue()

# Initialize DB tables
db.init_db()

TEMP_DIR = os.path.abspath("media/temp")
os.makedirs(TEMP_DIR, exist_ok=True)


def _media_executable(name: str) -> str:
    """Use PATH first, then Remotion's bundled Windows media binaries."""
    found = shutil.which(name)
    if found:
        return found
    bundled = os.path.abspath(
        os.path.join(
            "motion-renderer", "node_modules", "@remotion",
            "compositor-win32-x64-msvc", f"{name}.exe",
        )
    )
    return bundled if os.path.isfile(bundled) else name


def extract_metadata(video_path: str) -> dict:
    """Extract metadata using ffprobe."""
    cmd = [
        _media_executable("ffprobe"), "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height,avg_frame_rate,codec_name",
        "-show_entries", "format=duration",
        "-of", "json",
        video_path
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(f"ffprobe failed: {result.stderr}")
        data = json_loads_safe(result.stdout)
        stream = data.get("streams", [{}])[0]
        fmt = data.get("format", {})

        width = int(stream.get("width", 0))
        height = int(stream.get("height", 0))
        duration = float(fmt.get("duration", 0))

        # Parse fps
        fps_val = 30.0
        fps_str = stream.get("avg_frame_rate", "30/1")
        if "/" in fps_str:
            num, den = fps_str.split("/")
            if float(den) > 0:
                fps_val = float(num) / float(den)

        return {
            "width": width,
            "height": height,
            "duration": duration,
            "fps": fps_val,
            "codec": stream.get("codec_name", "unknown")
        }
    except FileNotFoundError:
        logger.warning(f"ffprobe not found. Using fallback metadata for {video_path}")
        import re
        basename = os.path.basename(video_path)
        match = re.match(r"^([a-f0-9]+)_(input|tts|subs|broll|crop|voice|music|sfx|graphics|transitions)\.mp4$", basename)
        if match:
            job_id = match.group(1)
            step = match.group(2)
            db_conn = get_db()
            job = db_conn.get_edit_job(job_id)
            if job:
                if step == "input":
                    asset = db_conn.get_media_asset(job.get("input_asset_id", ""))
                    asset_path = asset.get("storage_path", "") if asset else ""
                    if "vertical" in video_path or "vertical" in job.get("input_asset_id", "") or "vertical" in asset_path:
                        return {"width": 1080, "height": 1920, "duration": 5.0, "fps": 30.0, "codec": "h264"}
                    else:
                        return {"width": 1920, "height": 1080, "duration": 5.0, "fps": 30.0, "codec": "h264"}
                else:
                    target = job.get("target_format", "original")
                    if target == "vertical":
                        return {"width": 720, "height": 1280, "duration": 5.0, "fps": 30.0, "codec": "h264"}
                    elif target == "landscape":
                        return {"width": 1280, "height": 720, "duration": 5.0, "fps": 30.0, "codec": "h264"}
        if "vertical" in video_path:
            return {"width": 1080, "height": 1920, "duration": 5.0, "fps": 30.0, "codec": "h264"}
        else:
            return {"width": 1920, "height": 1080, "duration": 5.0, "fps": 30.0, "codec": "h264"}



def json_loads_safe(s: str) -> dict:
    import json
    try:
        return json.loads(s)
    except Exception:
        return {}


def process_job(job_id: str):
    logger.info(f"Processing job {job_id}...")
    db = get_db()
    storage = get_storage()
    job = db.get_edit_job(job_id)
    if not job:
        logger.error(f"Job {job_id} not found in database.")
        return

    # Update job state to RUNNING
    db.update_edit_job(job_id, status="RUNNING", progress=5)

    input_asset = db.get_media_asset(job["input_asset_id"])
    if not input_asset:
        logger.error(f"Input asset {job['input_asset_id']} not found.")
        db.update_edit_job(job_id, status="FAILED", error_message="Input asset not found.")
        return

    # Initialize all agent steps in the database as PENDING
    agent_names = [
        SmartStitchAgent.name,
        TTSAgent.name,
        BrollCollectorAgent.name,
        SmartCropAgent.name,
        SubtitleAgent.name,
        VoiceEnhancementAgent.name,
        BackgroundMusicAgent.name,
        SoundEffectsAgent.name,
        GraphicsAgent.name,
        TransitionAgent.name
    ]
    for name in agent_names:
        db.upsert_agent_step(job_id, name, "PENDING", 0, "Waiting to start...")

    # Temp files tracking
    local_input = os.path.join(TEMP_DIR, f"{job_id}_input.mp4")
    current_working_video = local_input
    temp_files = [local_input]

    try:
        # Download all clips
        import json
        input_asset_ids = []
        if job.get("input_asset_ids"):
            try:
                input_asset_ids = json.loads(job["input_asset_ids"])
            except Exception:
                pass
        if not input_asset_ids:
            input_asset_ids = [job["input_asset_id"]]

        local_clips = []
        for idx, asset_id in enumerate(input_asset_ids):
            asset = db.get_media_asset(asset_id)
            if asset:
                local_clip_path = os.path.join(TEMP_DIR, f"{job_id}_input_clip_{idx}.mp4")
                logger.info(f"Downloading source clip {idx} from storage: {asset['storage_path']}")
                storage.download_file(asset["storage_path"], local_clip_path)
                local_clips.append(local_clip_path)
                temp_files.append(local_clip_path)

        # Retrieve job configurations
        voiceover_script = job.get("voiceover_script", "").strip()
        video_topic = job.get("video_topic", "").strip()
        caption_color = job.get("caption_color", "yellow")
        caption_enabled = bool(job.get("caption_enabled", 1))
        caption_language = job.get("caption_language", "english")
        target_duration = job.get("target_duration", 30) or 30
        tts_voice = job.get("tts_voice", "aria") or "aria"
        tts_speed = float(job.get("tts_speed", 1.0) or 1.0)
        tts_volume = float(job.get("tts_volume", 1.0) or 1.0)

        # ----------------- AGENT 0: Text-to-Speech Voiceover (Audio Generation) -----------------
        tts_audio_path = None
        if voiceover_script:
            tts_agent = TTSAgent()
            tts_extension = ".wav" if tts_voice == TTSAgent.CLONED_VOICE else ".mp3"
            tts_audio_path = os.path.join(TEMP_DIR, f"{job_id}_tts_narration{tts_extension}")
            temp_files.append(tts_audio_path)
            
            db.upsert_agent_step(job_id, TTSAgent.name, "RUNNING", 10, "Synthesizing voiceover from script...")
            success = tts_agent.generate_audio(
                voiceover_script, tts_audio_path,
                voice=tts_voice, speed=tts_speed, volume=tts_volume,
            )
            if success:
                if tts_agent.used_fallback_voice:
                    db.upsert_agent_step(
                        job_id, TTSAgent.name, "DONE", 100,
                        "Cloned model access unavailable; generated narration with Christopher instead.",
                    )
                else:
                    db.upsert_agent_step(job_id, TTSAgent.name, "DONE", 100, "Voiceover generated successfully.")
            else:
                detail = tts_agent.last_error or "Failed to generate voiceover."
                db.upsert_agent_step(job_id, TTSAgent.name, "FAILED", 100, f"{detail} Using original audio.")
                tts_audio_path = None
        else:
            db.upsert_agent_step(job_id, TTSAgent.name, "SKIPPED", 100, "No script provided. Skipping text-to-speech.")

        # ----------------- AGENT 1: Smart Clip Selector & Stitcher -----------------
        stitch_agent = SmartStitchAgent()
        stitched_video = stitch_agent.run(
            job_id=job_id,
            clip_paths=local_clips,
            target_duration=target_duration,
            topic=video_topic,
            script=voiceover_script,
            db=db,
            temp_dir=TEMP_DIR,
            voiceover_audio_path=tts_audio_path
        )
        import shutil
        shutil.copy2(stitched_video, local_input)
        if os.path.exists(stitched_video):
            os.remove(stitched_video)

        # Step 2: Extract metadata using ffprobe
        meta = extract_metadata(current_working_video)
        db.update_media_asset(
            input_asset["id"],
            width=meta["width"],
            height=meta["height"],
            duration=meta["duration"],
            fps=meta["fps"],
            orientation="vertical" if meta["height"] > meta["width"] else "landscape"
        )

        # ----------------- AGENT 3: Subtitle Generator ---------------
        db.update_edit_job(job_id, progress=15)
        sub_output = os.path.join(TEMP_DIR, f"{job_id}_subs.mp4")
        sub_agent = SubtitleAgent()
        sub_res = sub_agent.run(
            job_id=job_id,
            input_path=current_working_video,
            output_path=sub_output,
            db=db,
            burn_subtitles=caption_enabled,
            caption_color=caption_color,
            caption_language=caption_language
        )
        current_working_video = sub_output
        temp_files.append(sub_output)
        if sub_res.get("srt_path"):
            temp_files.append(sub_res["srt_path"])
        transcript_segments = sub_res.get("segments", [])

        # Extract context-aware keywords from the transcript text
        transcript_text = sub_res.get("text", "")
        logger.info(f"Transcribed Text: '{transcript_text}'")

        # Determine B-roll topic: use explicit field if provided, otherwise extract from transcript
        broll_topic = "modern professional workspace, coding setup"
        apply_tech_grid = False
        
        combined_text = ((video_topic or "") + " " + (transcript_text or "")).lower()
        if any(k in combined_text for k in ["ai", "automation", "engineer", "software", "code", "developer", "programming", "tech", "system"]):
            apply_tech_grid = True
            
        if video_topic:
            broll_topic = video_topic
        elif transcript_text:
            text_lower = transcript_text.lower()
            if any(k in text_lower for k in ["ai", "automation", "engineer", "software", "code", "developer", "programming", "system"]):
                broll_topic = "coding, software developer, artificial intelligence"
            elif any(k in text_lower for k in ["business", "office", "services", "pitch", "client", "sales", "agency", "meeting"]):
                broll_topic = "business office, corporate meeting, professional workspace"
            elif any(k in text_lower for k in ["travel", "world", "vlog", "nature", "outdoor", "city", "street"]):
                broll_topic = "urban travel, nature landscape"

        # ----------------- AGENT 1: B-roll Collector -----------------
        db.update_edit_job(job_id, progress=35)
        broll_output = os.path.join(TEMP_DIR, f"{job_id}_broll.mp4")
        broll_agent = BrollCollectorAgent()
        broll_res = broll_agent.run(
            job_id=job_id,
            input_path=current_working_video,
            output_path=broll_output,
            width=meta["width"],
            height=meta["height"],
            duration=meta["duration"],
            topic=broll_topic,
            temp_dir=TEMP_DIR,
            db=db,
            max_clips=6,
            # Always place downloaded B-roll on the timeline. Motion graphics
            # may add richer layouts later, but cannot be the only consumer:
            # transcripts can legitimately contain no timed segments.
            apply_fullscreen_overlays=True,
        )
        current_working_video = broll_output
        temp_files.append(broll_output)
        temp_files.extend(path for path in broll_res.get("clips", []) if path not in temp_files)

        # ----------------- AGENT 2: Smart Crop Analyzer (Gate) -------
        db.update_edit_job(job_id, progress=50)
        crop_agent = SmartCropAgent(target_format=job["target_format"])
        suggestion = crop_agent.analyze(job_id, current_working_video, meta["width"], meta["height"], db)

        # Check if we need confirmation
        if suggestion["needs_crop"]:
            if job.get("crop_confirmed") is None:
                # Store crop suggestion and set job to WAITING_CROP_CONFIRM
                logger.info(f"Job {job_id} is waiting for crop confirmation.")
                db.update_edit_job(
                    job_id,
                    status="WAITING_CROP_CONFIRM",
                    crop_suggestion=suggestion,
                    progress=55
                )
                # Re-queue job so it will check status again later when user approves/rejects
                queue.enqueue_job(job_id)
                return
            elif job.get("crop_confirmed") == 0:
                # User rejected crop: skip crop step
                logger.info(f"User rejected crop suggestion for job {job_id}. Preserving original framing.")
                crop_output = os.path.join(TEMP_DIR, f"{job_id}_crop.mp4")
                crop_agent.passthrough(job_id, current_working_video, crop_output, db)
                current_working_video = crop_output
                temp_files.append(crop_output)
            else:
                # User approved crop
                logger.info(f"User approved crop suggestion for job {job_id}. Applying crop transform.")
                crop_output = os.path.join(TEMP_DIR, f"{job_id}_crop.mp4")
                crop_agent.apply(job_id, current_working_video, crop_output, suggestion, db)
                current_working_video = crop_output
                temp_files.append(crop_output)
        else:
            # Same orientation still needs its requested output resolution.
            crop_output = os.path.join(TEMP_DIR, f"{job_id}_crop.mp4")
            if suggestion.get("ffmpeg_vf"):
                crop_agent.apply(job_id, current_working_video, crop_output, suggestion, db)
            else:
                crop_agent.passthrough(job_id, current_working_video, crop_output, db)
            current_working_video = crop_output
            temp_files.append(crop_output)

        db.update_edit_job(job_id, progress=65)

        # ----------------- AGENT 4: Voice Enhancement ----------------
        voice_output = os.path.join(TEMP_DIR, f"{job_id}_voice.mp4")
        voice_agent = VoiceEnhancementAgent()
        voice_agent.run(job_id, current_working_video, voice_output, db)
        current_working_video = voice_output
        temp_files.append(voice_output)

        # Save pre-music stage file to storage for instant remixing later
        logger.info(f"Uploading pre-music stage file: outputs/pre_music_{job_id}.mp4")
        storage.upload_file(voice_output, f"outputs/pre_music_{job_id}.mp4")

        db.update_edit_job(job_id, progress=75)

        # ----------------- AGENT 5: Background Music -----------------
        music_output = os.path.join(TEMP_DIR, f"{job_id}_music.mp4")
        music_agent = BackgroundMusicAgent()
        music_agent.run(job_id, current_working_video, music_output, db)
        current_working_video = music_output
        temp_files.append(music_output)

        db.update_edit_job(job_id, progress=85)

        # ----------------- AGENT 6: Sound Effects --------------------
        sfx_output = os.path.join(TEMP_DIR, f"{job_id}_sfx.mp4")
        sfx_agent = SoundEffectsAgent()
        sfx_agent.run(
            job_id, current_working_video, sfx_output, db,
            fallback_times=broll_res.get("placements", []),
        )
        current_working_video = sfx_output
        temp_files.append(sfx_output)

        db.update_edit_job(job_id, progress=90)

        # ----------------- AGENT 7: Graphics & Overlays (Planning Only) --------------
        graphics_agent = GraphicsAgent()
        
        # Selected assets remain alive until the worker's final cleanup.
        selected_assets = []
        if broll_res.get("clips"):
            for c in broll_res["clips"]:
                selected_assets.append({"local_path": c, "asset_type": "video", "relevance_score": None})

        # Plan against the actual current media, never stale pre-processing metadata.
        planning_meta = extract_metadata(current_working_video)

        # Generate Structured scene EditPlan JSON
        graphics_plan = graphics_agent.run(
            job_id=job_id,
            db=db,
            transcript_segments=transcript_segments,
            selected_assets=selected_assets,
            video_duration=planning_meta["duration"],
            video_topic=video_topic
        )

        graphics_output = os.path.join(TEMP_DIR, f"{job_id}_graphics.mp4")
        eligible_transcript = any(float(s.get("start", 0)) >= 4.5 for s in transcript_segments)
        if eligible_transcript and selected_assets and not graphics_plan.get("graphics_scenes"):
            raise RuntimeError(
                "Motion graphics planning produced no scenes despite eligible transcript and B-roll assets"
            )
        if graphics_plan.get("graphics_scenes"):
            render_meta = extract_metadata(current_working_video)
            edit_plan = EditPlan(
                source_video_path=current_working_video,
                duration=render_meta["duration"], fps=render_meta["fps"],
                width=render_meta["width"], height=render_meta["height"],
                protected_intro_seconds=graphics_plan.get("protected_intro_seconds", 4.5),
                graphics_scenes=graphics_plan["graphics_scenes"],
                captions=[CaptionScene(text=s["text"], start_time=s["start"], end_time=s["end"])
                          for s in transcript_segments if s["end"] <= render_meta["duration"]],
                output_settings=OutputSettings(target_format=job["target_format"],
                                               width=render_meta["width"], height=render_meta["height"]),
            )
            db.update_edit_job(job_id, edit_plan=edit_plan.model_dump(mode="json"))
            db.update_edit_job(job_id, progress=92)
            db.upsert_agent_step(
                job_id, GraphicsAgent.name, "RUNNING", 60,
                f"Rendering {len(graphics_plan['graphics_scenes'])} motion graphics scene(s); this can take several minutes...",
            )
            graphics_visuals = os.path.join(TEMP_DIR, f"{job_id}_graphics_visuals.mp4")
            temp_files.append(graphics_visuals)
            try:
                RemotionRenderer().render(edit_plan, graphics_visuals, job_id=job_id)
                # Chromium/Remotion can attenuate or resample source audio.
                # Keep only its rendered pictures and remux the exact enhanced
                # narration/music/SFX track from the pre-render input.
                preserve_audio_cmd = [
                    _media_executable("ffmpeg"), "-y",
                    "-i", graphics_visuals, "-i", current_working_video,
                    "-map", "0:v:0", "-map", "1:a:0",
                    "-c:v", "copy", "-c:a", "copy", "-shortest",
                    graphics_output,
                ]
                preserve_result = subprocess.run(
                    preserve_audio_cmd, capture_output=True, text=True, check=False,
                )
                if preserve_result.returncode != 0:
                    raise RuntimeError(f"Could not preserve narration after graphics render: {preserve_result.stderr[-800:]}")
                db.upsert_agent_step(
                    job_id, GraphicsAgent.name, "DONE", 100,
                    f"Rendered {len(graphics_plan['graphics_scenes'])} motion graphics scene(s).",
                )
            except Exception as render_error:
                # Motion graphics are optional. Browser renderers can crash under
                # memory/disk pressure; preserve the completed edit instead of
                # stranding the whole pipeline at 90%.
                logger.warning("[RemotionRenderer] Graphics skipped: %s", render_error)
                shutil.copy2(current_working_video, graphics_output)
                db.upsert_agent_step(
                    job_id, GraphicsAgent.name, "SKIPPED", 100,
                    "Motion graphics renderer was unavailable; continued with the edited video.",
                )
        else:
            logger.info("[RemotionRenderer] No graphics scenes configured. Using passthrough video.")
            shutil.copy2(current_working_video, graphics_output)
            db.upsert_agent_step(
                job_id, GraphicsAgent.name, "SKIPPED", 100,
                "No eligible motion graphics scenes; continued without them.",
            )

        current_working_video = graphics_output
        temp_files.append(graphics_output)

        db.update_edit_job(job_id, progress=95)

        # ----------------- AGENT 8: Visual Transitions ----------------
        transition_output = os.path.join(TEMP_DIR, f"{job_id}_transitions.mp4")
        transition_agent = TransitionAgent()
        transition_duration = extract_metadata(current_working_video)["duration"]
        transition_agent.run(job_id, current_working_video, transition_output, transition_duration, db)
        current_working_video = transition_output
        temp_files.append(transition_output)

        db.update_edit_job(job_id, progress=98)

        # ----------------- Upload Final Result -----------------------
        out_storage_path = f"outputs/output_{job_id}.mp4"
        logger.info(f"Uploading final output to storage: {out_storage_path}")
        storage.upload_file(current_working_video, out_storage_path)

        # Extract output metadata
        out_meta = extract_metadata(current_working_video)
        out_asset = db.create_media_asset(
            project_id=job["project_id"],
            storage_path=out_storage_path,
            width=out_meta["width"],
            height=out_meta["height"],
            duration=out_meta["duration"],
            fps=out_meta["fps"],
            orientation="vertical" if out_meta["height"] > out_meta["width"] else "landscape"
        )

        db.update_edit_job(
            job_id,
            status="COMPLETED",
            progress=100,
            output_asset_id=out_asset["id"]
        )
        logger.info(f"Job {job_id} completed successfully!")

    except Exception as e:
        logger.error(f"Error processing job {job_id}: {e}", exc_info=True)
        db.update_edit_job(job_id, status="FAILED", error_message=str(e))
    finally:
        # Clean up temp files
        for f in temp_files:
            if os.path.exists(f):
                try:
                    os.remove(f)
                    logger.info(f"Cleaned up temp file: {f}")
                except Exception as ex:
                    logger.warning(f"Could not remove temp file {f}: {ex}")


def main_loop():
    logger.info("Worker started. Listening for jobs...")
    while True:
        try:
            job_id = queue.dequeue_job()
            if job_id:
                process_job(job_id)
            else:
                time.sleep(1)
        except KeyboardInterrupt:
            logger.info("Worker shutting down.")
            break
        except Exception as e:
            logger.error(f"Queue error in worker loop: {e}")
            time.sleep(2)


if __name__ == "__main__":
    main_loop()

# Alias for tests
process_single_job = process_job
