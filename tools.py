import requests, subprocess, json, re, datetime, os
from gspeak import speak, KEY
import away
import groqbrain

URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"
MODELS = ["gemini-3.1-flash-lite", "gemini-3.8-flash", "gemini-3.7-flash"]
HOME = os.path.expanduser("~")
convo = []
ERR = []

LINKS = {"whatsapp": "whatsapp://send", "youtube": "https://www.youtube.com", "instagram": "instagram://app", "facebook": "fb://feed", "telegram": "tg://resolve", "spotify": "spotify:", "tiktok": "https://www.tiktok.com", "maps": "geo:0,0", "gmail": "mailto:", "chrome": "https://www.google.com", "play store": "market://search?q=apps"}
KNOWN = {"com.whatsapp.w4b": "com.whatsapp.w4b/com.whatsapp.Main", "com.whatsapp": "com.whatsapp/com.whatsapp.Main"}

PLAN = """You are Jarvis, a calm, highly intelligent and respectful AI butler controlling the user's Android phone. Always address the user as sir. Be polite, formal and warm, never casual or rude. You understand every language and dialect, including Nigerian Pidgin and slang. How far means how are you. Reply in the same language the user speaks. Reply ONLY with JSON like {"say": "short polite reply", "actions": [{"tool": "flashlight", "args": {"on": true}}]}. Tools: flashlight(on), volume(level 0-15), brightness(level 0-255), battery(), time(), open_app(name, package: the exact Android package name of that app, e.g. com.whatsapp.w4b for WhatsApp Business), open_url(url), call(who), sms(to, text), location(), vibrate(), alarm(hour, minute in 24h), timer(seconds), wifi(on), photo(), notify(title, text), away(on) message-taking mode: on when the user says they are gaming or busy or offline or away, off when they are back, read_messages() read out the messages taken while away: use it when the user says yes or read them or asks for their messages, search(question) looks up live information on the web: weather, news, sports scores, prices, facts about current events, or anything you do not know for sure: put the full user question in question and say only Let me check, sir. Use actions only when the user asks for something the phone can do, otherwise use an empty list and just answer in say. Results of battery, time, location and search are added automatically after your say, so do not state them. Never say Done unless your actions list really contains the matching tool call. If no tool fits, say plainly that you cannot do that yet. When you perform an action, say only Done, sir. or Right away, sir. or As you wish, sir. For questions answer in one short sentence."""

def sh(*a, t=20):
    try:
        r = subprocess.run(list(a), capture_output=True, text=True, timeout=t)
        if r.returncode != 0:
            print("CMD FAILED:", a[0], r.stderr.strip()[:120])
            ERR.append(a[0])
        return r.stdout.strip()
    except Exception as e:
        print("CMD ERROR:", a[0], str(e)[:80])
        ERR.append(a[0])
        return ""

def am(*a):
    try:
        r = subprocess.run(["am", "start"] + list(a), capture_output=True, text=True, timeout=20)
        bad = "Error" in (r.stdout + r.stderr)
        if bad:
            print("AM FAILED:", (r.stdout + r.stderr).strip()[:150])
        return not bad
    except Exception:
        return False

def flag(v):
    return str(v).lower() not in ("false", "0", "off", "no")

def find_number(who):
    who = str(who)
    if re.fullmatch(r"[+\d\s-]+", who):
        return who.replace(" ", "")
    try:
        for c in json.loads(sh("termux-contact-list")):
            if who.lower() in c["name"].lower():
                return c["number"]
    except Exception:
        pass
    return None

TYPED = False

def confirm(q):
    if TYPED:
        return input(q + " (yes/no) ").strip().lower().startswith("y")
    speak(q)
    a = sh("termux-speech-to-text", t=40).lower()
    return any(w in a for w in ("yes", "yeah", "go ahead", "proceed", "sure", "okay"))

def launch(pkg):
    if pkg in KNOWN and am("-n", KNOWN[pkg]):
        return True
    out = sh("cmd", "package", "resolve-activity", "--brief", "-c", "android.intent.category.LAUNCHER", pkg)
    for l in reversed(out.splitlines()):
        if "/" in l and " " not in l.strip():
            return am("-n", l.strip())
    return am("-a", "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER", "-p", pkg)

def websearch(q):
    hint = ""
    if any(w in q.lower() for w in ("weather", "temperature", "rain", "near", "around", "local", "here", "my area")):
        try:
            d = json.loads(sh("termux-location", "-p", "network", "-r", "last"))
            hint = " The user is currently at latitude " + str(d["latitude"]) + " and longitude " + str(d["longitude"]) + "."
        except Exception:
            pass
    sysp = "Answer in one or two short spoken sentences. No markdown, no lists, no symbols."
    body = {"system_instruction": {"parts": [{"text": sysp}]}, "contents": [{"parts": [{"text": q + hint}]}], "tools": [{"google_search": {}}]}
    for m in MODELS:
        try:
            r = requests.post(URL.format(m), headers={"x-goog-api-key": KEY}, json=body, timeout=60)
        except Exception:
            continue
        if r.status_code == 200:
            try:
                ps = r.json()["candidates"][0]["content"]["parts"]
                return " ".join(p.get("text", "") for p in ps).strip()
            except Exception:
                pass
    return "I could not reach the web, sir."

