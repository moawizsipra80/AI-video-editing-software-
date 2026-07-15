# AI Video Editor - Milestone 1

An offline-first, local AI-powered video editing backend. This milestone establishes the core landscape-to-vertical crop and export pipeline.

---

## Prerequisites & Installation

### 1. Python Environment
Ensure you have Python 3.8+ installed. 
Install the required dependencies from the project root:
```powershell
pip install -r backend/requirements.txt
```

### 2. FFmpeg & ffprobe Installation
FFmpeg and ffprobe must be installed on your machine and added to your system `PATH`.

#### Windows (using winget)
Run in PowerShell as Administrator:
```powershell
winget install --id=Gyan.FFmpeg
```
*(Make sure to open a new terminal window after installation so the PATH changes take effect).*

#### macOS (using Homebrew)
```bash
brew install ffmpeg
```

#### Linux (Debian/Ubuntu)
```bash
sudo apt update
sudo apt install ffmpeg
```

Verify FFmpeg is correctly installed by running:
```powershell
ffmpeg -version
ffprobe -version
```

---

## Getting Started

### 1. Launch the Backend Server
Start the local FastAPI server using `uvicorn`:
```powershell
uvicorn backend.main:app --reload
```
The server will run at: `http://127.0.0.1:8000`

On startup, the server automatically creates the SQLite database and directory structure under:
* `database/projects.db`
* `media/uploads/`
* `media/outputs/`
* `media/temp/`

---

## API Testing Guide

### 1. Upload a Video
Upload a landscape MP4 file to register a new editing job.

**PowerShell:**
```powershell
$result = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/jobs?target_format=vertical" `
  -Method Post `
  -Form @{ file = Get-Item "C:\path\to\your\landscape_video.mp4" }
$result | ConvertTo-Json
```

**cURL / bash:**
```bash
curl -X POST "http://127.0.0.1:8000/api/jobs?target_format=vertical" \
  -F "file=@/path/to/your/landscape_video.mp4"
```

Save the `id` from the JSON response (e.g., `5db96f7c-783a-44fe-a28a-1335cb99478f`).

---

### 2. Trigger Processing
Start the background cropping and scaling pipeline using the job ID.

**PowerShell:**
```powershell
$job_id = "your-job-id-here"
$result = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/jobs/$job_id/process" -Method Post
$result | ConvertTo-Json
```

**cURL / bash:**
```bash
curl -X POST "http://127.0.0.1:8000/api/jobs/your-job-id-here/process"
```

---

### 3. Check Job Status
Query the status, progress, and metadata of the job.

**PowerShell:**
```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/jobs/$job_id" -Method Get | ConvertTo-Json
```

**cURL / bash:**
```bash
curl -X GET "http://127.0.0.1:8000/api/jobs/your-job-id-here"
```

*Expected Statuses: `PENDING` -> `PROCESSING` -> `COMPLETED` or `FAILED`.*

---

### 4. Download Completed Video
Once status is `COMPLETED`, download the final vertical video.

**PowerShell:**
```powershell
Invoke-WebRequest -Uri "http://127.0.0.1:8000/api/jobs/$job_id/download" -OutFile "vertical_output.mp4"
```

**cURL / bash:**
```bash
curl -o vertical_output.mp4 -L "http://127.0.0.1:8000/api/jobs/your-job-id-here/download"
```

---

## Running Automated Tests

To run the full suite of unit tests (which includes mocked subprocess calls so FFmpeg isn't required to run tests):
```powershell
python -m pytest
```
