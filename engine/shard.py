"""Scene worker: writes narration, speaks it, draws the AI images and renders each scene clip."""
import json, math, os, re, subprocess, sys, time, zlib
from common import llm, wait_llm, notify, LANG_NAME, WPS

SHARD = int(sys.argv[1])
plan = json.load(open("plan.json"))
job = plan["job"]
lang = job.get("lang", "hi")
style = job.get("style", "story")
aspect = job.get("aspect", "9:16")
topic = plan["topic"]
W, H = (720, 1280) if aspect == "9:16" else (1280, 720)
GW, GH = (512, 896) if aspect == "9:16" else (896, 512)
FPS = 30
T = 0.6  # crossfade seconds
scenes = plan["scenes"]
per_shard = math.ceil(len(scenes) / plan["shards"])
mine = scenes[SHARD * per_shard:(SHARD + 1) * per_shard]
os.makedirs("out", exist_ok=True)
os.makedirs("img", exist_ok=True)
seed0 = zlib.crc32(job["id"].encode()) % 100000

STYLE_SUFFIX = {
    "plot2home": "photorealistic, architectural photography, natural light, sharp, 4k",
    "story": "cinematic film still, dramatic lighting, highly detailed, 4k",
    "news": "realistic photojournalism photo, natural light, detailed",
    "facts": "cinematic documentary photo, vivid, highly detailed, 4k",
}
NEG = "text, watermark, logo, letters, blurry, deformed, ugly, cartoon, lowres"
suffix = STYLE_SUFFIX.get(style, STYLE_SUFFIX["story"])

# ---------- 1. narration + visual prompts ----------
if style != "plot2home":
    wait_llm()
lname = LANG_NAME.get(lang, "Hindi")
prev_text = ""
for s in mine:
    words = max(6, int((s["secs"] - 0.4) * WPS.get(lang, 2.4)))
    if style == "plot2home":
        if not s.get("text"):
            lines = __import__('common').PLOT_LINES.get(lang, __import__('common').PLOT_LINES["hi"])[s["stage"]]
            s["text"] = lines[s.get("rep", 0) % len(lines)]
        house = f"a {topic}" if topic else "a modern two storey house"
        early = s["stage"] in ("RCC structure", "brickwork", "plaster")
        s["visual"] = s["base_prompt"].replace("{house}", "a modern house" if early else house)
    else:
        if s.get("text"):
            msg = (f"Video topic: {topic}. Narration of this scene: {s['text']}\n"
                   "Return JSON {\"visual\": \"one English prompt for an AI image generator describing exactly what is seen: subject, place, action, lighting, camera angle. No text or words in the image.\"}")
            d = None
            for _ in range(2):
                d = __import__('common').parse_json(llm([{"role": "user", "content": msg}], max_tokens=160, json_mode=True))
                if d and d.get("visual"):
                    break
            s["visual"] = (d or {}).get("visual") or s["heading"]
        else:
            msg = (f"You write a {style} video about: {topic}. It has {len(scenes)} scenes. This is scene {s['i']+1}: {s['heading']}.\n"
                   f"Previous narration: {prev_text[-400:] or '(start of video, open with a strong hook)'}\n"
                   + ("This is the last scene, end the video well.\n" if s['i'] == len(scenes) - 1 else "") +
                   f"Return JSON with two keys: \"text\" = the voice-over for this scene in {lname}, about {words} words, flowing on from the previous narration, no emojis, no scene labels; "
                   "\"visual\" = one English prompt for an AI image generator describing exactly what is seen (subject, place, action, lighting, camera angle), no text in the image.")
            d = None
            for _ in range(3):
                d = __import__('common').parse_json(llm([{"role": "user", "content": msg}], max_tokens=words * 9 + 160, json_mode=True))
                if d and d.get("text"):
                    break
            d = d or {}
            s["text"] = (d.get("text") or s["heading"]).strip()
            s["visual"] = (d.get("visual") or s["heading"]).strip()
    s["text"] = re.sub(r"[*#_\"“”]", "", s["text"]).strip()
    prev_text = s["text"]
    print("SCENE", s["i"], "|", s["text"], "|", s["visual"], flush=True)
