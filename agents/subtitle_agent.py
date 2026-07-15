"""
Agent 3: Subtitle Generator
Uses local OpenAI Whisper (tiny model) to transcribe audio and generate SRT subtitles.
Optionally burns subtitles into the video track.
"""
import os
import logging
import subprocess
import tempfile
import shutil

logger = logging.getLogger("SubtitleAgent")


class SubtitleAgent:
    """
    Transcribes speech using Whisper (tiny model, no API key needed),
    produces a .srt file, and optionally burns subtitles into the video.
    """
    name = "Subtitle Generator"

    def run(self, job_id: str, input_path: str, output_path: str, db,
            burn_subtitles: bool = True, caption_color: str = "yellow",
            caption_language: str = "english") -> dict:
        """
        Transcribe audio and produce subtitled output video.
        Returns: {'srt_path': ..., 'output_path': ...}
        """
        db.upsert_agent_step(job_id, self.name, "RUNNING", 10,
                             "Loading Whisper model (tiny)...")
        logger.info(f"[SubtitleAgent] Transcribing speech. Custom Color: {caption_color}, Language: {caption_language}")

        try:
            import whisper
            db.upsert_agent_step(job_id, self.name, "RUNNING", 30,
                                 "Transcribing audio with Whisper tiny model...")
            model = whisper.load_model("tiny")
        except Exception as e:
            logger.warning(f"[SubtitleAgent] Whisper import or load failed. Skipping subtitles: {e}")
            db.upsert_agent_step(job_id, self.name, "SKIPPED", 100,
                                 f"Whisper initialization failed (skipping): {e}")
            shutil.copy2(input_path, output_path)
            return {"srt_path": None, "output_path": output_path, "skipped": True}

        try:
            transcribe_options = {"word_timestamps": True}
            if caption_language.lower() == "english":
                # Whisper's translate task converts Urdu and other supported
                # speech directly into English captions locally. This is not
                # an external text translation request.
                transcribe_options.update({
                    "task": "translate",
                    "initial_prompt": "Translate Urdu or Roman Urdu speech into natural English.",
                })
            result = model.transcribe(input_path, **transcribe_options)
            segments = [
                {"start": float(s["start"]), "end": float(s["end"]), "text": str(s["text"]).strip()}
                for s in result.get("segments", []) if str(s.get("text", "")).strip()
            ]

            # 1. Write ASS subtitle file
            ass_path = input_path.replace(".mp4", ".ass")
            _write_ass_word_by_word(result["segments"], ass_path, caption_color, caption_language)
            logger.info(f"[SubtitleAgent] ASS written to {ass_path}")
            db.upsert_agent_step(job_id, self.name, "RUNNING", 70,
                                 f"Transcription complete ({len(result['segments'])} segments). Burning subtitles...")

            # 2. Burn subtitles ONLY if burn_subtitles (caption_enabled) is True
            if burn_subtitles:
                # Escape path for ffmpeg subtitles filter (Windows backslash issue)
                safe_ass = ass_path.replace("\\", "/").replace(":", "\\:")
                cmd = [
                    "ffmpeg", "-y", "-i", input_path,
                    "-vf", f"ass='{safe_ass}'",
                    "-c:v", "libx264", "-c:a", "copy",
                    output_path
                ]
                result_proc = subprocess.run(cmd, capture_output=True, text=True)
                if result_proc.returncode != 0:
                    logger.warning(f"[SubtitleAgent] Burn failed, copying original: {result_proc.stderr[-200:]}")
                    shutil.copy2(input_path, output_path)
            else:
                logger.info("[SubtitleAgent] Subtitles generation disabled by user. Passing video through without burning.")
                shutil.copy2(input_path, output_path)

            db.upsert_agent_step(job_id, self.name, "DONE", 100,
                                 "Subtitles generated and embedded.",
                                 {"srt_path": ass_path, "segments": segments})
            return {"srt_path": ass_path, "output_path": output_path, "skipped": False,
                    "text": result.get("text", ""), "segments": segments}

        except Exception as e:
            logger.warning(f"[SubtitleAgent] Failed or skipped: {e}", exc_info=True)
            msg = "Whisper transcription skipped (FFmpeg/Whisper missing)." if "ffmpeg" in str(e).lower() or isinstance(e, FileNotFoundError) else f"Subtitle generation skipped: {e}"
            db.upsert_agent_step(job_id, self.name, "SKIPPED", 100, msg)
            shutil.copy2(input_path, output_path)
            return {"srt_path": None, "output_path": output_path, "skipped": True}


