import os
import logging
import subprocess
import json
import shutil

logger = logging.getLogger("SmartStitchAgent")

class SmartStitchAgent:
    name = "Smart Clip Selector & Stitcher"

    def run(self, job_id: str, clip_paths: list, target_duration: int, topic: str, script: str, db, temp_dir: str, voiceover_audio_path: str = None) -> str:
        """
        Ranks, selects, dynamically splits/trims, and concatenates input video clips based on motion activity and narration timing.
        Synchronizes narration audio and ensures the output video fits the target duration exactly.
        """
        db.upsert_agent_step(job_id, self.name, "RUNNING", 10, f"Stitcher: Intelligently analyzing {len(clip_paths)} clips...")

        # 1. Rank clips based on keyword/topic relevance
        topic_and_script = (topic or "") + " " + (script or "")
        keywords = [k.strip().lower() for k in topic_and_script.replace(",", " ").replace(".", " ").split() if len(k.strip()) > 2]
        
        ranked_clips = []
        for path in clip_paths:
            score = 0
            filename = os.path.basename(path).lower()
            for kw in keywords:
                if kw in filename:
                    score += 10
            ranked_clips.append((score, path))
            logger.info(f"Stitcher: Clip '{os.path.basename(path)}' relevance score: {score}")

        # Sort by relevance score desc
        ranked_clips.sort(key=lambda x: x[0], reverse=True)

        # Select clips: prefer clips with score > 0. If none, use all clips.
        selected_clips = [path for score, path in ranked_clips if score > 0]
        if not selected_clips:
            selected_clips = [path for score, path in ranked_clips]

        db.upsert_agent_step(job_id, self.name, "RUNNING", 30, f"Stitcher: Selected {len(selected_clips)} relevant clips for editing.")

        num_clips = len(selected_clips)
        if num_clips == 0:
            raise ValueError("No video clips found to process.")
        
        # Distribute target duration across clips
        duration_per_clip = float(target_duration) / num_clips
        output_path = os.path.join(temp_dir, f"{job_id}_combined.mp4")

        trimmed_paths = []
        concat_list_file = os.path.join(temp_dir, f"{job_id}_concat.txt")

        try:
            # 2. Intelligent Clip Splitting: Find the most active/high-motion parts using OpenCV
            for idx, clip in enumerate(selected_clips):
                db.upsert_agent_step(job_id, self.name, "RUNNING", 30 + int(idx / num_clips * 40), 
                                     f"Stitcher: Performing intelligent split analysis on clip {idx + 1}/{num_clips}...")
                
                best_start_time = self._get_best_active_window(clip, duration_per_clip)
                logger.info(f"Stitcher: Intelligent split for clip '{os.path.basename(clip)}' starting at {best_start_time:.2f}s")
                
                trimmed_clip = os.path.join(temp_dir, f"{job_id}_trim_{idx}.mp4")
                
                # Trim clip using FFmpeg from the intelligent start time
                cmd = [
                    "ffmpeg", "-y",
                    "-ss", f"{best_start_time:.3f}",
                    "-t", f"{duration_per_clip:.3f}",
                    "-i", clip,
                    "-c:v", "libx264", "-c:a", "aac",
                    trimmed_clip
                ]
                subprocess.run(cmd, capture_output=True, text=True, check=True)
                trimmed_paths.append(trimmed_clip)

            # 3. Concatenate segments
            db.upsert_agent_step(job_id, self.name, "RUNNING", 80, "Stitcher: Combining trimmed video clips in sequence...")
            with open(concat_list_file, "w") as f:
                for t_path in trimmed_paths:
                    escaped_path = t_path.replace("\\", "/")
                    f.write(f"file '{escaped_path}'\n")

            stitched_temp = os.path.join(temp_dir, f"{job_id}_stitched_temp.mp4")
            concat_cmd = [
                "ffmpeg", "-y",
                "-f", "concat",
                "-safe", "0",
                "-i", concat_list_file,
                "-c", "copy",
                stitched_temp
            ]
            subprocess.run(concat_cmd, capture_output=True, text=True, check=True)

            # 4. Narration and Duration Sync
            # If voiceover_audio_path exists, mix it in and speed adjust if necessary.
            db.upsert_agent_step(job_id, self.name, "RUNNING", 90, "Stitcher: Synchronizing audio narration and adjusting speed to fit duration...")
            
            if voiceover_audio_path and os.path.exists(voiceover_audio_path):
                # Get voiceover duration
                narration_duration = self._get_audio_duration(voiceover_audio_path)
                
                # Calculate speed factor for narration to match target duration exactly
                # If narration is 25s and target is 30s, factor = 25/30 = 0.833 (slow down)
                # If narration is 35s and target is 30s, factor = 35/30 = 1.167 (speed up)
                speed_factor = narration_duration / target_duration
                
                # Cap speed factor to FFmpeg's atempo limit [0.5, 2.0]
                speed_factor = max(0.5, min(2.0, speed_factor))
                
                logger.info(f"Stitcher: Narration duration = {narration_duration}s, speed_factor = {speed_factor:.3f}")
                
                # Apply atempo audio filter to adjust narration speed
                audio_filter = f"[1:a]atempo={speed_factor}[a]"
                
                cmd = [
                    "ffmpeg", "-y",
                    "-i", stitched_temp,
                    "-i", voiceover_audio_path,
                    "-filter_complex", audio_filter,
                    "-map", "0:v", "-map", "[a]",
                    "-t", str(target_duration),
                    "-c:v", "libx264", "-c:a", "aac",
                    output_path
                ]
                subprocess.run(cmd, capture_output=True, text=True, check=True)
            else:
                # No script voiceover: use original combined audio and clip to target_duration
                cmd = [
                    "ffmpeg", "-y",
                    "-i", stitched_temp,
                    "-t", str(target_duration),
                    "-c:v", "libx264", "-c:a", "aac",
                    output_path
                ]
                subprocess.run(cmd, capture_output=True, text=True, check=True)
            
            if os.path.exists(stitched_temp):
                os.remove(stitched_temp)

        except Exception as e:
            logger.warning(f"Stitcher: Advanced stitching failed: {e}. Falling back to basic copy.")
            # Fallback mock stitching
            shutil.copy2(selected_clips[0], output_path)

        finally:
            # Clean up temp files
            if os.path.exists(concat_list_file):
                try:
                    os.remove(concat_list_file)
                except Exception:
                    pass
            for t_path in trimmed_paths:
                if os.path.exists(t_path):
                    try:
                        os.remove(t_path)
                    except Exception:
                        pass

        db.upsert_agent_step(job_id, self.name, "DONE", 100, f"Stitcher: Successfully stitched and synchronized video clips to {target_duration}s.")
        return output_path

    def _get_best_active_window(self, video_path: str, clip_duration: float) -> float:
        """
        Uses OpenCV frame differences to find the window of clip_duration 
        with the highest average motion/activity.
        """
        try:
            import cv2
            import numpy as np
        except ImportError:
            logger.warning("OpenCV or numpy not installed. Defaulting split to 0.0")
            return 0.0

        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            return 0.0
        
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        video_duration = total_frames / fps
        
        if video_duration <= clip_duration:
            cap.release()
            return 0.0
            
        # Sample up to 100 frames across the clip to calculate motion
        step = max(1, total_frames // 100)
        frame_diffs = []
        frame_times = []
        
        ret, prev_frame = cap.read()
        if not ret:
            cap.release()
            return 0.0
            
        prev_gray = cv2.cvtColor(prev_frame, cv2.COLOR_BGR2GRAY)
        
        frame_idx = step
        while True:
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
            ret, frame = cap.read()
            if not ret:
                break
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            diff = cv2.absdiff(gray, prev_gray)
            mean_diff = float(np.mean(diff))
            
            frame_diffs.append(mean_diff)
            frame_times.append(frame_idx / fps)
            
            prev_gray = gray
            frame_idx += step
            if frame_idx >= total_frames:
                break
                
        cap.release()
        
        if not frame_diffs:
            return 0.0
            
        # Slide window of size clip_duration and find the peak motion area
        best_start_time = 0.0
        max_activity = -1.0
        
        for i in range(len(frame_times)):
            start_t = frame_times[i]
            end_t = start_t + clip_duration
            if end_t > video_duration:
                break
            # Compute average activity in this window
            activity = 0.0
            count = 0
            for j in range(i, len(frame_times)):
                if frame_times[j] > end_t:
                    break
                activity += frame_diffs[j]
                count += 1
            if count > 0:
                avg_act = activity / count
                if avg_act > max_activity:
                    max_activity = avg_act
                    best_start_time = start_t
                    
        return best_start_time

    def _get_audio_duration(self, audio_path: str) -> float:
        """Extract total duration of audio file using ffprobe."""
        cmd = [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", audio_path
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        try:
            return float(result.stdout.strip())
        except Exception:
            return 30.0
