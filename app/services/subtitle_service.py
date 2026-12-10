"""WebVTT subtitle generator from Amazon Transcribe word-level JSON output."""

import json
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from app.core.config import Settings, get_settings
from app.core.logging import get_logger, log_event
from app.services.s3_service import S3Service
from app.utils.timestamps import format_vtt_timestamp

logger = get_logger(__name__)

SENTENCE_END_PUNCTUATION = {".", "?", "!"}
CLAUSE_PUNCTUATION = {",", ";", ":"}


@dataclass
class SubtitleCue:
    start: float
    end: float
    text: str


def _wrap_lines(words: List[str], max_chars_per_line: int, max_lines: int) -> str:
    """Wrap words into at most max_lines lines without exceeding max_chars_per_line."""
    lines: List[str] = []
    current = ""
    for word in words:
        candidate = word if not current else f"{current} {word}"
        if len(candidate) <= max_chars_per_line:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
            if len(lines) == max_lines - 1:
                # Put remaining words on the last allowed line
                continue
    if current:
        lines.append(current)

    if len(lines) > max_lines:
        merged_last = " ".join(lines[max_lines - 1 :])
        lines = lines[: max_lines - 1] + [merged_last]
    return "\n".join(lines)


def build_cues_from_transcribe(
    transcribe_json: Dict[str, Any],
    max_chars_per_line: int = 42,
    max_lines: int = 2,
    max_cue_duration: float = 6.0,
) -> List[SubtitleCue]:
    """Convert Amazon Transcribe JSON items into non-overlapping sentence-level SubtitleCues."""
    items = transcribe_json.get("results", {}).get("items", [])
    if not items:
        return []

    max_cue_chars = max_chars_per_line * max_lines
    cues: List[SubtitleCue] = []

    buf_words: List[str] = []
    buf_start: Optional[float] = None
    buf_end: Optional[float] = None

    def flush_cue() -> None:
        nonlocal buf_words, buf_start, buf_end
        if not buf_words or buf_start is None or buf_end is None:
            buf_words = []
            buf_start = None
            buf_end = None
            return
        end_ts = max(buf_end, buf_start + 0.4)
        text = _wrap_lines(buf_words, max_chars_per_line, max_lines)
        cues.append(SubtitleCue(start=buf_start, end=end_ts, text=text))
        buf_words = []
        buf_start = None
        buf_end = None

    for item in items:
        item_type = item.get("type")
        alternatives = item.get("alternatives") or []
        if not alternatives:
            continue
        content = alternatives[0].get("content", "")
        if not content:
            continue

        if item_type == "punctuation":
            if buf_words:
                buf_words[-1] = f"{buf_words[-1]}{content}"
            if content in SENTENCE_END_PUNCTUATION:
                flush_cue()
            elif content in CLAUSE_PUNCTUATION and len(" ".join(buf_words)) >= max_chars_per_line:
                flush_cue()
            continue

        # Pronunciation token with timestamps
        start_str = item.get("start_time")
        end_str = item.get("end_time")
        if start_str is None or end_str is None:
            continue

        word_start = float(start_str)
        word_end = float(end_str)

        if buf_start is None:
            buf_start = word_start

        projected_len = len(" ".join(buf_words + [content]))
        projected_dur = word_end - buf_start
        gap = (word_start - buf_end) if buf_end is not None else 0.0

        # Break on long pause (> 1.2s), char budget, or duration budget
        if buf_words and (gap > 1.2 or projected_len > max_cue_chars or projected_dur > max_cue_duration):
            flush_cue()
            buf_start = word_start

        buf_words.append(content)
        buf_end = word_end

    flush_cue()

    # Guarantee strictly non-overlapping timestamps
    for idx in range(len(cues) - 1):
        if cues[idx].end > cues[idx + 1].start:
            cues[idx].end = max(cues[idx].start + 0.1, cues[idx + 1].start)

    return cues


def render_webvtt(cues: List[SubtitleCue]) -> str:
    """Render SubtitleCue list into a valid WebVTT (.vtt) string."""
    lines = ["WEBVTT", ""]
    for cue in cues:
        lines.append(f"{format_vtt_timestamp(cue.start)} --> {format_vtt_timestamp(cue.end)}")
        lines.append(cue.text)
        lines.append("")
    return "\n".join(lines)


class SubtitleService:
    """Generates and stores WebVTT subtitles from Amazon Transcribe JSON."""

    def __init__(self, settings: Optional[Settings] = None, s3_service: Optional[S3Service] = None):
        self.settings = settings or get_settings()
        self.s3 = s3_service or S3Service(self.settings)

    def generate_vtt_from_transcribe_s3(
        self,
        video_id: str,
        language: str,
        transcription_s3_key: str,
    ) -> str:
        """Read transcription JSON from S3, generate WebVTT, and upload .vtt to S3."""
        raw = self.s3.get_bytes(transcription_s3_key)
        data = json.loads(raw.decode("utf-8"))

        cues = build_cues_from_transcribe(
            transcribe_json=data,
            max_chars_per_line=self.settings.subtitle_max_chars_per_line,
            max_lines=self.settings.subtitle_max_lines,
        )
        vtt_content = render_webvtt(cues)
        subtitle_key = self.s3.build_subtitle_key(video_id, language)
        self.s3.put_bytes(subtitle_key, vtt_content.encode("utf-8"), content_type="text/vtt; charset=utf-8")

        log_event(
            logger,
            20,
            "subtitle_vtt_generated",
            video_id=video_id,
            language=language,
            cue_count=len(cues),
            s3_key=subtitle_key,
        )
        return subtitle_key
