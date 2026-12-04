import os, json, re, subprocess, sys, threading, time, shlex, difflib, urllib.request, urllib.parse, urllib.error
import xml.etree.ElementTree as ET

HOME = "/data/data/com.termux/files/home"
BIN = "/data/data/com.termux/files/usr/bin/"
os.environ["PATH"] = BIN + ":" + os.environ.get("PATH", "")
PY = BIN + "python"
SCRIPT = HOME + "/jarvis.py"
MSG_FILE = HOME + "/jarvis_msgs.json"
KEY_FILE = HOME + "/.groq_key"
CHAT_FILE = HOME + "/jarvis_chat2.json"
NOTES_FILE = HOME + "/jarvis_notes.txt"
ACT_FILE = HOME + "/jarvis_acts.json"
ERR_FILE = HOME + "/jarvis_errors.log"
MODE = sys.argv[1] if len(sys.argv) > 1 else "once"
BACKGROUND = MODE == "background"
SPEAKING = None
MUTE = False

def ai_log(msg):
    try:
        open(ERR_FILE, "a").write(time.strftime("%H:%M:%S ") + str(msg)[:300] + "\n")
    except Exception:
        pass

def speak(text):
    global SPEAKING
    print("Jarvis:", text)
    if MUTE or MODE in ("text", "cmd"):
        return
    clean = re.sub(r"https?://\S+", "link", text)
    clean = re.sub(r"[^\w\s.,!?'%:;()-]", " ", clean)
    clean = clean.replace("Triumph", "Try Off N T")
    try:
        SPEAKING = subprocess.Popen(["termux-tts-speak", "-p", "1.0", "-r", "1.0", clean[:1500]])
    except Exception:
        pass

def wait_speech(limit=6):
    if SPEAKING is not None:
        try:
            SPEAKING.wait(timeout=limit)
        except Exception:
            pass

def listen():
    if MODE == "text":
        return input("You (0 = menu): ").strip().lower()
    wait_speech(20 if MODE == "live" else 4)
    print("Listening... speak now")
    try:
        out = subprocess.run(["termux-dialog", "speech", "-t", "Speak now"], capture_output=True, text=True, timeout=(None if MODE == "live" else 8)).stdout
        heard = (json.loads(out).get("text") or "").strip().lower()
    except Exception:
        print("Voice timed out, try again")
        if MODE != "live":
            globals()["MODE"] = "text"
            print("Mic stopped. Type here, or type 0 for the menu.")
        return ""
    heard = re.sub(r"[^\w\s']", " ", heard)
    heard = re.sub(r"\s+", " ", heard).strip()
    if heard:
        print("You:", heard)
    else:
        print("I did not hear anything, try again")
        if MODE != "live":
            globals()["MODE"] = "text"
            print("Mic stopped. Type here, or type 0 for the menu.")
    return heard

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf-8", errors="ignore")

def short(t):
    sentences = re.split(r"(?<=[.!?])\s+", t.strip())
    return " ".join(sentences[:2])[:220]

# --- WEATHER_OPENMETEO (added by patch_fix2.py) ---
def weather(city):
    try:
        name = re.sub(r"\b(weather|forecast|for|in|of|the|today|tomorrow|now|what|whats|is|how|like|at|me|check|show|tell|please)\b", " ", city or "", flags=re.I)
        name = " ".join(name.split()) or "Asaba"
        q = name.split(",")[0].strip()
        base = "https://geocoding-api.open-meteo.com/v1/search?count=1&name="
        g = json.loads(fetch(base + urllib.parse.quote(q)))
        if not g.get("results") and q.split():
            g = json.loads(fetch(base + urllib.parse.quote(q.split()[0])))
        r = g["results"][0]
        f = json.loads(fetch("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&timezone=auto"
                             "&current=temperature_2m,weather_code&daily=temperature_2m_max,precipitation_probability_max"
                             % (r["latitude"], r["longitude"])))
        codes = {0: "clear sky", 1: "mostly clear", 2: "partly cloudy", 3: "cloudy", 45: "foggy", 48: "foggy",
                 51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain",
                 65: "heavy rain", 80: "rain showers", 81: "rain showers", 82: "heavy showers",
                 95: "thunderstorm", 96: "thunderstorm", 99: "thunderstorm"}
        c, d = f["current"], f["daily"]
        return "%s, %d degrees, %s. Tomorrow, high %d, rain chance %d percent." % (
            r["name"], round(c["temperature_2m"]), codes.get(c["weather_code"], "mixed weather"),
            round(d["temperature_2m_max"][1]), d["precipitation_probability_max"][1] or 0)
    except Exception:
        return weather_old(city)
# --- END WEATHER_OPENMETEO ---

