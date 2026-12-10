"""Unit tests for WebVTT subtitle generation and timestamp formatting."""

from app.services.subtitle_service import build_cues_from_transcribe, render_webvtt
from app.utils.timestamps import format_vtt_timestamp


def test_format_vtt_timestamp():
    assert format_vtt_timestamp(0.0) == "00:00:00.000"
    assert format_vtt_timestamp(0.5) == "00:00:00.500"
    assert format_vtt_timestamp(65.125) == "00:01:05.125"
    assert format_vtt_timestamp(3661.9) == "01:01:01.900"


def test_build_cues_sentence_grouping_and_non_overlapping():
    transcribe_json = {
        "results": {
            "items": [
                {"start_time": "0.50", "end_time": "0.90", "alternatives": [{"content": "Hello"}], "type": "pronunciation"},
                {"alternatives": [{"content": ","}], "type": "punctuation"},
                {"start_time": "1.00", "end_time": "1.50", "alternatives": [{"content": "welcome"}], "type": "pronunciation"},
                {"start_time": "1.55", "end_time": "2.10", "alternatives": [{"content": "everyone"}], "type": "pronunciation"},
                {"alternatives": [{"content": "."}], "type": "punctuation"},
                {"start_time": "2.50", "end_time": "2.90", "alternatives": [{"content": "Today"}], "type": "pronunciation"},
                {"start_time": "3.00", "end_time": "3.50", "alternatives": [{"content": "we"}], "type": "pronunciation"},
                {"start_time": "3.55", "end_time": "4.20", "alternatives": [{"content": "learn"}], "type": "pronunciation"},
                {"alternatives": [{"content": "."}], "type": "punctuation"},
            ]
        }
    }
    cues = build_cues_from_transcribe(transcribe_json, max_chars_per_line=42, max_lines=2)
    assert len(cues) == 2
    assert cues[0].text == "Hello, welcome everyone."
    assert cues[1].text == "Today we learn."
    assert cues[0].end <= cues[1].start

    vtt = render_webvtt(cues)
    assert vtt.startswith("WEBVTT\n\n")
    assert "00:00:00.500 --> 00:00:02.100" in vtt
    assert "00:00:02.500 --> 00:00:04.200" in vtt


def test_empty_speech_produces_valid_empty_webvtt():
    cues = build_cues_from_transcribe({"results": {"items": []}})
    assert cues == []
    vtt = render_webvtt(cues)
    assert vtt == "WEBVTT\n"
