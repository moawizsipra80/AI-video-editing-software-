from backend.database_repo import SQLiteDatabaseRepository

_repo = SQLiteDatabaseRepository()

def init_db(force_recreate: bool = False):
    _repo.init_db(force_recreate)

def create_job(job_id: str, video_path: str, target_format: str) -> dict:
    # Ensure default project exists
    project = _repo.get_project("default-project")
    if not project:
        if not _repo.get_user_by_id("default-user"):
            _repo.create_user("default-user", "default@example.com", "default-password", "default-user")
        project = _repo.create_project("Default Project", "default-user", "default-project")
    
    # Ensure input media asset exists
    asset_id = f"asset-{job_id}"
    asset = _repo.get_media_asset(asset_id)
    if not asset:
        asset = _repo.create_media_asset(project["id"], video_path, asset_id)
        
    job = _repo.create_edit_job(
        project_id=project["id"],
        user_id=project["user_id"],
        input_asset_id=asset["id"],
        target_format=target_format,
        job_id=job_id
    )
    if job:
        job["settings"] = job.get("edit_plan")
    return job

def update_job(job_id: str, **kwargs) -> dict:
    if "settings" in kwargs:
        kwargs["edit_plan"] = kwargs.pop("settings")
    job = _repo.update_edit_job(job_id, **kwargs)
    if job:
        job["settings"] = job.get("edit_plan")
    return job

def get_job(job_id: str) -> dict:
    job = _repo.get_edit_job(job_id)
    if job:
        job["settings"] = job.get("edit_plan")
    return job