def transliterate_urdu_to_roman(urdu_text: str) -> str:
    """Phone-based mapping to convert Urdu script to readable Roman Urdu (phonetics)."""
    mapping = {
        'ا': 'a', 'ب': 'b', 'پ': 'p', 'ت': 't', 'ٹ': 't', 'ث': 's', 'ج': 'j', 'چ': 'ch',
        'ح': 'h', 'خ': 'kh', 'د': 'd', 'ڈ': 'd', 'ذ': 'z', 'ر': 'r', 'ڑ': 'r', 'ز': 'z',
        'ژ': 'zh', 'س': 's', 'ش': 'sh', 'ص': 's', 'ض': 'z', 'ط': 't', 'ظ': 'z', 'ع': 'a',
        'غ': 'gh', 'ف': 'f', 'ق': 'q', 'ک': 'k', 'گ': 'g', 'ل': 'l', 'م': 'm', 'ن': 'n',
        'و': 'w', 'ہ': 'h', 'ھ': 'h', 'ی': 'y', 'ے': 'e', 'ں': 'n', 'آ': 'aa', 'ء': 'e',
        'ُ': 'u', 'ِ': 'i', 'َ': 'a'
    }
    words = urdu_text.split()
    roman_words = []
    for word in words:
        roman_word = "".join(mapping.get(char, char) for char in word)
        # Clean up some common transliteration styles to make it more readable
        roman_word = roman_word.replace("sh", "sh").replace("kh", "kh")
        roman_words.append(roman_word)
    return " ".join(roman_words)


def _write_ass_word_by_word(segments: list, path: str, color: str, language: str):
    """Convert Whisper segments to ASS format, applying custom styles and translations."""
    color_map = {
        "yellow": "&H0000FFFF",
        "white": "&H00FFFFFF",
        "green": "&H0000E600",
        "cyan": "&H00FFFF00"
    }
    primary_color = color_map.get(color.lower(), "&H0000FFFF")

    with open(path, "w", encoding="utf-8") as f:
        f.write("[Script Info]\nScriptType: v4.00+\nPlayResX: 640\nPlayResY: 360\n\n")
        f.write("[V4+ Styles]\n")
        f.write("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n")
        f.write(f"Style: Default,Impact,32,{primary_color},&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,4.0,1.5,2,10,10,130,1\n\n")
        f.write("[Events]\n")
        f.write("Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
        
        target_lang = language.lower()

        for seg in segments:
            seg_start = seg["start"]
            seg_end = seg["end"]
            duration = max(0.1, seg_end - seg_start)
            segment_text = seg["text"].strip()

            # Translate segment if needed
            if target_lang != "english" and segment_text:
                try:
                    from deep_translator import GoogleTranslator
                    lang_code_map = {
                        "hindi": "hi",
                        "urdu": "ur",
                        "roman urdu": "ur"
                    }
                    lang_code = lang_code_map.get(target_lang, "en")
                    if lang_code != "en":
                        translated = GoogleTranslator(source='auto', target=lang_code).translate(segment_text)
                        if translated:
                            if target_lang == "roman urdu":
                                segment_text = transliterate_urdu_to_roman(translated)
                            else:
                                segment_text = translated
                except Exception as ex:
                    logger.warning(f"Translation failed, falling back to original: {ex}")

            # Split text equally among the segment timeline to maintain word-by-word style
            seg_text_words = segment_text.split()
            if not seg_text_words:
                continue

            word_dur = duration / len(seg_text_words)
            for idx, w_str in enumerate(seg_text_words):
                w_start = seg_start + (idx * word_dur)
                w_end = w_start + word_dur
                start = _fmt_time_ass(w_start)
                end = _fmt_time_ass(w_end)
                text = w_str.strip().upper()
                if text:
                    f.write(f"Dialogue: 0,{start},{end},Default,,0,0,0,,{text}\n")


def _fmt_time_ass(seconds: float) -> str:
    """Format seconds as H:MM:SS.cs for ASS."""
    cs = int((seconds % 1) * 100)
    s = int(seconds)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"
