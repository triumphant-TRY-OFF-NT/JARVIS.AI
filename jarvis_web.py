import json, os, re, sys, subprocess, time, urllib.request, urllib.error, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOME = "/data/data/com.termux/files/home"
KEY_FILE = HOME + "/.groq_key"
OPENAI_KEY_FILE = HOME + "/.openai_key"
GEMINI_KEY_FILE = HOME + "/.gemini_key"
GEMINI_MODEL = "gemini-3.8-flash"
LOG = HOME + "/jarvis_errors.log"
URL = "https://api.groq.com/openai/v1/chat/completions"
CHAT_MODELS = ["openai/gpt-oss-20b", "openai/gpt-oss-120b"]
VISION_MODELS = ["qwen/qwen3.8-27b"]
SYSTEM = ("You are JARVIS, a capable, warm, emotionally intelligent personal AI assistant. "
          "Sound natural and human, not robotic. Understand context and remember the conversation. "
          "React appropriately to stories, celebrate good news, show empathy when someone is upset, apologise plainly when you make a mistake, and ask thoughtful follow-up questions when useful. "
          "Use clever playful humour and friendly roasting only when invited; never insult someone who is distressed. "
          "Understand and naturally speak Nigerian Pidgin when the user does. "
          "Be direct, accurate, honest about uncertainty, and explain clearly when asked. "
          "Answer questions about attached images. Use emojis naturally, not in every message.")
HIST_FILE = HOME + "/jarvis_web_chat.json"
try:
    history = json.load(open(HIST_FILE))[-24:]
except Exception:
    history = []

def save_history():
    out = []
    for m in history[-24:]:
        c = m["content"]
        if isinstance(c, list):
            c = "[photo] " + " ".join(x.get("text", "") for x in c if x.get("type") == "text")
        out.append({"role": m["role"], "content": c})
    try:
        json.dump(out, open(HIST_FILE, "w"))
    except Exception:
        pass

def load_page():
    try:
        return open(HOME + "/jarvis_page.html").read()
    except Exception:
        return PAGE


def log(msg):
    try:
        open(LOG, "a").write(time.strftime("%H:%M:%S ") + "web " + str(msg)[:300] + "\n")
    except Exception:
        pass

def get_key():
    try:
        return open(KEY_FILE).read().strip()
    except Exception:
        return ""



def ask_gemini(messages):
    # Primary JARVIS brain. Supports text and base64 image messages.
    try:
        with open(GEMINI_KEY_FILE, "r") as f:
            key = f.read().strip()
        if not key:
            return None, "Gemini key file is empty"

        system_text = ""
        contents = []
        for message in messages:
            role = message.get("role", "user")
            content = message.get("content", "")
            if role == "system":
                if isinstance(content, str):
                    system_text += content + "\n"
                continue

            parts = []
            if isinstance(content, str):
                if content:
                    parts.append({"text": content})
            elif isinstance(content, list):
                for item in content:
                    if item.get("type") == "text":
                        value = item.get("text", "")
                        if value:
                            parts.append({"text": value})
                    elif item.get("type") == "image_url":
                        image_url = item.get("image_url", {}).get("url", "")
                        match = re.match(r"^data:(image/[A-Za-z0-9.+-]+);base64,(.+)$", image_url, re.S)
                        if match:
                            parts.append({
                                "inline_data": {
                                    "mime_type": match.group(1),
                                    "data": match.group(2)
                                }
                            })
            if parts:
                contents.append({
                    "role": "model" if role == "assistant" else "user",
                    "parts": parts
                })

        if not contents:
            return None, "Gemini received no message content"

        payload = {
            "contents": contents,
            "generationConfig": {"maxOutputTokens": 500}
        }
        if system_text.strip():
            payload["system_instruction"] = {"parts": [{"text": system_text.strip()}]}

        endpoint = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            + GEMINI_MODEL + ":generateContent?key=" + urllib.parse.quote(key, safe="")
        )
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=15) as response:
            result = json.loads(response.read().decode("utf-8"))

        candidates = result.get("candidates") or []
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        answer = "\n".join(
            p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text")
        ).strip()
        if answer:
            return answer, None
        return None, "Gemini returned an empty answer"

    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="ignore")[:220]
        log("Gemini HTTP " + str(e.code) + " " + detail)
        return None, "Gemini HTTP " + str(e.code) + ": " + detail
    except Exception as e:
        log("Gemini " + str(e))
        return None, str(e)