def weather_old(city):
    try:
        data = None
        if city and "," not in city:
            try:
                d = json.loads(fetch("https://wttr.in/" + urllib.parse.quote(city + ",Nigeria") + "?format=j1"))
                na = d["nearest_area"][0]
                same = difflib.SequenceMatcher(None, na["areaName"][0]["value"].lower(), city.lower()).ratio() > 0.6
                if na["country"][0]["value"].lower() == "nigeria" and same:
                    data = d
            except Exception:
                data = None
        if data is None:
            data = json.loads(fetch("https://wttr.in/" + urllib.parse.quote(city) + "?format=j1"))
        cur = data["current_condition"][0]
        area = data["nearest_area"][0]["areaName"][0]["value"]
        desc = cur["weatherDesc"][0]["value"].strip()
        tomorrow = data["weather"][1]
        return area + ", " + cur["temp_C"] + " degrees, " + desc + ". Tomorrow, high " + tomorrow["maxtempC"] + "."
    except Exception:
        return "Sorry Triumph, I could not get the weather."

def news():
    try:
        root = ET.fromstring(fetch("https://feeds.bbci.co.uk/news/rss.xml"))
        titles = [i.find("title").text for i in root.iter("item")][:3]
        return ". ".join(titles)
    except Exception:
        return "Sorry Triumph, I could not get the news."

