import unittest
from unittest.mock import patch, MagicMock
import subprocess
import json
import os
import tempfile

from backend.schemas import VideoMetadata, EditPlan, CropPlan, OutputSettings
from backend.metadata_extractor import extract_metadata, MetadataExtractionError
from agents.formatting_agent import FormattingAgent
from backend.database import init_db, create_job, update_job, get_job
from backend.rendering_service import FFmpegRenderingService

class TestMilestone1(unittest.TestCase):
    
    def setUp(self):
        # Isolate tests so they can never erase application users and projects.
        import backend.database
        from backend.database_repo import SQLiteDatabaseRepository
        self._original_repo = backend.database._repo
        handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._test_db_path = handle.name
        handle.close()
        backend.database._repo = SQLiteDatabaseRepository(self._test_db_path)
        backend.database._repo.init_db(force_recreate=True)

    def tearDown(self):
        import backend.database
        backend.database._repo = self._original_repo
        try:
            os.remove(self._test_db_path)
        except OSError:
            pass

    @patch("subprocess.run")
    def test_metadata_extraction_success(self, mock_run):
        # Mock successful ffprobe output
        mock_output = {
            "streams": [
                {
                    "width": 1920,
                    "height": 1080,
                    "codec_name": "h264",
                    "avg_frame_rate": "30/1"
                }
            ],
            "format": {
                "duration": "10.5"
            }
        }
        
        mock_proc = MagicMock()
        mock_proc.stdout = json.dumps(mock_output)
        mock_proc.returncode = 0
        mock_run.return_value = mock_proc
        
        metadata = extract_metadata("dummy.mp4")
        
        self.assertEqual(metadata.width, 1920)
        self.assertEqual(metadata.height, 1080)
        self.assertEqual(metadata.duration, 10.5)
        self.assertEqual(metadata.fps, 30.0)
        self.assertEqual(metadata.codec, "h264")
        
        mock_run.assert_called_once()

    @patch("subprocess.run")
    def test_metadata_extraction_failure(self, mock_run):
        # Mock ffprobe failing (raising CalledProcessError)
        mock_run.side_effect = subprocess.CalledProcessError(
            returncode=1,
            cmd="ffprobe",
            stderr="Invalid file"
        )
        
        with self.assertRaises(MetadataExtractionError):
            extract_metadata("corrupt.mp4")

    @patch("subprocess.run")
    def test_metadata_extraction_missing_ffprobe(self, mock_run):
        # Mock ffprobe not installed
        mock_run.side_effect = FileNotFoundError()
        
        with self.assertRaises(MetadataExtractionError):
            extract_metadata("dummy.mp4")

    def test_formatting_agent_crop_plan_vertical(self):
        # 1920x1080 video cropped to vertical 9:16
        metadata = VideoMetadata(
            width=1920,
            height=1080,
            duration=5.0,
            fps=30.0,
            codec="h264"
        )
        
        agent = FormattingAgent(target_format="vertical")
        edit_plan = agent.generate_edit_plan("dummy_path.mp4", metadata)
        
        # Expected crop: height is 1080. width is 1080 * 9/16 = 607.
        # X offset is (1920 - 607) // 2 = 656.
        self.assertEqual(edit_plan.crop.width, 607)
        self.assertEqual(edit_plan.crop.height, 1080)
        self.assertEqual(edit_plan.crop.x_offset, 656)
        self.assertEqual(edit_plan.crop.y_offset, 0)
        self.assertEqual(edit_plan.output_settings.width, 720)
        self.assertEqual(edit_plan.output_settings.height, 1280)
        self.assertEqual(edit_plan.output_settings.target_format, "vertical")

    def test_database_lifecycle(self):
        job_id = "test-job-uuid-1"
        video_path = "e:/uploads/test.mp4"
        target_format = "vertical"
        
        # 1. Create Job
        job = create_job(job_id, video_path, target_format)
        self.assertIsNotNone(job)
        self.assertEqual(job["id"], job_id)
        self.assertEqual(job["status"], "PENDING")
        self.assertEqual(job["progress"], 0)
        
        # 2. Update status and progress
        updated = update_job(job_id, status="PROCESSING", progress=40)
        self.assertEqual(updated["status"], "PROCESSING")
        self.assertEqual(updated["progress"], 40)
        
        # 3. Update with edit settings
        edit_plan_dict = {
            "video_path": video_path,
            "crop": {"x_offset": 656, "y_offset": 0, "width": 607, "height": 1080},
            "output_settings": {"target_format": "vertical", "width": 720, "height": 1280}
        }
        updated = update_job(job_id, settings=edit_plan_dict)
        self.assertEqual(updated["settings"]["crop"]["x_offset"], 656)
        self.assertEqual(updated["settings"]["output_settings"]["width"], 720)
        
        # 4. Read Job
        fetched = get_job(job_id)
        self.assertEqual(fetched["id"], job_id)
        self.assertEqual(fetched["status"], "PROCESSING")

    def test_ffmpeg_command_construction(self):
        edit_plan = EditPlan(
            video_path="input.mp4",
            crop=CropPlan(x_offset=100, y_offset=200, width=500, height=600),
            output_settings=OutputSettings(target_format="vertical", width=720, height=1280)
        )
        
        cmd = FFmpegRenderingService.build_ffmpeg_command(edit_plan, "output.mp4")
        
        # Assert structure of FFmpeg command
        self.assertIn("ffmpeg", cmd)
        self.assertIn("-y", cmd)
        self.assertIn("input.mp4", cmd)
        self.assertIn("output.mp4", cmd)
        
        # Filter string check
        vf_index = cmd.index("-vf")
        filter_str = cmd[vf_index + 1]
        self.assertEqual(filter_str, "crop=500:600:100:200,scale=720:1280")

    @patch("subprocess.run")
    def test_rendering_service_success(self, mock_run):
        edit_plan = EditPlan(
            video_path="input.mp4",
            crop=CropPlan(x_offset=100, y_offset=200, width=500, height=600),
            output_settings=OutputSettings(target_format="vertical", width=720, height=1280)
        )
        
        mock_run.return_value = MagicMock(returncode=0)
        progress_calls = []
        def progress_cb(progress):
            progress_calls.append(progress)
            
        FFmpegRenderingService.render(edit_plan, "output.mp4", update_progress_cb=progress_cb)
        
        self.assertEqual(progress_calls, [10, 30, 50, 100])
        mock_run.assert_called_once()

    @patch("subprocess.run")
    def test_rendering_service_failure(self, mock_run):
        edit_plan = EditPlan(
            video_path="input.mp4",
            crop=CropPlan(x_offset=100, y_offset=200, width=500, height=600),
            output_settings=OutputSettings(target_format="vertical", width=720, height=1280)
        )
        
        mock_run.side_effect = subprocess.CalledProcessError(
            returncode=1,
            cmd="ffmpeg",
            stderr="FFmpeg crop filter error"
        )
        
        from backend.rendering_service import RenderingError
        with self.assertRaises(RenderingError):
            FFmpegRenderingService.render(edit_plan, "output.mp4")
