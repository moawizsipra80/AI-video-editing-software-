import os
import shutil
import logging
from typing import Optional, List
from dotenv import load_dotenv
load_dotenv()
from fastapi import FastAPI, Depends, UploadFile, File, Form, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, EmailStr
import asyncio

from backend.database_repo import get_db
from backend.storage_service import get_storage
from backend.queue_service import get_queue
from backend.auth import hash_password, verify_password, create_access_token, get_current_user, bearer_scheme

# Setup logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("VideoEditorCloudAPI")

app = FastAPI(title="AI Video Editor - Cloud Pipeline", version="2.0.0")


@app.get("/api/health")
def health_check():
    return {"status": "ok"}

# CORS middleware config
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Core service singletons
db = get_db()
storage = get_storage()
queue = get_queue()

# Ensure database tables exist
db.init_db()

# --- Pydantic Schemas ---
class UserRegister(BaseModel):
    username: str
    email: EmailStr
    password: str

class UserLogin(BaseModel):
    username: str
    password: str

class ProjectCreate(BaseModel):
    name: str

class CropConfirmation(BaseModel):
    confirm: int  # 1 for approve, 0 for reject


# --- Auth Routes ---
@app.post("/api/v2/auth/register")
def register(user: UserRegister):
    try:
        hashed = hash_password(user.password)
        created = db.create_user(user.username, user.email, hashed)
        return {"status": "success", "message": "User registered successfully", "user_id": created["id"]}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/v2/auth/login")
