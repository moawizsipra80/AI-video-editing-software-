import unittest
import os
import cv2
import numpy as np
import shutil
from unittest.mock import patch, MagicMock

from backend.schemas import VideoMetadata
from agents.formatting_agent import FormattingAgent
from backend.database_repo import SQLiteDatabaseRepository
from backend.storage_service import LocalStorageProvider
from backend.queue_service import QueueService
from backend.rendering_service import FFmpegRenderingService
from backend.worker import process_single_job

class TestMilestone2(unittest.TestCase):
    
    @classmethod
    def setUpClass(cls):
        # Create a sample vertical video for integration testing
        cls.vertical_video_path = "sample_vertical_input.mp4"
        cls.create_dummy_video(cls.vertical_video_path, width=1080, height=1920)
        
        # Ensure landscape video exists
        cls.landscape_video_path = "sample_landscape.mp4"
        if not os.path.exists(cls.landscape_video_path):
            cls.create_dummy_video(cls.landscape_video_path, width=1920, height=1080)

    @classmethod
    def tearDownClass(cls):
        # Clean up generated source videos
        if os.path.exists(cls.vertical_video_path):
            os.remove(cls.vertical_video_path)
        # Note: we can keep sample_landscape.mp4 for manual usage if needed

    @staticmethod
    def create_dummy_video(path: str, width: int, height: int, duration_frames=30):
        fourcc = cv2.VideoWriter_fourcc(*'mp4v')
        out = cv2.VideoWriter(path, fourcc, 30, (width, height))
        for i in range(duration_frames):
            frame = np.zeros((height, width, 3), dtype=np.uint8)
            # Draw simple circle
            cv2.circle(frame, (width // 2, height // 2), min(width, height) // 4, (0, 0, 255), -1)
            cv2.putText(frame, f"Frame {i}", (50, 100), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
            out.write(frame)
        out.release()

    def setUp(self):
        # Use isolated test DB and local storage bucket
        self.db = SQLiteDatabaseRepository("database/test_milestone2.db")
        self.db.init_db(force_recreate=True)
        import backend.database_repo
        backend.database_repo._db_instance = self.db
        self.storage = LocalStorageProvider("media/test_buckets")
        
        # Create a default project
        self.db.create_user("testuser", "test@example.com", "password", "user-123")
        self.project = self.db.create_project("Test Project", "user-123")

    def tearDown(self):
        # Clean up test database and storage folders
        import gc
        gc.collect()
        if os.path.exists("database/test_milestone2.db"):
            try:
                os.remove("database/test_milestone2.db")
            except Exception as e:
                print(f"Warning: Could not remove test DB: {e}")
        if os.path.exists("media/test_buckets"):
            shutil.rmtree("media/test_buckets")

    # 1. AUTOMATED TESTS FOR ALL ORIENTATION COMBINATIONS
    def test_orientation_combos(self):
        agent_original = FormattingAgent(target_format="original")
        agent_landscape = FormattingAgent(target_format="landscape")
        agent_vertical = FormattingAgent(target_format="vertical")

        meta_landscape = VideoMetadata(width=1920, height=1080, duration=5.0, fps=30.0, codec="h264")
        meta_vertical = VideoMetadata(width=1080, height=1920, duration=5.0, fps=30.0, codec="h264")

        # Landscape to Landscape
        plan = agent_landscape.generate_edit_plan("input.mp4", meta_landscape)
        self.assertFalse(plan.blurred_background)
        self.assertIsNone(plan.crop)
        self.assertEqual(plan.output_settings.width, 1280)
        self.assertEqual(plan.output_settings.height, 720)

        # Landscape to Vertical
        plan = agent_vertical.generate_edit_plan("input.mp4", meta_landscape)
        self.assertFalse(plan.blurred_background)
        self.assertIsNotNone(plan.crop)
        self.assertEqual(plan.crop.width, 607) # center crop
        self.assertEqual(plan.output_settings.width, 720)
        self.assertEqual(plan.output_settings.height, 1280)

        # Vertical to Vertical
        plan = agent_vertical.generate_edit_plan("input.mp4", meta_vertical)
        self.assertFalse(plan.blurred_background)
        self.assertIsNone(plan.crop)
        self.assertEqual(plan.output_settings.width, 720)
        self.assertEqual(plan.output_settings.height, 1280)

        # Vertical to Landscape (Blurred Background)
        plan = agent_landscape.generate_edit_plan("input.mp4", meta_vertical)
        self.assertTrue(plan.blurred_background)
        self.assertIsNone(plan.crop)
        self.assertEqual(plan.output_settings.width, 1280)
        self.assertEqual(plan.output_settings.height, 720)

    # 2. INTEGRATION TEST: LANDSCAPE TO VERTICAL (REAL EXECUTED FFMPEG CROP)
    @patch("backend.worker.get_db")
    @patch("backend.worker.get_storage")
    def test_integration_landscape_to_vertical(self, mock_get_storage, mock_get_db):
        mock_get_db.return_value = self.db
        mock_get_storage.return_value = self.storage

        # Place input video in our storage bucket
        self.storage.upload_file(self.landscape_video_path, "uploads/landscape.mp4")
        
        # Create DB records
        asset = self.db.create_media_asset(self.project["id"], "uploads/landscape.mp4")
        job = self.db.create_edit_job(self.project["id"], "user-123", asset["id"], "vertical")
        self.db.update_edit_job(job["id"], crop_confirmed=1)
        
        # Run worker processing directly
        process_single_job(job["id"])
        
        # Retrieve job and assert success
        updated_job = self.db.get_edit_job(job["id"])
        self.assertEqual(updated_job["status"], "COMPLETED")
        self.assertEqual(updated_job["progress"], 100)
        self.assertIsNotNone(updated_job["output_asset_id"])

        output_asset = self.db.get_media_asset(updated_job["output_asset_id"])
        self.assertTrue(os.path.exists(self.storage._get_absolute_path(output_asset["storage_path"])))
        self.assertEqual(output_asset["width"], 720)
        self.assertEqual(output_asset["height"], 1280)

    # 3. INTEGRATION TEST: VERTICAL TO LANDSCAPE (REAL EXECUTED FFMPEG BLUR OVERLAY)
    @patch("backend.worker.get_db")
    @patch("backend.worker.get_storage")
    def test_integration_vertical_to_landscape(self, mock_get_storage, mock_get_db):
        mock_get_db.return_value = self.db
        mock_get_storage.return_value = self.storage

        # Place input video in our storage bucket
        self.storage.upload_file(self.vertical_video_path, "uploads/vertical.mp4")
        
        # Create DB records
        asset = self.db.create_media_asset(self.project["id"], "uploads/vertical.mp4")
        job = self.db.create_edit_job(self.project["id"], "user-123", asset["id"], "landscape")
        self.db.update_edit_job(job["id"], crop_confirmed=1)
        
        # Run worker processing directly
        process_single_job(job["id"])
        
        # Retrieve job and assert success
        updated_job = self.db.get_edit_job(job["id"])
        self.assertEqual(updated_job["status"], "COMPLETED")
        self.assertEqual(updated_job["progress"], 100)
        self.assertIsNotNone(updated_job["output_asset_id"])

        output_asset = self.db.get_media_asset(updated_job["output_asset_id"])
        self.assertTrue(os.path.exists(self.storage._get_absolute_path(output_asset["storage_path"])))
        self.assertEqual(output_asset["width"], 1280)
        self.assertEqual(output_asset["height"], 720)