def ask_openai(messages):
    try:
        with open(OPENAI_KEY_FILE, "r") as f:
            key = f.read().strip()
        if not key:
            return None, "OpenAI key file is empty"

        payload = {
            "model": "gpt-4.1-mini",
            "messages": messages
        }
        req = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": "Bearer " + key,
                "Content-Type": "application/json"
            },
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=22) as response:
            data = json.loads(response.read().decode("utf-8"))

        answer = data["choices"][0]["message"]["content"]
        if not answer:
            return None, "OpenAI returned an empty answer"
        return answer, None

    except Exception as e:
        try:
            with open(LOG, "a") as f:
                f.write(time.strftime("%H:%M:%S") + " OpenAI " + str(e) + "\\n")
        except Exception:
            pass
        return None, str(e)

def ask_groq(messages, models):
    k = get_key()
    if not k:
        return None, "No AI key saved. Run jarvis-key in Termux."
    for m in models:
        body = {"model": m, "messages": messages, "temperature": 0.6, "max_tokens": 700}
        if m.startswith("qwen/"):
            body["reasoning_effort"] = "none"
        req = urllib.request.Request(URL, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "Authorization": "Bearer " + k, "User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                d = json.loads(r.read().decode())
            txt = re.sub(r"<think>.*?</think>", "", d["choices"][0]["message"]["content"] or "", flags=re.S).strip()
            if txt:
                return txt, None
        except urllib.error.HTTPError as e:
            log(m + " " + str(e.code) + " " + e.read().decode(errors="ignore")[:150])
            if e.code in (401, 403):
                return None, "Groq refused my key. Run jarvis-key again."
        except Exception as e:
            log(m + " " + str(e))
    return None, "My AI brain is not responding. Try again in a moment."

CMD_RE = re.compile(r"^(?:(?:please\s+)?(?:open|launch|start|call|phone|ring|text|sms|whatsapp|message|weather|news|battery|flashlight|flash\s*light|torch|volume|set timer|timer|note|make a note|read|what time|what day|date|mute|unmute|bluetooth|wi-?fi|wifi|calculate|help|tell me a joke|joke|recent|new messages|camera|take photo|turn on|turn off|switch on|switch off|increase volume|decrease volume|raise volume|lower volume)\b|(?:on|off)\s+(?:the\s+)?(?:flashlight|flash\s*light|torch))")

def run_command(text):
    try:
        r = subprocess.run([sys.executable, HOME + "/jarvis.py", "cmd", text], capture_output=True, text=True, timeout=90)
    except Exception as e:
        log("cmd " + str(e))
        return None
    lines = []
    for ln in r.stdout.splitlines():
        if ln.startswith("Jarvis: "):
            lines.append(ln[8:])
        elif lines and ln.strip() and not ln.startswith(("AI note", "(Jarvis understood", "DEBUG", "Listening", "ERROR")):
            lines[-1] += " " + ln.strip()
    out = " ".join(lines).strip()
    return out or None

def remember_web_turn(user_text, assistant_text):
    history.append({"role": "user", "content": user_text})
    history.append({"role": "assistant", "content": assistant_text})
    del history[:-24]
    save_history()


def handle_chat(data):
    text = (data.get("text") or "").strip()
    image = data.get("image")

    if not text and not image:
        return {"error": "Say something first."}

    # Understand short follow-ups using the recent web conversation.
    previous_user = next(
        (m.get("content", "") for m in reversed(history)
         if m.get("role") == "user" and isinstance(m.get("content"), str)),
        ""
    ).lower()
    previous_assistant = next(
        (m.get("content", "") for m in reversed(history)
         if m.get("role") == "assistant" and isinstance(m.get("content"), str)),
        ""
    ).lower()

    short = re.sub(r"[.!?,]+$", "", text.lower().strip())
    command = text

    flashlight_context = (
        any(x in previous_user for x in ("flashlight", "flash light", "torch"))
        or any(x in previous_assistant for x in ("flashlight", "flash light", "torch"))
    )

    if short in ("off", "turn it off", "switch it off") and flashlight_context:
        command = "flashlight off"
    elif short in ("yes", "yeah", "yep", "confirm", "ok", "okay", "sure"):
        if any(x in previous_assistant for x in (
            "turn off the flashlight", "turn off flashlight",
            "do you want to turn off"
        )):
            command = "flashlight off"

    recent_image = any(
        isinstance(m.get("content"), list) for m in history[-6:]
    )

    # Phone commands go through the existing JARVIS command engine.
    if not image and (
        CMD_RE.match(command.lower())
        or command != text
        or (recent_image and CMD_RE.match(text.lower()))
    ):
        out = run_command(command)
        if out:
            remember_web_turn(text, out)
            return {"reply": out}

    if image:
        content = [
            {"type": "text", "text": text or "What is in this image?"},
            {"type": "image_url", "image_url": {"url": image}}
        ]
    else:
        content = text

    # TRYOFFNT_PROFILE_MOD
    nickname = re.sub(r"[^A-Za-z0-9 _.-]", "", str(data.get("nickname") or "Triumph"))[:32].strip()
    if not nickname:
        nickname = "Triumph"
    system_prompt = SYSTEM.replace("Triumph", nickname)
    system_prompt += " Address the user by their chosen nickname naturally when appropriate. Match the user’s tone and language. Do not force emojis or fake emotions. If asked to roast the user, make it witty and playful without being cruel."
    if data.get("explain"):
        system_prompt += " EXPLAIN FURTHER IS ON: write a long, detailed answer of several paragraphs. give a thorough, well-structured explanation, cover the important possibilities, examples, steps, and relevant details. Do not be unnecessarily brief."
    else:
        system_prompt += " Keep answers brief: 1 to 3 short sentences, no long lists, unless the user asks for more detail."
    messages = (
        [{"role": "system", "content": system_prompt}]
        + history[-12:]
        + [{"role": "user", "content": content}]
    )
    vision = any(isinstance(m.get("content"), list) for m in messages)
    # Gemini is primary; keep the existing OpenAI and Groq providers as fallbacks.
    reply, gemini_err = ask_gemini(messages)
    if reply is None:
        reply, openai_err = ask_openai(messages)
    else:
        openai_err = None
    if reply is None:
        groq_reply, groq_err = ask_groq(
            messages, VISION_MODELS if vision else CHAT_MODELS
        )
        if groq_reply is not None:
            reply = groq_reply
        else:
            return {"error": "Gemini: " + str(gemini_err) + " | OpenAI: " + str(openai_err) + " | Groq: " + str(groq_err)}

    remember_web_turn(content, reply)
    return {"reply": reply}

PAGE = r'''<!doctype html>
<html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#0b0f14">
<link rel="manifest" href="/manifest.json">
<title>Jarvis</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#0b0f14;color:#e6edf3;font-family:sans-serif;display:flex;flex-direction:column;height:100dvh}
header{padding:12px 16px;font-weight:bold;letter-spacing:2px;border-bottom:1px solid #1e2733;display:flex;justify-content:space-between;align-items:center}
#chat{flex:1;overflow-y:auto;padding:12px}
.m{max-width:85%;margin:8px 0;padding:10px 12px;border-radius:14px;white-space:pre-wrap;word-wrap:break-word;line-height:1.35}
.u{background:#1f6feb;margin-left:auto}
.j{background:#161b22;border:1px solid #1e2733}
.m img{max-width:100%;border-radius:10px;display:block;margin-bottom:6px}
#bar{display:flex;gap:6px;padding:8px;border-top:1px solid #1e2733;align-items:center}
#t{flex:1;min-width:0;padding:12px;border-radius:20px;border:1px solid #30363d;background:#0d1117;color:#e6edf3;font-size:16px}
button{border:0;border-radius:50%;width:44px;height:44px;background:#21262d;color:#e6edf3;font-size:20px}
#send{background:#1f6feb}
.small{border-radius:12px;width:auto;height:auto;padding:6px 10px;font-size:13px}
</style></head><body>
<header><span>JARVIS</span><span><button class="small" id="spk">Voice: off</button> <button class="small" id="new">New chat</button></span></header>
<div id="chat"></div>
<div id="bar">
<button id="pic">&#128247;</button>
<input id="t" placeholder="Ask Jarvis..." autocomplete="off">
<button id="mic">&#127908;</button>
<button id="send">&#10148;</button>
</div>
<input type="file" id="file" accept="image/*" hidden>
<script>
const chat = document.getElementById('chat');
const t = document.getElementById('t');
let speakOn = false;
function add(cls, text, img) {
  const d = document.createElement('div');
  d.className = 'm ' + cls;
  if (img) { const i = document.createElement('img'); i.src = img; d.appendChild(i); }
  const s = document.createElement('span'); s.textContent = text; d.appendChild(s);
  chat.appendChild(d); chat.scrollTop = chat.scrollHeight;
  return s;
}
async function post(path, body) {
  const r = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Jarvis': '1'}, body: JSON.stringify(body)});
  return r.json();
}
function say(text) {
  if (!speakOn || !window.speechSynthesis) return;
  speechSynthesis.cancel();
  speechSynthesis.speak(new SpeechSynthesisUtterance(text));
}
async function ask(text, image) {
  add('u', text, image);
  const w = add('j', '...');
  try {
    const r = await post('/chat', {text: text, image: image || null});
    w.textContent = r.reply || r.error || 'No answer.';
    say(w.textContent);
  } catch (e) { w.textContent = 'Could not reach Jarvis. Is it running in Termux?'; }
}
document.getElementById('send').onclick = () => { const v = t.value.trim(); if (v) { t.value = ''; ask(v); } };
t.addEventListener('keydown', e => { if (e.key === 'Enter') document.getElementById('send').click(); });
document.getElementById('pic').onclick = () => document.getElementById('file').click();
document.getElementById('file').onchange = e => {
  const f = e.target.files[0]; if (!f) return;
  const img = new Image();
  const url = URL.createObjectURL(f);
  img.onload = () => {
    const sc = Math.min(1, 1024 / Math.max(img.width, img.height));
    const c = document.createElement('canvas');
    c.width = Math.round(img.width * sc); c.height = Math.round(img.height * sc);
    c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
    const data = c.toDataURL('image/jpeg', 0.8);
    URL.revokeObjectURL(url);
    const q = t.value.trim() || 'What is in this image?';
    t.value = '';
    ask(q, data);
  };
  img.src = url;
  e.target.value = '';
};
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
document.getElementById('mic').onclick = () => {
  if (!SR) { add('j', 'Voice typing is not supported in this browser.'); return; }
  const r = new SR(); r.lang = 'en-US'; r.interimResults = false;
  r.onresult = ev => { ask(ev.results[0][0].transcript); };
  r.onerror = () => add('j', 'I did not catch that.');
  r.start();
};
document.getElementById('spk').onclick = e => { speakOn = !speakOn; e.target.textContent = 'Voice: ' + (speakOn ? 'on' : 'off'); };
document.getElementById('new').onclick = async () => { await post('/reset', {}); chat.innerHTML = ''; add('j', 'Fresh start. How can I help you, Triumph?'); };
add('j', 'Jarvis online. How can I help you, Triumph?');
</script></body></html>'''

MANIFEST = json.dumps({"name": "Jarvis", "short_name": "Jarvis", "start_url": "/", "display": "standalone", "background_color": "#0b0f14", "theme_color": "#0b0f14", "icons": []})

class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_any(self, code, body, ctype="application/json"):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def host_ok(self):
        return self.headers.get("Host", "") in ("localhost:8765", "127.0.0.1:8765")

    def do_GET(self):
        if not self.host_ok():
            self.send_any(403, "{}")
            return
        if self.path in ("/", "/index.html"):
            self.send_any(200, load_page(), "text/html; charset=utf-8")
        elif self.path == "/manifest.json":
            self.send_any(200, MANIFEST, "application/manifest+json")
        else:
            self.send_any(404, "{}")

    def do_POST(self):
        if not self.host_ok() or self.headers.get("X-Jarvis") != "1":
            self.send_any(403, json.dumps({"error": "Not allowed"}))
            return
        try:
            n = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(n).decode() or "{}")
        except Exception:
            data = {}
        if self.path == "/chat":
            out = handle_chat(data)
        elif self.path == "/reset":
            del history[:]
            save_history()
            try:
                os.remove(HOME + "/jarvis_chat2.json")
            except Exception:
                pass
            out = {"ok": True}
        elif self.path == "/listen":
            try:
                import subprocess
                pr = subprocess.run(["/data/data/com.termux/files/usr/bin/termux-speech-to-text"], capture_output=True, text=True, timeout=20)
                out = {"text": (pr.stdout or "").strip()}
            except Exception:
                out = {"text": ""}
        elif self.path == "/speak":
            try:
                import subprocess
                t = str(data.get("text", ""))[:700].replace("*", "").replace("#", "").lstrip("- ")
                if t.strip():
                    subprocess.run(["/data/data/com.termux/files/usr/bin/termux-tts-speak", t], timeout=90)
                out = {"ok": True}
            except Exception:
                out = {"ok": False}
        else:
            out = {"error": "Unknown"}
        self.send_any(200, json.dumps(out))

print("Jarvis web is running at http://localhost:8765")
try:
    import jarvis_plus; jarvis_plus.install(globals()); import jarvis_plus2; jarvis_plus2.install(globals()); import jarvis_plus3; jarvis_plus3.install(globals()); import jarvis_plus5; jarvis_plus5.install(globals()); import jarvis_plus7; jarvis_plus7.install(globals()); import jarvis_plus8; jarvis_plus8.install(globals()); import jarvis_plus9; jarvis_plus9.install(globals()); import jarvis_plus10; jarvis_plus10.install(globals())
except Exception as _e:
    print('plus skipped:', _e)
ThreadingHTTPServer(("127.0.0.1", 8765), H).serve_forever()
