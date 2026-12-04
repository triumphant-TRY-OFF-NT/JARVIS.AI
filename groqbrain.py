import requests, os

URL = "https://api.groq.com/openai/v1"
MODELS = []

def key():
    try:
        return open(os.path.expanduser("~/.groqkey")).read().strip()
    except Exception:
        return ""

def models(k):
    if not MODELS:
        ids = []
        try:
            r = requests.get(URL + "/models", headers={"Authorization": "Bearer " + k}, timeout=20)
            ids = [m["id"] for m in r.json()["data"]]
        except Exception:
            pass
        bad = ("whisper", "tts", "guard", "orpheus", "playai")
        ids = [i for i in ids if not any(b in i for b in bad)]
        pref = ["llama-3.3-70b-versatile", "llama-3.1-8b-instant", "openai/gpt-oss-20b"]
        MODELS.extend([p for p in pref if p in ids] or ids[:3] or pref[:2])
    return MODELS

def ask(plan, convo):
    k = key()
    if not k:
        return None
    msgs = [{"role": "system", "content": plan}]
    for c in convo:
        msgs.append({"role": "assistant" if c["role"] == "model" else "user", "content": c["parts"][0]["text"]})
    for m in models(k):
        body = {"model": m, "messages": msgs, "response_format": {"type": "json_object"}, "temperature": 0.2}
        try:
            r = requests.post(URL + "/chat/completions", headers={"Authorization": "Bearer " + k}, json=body, timeout=30)
        except Exception:
            continue
        if r.status_code == 200:
            return r.json()["choices"][0]["message"]["content"]
        print("GROQ:", m, r.status_code)
    return None
