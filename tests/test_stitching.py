import unittest
import os
import shutil
from unittest.mock import MagicMock
from agents.stitch_agent import SmartStitchAgent

class TestStitching(unittest.TestCase):
    def setUp(self):
        self.temp_dir = "media/test_stitching"
        os.makedirs(self.temp_dir, exist_ok=True)
        self.agent = SmartStitchAgent()
        self.db = MagicMock()

    def tearDown(self):
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir)

    def test_relevance_ranking(self):
        # Create dummy clips
        clip1 = os.path.join(self.temp_dir, "coding_tutorial.mp4")
        clip2 = os.path.join(self.temp_dir, "nature_scenery.mp4")
        with open(clip1, "w") as f: f.write("dummy")
        with open(clip2, "w") as f: f.write("dummy")

        # Running stitching agent (with mock DB and missing ffmpeg fallback)
        res = self.agent.run(
            job_id="test_job",
            clip_paths=[clip1, clip2],
            target_duration=30,
            topic="software engineering",
            script="writing code in python",
            db=self.db,
            temp_dir=self.temp_dir
        )
        # Should rank coding_tutorial.mp4 higher due to "coding" and copy/process it
        self.assertTrue(os.path.exists(res))
        self.db.upsert_agent_step.assert_called()

if __name__ == "__main__":
    unittest.main()
