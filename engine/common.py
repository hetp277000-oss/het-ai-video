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
    ("empty plot", "empty vacant land plot, bare brown soil and dry grass, nothing built, no building at all, boundary ropes, same street and trees, daytime"),
    ("site cleaning", "yellow excavator levelling bare soil on an empty plot, mud heaps, no building, construction site, same street and trees, daytime"),
    ("foundation", "foundation excavation pits with steel rebar cages and concrete footings in the ground, no walls, no building above ground, workers, daytime"),
    ("columns", "only bare grey concrete columns with steel rods sticking out and wooden shuttering on a plinth, no walls, no floors above, construction site, daytime"),
    ("RCC structure", "bare grey RCC concrete skeleton frame of {house}, only columns and floor slabs, open sides, no walls, no windows, bamboo scaffolding, construction site, daytime"),
    ("brickwork", "unfinished {house} with exposed red brick walls inside grey concrete frame, empty window openings, scaffolding, construction workers, daytime"),
    ("plaster", "unpainted grey cement plastered {house} under construction, empty window openings, scaffolding, daytime"),
    ("finishing", "{house} nearly finished, workers fixing wooden cladding fins and installing big glass windows, scaffolding partly removed, daytime"),
    ("final look", "{house}, completed, beautiful landscaping, daytime, architectural photography"),
    ("night view", "{house}, completed, at night, dark blue night sky, soft warm golden lights glowing from windows and cove lighting, architectural photography"),
]


PLOT_LINES = {
 "hi": {
  "empty plot": ["खाली प्लॉट पर ऐसा घर? पहले इसका स्ट्रक्चर देखो, फिर फाइनल लुक।", "ये था एक सादा सा खाली प्लॉट।"],
  "site cleaning": ["शुरुआत हुई प्लॉट की सफ़ाई और लेवलिंग से।", "मशीनों ने ज़मीन को बराबर किया।"],
  "foundation": ["फिर गहरी खुदाई करके मज़बूत फाउंडेशन तैयार हुआ।", "सरिया और कंक्रीट से नींव भरी गई।"],
  "columns": ["सरिया और कंक्रीट से कॉलम और प्लिंथ बीम खड़े हुए।", "एक एक कॉलम ऊपर उठने लगा।"],
  "RCC structure": ["धीरे धीरे पूरा आर सी सी स्ट्रक्चर तैयार हो गया।", "स्लैब डलते ही घर का ढांचा दिखने लगा।"],
  "brickwork": ["अब ईंटों की दीवारों से घर ने शेप लेना शुरू किया।", "हर मंज़िल पर दीवारें खड़ी हो गईं।"],
  "plaster": ["प्लास्टर के बाद दीवारें स्मूद और साफ़ हो गईं।", "अब घर फ़िनिशिंग के लिए तैयार था।"],
  "finishing": ["फ़िनिशिंग में वुडन फ़िन्स और बड़ी ग्लास विंडोज़ इसे फ़्यूचरिस्टिक लुक देती हैं।", "हर कोने पर बारीकी से काम हुआ।"],
  "final look": ["और ये रहा फाइनल लुक, एकदम शानदार।", "देखो कैसा बदल गया वही खाली प्लॉट।"],
  "night view": ["रात में सॉफ़्ट वॉर्म लाइटिंग इसकी हर कर्व को खूबसूरती से हाइलाइट करती है। आपके प्लॉट पर ऐसा घर कैसा लगेगा?", "रात में ये घर किसी महल से कम नहीं लगता।"],
 },
 "en": {
  "empty plot": ["A house like this on an empty plot? Watch the structure first, then the final look.", "It all started with a plain empty plot."],
  "site cleaning": ["First, the plot was cleared and levelled.", "Machines flattened the ground."],
  "foundation": ["Then deep trenches and a strong foundation went in.", "Steel and concrete filled the footings."],
  "columns": ["Steel and concrete columns started rising.", "Column by column, it grew."],
  "RCC structure": ["Slowly the full RCC frame took shape.", "With every slab, the house appeared."],
  "brickwork": ["Brick walls gave the house its form.", "Walls went up on every floor."],
  "plaster": ["After plaster, the walls turned smooth and clean.", "Now it was ready for finishing."],
  "finishing": ["Wooden fins and big glass windows give it a futuristic look.", "Every corner got careful detailing."],
  "final look": ["And here is the final look. Stunning.", "Look what that empty plot became."],
  "night view": ["At night, soft warm lighting highlights every curve. How would this look on your plot?", "At night it glows like a palace."],
 }}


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