notify(job, "write", f"Worker {SHARD+1}: script for {len(mine)} scenes ready")

# stop the LLM to free RAM for the image model
subprocess.run(["pkill", "-f", "llama-server"])

# ---------- 2. voice ----------
VOICES = {("hi", "male"): "hi_IN-pratham-medium", ("hi", "female"): "hi_IN-priyamvada-medium",
          ("en", "male"): "en_US-ryan-high", ("en", "female"): "en_US-amy-medium"}
voice = VOICES.get((lang, job.get("voice", "male")), "hi_IN-pratham-medium")


def dur(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True).stdout.strip()
    try:
        return float(out)
    except Exception:
        return 0.0


for s in mine:
    wav = f"out/v{s['i']:04d}.wav"
    subprocess.run(["./piper/piper", "--model", f"voices/{voice}.onnx", "--output_file", wav,
                    "--length_scale", str(job.get("speed_scale", 1.0)), "--sentence_silence", "0.2"],
                   input=s["text"].encode(), capture_output=True)
    s["voice"] = wav
    s["vdur"] = dur(wav)
    s["len"] = round(max(s["secs"], s["vdur"] + 0.4), 2)

# ---------- 3. images ----------
import torch
from diffusers import AutoPipelineForText2Image, AutoPipelineForImage2Image
from PIL import Image
torch.set_num_threads(os.cpu_count() or 4)
t2i = AutoPipelineForText2Image.from_pretrained("stabilityai/sd-turbo", variant="fp16", torch_dtype=torch.float32)
t2i.set_progress_bar_config(disable=True)
i2i = AutoPipelineForImage2Image.from_pipe(t2i)


def gen(prompt, seed, init=None, strength=0.6):
    g = torch.Generator("cpu").manual_seed(seed)
    p = f"{prompt}, {suffix}"[:400]
    if init is None:
        return t2i(prompt=p, negative_prompt=None, num_inference_steps=2, guidance_scale=0.0,
                   width=GW, height=GH, generator=g).images[0]
    return i2i(prompt=p, image=init, num_inference_steps=4, strength=strength, guidance_scale=0.0, generator=g).images[0]


t0 = time.time()
final_house = None
if style == "plot2home":
    house = f"a {topic}" if topic else "a modern two storey house"
    final_house = gen(f"{house}, completed, beautiful landscaping, daytime, architectural photography", seed0)
if style == "plot2home":
    # build the timelapse backwards: final house -> finishing -> ... -> empty plot, each from the next one,
    # so every stage keeps the same camera, plot and outline.
    order = [x for x in reversed(scenes)]
    BACK = {"night view": 0.7, "final look": 0.0, "finishing": 0.55, "plaster": 0.65, "brickwork": 0.75,
            "RCC structure": 0.82, "columns": 0.88, "foundation": 0.9, "site cleaning": 0.93, "empty plot": 0.97}
    cache, nxt = {}, final_house
    for sc in order:
        if sc["stage"] == "night view":
            cache[sc["i"]] = gen(sc["visual"], seed0 + sc["i"] * 13, final_house, BACK["night view"])
            continue
        if sc["stage"] == "final look" and not sc.get("rep"):
            cache[sc["i"]] = final_house
        else:
            nxt = gen(sc["visual"], seed0 + sc["i"] * 13, nxt, BACK.get(sc["stage"], 0.6))
            cache[sc["i"]] = nxt
        if sc["i"] <= min(m["i"] for m in mine):
            break
for s in mine:
    k = 1 if style == "plot2home" else max(1, round(s["len"] / 5))
    s["imgs"] = []
    for j in range(k):
        seed = seed0 + s["i"] * 13 + j
        if style == "plot2home":
            im = cache[s["i"]]
        else:
            vp = s["visual"] if j == 0 else f"{s['visual']}, different camera angle"
            im = gen(vp, seed)
        path = f"img/{s['i']:04d}_{j}.png"
        im.save(path)
        s["imgs"].append(path)
notify(job, "images", f"Worker {SHARD+1}: {sum(len(s['imgs']) for s in mine)} AI images drawn in {int(time.time()-t0)} s")

