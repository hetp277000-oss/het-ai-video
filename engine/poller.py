"""Watches the public job queue (ntfy topic) and starts a 'make video' run for each new request."""
import base64, json, os, re, subprocess, time, urllib.request

QUEUE = "hetaiv-q-iulzbonmetdi"
ACK = QUEUE + "-ack"
START = time.time()
RUN_FOR = 5 * 3600 + 40 * 60
REPO = os.environ.get("GITHUB_REPOSITORY", "hetp277000-oss/het-ai-video")


def get(url):
    try:
        return urllib.request.urlopen(url, timeout=30).read().decode()
    except Exception as e:
        print("get failed", url, e)
        return ""


def msgs(topic, since):
    out = []
    for line in get(f"https://ntfy.sh/{topic}/json?poll=1&since={since}").splitlines():
        try:
            m = json.loads(line)
        except Exception:
            continue
        if m.get("event") == "message":
            out.append(m)
    return out


done = set(m.get("message", "").strip() for m in msgs(ACK, "12h"))
print("already handled", len(done))
since = "3h"


def clean(raw):
    j = json.loads(raw)
    jid = re.sub(r"[^a-z0-9]", "", str(j.get("id", "")).lower())[:16]
    reply = re.sub(r"[^A-Za-z0-9_-]", "", str(j.get("reply", "")))[:60]
    if len(jid) < 8 or not reply.startswith("hetaiv-r-"):
        return None
    return {
        "id": jid,
        "reply": reply,
        "topic": str(j.get("topic", ""))[:600],
        "script": str(j.get("script", ""))[:8000],
        "style": j.get("style") if j.get("style") in ("plot2home", "story", "news", "facts") else "story",
        "lang": j.get("lang") if j.get("lang") in ("hi", "en") else "hi",
        "voice": j.get("voice") if j.get("voice") in ("male", "female") else "male",
        "aspect": j.get("aspect") if j.get("aspect") in ("9:16", "16:9") else "9:16",
        "minutes": max(0.25, min(30.0, float(j.get("minutes", 1)))),
    }


while time.time() - START < RUN_FOR:
    for m in msgs(QUEUE, since):
        since = m["id"]
        raw = m.get("message", "")
        if m.get("attachment"):
            raw = get(m["attachment"]["url"])
        try:
            job = clean(raw)
        except Exception as e:
            print("bad job", e)
            continue
        if not job or job["id"] in done:
            continue
        done.add(job["id"])
        b64 = base64.b64encode(json.dumps(job, ensure_ascii=False).encode()).decode()
        r = subprocess.run(["gh", "workflow", "run", "make.yml", "--repo", REPO, "-f", f"id={job['id']}", "-f", f"job={b64}"],
                           capture_output=True, text=True)
        print("dispatch", job["id"], r.returncode, r.stderr[-300:])
        urllib.request.urlopen(urllib.request.Request(f"https://ntfy.sh/{ACK}", data=job["id"].encode(), method="POST")).read()
        msg = {"stage": "queued", "msg": "Request received, AI workers are starting (1-2 min)"} if r.returncode == 0 else \
              {"stage": "error", "msg": "Could not start the video, please try again"}
        urllib.request.urlopen(urllib.request.Request(f"https://ntfy.sh/{job['reply']}", data=json.dumps(msg).encode(), method="POST")).read()
    time.sleep(10)
print("poller done, restarting")
