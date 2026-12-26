"""Final job: joins every scene clip into one video and writes the title/description."""
import glob, json, os, subprocess
from common import notify, llm

plan = json.load(open("plan.json"))
job = plan["job"]
clips = sorted(glob.glob("parts/**/c*.mp4", recursive=True), key=lambda p: os.path.basename(p))
scenes = []
for f in sorted(glob.glob("parts/**/scenes_*.json", recursive=True)):
    scenes += json.load(open(f))
scenes.sort(key=lambda s: s["i"])
notify(job, "join", f"Joining {len(clips)} scenes into the final video")
with open("list.txt", "w") as fh:
    for c in clips:
        fh.write(f"file '{os.path.abspath(c)}'\n")
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "list.txt",
                "-c", "copy", "-movflags", "+faststart", "video.mp4"], check=True)
# thumbnail = the most striking frame: first image of the last scene for plot2home, else first scene
thumb_src = None
if scenes:
    pick = scenes[-2] if job.get("style") == "plot2home" and len(scenes) > 1 else scenes[0]
    thumb_src = pick.get("imgs", [None])[0]
dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", "video.mp4"],
                           capture_output=True, text=True).stdout.strip() or 0)
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(min(2.0, dur / 2)), "-i", "video.mp4", "-frames:v", "1", "thumb.jpg"])
script = "\n\n".join(s.get("text", "") for s in scenes)
open("script.txt", "w").write(script)
meta = {"id": job["id"], "duration": round(dur, 1), "scenes": len(scenes), "topic": plan["topic"],
        "size_mb": round(os.path.getsize("video.mp4") / 1e6, 1)}
json.dump(meta, open("meta.json", "w"), ensure_ascii=False)
print(meta)