# ---------- 4. render scene clips ----------
FONT_SIZE = 46 if aspect == "9:16" else 40
MARGIN_V = 260 if aspect == "9:16" else 60


def ass_time(t):
    h = int(t // 3600); m = int(t % 3600 // 60); sec = t % 60
    return f"{h}:{m:02d}:{sec:05.2f}"


def write_ass(s, path, offset):
    words = s["text"].split()
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= 5 or re.search(r"[.!?।,]$", w):
            chunks.append(" ".join(cur)); cur = []
    if cur:
        chunks.append(" ".join(cur))
    total = sum(len(c) for c in chunks) or 1
    span = max(0.5, s["vdur"] - 0.2)
    t = offset
    lines = []
    for c in chunks:
        d = span * len(c) / total
        lines.append(f"Dialogue: 0,{ass_time(t)},{ass_time(t+d)},Cap,,0,0,0,,{c}")
        t += d
    hdr = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Hind,{FONT_SIZE},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,4,1,2,40,40,{MARGIN_V},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    open(path, "w").write(hdr + "\n".join(lines) + "\n")


prev_img = None
if mine and mine[0]["i"] > 0:
    prev_img = None  # shard boundary: hard cut
for s in mine:
    imgs = s["imgs"]
    segs = ([prev_img] if prev_img else []) + imgs
    L = s["len"]
    n_tr = len(segs) - 1
    lead = T if prev_img else 0
    d = (L + T * n_tr - lead) / len(imgs)
    inputs, filt = [], []
    for idx, p in enumerate(segs):
        is_prev = prev_img is not None and idx == 0
        sd = T if is_prev else d
        frames = max(2, round(sd * FPS))
        inputs += ["-loop", "1", "-framerate", str(FPS), "-t", f"{sd:.3f}", "-i", p]
        cw, ch = int(W * 1.5), int(H * 1.5)
        if is_prev:
            filt.append(f"[{idx}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps={FPS},format=yuv420p[s{idx}]")
        else:
            drift = ["0", "(iw-iw/zoom)/2*0.6", "-(iw-iw/zoom)/2*0.6"][(s['i'] + idx) % 3]
            filt.append(
                f"[{idx}:v]scale={cw}:{ch}:force_original_aspect_ratio=increase,crop={cw}:{ch},"
                f"zoompan=z='1.15-0.15*on/{frames}':x='iw/2-(iw/zoom/2)+({drift})*(1-on/{frames})':y='ih/2-(ih/zoom/2)':"
                f"d=1:s={W}x{H}:fps={FPS},setsar=1,format=yuv420p,trim=duration={sd:.3f}[s{idx}]")
    last = "s0"
    acc = T if prev_img else d
    for idx in range(1, len(segs)):
        off = acc - T
        filt.append(f"[{last}][s{idx}]xfade=transition=fade:duration={T}:offset={off:.3f}[x{idx}]")
        last = f"x{idx}"
        acc = acc + d - T
    ass = f"out/c{s['i']:04d}.ass"
    write_ass(s, ass, 0.15)
    filt.append(f"[{last}]subtitles={ass}:fontsdir=fonts,trim=duration={L:.3f},setpts=PTS-STARTPTS[v]")
    ai = len(segs)
    inputs += ["-i", s["voice"]]
    filt.append(f"[{ai}:a]adelay=150|150,apad,atrim=duration={L:.3f},aformat=sample_rates=44100:channel_layouts=stereo[a]")
    out = f"out/c{s['i']:04d}.mp4"
    cmd = ["ffmpeg", "-y", "-loglevel", "error"] + inputs + ["-filter_complex", ";".join(filt), "-map", "[v]", "-map", "[a]",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", str(FPS), "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "128k", "-t", f"{L:.3f}", out]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print("FFMPEG FAIL", s["i"], r.stderr[-2000:])
        raise SystemExit(1)
    prev_img = imgs[-1]
    print("rendered", out, L, flush=True)

json.dump(mine, open(f"out/scenes_{SHARD:02d}.json", "w"), ensure_ascii=False, indent=1)
notify(job, "render", f"Worker {SHARD+1}: {len(mine)} scenes rendered", {"done_shard": SHARD})
