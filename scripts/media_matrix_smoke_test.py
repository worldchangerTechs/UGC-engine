"""FFmpeg export/voiceover integration test; Edge TTS is locally stubbed."""
from __future__ import annotations
import os, shutil, subprocess, sys, tempfile, types
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
# The test does not require the Google SDK because it exercises only FFmpeg helpers.
google=types.ModuleType('google'); google.__path__=[]
genai=types.ModuleType('google.genai'); genai.__path__=[]
gtypes=types.ModuleType('google.genai.types'); gtypes.Part=types.SimpleNamespace(from_bytes=lambda **kw:kw); gtypes.GenerateContentConfig=lambda **kw:kw; gtypes.GenerateVideosConfig=lambda **kw:kw
genai.types=gtypes; google.genai=genai
sys.modules.update({'google':google,'google.genai':genai,'google.genai.types':gtypes})
from ugc_engine import studio

def run(cmd): subprocess.run(cmd,check=True,capture_output=True)
def probe(path): return studio._probe_video(Path(path))
def main():
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'): raise SystemExit('FFmpeg and ffprobe are required')
    with tempfile.TemporaryDirectory(prefix='ugc-media-matrix-') as td:
        root=Path(td); studio.OUT=root; src=root/'sample.mp4'
        run(['ffmpeg','-y','-f','lavfi','-i','testsrc2=size=640x360:rate=30:duration=3','-f','lavfi','-i','sine=frequency=440:duration=3','-shortest','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',str(src)])
        expected={'vertical_1080':(1080,1920),'vertical_720':(720,1280),'square_1080':(1080,1080),'landscape_1080':(1920,1080)}
        for preset,dims in expected.items():
            out=root/f'{preset}.mp4'; studio._render_edit(src,out,[{'start':0,'end':2.5}],True,lambda _:None,'warm',preset,'cut')
            m=probe(out); assert (m['width'],m['height'])==dims,(preset,m)
            assert m['has_audio'] and abs(m['duration']-2.5)<0.25,(preset,m)
        class Communicate:
            def __init__(self,text,voice,rate,pitch,volume): pass
            async def save(self,audio_path,subtitle_path):
                run(['ffmpeg','-y','-f','lavfi','-i','sine=frequency=880:duration=2','-q:a','5',audio_path])
                Path(subtitle_path).write_text('WEBVTT\n\n00:00:00.000 --> 00:00:01.500\nTest narration subtitle\n',encoding='utf-8')
        edge=types.ModuleType('edge_tts'); edge.Communicate=Communicate; sys.modules['edge_tts']=edge
        os.environ['UGC_VOICEOVER_ENABLED']='true'; voiced=root/'voiceover.mp4'; shutil.copy2(src,voiced); logs=[]
        studio._add_voiceover(voiced,'A short test narration','voice-test',logs.append,{'burn_subtitles':True})
        vm=probe(voiced); assert vm['has_audio'] and vm['duration']>2.7,vm
        assert any('Added AI voiceover' in x for x in logs),logs
    print('Media matrix: PASS (4 export presets, original audio retained, voiceover mix path, VTT subtitle burn path).')
    print('NOTE: Edge TTS was stubbed with synthetic audio; live speech synthesis still requires internet and the Edge TTS service.')
if __name__=='__main__': main()
