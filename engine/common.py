import json, os, re, time, urllib.request

NTFY = "https://ntfy.sh"


def notify(job, stage, msg, extra=None):
    """Push a status line to the job's ntfy topic (the website listens there)."""
    topic = job.get("reply")
    if not topic:
        return
    body = {"stage": stage, "msg": msg, "t": int(time.time())}
    if extra:
        body.update(extra)
    try:
        req = urllib.request.Request(f"{NTFY}/{topic}", data=json.dumps(body).encode(), method="POST")
        urllib.request.urlopen(req, timeout=15).read()
    except Exception as e:
        print("notify failed", e)


def llm(messages, max_tokens=400, temperature=0.7, json_mode=False, port=8080):
    body = {"messages": messages, "max_tokens": max_tokens, "temperature": temperature, "top_p": 0.9}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    for attempt in range(3):
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions",
                                         data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
            d = json.loads(urllib.request.urlopen(req, timeout=600).read())
            return d["choices"][0]["message"]["content"].strip()
        except Exception as e:
            print("llm error", e)
            time.sleep(3)
    return ""


def wait_llm(port=8080, secs=300):
    t = time.time()
    while time.time() - t < secs:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5).read()
            return True
        except Exception:
            time.sleep(2)
    return False


def parse_json(s):
    m = re.search(r"\{.*\}", s, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None


LANG_NAME = {"hi": "Hindi (Devanagari script, simple spoken Hindi like a YouTube narrator)",
             "en": "English", "gu": "Gujarati"}

# words spoken per second by the Piper voices (measured roughly)
WPS = {"hi": 2.4, "en": 2.5, "gu": 2.2}

PLOT_STAGES = [
    ("empty plot", "an empty vacant residential land plot with dry grass and soil, boundary marked with ropes, Indian city street, daytime, wide shot"),
    ("site cleaning", "workers clearing and levelling a vacant residential plot, JCB excavator, soil heaps, Indian construction site, daytime"),
    ("foundation", "excavated foundation trenches and steel reinforcement bars for column footings on a residential plot, construction workers, daytime"),
    ("columns", "RCC concrete columns and plinth beams rising with steel rods and wooden shuttering, residential construction site, daytime"),
    ("RCC structure", "grey RCC concrete frame structure of a modern two storey house with slabs and columns, scaffolding, construction site, daytime"),
    ("brickwork", "red brick walls being built inside the concrete frame of a modern two storey house, scaffolding, workers, daytime"),
    ("plaster", "plastered grey walls of a modern two storey house under construction, window openings, scaffolding, daytime"),
    ("finishing", "modern two storey house facade getting finishing work, wooden cladding fins, large glass windows being fitted, daytime"),
    ("final look", "{house}, completed, beautiful landscaping, daytime, architectural photography"),
    ("night view", "{house}, completed, at night with soft warm lights glowing, warm cove lighting, dusk sky, architectural photography"),
]


def scene_plan(job):
    """Decide scene count / seconds per scene."""
    secs = max(15, min(1800, int(float(job.get("minutes", 1)) * 60)))
    style = job.get("style", "story")
    if style == "plot2home":
        per = max(3.0, secs / len(PLOT_STAGES))
        n = max(len(PLOT_STAGES), round(secs / 12)) if secs > 150 else len(PLOT_STAGES)
        return secs, n, secs / n
    per = 12 if secs > 120 else 8
    n = max(3, round(secs / per))
    return secs, n, secs / n