def login(credentials: UserLogin):
    user = db.get_user_by_username(credentials.username)
    if not user or not verify_password(credentials.password, user["hashed_password"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = create_access_token(user["id"], user["username"])
    return {"access_token": token, "token_type": "bearer", "username": user["username"]}


# --- Protected API Routes ---
@app.get("/api/v2/projects")
def list_projects(current_user: dict = Depends(get_current_user)):
    return db.list_projects_for_user(current_user["id"])


@app.post("/api/v2/projects")
def create_project(project: ProjectCreate, current_user: dict = Depends(get_current_user)):
    p = db.create_project(project.name, current_user["id"])
    logger.info(f"Created project {p['id']} for user {current_user['username']}")
    return p


@app.post("/api/v2/jobs")
async def create_job(
    project_id: str = Form(...),
    target_format: str = Form(...),
    file: Optional[UploadFile] = File(None),
    files: Optional[List[UploadFile]] = File(None),
    caption_color: str = Form("yellow"),
    caption_enabled: int = Form(1),
    video_topic: str = Form(""),
    voiceover_script: str = Form(""),
    tts_voice: str = Form("aria"),
    tts_speed: float = Form(1.0),
    tts_volume: float = Form(1.0),
    caption_language: str = Form("english"),
    target_duration: Optional[int] = Form(30),
    current_user: dict = Depends(get_current_user)
):
    # Verify project belongs to current_user
    proj = db.get_project(project_id)
    if not proj or proj["user_id"] != current_user["id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to project.")

    import json
    import uuid

    # Collect all files
    all_files = []
    if file:
        all_files.append(file)
    if files:
        all_files.extend(files)
    if not all_files:
        raise HTTPException(status_code=400, detail="No files uploaded.")

    asset_ids = []
    job_id = uuid.uuid4().hex

    for idx, f in enumerate(all_files):
        asset_id = uuid.uuid4().hex
        file_ext = os.path.splitext(f.filename)[1] or ".mp4"
        storage_path = f"uploads/{asset_id}{file_ext}"

        # Temp local save to upload through storage service
        temp_local = os.path.abspath(f"media/temp_{asset_id}{file_ext}")
        os.makedirs(os.path.dirname(temp_local), exist_ok=True)
        with open(temp_local, "wb") as buffer:
            shutil.copyfileobj(f.file, buffer)

        # Save to storage service (S3/local storage)
        storage.upload_file(temp_local, storage_path)
        file_size = os.path.getsize(temp_local) if os.path.exists(temp_local) else 0
        if os.path.exists(temp_local):
            os.remove(temp_local)

        # Create Media Asset entry
        asset = db.create_media_asset(
            project_id=project_id,
            storage_path=storage_path,
            asset_id=asset_id,
            file_size=file_size
        )
        asset_ids.append(asset_id)

    # Create Edit Job
    primary_asset_id = asset_ids[0]
    input_asset_ids_str = json.dumps(asset_ids)
    job = db.create_edit_job(
        project_id=project_id,
        user_id=current_user["id"],
        input_asset_id=primary_asset_id,
        target_format=target_format,
        job_id=job_id,
        caption_color=caption_color,
        caption_enabled=int(caption_enabled),
        video_topic=video_topic,
        voiceover_script=voiceover_script,
        caption_language=caption_language,
        target_duration=target_duration,
        input_asset_ids=input_asset_ids_str,
        tts_voice=tts_voice, tts_speed=max(0.5, min(2.0, tts_speed)),
        tts_volume=max(0.1, min(2.0, tts_volume))
    )

    # Enqueue in QueueService (Redis/DB)
    queue.enqueue_job(job_id)
    logger.info(f"Created job {job_id} for user {current_user['username']} with {len(asset_ids)} clips. Job enqueued.")
    return {"job_id": job_id, "status": "PENDING"}


@app.get("/api/v2/jobs")
def list_jobs(current_user: dict = Depends(get_current_user)):
    return db.list_edit_jobs_for_user(current_user["id"])


@app.get("/api/v2/jobs/{job_id}")
def get_job(job_id: str, current_user: dict = Depends(get_current_user)):
    job = db.get_edit_job_for_user(job_id, current_user["id"])
    if not job:
        raise HTTPException(status_code=404, detail="Job not found or access denied.")
    # Append current agent steps progress
    steps = db.get_agent_steps(job_id)
    job["steps"] = steps
    return job


@app.post("/api/v2/jobs/{job_id}/approve-crop")
def approve_crop(job_id: str, conf: CropConfirmation, current_user: dict = Depends(get_current_user)):
    job = db.get_edit_job_for_user(job_id, current_user["id"])
    if not job:
        raise HTTPException(status_code=404, detail="Job not found or access denied.")

    if job["status"] != "WAITING_CROP_CONFIRM":
        raise HTTPException(status_code=400, detail=f"Job is not waiting for crop confirmation (status={job['status']})")

    # Update job with user choice and status to PENDING to trigger dequeue in worker
    db.update_edit_job(job_id, crop_confirmed=conf.confirm, status="PENDING")
    # Re-trigger queue pick up
    queue.enqueue_job(job_id)
    return {"status": "success", "message": "Crop selection updated, resuming job."}


class RemixRequest(BaseModel):
    music_track: str
    volume: float

@app.post("/api/v2/jobs/{job_id}/remix")
async def remix_job(
    job_id: str,
    req: RemixRequest,
    current_user: dict = Depends(get_current_user)
):
    # Verify job belongs to user
    job = db.get_edit_job_for_user(job_id, current_user["id"])
    if not job:
        raise HTTPException(status_code=404, detail="Job not found or access denied.")

    # Update status synchronously so SSE immediately picks up the state transition
    db.update_edit_job(job_id, status="RUNNING", progress=80)

    async def run_remix():
        logger.info(f"Remixing job {job_id}: music_track={req.music_track}, volume={req.volume}")
        
        import os
        import subprocess
        import shutil
        from agents.sfx_agent import SoundEffectsAgent
        from backend.worker import _media_executable

        temp_dir = os.path.abspath("media/temp")
        local_visuals = os.path.join(temp_dir, f"{job_id}_existing_visuals.mp4")
        local_pre_music = os.path.join(temp_dir, f"{job_id}_pre_music.mp4")
        music_output = os.path.join(temp_dir, f"{job_id}_remix_music.mp4")
        sfx_output = os.path.join(temp_dir, f"{job_id}_remix_sfx.mp4")
        
        try:
            # Preserve the completed visual track (including Remotion graphics
            # and transitions) and use the pre-music checkpoint only as clean audio.
            output_asset = db.get_media_asset(job.get("output_asset_id", ""))
            if not output_asset:
                raise RuntimeError("Existing rendered output is unavailable for remix")
            storage.download_file(output_asset["storage_path"], local_visuals)
            storage.download_file(f"outputs/pre_music_{job_id}.mp4", local_pre_music)
            
            # 2. Run Background Music with selected volume/track
            if req.music_track != "none":
                from agents.background_music_agent import MUSIC_DIR
                music_path = os.path.join(MUSIC_DIR, req.music_track)
                if os.path.exists(music_path):
                    db.upsert_agent_step(job_id, "Background Music", "RUNNING", 50, f"Remixing background track at {int(req.volume*100)}% volume...")
                    cmd = [
                        _media_executable("ffmpeg"), "-y",
                        "-i", local_visuals,
                        "-i", local_pre_music,
                        "-stream_loop", "-1", "-i", music_path,
                        "-filter_complex",
                        f"[1:a]volume=1.0[voice];[2:a]volume={req.volume}[music];"
                        f"[voice][music]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.92[aout]",
                        "-map", "0:v", "-map", "[aout]",
                        "-c:v", "copy", "-c:a", "aac", "-shortest",
                        music_output
                    ]
                    subprocess.run(cmd, check=True)
                    db.upsert_agent_step(job_id, "Background Music", "DONE", 100, "Background music looped across the full video and remixed successfully.")
                    current_working_video = music_output
                else:
                    logger.warning(f"Music track not found: {music_path}")
                    cmd = [_media_executable("ffmpeg"), "-y", "-i", local_visuals, "-i", local_pre_music,
                           "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-shortest", music_output]
                    subprocess.run(cmd, check=True)
                    current_working_video = music_output
            else:
                db.upsert_agent_step(job_id, "Background Music", "SKIPPED", 100, "Background music disabled by user.")
                cmd = [_media_executable("ffmpeg"), "-y", "-i", local_visuals, "-i", local_pre_music,
                       "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-shortest", music_output]
                subprocess.run(cmd, check=True)
                current_working_video = music_output

            # 3. Sound Effects (Agent 6)
            sfx_agent = SoundEffectsAgent()
            sfx_agent.run(job_id, current_working_video, sfx_output, db)
            current_working_video = sfx_output

            # Graphics and transitions are already present in the preserved
            # visual stream. Remixing must never plan or overwrite them.
            out_storage_path = f"outputs/output_{job_id}.mp4"
            storage.upload_file(current_working_video, out_storage_path)

            db.update_edit_job(
                job_id,
                status="COMPLETED",
                progress=100
            )
            logger.info(f"Remix for job {job_id} completed successfully!")

        except Exception as e:
            logger.error(f"Error remixing job {job_id}: {e}", exc_info=True)
            db.update_edit_job(job_id, status="FAILED", error_message=f"Remix failed: {str(e)}")
        finally:
            # Cleanup temp files
            for f in [local_visuals, local_pre_music, music_output, sfx_output]:
                if os.path.exists(f):
                    try:
                        os.remove(f)
                    except Exception:
                        pass

    import asyncio
    asyncio.create_task(run_remix())
    return {"status": "success", "message": "Remix process started."}


@app.post("/api/v2/jobs/{job_id}/advanced-effects")
async def apply_advanced_effects(
    job_id: str,
    current_user: dict = Depends(get_current_user),
):
    """Run an automated second pass over an already completed edit."""
    job = db.get_edit_job_for_user(job_id, current_user["id"])
    if not job:
        raise HTTPException(status_code=404, detail="Job not found or access denied.")
    if job["status"] != "COMPLETED" or not job.get("output_asset_id"):
        raise HTTPException(status_code=400, detail="Complete the normal edit before applying advanced effects.")

    advanced_step = next(
        (step for step in db.get_agent_steps(job_id) if step["agent_name"] == "Advanced Stickers & Overlays"),
        None,
    )
    if advanced_step and advanced_step["status"] == "DONE":
        raise HTTPException(status_code=409, detail="Advanced effects have already been applied to this video.")
    if advanced_step and advanced_step["status"] == "RUNNING":
        raise HTTPException(status_code=409, detail="Advanced effects are already running for this video.")

    db.upsert_agent_step(
        job_id, "Advanced Stickers & Overlays", "RUNNING", 5,
        "Starting the automatic start, middle, and end effects pass...",
    )
    db.update_edit_job(job_id, status="RUNNING", progress=92)

    async def run_advanced_pass():
        import asyncio
        from agents.advanced_effects_agent import AdvancedEffectsAgent
        from backend.worker import _media_executable

        temp_dir = os.path.abspath("media/temp")
        source = os.path.join(temp_dir, f"{job_id}_advanced_source.mp4")
        enhanced = os.path.join(temp_dir, f"{job_id}_advanced_output.mp4")
        try:
            output_asset = db.get_media_asset(job["output_asset_id"])
            if not output_asset:
                raise RuntimeError("Completed output asset is unavailable.")
            storage.download_file(output_asset["storage_path"], source)
            await asyncio.to_thread(
                AdvancedEffectsAgent().run,
                job_id, source, enhanced, db, _media_executable("ffmpeg"),
            )
            storage.upload_file(enhanced, output_asset["storage_path"])
            db.update_edit_job(job_id, status="COMPLETED", progress=100, error_message=None)
            logger.info("Advanced effects pass completed for job %s", job_id)
        except Exception as exc:
            logger.error("Advanced effects failed for job %s: %s", job_id, exc, exc_info=True)
            db.upsert_agent_step(
                job_id, AdvancedEffectsAgent.name, "FAILED", 100,
                f"Advanced effects failed: {exc}",
            )
            # Preserve the existing completed video if the optional pass fails.
            db.update_edit_job(job_id, status="COMPLETED", progress=100, error_message=None)
        finally:
            for path in (source, enhanced):
                if os.path.exists(path):
                    try:
                        os.remove(path)
                    except OSError:
                        pass

    import asyncio
    asyncio.create_task(run_advanced_pass())
    return {"status": "success", "message": "Advanced effects agent started."}


@app.get("/api/v2/jobs/{job_id}/download")
def download_output(
    job_id: str,
    token: Optional[str] = None,
    current_user: Optional[dict] = Depends(bearer_scheme)
):
    # Support token in query string or Bearer header
    resolved_token = None
    if current_user and current_user.credentials:
        resolved_token = current_user.credentials
    elif token:
        resolved_token = token

    if not resolved_token:
        raise HTTPException(status_code=401, detail="Not authenticated. Please log in.")

    from backend.auth import decode_token
    payload = decode_token(resolved_token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token.")

    user_info = {"id": payload["sub"], "username": payload["username"]}
    job = db.get_edit_job_for_user(job_id, user_info["id"])
    if not job or job["status"] != "COMPLETED" or not job["output_asset_id"]:
        raise HTTPException(status_code=404, detail="Job output not ready or not found.")

    out_asset = db.get_media_asset(job["output_asset_id"])
    if not out_asset:
        raise HTTPException(status_code=404, detail="Output asset record not found.")

    # Download from storage bucket to temp local file to serve response
    local_temp = os.path.abspath(f"media/temp_download_{job_id}.mp4")
    storage.download_file(out_asset["storage_path"], local_temp)

    # Return file and background task to delete the temporary download file
    from fastapi.background import BackgroundTasks
    bg = BackgroundTasks()
    def cleanup():
        if os.path.exists(local_temp):
            try:
                os.remove(local_temp)
            except Exception:
                pass
    bg.add_task(cleanup)

    return FileResponse(local_temp, media_type="video/mp4", filename=f"output_{job_id}.mp4", background=bg)


# --- Server-Sent Events (SSE) Stream for Live Progress ---
@app.get("/api/v2/jobs/{job_id}/stream")
async def job_progress_stream(job_id: str, token: str):
    # Perform manual JWT verification since EventSource doesn't support Authorization headers easily
    from backend.auth import decode_token
    payload = decode_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Unauthorized")
    user_id = payload["sub"]

    job = db.get_edit_job_for_user(job_id, user_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    from sse_starlette.sse import EventSourceResponse
    async def event_generator():
        last_status = None
        last_progress = -1
        while True:
            # Poll database for status and steps
            j = db.get_edit_job(job_id)
            if not j:
                break
            steps = db.get_agent_steps(job_id)
            data = {
                "status": j["status"],
                "progress": j["progress"],
                "error_message": j.get("error_message"),
                "crop_suggestion": j.get("crop_suggestion"),
                "steps": steps
            }
            import json
            yield {"data": json.dumps(data)}

            if j["status"] in ["COMPLETED", "FAILED", "WAITING_CROP_CONFIRM"]:
                # If waiting confirmation, client might handle user response and re-poll.
                # Let's pause yielding until user choice is resolved, or simply loop slower.
                if j["status"] != "WAITING_CROP_CONFIRM":
                    break

            await asyncio.sleep(1)

    return EventSourceResponse(event_generator())


# Serve static web dashboard files
# Motionity is vendored under its MIT license as an advanced interactive
# motion-graphics studio. Mount it before the catch-all frontend route.
app.mount(
    "/motionity",
    StaticFiles(directory="third_party/motionity/src", html=True),
    name="motionity",
)
app.mount("/", StaticFiles(directory="frontend", html=True), name="static")