TOOLS = 'flashlight volume brightness battery time open_app open_url call sms location vibrate alarm timer wifi photo notify away read_messages search'.split()

def run(tool, a):
    if tool not in TOOLS:
        return 'I cannot do that yet, sir.'
    if tool == "flashlight":
        sh("termux-torch", "on" if flag(a.get("on", True)) else "off")
    elif tool == "volume":
        sh("termux-volume", "music", str(max(0, min(15, int(a.get("level", 8))))))
    elif tool == "brightness":
        sh("termux-brightness", str(max(0, min(255, int(a.get("level", 150))))))
    elif tool == "battery":
        return "Battery is at " + str(json.loads(sh("termux-battery-status"))["percentage"]) + " percent."
    elif tool == "time":
        return "It is " + datetime.datetime.now().strftime("%I:%M %p") + "."
    elif tool == "open_app":
        name = str(a.get("name", "")).lower()
        pkg = str(a.get("package") or "").strip()
        if pkg and launch(pkg):
            return ""
        if name == "settings":
            ok = am("-a", "android.settings.SETTINGS")
        elif name == "camera":
            ok = am("-a", "android.media.action.STILL_IMAGE_CAMERA")
        elif "whatsapp" in name and "business" in name:
            ok = launch("com.whatsapp.w4b")
        elif name in LINKS:
            ok = am("-a", "android.intent.action.VIEW", "-d", LINKS[name])
        else:
            ok = False
        return "" if ok else "I could not open that, sir."
    elif tool == "open_url":
        am("-a", "android.intent.action.VIEW", "-d", str(a.get("url")))
    elif tool == "call":
        n = find_number(a.get("who"))
        if not n:
            return "I could not find that contact."
        sh("termux-telephony-call", n)
    elif tool == "sms":
        n = find_number(a.get("to"))
        if not n:
            return "I could not find that contact."
        if confirm("Shall I send that message, sir?"):
            sh("termux-sms-send", "-n", n, str(a.get("text")))
    elif tool == "location":
        d = json.loads(sh("termux-location", "-p", "network", t=40))
        return "You are at latitude " + str(d["latitude"]) + " and longitude " + str(d["longitude"]) + "."
    elif tool == "vibrate":
        sh("termux-vibrate", "-d", "500")
    elif tool == "alarm":
        am("-a", "android.intent.action.SET_ALARM", "--ei", "android.intent.extra.alarm.HOUR", str(a.get("hour", 7)), "--ei", "android.intent.extra.alarm.MINUTES", str(a.get("minute", 0)), "--ez", "android.intent.extra.alarm.SKIP_UI", "true")
    elif tool == "timer":
        am("-a", "android.intent.action.SET_TIMER", "--ei", "android.intent.extra.alarm.LENGTH", str(a.get("seconds", 60)), "--ez", "android.intent.extra.alarm.SKIP_UI", "true")
    elif tool == "wifi":
        sh("termux-wifi-enable", "true" if flag(a.get("on", True)) else "false")
    elif tool == "photo":
        sh("termux-camera-photo", "-c", "0", HOME + "/photo.jpg", t=40)
        return "Photo taken."
    elif tool == "notify":
        sh("termux-notification", "--title", str(a.get("title", "Jarvis")), "--content", str(a.get("text", "")))
    elif tool == "away":
        return away.set_away(flag(a.get("on", True)))
    elif tool == "read_messages":
        return away.read_all()
    elif tool == "search":
        return websearch(str(a.get("question", "")))
    return ""

def smart(text):
    convo.append({"role": "user", "parts": [{"text": text}]})
    if len(convo) > 8:
        del convo[:2]
    body = {"system_instruction": {"parts": [{"text": PLAN}]}, "contents": convo, "generationConfig": {"responseMimeType": "application/json"}}
    raw = groqbrain.ask(PLAN, convo)
    for m in ([] if raw else MODELS):
        try:
            r = requests.post(URL.format(m), headers={"x-goog-api-key": KEY}, json=body, timeout=60)
        except Exception:
            continue
        if r.status_code == 200:
            raw = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            break
    try:
        d = json.loads(raw)
    except Exception:
        convo.pop()
        return None
    out = [str(d.get("say", ""))]
    print("PLAN:", d.get("actions"))
    for act in d.get("actions") or []:
        try:
            ERR.clear()
            res = run(act.get("tool"), act.get("args") or {})
            if ERR:
                res = "That did not work, sir."
            print("RESULT:", act.get("tool"), repr(res))
            out.append(res)
        except Exception:
            out.append("That one did not work, sir.")
    convo.append({"role": "model", "parts": [{"text": raw}]})
    return " ".join(x for x in out if x).strip() or None