def web_answer(question):
    q = re.sub(r"^(what is|what are|who is|who was|tell me about|search for|search|google)\s+", "", question).strip()
    if not q:
        return ""
    try:
        d = json.loads(fetch("https://api.duckduckgo.com/?q=" + urllib.parse.quote(q) + "&format=json&no_html=1&skip_disambig=1"))
        if d.get("AbstractText"):
            return short(d["AbstractText"])
    except Exception:
        pass
    try:
        s = json.loads(fetch("https://en.wikipedia.org/w/api.php?action=query&list=search&format=json&srlimit=1&srsearch=" + urllib.parse.quote(q)))
        title = s["query"]["search"][0]["title"]
        p = json.loads(fetch("https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(title)))
        return short(p["extract"])
    except Exception:
        return ""

APPS = {
    "whatsapp business": "com.whatsapp.w4b",
    "business whatsapp": "com.whatsapp.w4b",
    "whatsapp": "com.whatsapp.w4b",
    "normal whatsapp": "com.whatsapp",
    "regular whatsapp": "com.whatsapp",
    "tiktok": "com.zhiliaoapp.musically.go",
    "tiktok lite": "com.zhiliaoapp.musically.go",
    "normal tiktok": "com.zhiliaoapp.musically",
    "regular tiktok": "com.zhiliaoapp.musically",
    "efootball": "jp.konami.pesam",
    "football": "jp.konami.pesam",
    "telegram": "org.telegram.messenger",
    "chrome": "com.android.chrome",
    "youtube": "com.google.android.youtube",
    "facebook": "com.facebook.katana",
    "instagram": "com.instagram.android",
    "settings": "com.android.settings",
    "spotify": "com.spotify.music",
    "gmail": "com.google.android.gm",
    "maps": "com.google.android.apps.maps",
    "play store": "com.android.vending",
    "snapchat": "com.snapchat.android",
    "twitter": "com.twitter.android",
    "photos": "com.google.android.apps.photos",
    "call of duty": "com.activision.callofduty.shooter",
    "cod mobile": "com.activision.callofduty.shooter",
    "claude": "com.anthropic.claude",
    "audiomack": "com.audiomack",
    "gemini": "com.google.android.apps.bard",
    "ha tunnel": "com.hatunnel.plus",
    "moniepoint": "com.moniepoint.personal",
    "opera mini": "com.opera.mini.native",
    "opera": "com.opera.mini.native",
    "ovpn spider": "com.ovpnspider",
    "vpnify": "com.vpn.free.hotspot.secure.vpnify",
    "yoma football": "com.yomafootball.app",
    "yoma": "com.yomafootball.app",
    "privado": "io.privado.android",
    "stark vpn": "istark.vpn.starkreloaded",
    "stark": "istark.vpn.starkreloaded",
    "glo": "net.one97.selfcare.globacom",
    "zarchiver": "ru.zdevs.zarchiver",
    "opay": "team.opay.pay",
    "bus simulator": "com.maleo.bussimulatorid",
    "termux": "com.termux",
    "skolra": "com.geodeveloper.skolra",
    "smartcash": "com.africa.smartcash",
}

def run_ok(cmd):
    try:
        env = {k: v for k, v in os.environ.items() if k != "LD_PRELOAD"}
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=15, env=env)
        out = (r.stdout + r.stderr).strip()
        bad = ("Error" in out) or ("Exception" in out) or ("No activities" in out)
        if bad:
            ai_log("run " + out[:200])
        return not bad
    except Exception as e:
        ai_log("run " + str(e))
        return False

def find_activity(pkg):
    try:
        cache = json.load(open(ACT_FILE))
    except Exception:
        cache = {}
    if pkg in cache:
        return cache[pkg]
    try:
        r = subprocess.run(["cmd", "package", "resolve-activity", "--user", "0", "--brief", "-a", "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER", pkg], capture_output=True, text=True, timeout=15)
        lines = [l.strip() for l in r.stdout.splitlines() if l.strip().startswith(pkg + "/")]
        if lines:
            cache[pkg] = lines[-1]
            json.dump(cache, open(ACT_FILE, "w"))
            return lines[-1]
    except Exception as e:
        ai_log("activity " + str(e))
    return None

def launch_app(pkg):
    main = ["am", "start", "-a", "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER"]
    comp = find_activity(pkg)
    if comp and run_ok(main + ["-n", comp]):
        return True
    return run_ok(main + ["-p", pkg])

def do_open(key, pkg):
    if launch_app(pkg):
        speak("Opening " + key + ", Triumph.")
    else:
        speak("Sorry Triumph, I could not open " + key + ".")
    return True

def open_app(cmd):
    m = re.match(r"^(?:please\s+)?(?:open|launch|start)\s+(.+)$", cmd)
    if not m:
        return False
    name = re.sub(r"^(?:open|launch|start)\s+", "", m.group(1).strip())
    if not name or name in ("open", "launch", "start"):
        speak("Which app, Triumph?")
        return True
    for key, pkg in sorted(APPS.items(), key=lambda kv: -len(kv[0])):
        if re.search(r"\b" + re.escape(key) + r"\b", name):
            return do_open(key, pkg)
    close = difflib.get_close_matches(name, list(APPS), n=1, cutoff=0.5)
    if close:
        return do_open(close[0], APPS[close[0]])
    speak("Sorry Triumph, I do not know that app yet.")
    return True

def get_contacts():
    try:
        r = subprocess.run(["termux-contact-list"], capture_output=True, text=True, timeout=20)
        return json.loads(r.stdout)
    except Exception:
        return []

def find_number(target):
    digits = re.sub(r"[\s\-]", "", target)
    if re.fullmatch(r"\+?\d{6,15}", digits):
        return digits, digits
    names = {}
    for c in get_contacts():
        n = (c.get("name") or "").lower()
        if n:
            names[n] = c
    for n, c in names.items():
        if target in n:
            return c.get("number"), c.get("name")
    close = difflib.get_close_matches(target, list(names), n=1, cutoff=0.6)
    if close:
        c = names[close[0]]
        return c.get("number"), c.get("name")
    return None, target

def call_person(cmd):
    m = re.match(r"^(?:please\s+)?(?:call|phone|ring)\s+(.+)$", cmd)
    if not m:
        return False
    target = m.group(1).strip()
    number, name = find_number(target)
    if not number:
        speak("Sorry Triumph, I could not find " + target + " in your contacts.")
        return True
    speak("Calling " + name + ", Triumph.")
    wait_speech()
    subprocess.run(["termux-telephony-call", number])
    return True

def compose_message(cmd):
    m = re.match(r"^(?:please\s+)?(?:send\s+)?(?:a\s+)?(whatsapp|sms|text|message|chat|talk\s+to|tell)\s+(?:to\s+)?(.+)$", cmd)
    if not m:
        return False
    rest = m.group(2).strip()
    kind = "whatsapp" if m.group(1) == "whatsapp" else "sms"
    wa = re.search(r"\s*\b(?:in|on|via|through|using|for|with)\s+whatsapp(?:\s+buss?\w*)?\b\s*", rest)
    if wa:
        kind = "whatsapp"
        rest = (rest[:wa.start()] + " " + rest[wa.end():]).strip()
    parts = re.split(r"\s+(?:saying|say|that)\s+", rest, maxsplit=1)
    if len(parts) < 2 or not parts[0].strip() or not parts[1].strip():
        return False
    target = parts[0].strip()
    msg = parts[1].strip()
    number, name = find_number(target)
    if not number:
        speak("Sorry Triumph, I could not find " + target + " in your contacts.")
        return True
    if kind == "sms":
        act = (BIN + "termux-sms-send -n " + shlex.quote(number) + " " + shlex.quote(msg) +
               " && " + BIN + "termux-notification --id jarvis_draft --title Jarvis --content " + shlex.quote("SMS sent to " + name))
        label = "Send SMS"
    else:
        num = re.sub(r"\D", "", number)
        if num.startswith("0"):
            num = "234" + num[1:]
        url = "https://wa.me/" + num + "?text=" + urllib.parse.quote(msg)
        act = (BIN + "am start -a android.intent.action.VIEW -d " + shlex.quote(url) + " -p com.whatsapp.w4b" +
               " && " + BIN + "termux-notification-remove jarvis_draft")
        label = "Open chat"
    subprocess.Popen([BIN + "termux-notification", "--id", "jarvis_draft", "--title", "Message to " + name,
                      "--content", msg, "--priority", "high",
                      "--button1", label, "--button1-action", act,
                      "--button2", "Cancel", "--button2-action", BIN + "termux-notification-remove jarvis_draft"])
    speak("Message for " + name + " is ready. Check your notification.")
    return True

GAME = {"msgs": [], "seen": set(), "ask": False}
SKIP_RE = r"^\d+ (new )?(messages?|chats?)( from \d+ chats?)?$"
PKG_NAMES = {
    "com.whatsapp.w4b": "WhatsApp Business",
    "com.whatsapp": "WhatsApp",
    "com.zhiliaoapp.musically.go": "TikTok",
    "com.zhiliaoapp.musically": "TikTok",
    "com.google.android.gm": "Gmail",
    "com.google.android.gm.lite": "Gmail",
    "com.microsoft.office.outlook": "Outlook",
    "com.yahoo.mobile.client.android.mail": "Yahoo Mail",
    "com.android.email": "Email",
}

def read_notifs():
    try:
        r = subprocess.run(["termux-notification-list"], capture_output=True, text=True, timeout=20)
        return json.loads(r.stdout)
    except Exception:
        return []

def notif_key(n):
    return (n.get("key", ""), str(n.get("when", "")), n.get("content", ""))

def screen_awake():
    try:
        r = subprocess.run(["dumpsys", "power"], capture_output=True, text=True, timeout=10)
        m = re.search(r"mWakefulness=(\w+)", r.stdout)
        if m:
            return m.group(1) == "Awake"
    except Exception:
        pass
    return None

def plural(n, word):
    return str(n) + " " + word + ("" if n == 1 else "s")

def summary_text():
    counts = {}
    for app, who, text in GAME["msgs"]:
        counts[app] = counts.get(app, 0) + 1
    total = sum(counts.values())
    parts = [str(c) + " on " + a for a, c in counts.items()]
    return "You have " + plural(total, "new message") + ": " + ", ".join(parts) + ". Read them?"

def save_msgs():
    try:
        old = json.load(open(MSG_FILE))
    except Exception:
        old = []
    old.extend([list(m) for m in GAME["msgs"]])
    json.dump(old, open(MSG_FILE, "w"))

def announce():
    if not GAME["msgs"]:
        return
    text = summary_text()
    speak(text)
    if BACKGROUND:
        save_msgs()
        GAME["msgs"] = []
        subprocess.Popen([BIN + "termux-notification", "--id", "jarvis", "--title", "Jarvis", "--content", text,
                          "--button1", "Read", "--button1-action", PY + " " + SCRIPT + " readmsgs",
                          "--button2", "Clear", "--button2-action", "rm -f " + MSG_FILE])
    else:
        GAME["ask"] = True

def read_saved():
    try:
        data = json.load(open(MSG_FILE))
    except Exception:
        data = []
    if not data:
        speak("You have no saved messages, Triumph.")
    else:
        parts = ["From " + who + ". " + text[:120] for app, who, text in data]
        speak(" . Next. ".join(parts))
        os.remove(MSG_FILE)
    wait_speech(300)

def read_all_msgs():
    parts = ["From " + who + ". " + text[:120] for app, who, text in GAME["msgs"]]
    speak(" . Next. ".join(parts))
    GAME["msgs"] = []

def read_recent():
    try:
        data = json.load(open(MSG_FILE))
    except Exception:
        data = []
    data += [list(m) for m in GAME["msgs"]]
    if not data:
        speak("You have no new messages, Triumph.")
        return
    parts = ["From " + who + ". " + text[:120] for app, who, text in data]
    speak(" . Next. ".join(parts))
    wait_speech(90)
    GAME["msgs"] = []
    try:
        os.remove(MSG_FILE)
    except Exception:
        pass
    subprocess.Popen([BIN + "termux-notification-remove", "jarvis"])

def watcher():
    last = screen_awake() if SCREEN_OK else None
    last_new = 0
    while True:
        awake = screen_awake() if SCREEN_OK else None
        for n in read_notifs():
            pkg = n.get("packageName", "")
            content = n.get("content", "") or ""
            if pkg not in PKG_NAMES or not content:
                continue
            if re.match(SKIP_RE, content.strip().lower()):
                continue
            k = notif_key(n)
            if k in GAME["seen"]:
                continue
            GAME["seen"].add(k)
            if awake is not True:
                title = re.sub(r"\s*\(\d+ messages?\)", "", n.get("title", "") or "someone")
                text = content
                if ": " in title:
                    title, sender = title.split(": ", 1)
                    text = sender.lstrip("~ ").strip() + " says " + content
                GAME["msgs"].append((PKG_NAMES[pkg], title, text))
                last_new = time.time()
        if GAME["msgs"] and not GAME["ask"]:
            if awake is None:
                if time.time() - last_new > 45:
                    announce()
            elif awake is True and last is False:
                announce()
        last = awake
        time.sleep(15)

AI_MODELS = ["llama-3.3-70b-versatile", "openai/gpt-oss-120b", "llama-3.1-8b-instant"]
AI_SYSTEM = (
    "You are Jarvis, a smart, polite and witty voice assistant living on the owner Android phone, like Jarvis from Iron Man. "
    "The user speech comes from speech recognition, so words may be misspelled or misheard; use common sense. "
    "The user may mix English and Nigerian Pidgin; understand both and answer in the language used. "
    "In Pidgin, how far means hello, how are you, so treat it as a greeting and reply naturally. "
    "Always answer with ONE JSON object and nothing else. "
    'If the user wants the phone to do something, answer {"command": "<one command>"} using exactly one of these forms: '
    "open <app name> | call <name or number> | text <name> saying <message> | whatsapp <name> saying <message> | weather in <city> | news | recent messages | battery | what time is it | what day is it | flashlight on | flashlight off | volume up | volume down | volume max | volume <0-100> | set timer for <number> minutes | note <text> | read my notes | calculate <math> | tell me a joke | mute | unmute | bluetooth settings | wifi settings. "
    'Otherwise answer {"reply": "<your answer>"}. '
    "Replies are spoken aloud: plain text only, no markdown, no emojis, no lists, one to three short sentences unless the user asks for more detail. "
    "Call the user Triumph when you address them by name, never sir. "
    "Be natural, friendly and direct. Say so honestly if you do not know something."
)

def ai_key():
    try:
        return open(KEY_FILE).read().strip()
    except Exception:
        return ""

def load_chat():
    try:
        return json.load(open(CHAT_FILE))[-20:]
    except Exception:
        return []

def save_chat(hist):
    try:
        json.dump(hist[-20:], open(CHAT_FILE, "w"))
    except Exception:
        pass

def ai_route(text):
    key = ai_key()
    if not key:
        return None
    hist = load_chat()
    messages = [{"role": "system", "content": AI_SYSTEM}] + hist + [{"role": "user", "content": text}]
    data = None
    limit_hit = False
    start = time.time()
    for model in AI_MODELS:
        if time.time() - start > 40:
            break
        body = {"model": model, "messages": messages, "temperature": 0.6, "max_tokens": 500, "response_format": {"type": "json_object"}}
        req = urllib.request.Request("https://api.groq.com/openai/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "Authorization": "Bearer " + key, "User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                data = json.loads(r.read().decode())
            break
        except urllib.error.HTTPError as e:
            ai_log(model + " " + str(e.code) + " " + e.read().decode(errors="ignore")[:150])
            if e.code in (401, 403):
                return ("reply", "Groq refused my key, Triumph. Run jarvis-key again.")
            if e.code == 429:
                limit_hit = True
        except Exception as e:
            ai_log(model + " " + str(e))
    if not data:
        if limit_hit:
            return ("reply", "I have used up my AI limit for now, Triumph. Try again in a minute.")
        return None
    try:
        raw = data["choices"][0]["message"]["content"]
        parsed = json.loads(raw)
        if "command" in parsed and parsed["command"]:
            return ("command", str(parsed["command"]).strip())
        reply = parsed.get("reply") or parsed.get("message") or str(raw)
        save_chat(hist + [{"role": "user", "content": text}, {"role": "assistant", "content": reply}])
        return ("reply", reply)
    except Exception as e:
        ai_log("ai_route parse " + str(e))
        return ("reply", "I got a response, Triumph, but could not read it cleanly.")
    return ("reply", "No AI response came back, Triumph.")
# --- COMMAND HANDLERS & HELPERS ---

def get_battery():
    try:
        r = subprocess.run(["termux-battery-status"], capture_output=True, text=True, timeout=10)
        d = json.loads(r.stdout)
        pct = str(d.get("percentage", ""))
        status = "charging" if d.get("plugged", "") != "UNPLUGGED" else "discharging"
        return "Battery is at " + pct + " percent and " + status + "."
    except Exception:
        return "Could not check battery level, Triumph."

def set_flashlight(on=True):
    state = "on" if on else "off"
    try:
        r = subprocess.run(["termux-torch", state], timeout=15, capture_output=True, text=True)
        if r.returncode != 0:
            time.sleep(1)
            subprocess.run(["termux-torch", state], timeout=15)
        return "Flashlight turned " + state + "."
    except Exception:
        return "Could not adjust flashlight, Triumph."

def set_volume(val):
    try:
        if val == "up":
            subprocess.run(["cmd", "media_session", "volume", "--stream", "3", "--adj", "raise"], timeout=5)
            return "Volume turned up."
        elif val == "down":
            subprocess.run(["cmd", "media_session", "volume", "--stream", "3", "--adj", "lower"], timeout=5)
            return "Volume turned down."
        elif val == "max":
            subprocess.run(["cmd", "media_session", "volume", "--stream", "3", "--set", "15"], timeout=5)
            return "Volume set to maximum."
        else:
            v = int(val)
            level = max(0, min(15, int((v / 100.0) * 15)))
            subprocess.run(["cmd", "media_session", "volume", "--stream", "3", "--set", str(level)], timeout=5)
            return "Volume set to " + str(v) + " percent."
    except Exception:
        return "Could not change volume, Triumph."

def set_timer(minutes):
    try:
        sec = int(float(minutes) * 60)
        def alert():
            time.sleep(sec)
            speak("Timer finished, Triumph!")
            subprocess.Popen([BIN + "termux-notification", "--id", "jarvis_timer", "--title", "Jarvis Timer", "--content", "Time is up!"])
        threading.Thread(target=alert, daemon=True).start()
        return "Timer set for " + str(minutes) + " minutes."
    except Exception:
        return "Invalid timer duration, Triumph."

def handle_note(text):
    try:
        with open(NOTES_FILE, "a") as f:
            f.write(time.strftime("[%Y-%m-%d %H:%M] ") + text + "\n")
        return "Note saved, Triumph."
    except Exception:
        return "Could not save note."

def read_notes():
    try:
        if not os.path.exists(NOTES_FILE):
            return "You have no saved notes, Triumph."
        lines = open(NOTES_FILE).read().strip().splitlines()
        if not lines:
            return "Your notes file is empty, Triumph."
        recent = lines[-5:]
        return "Here are your recent notes: " + " . ".join(recent)
    except Exception:
        return "Could not read notes."

def do_math(expr):
    clean = re.sub(r"[^\d+\-*/.() ]", "", expr)
    try:
        res = eval(clean, {"__builtins__": None}, {})
        return "The answer is " + str(res)
    except Exception:
        return "Invalid math expression, Triumph."

# --- DIRECT COMMAND EXECUTOR ---


def normalize_command(cmd):
    c = re.sub(r"\s+", " ", cmd.lower().strip())
    c = re.sub(r"[?.!,]+$", "", c)

    if re.search(r"\b(on|off)\s+(?:the\s+)?(?:flashlight|flash\s*light|torch)\b", c):
        state = "off" if re.search(r"\boff\s+", c) else "on"
        return "flashlight " + state
    if re.search(r"\b(?:turn|switch|put|set)\s+(?:the\s+)?(?:flashlight|flash\s*light|torch)\s+(on|off)\b", c):
        m = re.search(r"\b(on|off)\b", c)
        return "flashlight " + m.group(1)
    if re.search(r"\b(?:turn|switch|put|set)\s+(on|off)\s+(?:the\s+)?(?:flashlight|flash\s*light|torch)\b", c):
        m = re.search(r"\b(on|off)\s+(?:the\s+)?(?:flashlight|flash\s*light|torch)", c)
        return "flashlight " + m.group(1)
    if re.search(r"\b(?:wifi|wi-fi|wi fi)\b", c):
        return "wifi settings"
    if re.search(r"\bbluetooth\b", c):
        return "bluetooth settings"
    # JARVIS_WEB_VOLUME_PERCENT_FIX
    if "volume" in c:
        vm = (re.search(r"\\bmax(?:imum)?\\s*(\\d{1,3})\\b", c)
              or re.search(r"\\b(\\d{1,3})\\s*%", c)
              or re.search(r"\\bvolume\\b.*?\\b(\\d{1,3})\\b", c))
        if vm:
            return "volume " + vm.group(1)
    if re.search(r"\b(?:increase|raise|boost)\s+(?:the\s+)?volume\b|\bvolume\s+up\b", c):
        return "volume up"
    if re.search(r"\b(?:decrease|lower|reduce)\s+(?:the\s+)?volume\b|\bvolume\s+down\b", c):
        return "volume down"
    if re.search(r"\b(?:maximum|max)\s+volume\b|\bvolume\s+max\b", c):
        return "volume max"
    if re.search(r"\b(?:battery status|battery level|check battery)\b", c):
        return "battery"
    if c in ("camera", "open camera", "launch camera", "take photo", "take a photo", "take picture", "take a picture"):
        return "open camera"
    c = re.sub(r"^(?:please\s+)?(?:turn|switch)\s+on\s+", "", c) if c.startswith(("turn on flashlight", "switch on flashlight")) else c
    c = re.sub(r"^set\s+a\s+timer\s+", "set timer ", c)
    c = re.sub(r"^make\s+a\s+note\s+", "note ", c)
    return c


def is_local_command(c):
    return bool(
        re.match(r"^(?:open|launch|start|call|phone|ring|text|sms|whatsapp|message|weather|news|battery|flashlight|flash\s*light|torch|volume|set timer|timer|note|make a note|read|what time|what day|date|mute|unmute|bluetooth|wi-?fi|wifi|calculate|help|tell me a joke|joke|recent|new messages|camera|take photo)\b", c)
        or re.match(r"^(?:on|off)\s+(?:the\s+)?(?:flashlight|flash\s*light|torch)\b", c)
        or re.match(r"^(?:turn|switch)\s+(?:on|off)\s+(?:the\s+)?(?:flashlight|flash\s*light|torch|wifi|wi-?fi|bluetooth)\b", c)
        or re.match(r"^(?:increase|raise|boost|decrease|lower|reduce)\s+(?:the\s+)?volume\b", c)
    )


def run_command(cmd):
    global MUTE
    cmd = normalize_command(cmd)

    if cmd == "open camera":
        if run_ok(["am", "start", "-a", "android.media.action.IMAGE_CAPTURE"]):
            speak("Opening camera, Triumph.")
        else:
            speak("I could not open the camera.")
        return

    if cmd == "wifi settings":
        run_ok(["am", "start", "-a", "android.settings.WIFI_SETTINGS"])
        speak("Opening Wi-Fi settings. Android may require you to switch Wi-Fi on or off there.")
        return
    if cmd == "bluetooth settings":
        run_ok(["am", "start", "-a", "android.settings.BLUETOOTH_SETTINGS"])
        speak("Opening Bluetooth settings.")
        return

    if open_app(cmd):
        return
    if call_person(cmd):
        return
    if compose_message(cmd):
        return

    if cmd.startswith("weather"):
        city = re.sub(r"^weather\s*(?:in)?\s*", "", cmd).strip() or "Asaba"
        speak(weather(city))
    elif cmd == "news" or cmd.startswith("news "):
        speak(news())
    elif any(x in cmd for x in ("recent messages", "read msgs", "read my messages", "read notifications")):
        read_recent()
    elif "battery" in cmd:
        speak(get_battery())
    elif "what time" in cmd or "time is it" in cmd:
        speak("It is " + time.strftime("%I:%M %p"))
    elif "what day" in cmd or "date" in cmd:
        speak("Today is " + time.strftime("%A, %B %d, %Y"))
    elif cmd == "flashlight on" or cmd == "torch on":
        speak(set_flashlight(True))
    elif cmd == "flashlight off" or cmd == "torch off":
        speak(set_flashlight(False))
    elif cmd == "volume up":
        speak(set_volume("up"))
    elif cmd == "volume down":
        speak(set_volume("down"))
    elif cmd == "volume max":
        speak(set_volume("max"))
    elif cmd.startswith("volume "):
        speak(set_volume(cmd.replace("volume", "", 1).strip()))
    elif cmd.startswith("set timer") or cmd.startswith("timer"):
        m = re.search(r"\d+", cmd)
        if m:
            speak(set_timer(m.group(0)))
        else:
            speak("How many minutes, Triumph?")
    elif cmd.startswith("note "):
        speak(handle_note(cmd[5:]))
    elif "read my notes" in cmd or "read notes" in cmd:
        speak(read_notes())
    elif cmd.startswith("calculate "):
        speak(do_math(cmd[10:]))
    elif cmd == "help":
        speak("I can open apps, make calls, prepare messages, check weather and news, read messages, check battery, control flashlight and volume, open Wi-Fi and Bluetooth settings, set timers, save notes and calculate.")
    elif "mute" in cmd and "unmute" not in cmd:
        MUTE = True
        print("Jarvis: Muted.")
    elif "unmute" in cmd:
        MUTE = False
        speak("I am unmuted, Triumph.")
    else:
        ans = smart_reply(cmd)
        if ans == "__DONE__":
            return
        ans = ans or web_answer(cmd)
        if ans:
            speak(ans)
        else:
            speak("I am not sure how to handle that command yet, Triumph.")


# --- MAIN LOOP ---

# --- SMART FALLBACK (added by patch_smart.py) ---
SMART_CMDS = ["flashlight on", "flashlight off", "volume up", "volume down", "volume max", "mute", "unmute", "battery", "help"]
_SMART_BUSY = [False]
_RECENT_FILE = os.path.expanduser("~/.jarvis_recent.json")

def _recent_load():
    try:
        import json
        return json.load(open(_RECENT_FILE))
    except Exception:
        return []

def _recent_add(role, text):
    try:
        import json
        r = _recent_load()
        r.append({"r": role, "t": str(text)[:300]})
        json.dump(r[-10:], open(_RECENT_FILE, "w"))
    except Exception:
        pass

def remember_user(text):
    _recent_add("user", text)

def _smart_key():
    import re
    for p in ("~/.groq_key", "~/.jarvis_key"):
        try:
            m = re.search(r"gsk_[A-Za-z0-9]{20,}", open(os.path.expanduser(p)).read())
            if m:
                return m.group(0)
        except Exception:
            pass
    m = re.search(r"gsk_[A-Za-z0-9]{20,}", os.environ.get("GROQ_API_KEY", ""))
    return m.group(0) if m else None

SMART_MODELS = ["openai/gpt-oss-120b", "llama-3.1-8b-instant", "llama-3.3-70b-versatile"]

def _smart_call(key, messages):
    import json, urllib.request
    last = None
    for m in SMART_MODELS:
        body = {"model": m, "messages": messages, "temperature": 0.5, "max_tokens": 700,
                "response_format": {"type": "json_object"}}
        if m.startswith("openai/gpt-oss"):
            body["reasoning_effort"] = "low"
        req = urllib.request.Request("https://api.groq.com/openai/v1/chat/completions",
                                     data=json.dumps(body).encode(),
                                     headers={"Authorization": "Bearer " + key, "Content-Type": "application/json",
                                              "User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                txt = json.load(r)["choices"][0]["message"]["content"] or ""
            if txt.strip():
                return txt
        except Exception as e:
            last = e
    raise last or RuntimeError("no reply")

def smart_reply(text):
    if _SMART_BUSY[0]:
        return None
    _SMART_BUSY[0] = True
    try:
        import json
        key = _smart_key()
        if not key:
            return None
        recent = _recent_load()[-8:]
        convo = "\n".join(("User: " if x["r"] == "user" else "Jarvis: ") + x["t"] for x in recent)
        system = ("You are Jarvis, a smart, friendly phone assistant for Triumph. You understand any language, "
                  "Nigerian Pidgin, slang and typos. Reply in the language the user used, in one or two short sentences. "
                  "Use the recent conversation to understand short messages like off, ok, yes, again. "
                  "Return ONLY JSON: {\"command\": \"\", \"reply\": \"\"}. "
                  "Set command to exactly one of these only when the user clearly wants that phone action: "
                  + ", ".join(SMART_CMDS) + ". Otherwise leave command empty and put your answer in reply. "
                  "Never put anything except those exact strings in command.")
        msgs = [{"role": "system", "content": system},
                {"role": "user", "content": "Recent conversation:\n" + convo + "\n\nLatest message: " + text}]
        d = json.loads(_smart_call(key, msgs))
        cmd = str(d.get("command", "")).strip().lower()
        reply = str(d.get("reply", "")).strip()
        if cmd in SMART_CMDS:
            _recent_add("assistant", "(did: " + cmd + ")")
            run_command(cmd)
            return "__DONE__"
        if reply:
            _recent_add("assistant", reply)
            return reply
        return None
    except Exception:
        return None
    finally:
        _SMART_BUSY[0] = False
# --- END SMART FALLBACK ---



def show_command_menu():
    global MODE

    while True:
        print("\n")
        print("========== JARVIS START ==========")
        print()
        print("  1. Talk")
        print("     One voice command and reply")
        print()
        print("  2. Live Talk")
        print("     Continuous voice conversation")
        print()
        print("  3. Type Your Command")
        print()
        print("  4. Input API Key")
        print()
        print("  5. Upload Image / Ask AI")
        print()
        print("  6. Exit")
        print()
        print("  0. Back")
        print()
        print("----------------------------------------")
        print("    DESIGNED AND CREATED BY Triumph")
        print("========================================")

        choice = input("\nChoose an option: ").strip()

        if choice == "6":
            print("JARVIS shutting down. Goodbye, Triumph.")
            return False

        if choice == "0":
            continue

        if choice == "1":
            MODE = "once"
            print("\nJARVIS: Talk mode activated.")
            try:
                command = listen()
                if command and command not in ("0", "off", "exit", "quit"):
                    process_text(command)
            except SystemExit:
                pass
            except Exception as e:
                ai_log("talk mode: " + str(e))
                print("Talk mode error:", e)
            MODE = "once"
            input("\nPress Enter to return to menu...")
            continue

        if choice == "2":
            MODE = "live"
            print("\nLIVE TALK ACTIVE. Say OFF or EXIT to stop.")
            try:
                while True:
                    command = listen()
                    if command in ("off", "exit", "quit", "shut down", "jarvis off"):
                        speak("Live talk stopped. Returning to menu.")
                        break
                    if command:
                        process_text(command)
            except SystemExit:
                pass
            except KeyboardInterrupt:
                print("\nLive talk stopped.")
            except Exception as e:
                ai_log("live mode: " + str(e))
                print("Live mode error:", e)
            MODE = "once"
            continue

        if choice == "3":
            MODE = "text"
            print("\nTYPE MODE ACTIVE. Enter 0 to return to menu.")
            while True:
                try:
                    command = input("\nYou: ").strip()
                    if command == "0":
                        break
                    if command:
                        process_text(command)
                except SystemExit:
                    break
                except (KeyboardInterrupt, EOFError):
                    break
                except Exception as e:
                    ai_log("text mode: " + str(e))
                    print("Error:", e)
            MODE = "once"
            continue

        if choice == "4":
            key = input("\nPaste your Groq API key: ").strip()
            if not key:
                print("No key entered.")
            elif not key.startswith("gsk_"):
                print("That does not look like a Groq API key. No changes made.")
            else:
                try:
                    with open(KEY_FILE, "w") as f:
                        f.write(key)
                    os.chmod(KEY_FILE, 0o600)
                    print("Groq API key saved successfully.")
                except Exception as e:
                    print("Could not save key:", e)
            input("\nPress Enter to return to menu...")
            continue

        if choice == "5":
            print("\nOpening JARVIS image chat...")
            try:
                import socket
                running = False
                sock = socket.socket()
                try:
                    running = sock.connect_ex(("127.0.0.1", 8765)) == 0
                finally:
                    sock.close()

                if not running:
                    subprocess.Popen(
                        [PY, HOME + "/jarvis_web.py"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True
                    )
                    time.sleep(1)

                subprocess.run(
                    ["termux-open-url", "http://localhost:8765"],
                    check=False
                )
            except Exception as e:
                print("Could not open image chat:", e)
            input("\nPress Enter to return to menu...")
            continue

        print("Invalid choice. Choose 0 to 6.")

    return True

def process_text(user_input):
    if not user_input:
        return
    if user_input.strip().lower() == "0":
        return
    if user_input.strip().lower() in ("exit", "quit", "bye"):
        speak("Goodbye Triumph.")
        sys.exit(0)

    remember_user(user_input)
    normalized = normalize_command(user_input)
    if is_local_command(normalized):
        run_command(normalized)
        return

    res = ai_route(user_input)
    if res:
        kind, val = res
        if kind == "command":
            run_command(val)
        else:
            speak(val)
    else:
        run_command(user_input)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "cmd":
        command = " ".join(sys.argv[2:]).strip()
        if command:
            run_command(command)
        return

    if len(sys.argv) > 1 and sys.argv[1] == "readmsgs":
        read_saved()
        return

    global SCREEN_OK, MODE
    MODE = "once"
    SCREEN_OK = screen_awake() is not None
    threading.Thread(target=watcher, daemon=True).start()

    speak("Jarvis start.")
    show_command_menu()

if __name__ == "__main__":
    main()
