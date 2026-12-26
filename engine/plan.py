"""Plan job: read the request, write plan.json with every scene's heading, and pick shards."""
import json, math, os, re, sys
from common import llm, wait_llm, notify, scene_plan, PLOT_STAGES, LANG_NAME, WPS

job = json.load(open("job.json"))
lang = job.get("lang", "hi")
topic = (job.get("topic") or "").strip()[:600] or "an amazing modern house"
style = job.get("style", "story")
secs, n, per = scene_plan(job)
notify(job, "plan", f"Planning {n} scenes for {secs//60} min {secs%60} s video")

scenes = []
user_script = (job.get("script") or "").strip()

if user_script:
    # split the user's own script into scenes of ~per seconds of speech
    sents = [s.strip() for s in re.split(r"(?<=[.!?।])\s+|\n+", user_script) if s.strip()]
    target_words = max(8, int(per * WPS.get(lang, 2.4)))
    cur = []
    for s in sents:
        cur.append(s)
        if sum(len(x.split()) for x in cur) >= target_words:
            scenes.append({"text": " ".join(cur)}); cur = []
    if cur:
        scenes.append({"text": " ".join(cur)})
    for s in scenes:
        s["heading"] = s["text"][:120]
elif style == "plot2home":
    reps = max(1, round(n / len(PLOT_STAGES)))
    angles = ["", "aerial drone view, ", "side angle view, ", "close-up detail, ", "street view, "]
    for key, prompt in PLOT_STAGES:
        for r in range(reps):
            scenes.append({"heading": key, "stage": key, "base_prompt": angles[r % len(angles)] + prompt, "rep": r})
else:
    wait_llm()
    heads = []
    tries = 0
    while len(heads) < n and tries < 12:
        tries += 1
        need = min(30, n - len(heads))
        prev = "\n".join(heads[-8:])
        msg = (f"We are making a {secs//60}-minute {style} video about: {topic}\n"
               f"It has {n} scenes in total. Scenes written so far ({len(heads)}):\n{prev or '(none)'}\n\n"
               f"Write the next {need} scene headings (scene {len(heads)+1} to {len(heads)+need}). "
               "Each heading is one short English line saying what happens in that scene, in story order, no numbering, "
               "with a real beginning, middle and ending across the whole video. Output only the lines.")
        out = llm([{"role": "user", "content": msg}], max_tokens=60 * need, temperature=0.8)
        for line in out.splitlines():
            line = re.sub(r"^\s*(\d+[.):-]|[-*•])\s*", "", line).strip().strip('"')
            if 4 < len(line) < 200:
                heads.append(line)
        heads = heads[:n]
    while len(heads) < n:
        heads.append(f"{topic} - part {len(heads)+1}")
    scenes = [{"heading": h} for h in heads]

for i, s in enumerate(scenes):
    s["i"] = i
    s["secs"] = round(secs / len(scenes), 2)

# one shard per ~8 scenes, at most 12 runners at once
shards = max(1, min(12, math.ceil(len(scenes) / 8)))
if style == "plot2home":
    shards = 1 if len(scenes) <= 20 else min(12, math.ceil(len(scenes) / 10))
plan = {"job": job, "secs": secs, "scenes": scenes, "shards": shards, "topic": topic}
json.dump(plan, open("plan.json", "w"), ensure_ascii=False, indent=1)
open(os.environ.get("GITHUB_OUTPUT", "/dev/null"), "a").write(
    "matrix=" + json.dumps(list(range(shards))) + "\n")
notify(job, "plan", f"Plan ready: {len(scenes)} scenes on {shards} AI workers", {"scenes": len(scenes)})
print(json.dumps(plan, ensure_ascii=False)[:3000])
