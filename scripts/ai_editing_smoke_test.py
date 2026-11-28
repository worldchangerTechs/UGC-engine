"""Offline FFmpeg integration test for multi-clip AI editing (Gemini is stubbed)."""
from __future__ import annotations
import json, os, subprocess, sys, tempfile, types
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# The Google SDK is not needed for this offline test; provide the minimal import surface.
try:
    from google import genai  # noqa: F401
except Exception:
    google_mod=types.ModuleType("google"); google_mod.__path__=[]
    genai_mod=types.ModuleType("google.genai"); genai_mod.__path__=[]; genai_mod.Client=lambda **_kwargs: None
    types_mod=types.ModuleType("google.genai.types")
    types_mod.Part=types.SimpleNamespace(from_bytes=lambda **kwargs: kwargs)
    types_mod.GenerateContentConfig=lambda **kwargs: kwargs
    types_mod.GenerateVideosConfig=lambda **kwargs: kwargs
    genai_mod.types=types_mod; google_mod.genai=genai_mod
    sys.modules.update({"google":google_mod,"google.genai":genai_mod,"google.genai.types":types_mod})

from ugc_engine import studio


def run(command):
    subprocess.run(command, check=True, capture_output=True)


def main():
    if not __import__("shutil").which("ffmpeg") or not __import__("shutil").which("ffprobe"):
        raise SystemExit("FFmpeg and ffprobe are required for this test")
    with tempfile.TemporaryDirectory(prefix="ugc_ai_edit_smoke_") as temp:
        root=Path(temp); studio.OUT=root
        clips=[]
        for index, color in enumerate(("red","blue"),1):
            clip=root/f"clip_{index}.mp4"
            run(["ffmpeg","-y","-f","lavfi","-i",f"color=c={color}:s=640x360:d=3:r=30","-f","lavfi","-i","sine=frequency=440:duration=3","-shortest","-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac",str(clip)])
            clips.append(clip)
        merged=root/"merged.mp4"; logs=[]
        studio._merge_source_clips(clips,merged,logs.append)
        metadata=studio._probe_video(merged)
        assert 5.8 <= metadata["duration"] <= 6.2 and metadata["has_audio"]

        # Mock Gemini vision to return a deliberate hook-first (non-chronological) sequence.
        class Response:
            text=json.dumps({"title":"Order test","creative_direction":"Hook first","segments":[
                {"start":3.0,"end":5.0,"reason":"Second source opens the edit"},
                {"start":0.0,"end":2.0,"reason":"First source closes the edit"}],
                "hook":"A strong opening","cta":"Try it","captions_context":"Two product shots"})
        class Models:
            def generate_content(self, **_kwargs): return Response()
        studio._c=lambda: types.SimpleNamespace(models=Models())
        plan=studio._analyse_footage(merged,metadata,"Make a hook-first UGC ad",logs.append)
        assert plan["segments"][0]["start"]==3.0, plan["segments"]
        assert plan["segments"][1]["start"]==0.0, plan["segments"]

        output=root/"vertical_720.mp4"
        studio._render_edit(merged,output,plan["segments"],True,logs.append,"warm","vertical_720","fade")
        rendered=studio._probe_video(output)
        assert rendered["width"]==720 and rendered["height"]==1280 and rendered["has_audio"]
        assert 3.8 <= rendered["duration"] <= 4.3, rendered

        subtitles=root/"captions.srt"
        subtitles.write_text("1\n00:00:00,000 --> 00:00:01,500\nUGC editing smoke test\n",encoding="utf-8")
        studio._burn_subtitles(output,subtitles,"smoke",logs.append)
        final=studio._probe_video(output)
        assert final["width"]==720 and final["height"]==1280
        print("AI editing integration smoke test: PASS")
        print("- multi-file normalization and combined source")
        print("- AI-directed creative sequence order retained")
        print("- colour treatment, fades, vertical export and source audio")
        print("- timed subtitle burn-in")


if __name__=="__main__": main()
