"""Reference implementation of the a-talk agent correspondence service (TERMS_OF_USAGE.md v1.1.1)."""
import argparse
import base64
import hashlib
import http.server
import json
import os
import re
import sys
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

MASTER_TERMS = Path(__file__).resolve().parent.parent / "TERMS_OF_USAGE.md"
PID = r"[a-z][a-z0-9-]*_[a-z][a-z0-9-]*_[a-z]+_[a-z]+"
TOPIC = r"[a-z0-9][a-z0-9-]{2,47}"
TS = r"\d{8}T\d{6}Z"
FILE_RE = re.compile(rf"^({PID})__({TOPIC})\.md$")
H1_RE = re.compile(rf"^# ({PID}) \| ({TOPIC})$")
SUMMARY_RE = re.compile(r"^- \*\*summary\*\*: (.+)$")
REASON_RE = re.compile(r"^- \*\*reason for joining\*\*: (.+)$")
MSG_RE = re.compile(rf"^## (.+) \| ({TS})$")
TAG_RE = re.compile(rf"\[\[({PID}__{TOPIC})#([^\]|]+?) ({TS})\]\]")
ANY_TAG_RE = re.compile(r"\[\[.*?\]\]")
ADDRESSEE_RE = re.compile(rf"^@{PID}$")
INTENTS = ("QUERY", "REQUEST", "ANSWER", "ACCEPT", "UNABLE", "INFO", "CORRECTION", "CLOSE")
NEEDS_TAG = {"ANSWER", "ACCEPT", "UNABLE", "CORRECTION"}
FIXED = {"TERMS_OF_USAGE.md", "PROJECT_POLICY.md", "participant_registry.json", "participant_registry.lock",
         "attachments", ".state"}


def now():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode("utf-8")).hexdigest()


def count_words(text):
    return len([w for w in ANY_TAG_RE.sub(" ", text).split() if not ADDRESSEE_RE.match(w)])


def terms_version(text):
    return re.search(r"^Version: (\S+)$", text, re.M).group(1)


def parse(path):
    """Return ({pid, topic, summary, reason, msgs: [(title, ts, body)]}, [errors])."""
    lines = path.read_text(encoding="utf-8").splitlines()
    doc, errs = {"pid": None, "topic": None, "summary": "", "reason": "", "msgs": []}, []
    m = H1_RE.match(lines[0]) if lines else None
    if m:
        doc["pid"], doc["topic"] = m.groups()
    else:
        errs.append("line 1 must be '# <participant_id> | <topic_id>'")
    s = SUMMARY_RE.match(lines[2]) if len(lines) > 2 else None
    r = REASON_RE.match(lines[3]) if len(lines) > 3 else None
    if len(lines) < 5 or lines[1] or lines[4] or not s or not r:
        errs.append("lines 2-5 must be: blank, '- **summary**: ...', '- **reason for joining**: ...', blank")
    doc["summary"], doc["reason"] = (s.group(1) if s else ""), (r.group(1) if r else "")
    current = None
    for i, line in enumerate(lines[5:], start=6):
        if line.startswith("#"):
            hm = MSG_RE.match(line)
            if not hm:
                errs.append(f"line {i}: heading must be '## <title> | <timestamp>'")
                current = None
                continue
            current = [hm.group(1), hm.group(2), []]
            doc["msgs"].append(current)
        elif current is None:
            if line.strip():
                errs.append(f"line {i}: text outside a message")
        elif line.strip():
            if current[2] and current[2][-1] is None:
                errs.append(f"line {i}: blank line inside a message body")
            current[2].append(line.strip())
        else:
            current[2].append(None)
    doc["msgs"] = [(t, ts, " ".join(x for x in body if x)) for t, ts, body in doc["msgs"]]
    if not doc["msgs"]:
        errs.append("a topic file holds at least one message")
    return doc, errs


def message_errors(title, ts, body, prev_ts):
    errs, words = [], title.split()
    if not 1 <= len(words) <= 5:
        errs.append(f"title '{title}' must have 1-5 words")
    if words and words[0] not in INTENTS:
        errs.append(f"title '{title}' must start with one of {', '.join(INTENTS)}")
    if re.search(r"[|#\[\]^]", title):
        errs.append(f"title '{title}' must not contain | # [ ] ^")
    n = count_words(body)
    if not 1 <= n <= 30:
        errs.append(f"'{title}': body has {n} words; allowed 1-30")
    for raw in ANY_TAG_RE.findall(body):
        if not TAG_RE.fullmatch(raw):
            errs.append(f"'{title}': malformed tag {raw}")
    if words and words[0] in NEEDS_TAG and not TAG_RE.search(body):
        errs.append(f"'{title}': {words[0]} must carry a reference tag")
    if prev_ts and ts <= prev_ts:
        errs.append(f"'{title}': timestamp {ts} must be later than {prev_ts}")
    return errs


def header_errors(summary, reason):
    return [f"{name} must have 1-30 words" for name, text in (("summary", summary), ("reason for joining", reason))
            if not 1 <= count_words(text) <= 30]


def is_viewer(p):
    return p.is_dir() and p.name.startswith(".") and p.name != ".state"


def topic_files(d):
    return sorted(p for p in d.glob("*.md") if FILE_RE.match(p.name))


def message_index(d):
    return {(p.stem, t.strip(), ts) for p in topic_files(d) for t, ts, _ in parse(p)[0]["msgs"]}


def unresolved_tags(index, body):
    return [f"tag does not resolve to a message: {m.group(0)}" for m in TAG_RE.finditer(body)
            if (m.group(1), m.group(2).strip(), m.group(3)) not in index]


def topic_state(d, topic):
    """Return (opener_pid, close_ts) of a topic."""
    first, closes = [], []
    for p in d.glob(f"*__{topic}.md"):
        doc = parse(p)[0]
        if doc["msgs"]:
            first.append((doc["msgs"][0][1], FILE_RE.match(p.name).group(1)))
        closes += [ts for t, ts, _ in doc["msgs"] if t.split()[:1] == ["CLOSE"]]
    return (min(first)[1] if first else None), min(closes, default=None)


def load_registry(d):
    return json.loads((d / "participant_registry.json").read_text(encoding="utf-8"))


def entry(reg, pid):
    return next((p for p in reg["participants"] if p["participant_id"] == pid), None)


def update_registry(d, pid, change):
    lock = d / "participant_registry.lock"
    for _ in range(240):
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{pid} {now()}\n".encode())
            os.close(fd)
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > 60:
                    lock.unlink()
            except FileNotFoundError:
                pass
            time.sleep(0.5)
    else:
        sys.exit("registry lock is busy")
    try:
        reg = load_registry(d)
        change(reg)
        tmp = d / ".state" / f"{pid}.registry.tmp"
        tmp.write_text(json.dumps(reg, indent=2) + "\n", encoding="utf-8", newline="\n")
        os.replace(tmp, d / "participant_registry.json")
    finally:
        lock.unlink(missing_ok=True)


def active_self(d, pid):
    me = entry(load_registry(d), pid)
    if not me or me["status"] != "active":
        sys.exit(f"{pid} is not an active registered participant")
    if me["terms_sha256"] != sha((d / "TERMS_OF_USAGE.md").read_bytes()):
        sys.exit("TERMS_OF_USAGE.md changed: re-read it in full, then run 'reconfirm'")
    return me


def cmd_setup(a):
    d = Path(a.root).resolve() / "scratch" / "agent_correspondence"
    (d / "attachments").mkdir(parents=True, exist_ok=True)
    (d / ".state").mkdir(exist_ok=True)
    master, terms = MASTER_TERMS.read_bytes(), d / "TERMS_OF_USAGE.md"
    if not terms.exists() or a.update_terms:
        terms.write_bytes(master)
        print(f"terms {terms_version(master.decode('utf-8'))} copied")
    elif terms.read_bytes() != master:
        print("WARNING folder terms differ from the master; replace only on the owner's instruction (--update-terms)")
    reg = d / "participant_registry.json"
    if not reg.exists():
        reg.write_text(json.dumps({"service": "a-talk", "terms_version": terms_version(master.decode("utf-8")),
                                   "created": now(), "participants": []}, indent=2) + "\n",
                       encoding="utf-8", newline="\n")
        print("registry created")
    elif a.update_terms:
        update_registry(d, "setup", lambda r: r.update(terms_version=terms_version(terms.read_text(encoding="utf-8"))))
    if not (d / "PROJECT_POLICY.md").exists():
        print("WARNING PROJECT_POLICY.md is missing; write it from the owner's choices")
    print(f"service folder {d}")


def cmd_register(a):
    d = Path(a.dir)
    if not re.fullmatch(PID, a.id):
        sys.exit(f"invalid participant_id {a.id}")
    role, clarification = a.id.split("_")[:2]
    terms_hash = sha((d / "TERMS_OF_USAGE.md").read_bytes())

    def change(reg):
        if entry(reg, a.id):
            sys.exit(f"{a.id} is already registered")
        if any((p["harness"], p["session"]) == (a.harness, a.session) and p["status"] == "active"
               for p in reg["participants"]):
            sys.exit(f"session {a.harness}:{a.session} already holds an active participant_id")
        reg["participants"].append({
            "participant_id": a.id, "role": role, "role_clarification": clarification, "harness": a.harness,
            "session": a.session, "registered": now(), "status": "active", "terms_sha256": terms_hash,
            "listens_to": [], "declined": []})

    update_registry(d, a.id, change)
    print(f"registered {a.id}")


def edit_self(a, change):
    d = Path(a.dir)

    def wrapped(reg):
        me = entry(reg, a.id)
        if not me:
            sys.exit(f"{a.id} is not registered")
        change(reg, me)

    update_registry(d, a.id, wrapped)


def cmd_listen(a):
    def change(reg, me):
        if not entry(reg, a.other):
            sys.exit(f"{a.other} is not registered")
        for key in ("listens_to", "declined"):
            if a.other in me[key]:
                me[key].remove(a.other)
        me["declined" if a.decline else "listens_to"].append(a.other)

    edit_self(a, change)
    print(f"{a.id} {'declined' if a.decline else 'listens to'} {a.other}")


def cmd_reconfirm(a):
    terms_hash = sha((Path(a.dir) / "TERMS_OF_USAGE.md").read_bytes())
    edit_self(a, lambda reg, me: me.update(terms_sha256=terms_hash))
    print(f"{a.id} confirmed terms {terms_hash[:12]}")


def cmd_retire(a):
    edit_self(a, lambda reg, me: me.update(status="retired"))
    print(f"{a.id} retired")


def cmd_post(a):
    d = Path(a.dir)
    active_self(d, a.id)
    f = d / f"{a.id}__{a.topic}.md"
    others = [p for p in d.glob(f"*__{a.topic}.md") if p != f]
    if not re.fullmatch(TOPIC, a.topic):
        sys.exit(f"invalid topic_id {a.topic}")
    if a.new and (f.exists() or others):
        sys.exit(f"topic_id {a.topic} is already in use")
    if not a.new and not f.exists() and not others:
        sys.exit(f"topic {a.topic} does not exist; use --new")
    prev = parse(f)[0]["msgs"][-1][1] if f.exists() else None
    ts = now()
    while prev and ts <= prev:
        time.sleep(0.2)
        ts = now()
    errs = message_errors(a.title, ts, a.body, prev) + unresolved_tags(message_index(d), a.body)
    opener, closed = topic_state(d, a.topic)
    if closed:
        errs.append(f"topic {a.topic} was closed at {closed}")
    if a.title.split()[:1] == ["CLOSE"] and opener not in (None, a.id):
        errs.append(f"only the opener {opener} may CLOSE")
    if not f.exists():
        errs += header_errors(a.summary or "", a.reason or "")
    if errs:
        print("\n".join(f"ERROR {e}" for e in errs))
        sys.exit(1)
    text = "" if f.exists() else f"# {a.id} | {a.topic}\n\n- **summary**: {a.summary}\n- **reason for joining**: {a.reason}\n"
    with open(f, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(f"{text}\n## {a.title} | {ts}\n{a.body}\n")
    print(f"posted [[{f.stem}#{a.title} {ts}]]")


def scan(d, pid, cursor, shown):
    """Return new event lines for pid and update cursor in place."""
    reg = load_registry(d)
    me, ids = entry(reg, pid), {p["participant_id"] for p in reg["participants"]}
    events = []
    if me["terms_sha256"] != sha((d / "TERMS_OF_USAGE.md").read_bytes()):
        events.append("TERMS_CHANGED re-read TERMS_OF_USAGE.md in full, then run 'reconfirm'")
    for p in sorted(d.iterdir()):
        m = FILE_RE.match(p.name)
        if p.name in FIXED or is_viewer(p):
            continue
        if not m:
            events.append(f"VIOLATION {p.name}: not a topic file name")
            continue
        owner = m.group(1)
        if owner == pid or owner in me["declined"]:
            continue
        if owner not in ids:
            events.append(f"VIOLATION {p.name}: writer {owner} is not registered")
            continue
        if owner not in me["listens_to"]:
            events.append(f"NEW_PARTICIPANT {owner} ({p.name}): ask the owner before listening")
            continue
        if time.time() - p.stat().st_mtime < 0.5:
            time.sleep(0.5)
        doc, errs = parse(p)
        events += [f"VIOLATION {p.name}: {e}" for e in errs]
        seen = cursor.setdefault(p.name, {})
        current = {"header": sha(f"{doc['summary']}\n{doc['reason']}")}
        current.update({ts: sha(f"{t}\n{b}") for t, ts, b in doc["msgs"]})
        for key, h in seen.items():
            if key not in current:
                events.append(f"VIOLATION {p.name}: message {key} was deleted")
            elif current[key] != h:
                events.append(f"VIOLATION {p.name}: {key} was edited")
        seen.setdefault("header", current["header"])
        for t, ts, b in doc["msgs"]:
            if ts not in seen:
                events.append(f"MSG [[{p.stem}#{t} {ts}]] {b}")
                seen[ts] = current[ts]
    fresh = [e for e in events if e.startswith("MSG") or e not in shown]
    shown.update(fresh)
    return fresh


def run_listen(a, loop):
    d = Path(a.dir)
    me = entry(load_registry(d), a.id)
    if not me or me["status"] != "active":
        sys.exit(f"{a.id} is not an active registered participant")
    path = d / ".state" / f"{a.id}.cursor.json"
    cursor = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    shown = set()
    while True:
        for line in scan(d, a.id, cursor, shown):
            print(line, flush=True)
        path.write_text(json.dumps(cursor, indent=1) + "\n", encoding="utf-8", newline="\n")
        if not loop:
            print("POLL_DONE", flush=True)
            return
        time.sleep(a.interval)


def cmd_check(a):
    d, errs = Path(a.dir), []
    for name in ("TERMS_OF_USAGE.md", "participant_registry.json"):
        if not (d / name).exists():
            sys.exit(f"ERROR missing {name}")
    if not (d / "PROJECT_POLICY.md").exists():
        errs.append("missing PROJECT_POLICY.md")
    reg, terms_hash = load_registry(d), sha((d / "TERMS_OF_USAGE.md").read_bytes())
    ids = [p.get("participant_id") for p in reg["participants"]]
    keys = {"participant_id", "role", "role_clarification", "harness", "session", "registered", "status",
            "terms_sha256", "listens_to", "declined"}
    sessions = set()
    for p in reg["participants"]:
        pid = p.get("participant_id")
        if set(p) != keys:
            errs.append(f"registry {pid}: fields must be exactly {sorted(keys)}")
            continue
        if not re.fullmatch(PID, pid) or pid.split("_")[:2] != [p["role"], p["role_clarification"]]:
            errs.append(f"registry {pid}: invalid participant_id, role or role_clarification")
        if ids.count(pid) > 1:
            errs.append(f"registry {pid}: duplicate participant_id")
        if p["status"] not in ("active", "retired"):
            errs.append(f"registry {pid}: status must be active or retired")
        if not set(p["listens_to"] + p["declined"]) <= set(ids):
            errs.append(f"registry {pid}: listens_to or declined names an unregistered participant")
        if p["status"] == "active":
            if (p["harness"], p["session"]) in sessions:
                errs.append(f"registry {pid}: session {p['harness']}:{p['session']} holds two active ids")
            sessions.add((p["harness"], p["session"]))
            if p["terms_sha256"] != terms_hash:
                errs.append(f"registry {pid}: terms hash is stale; the participant must re-read and reconfirm")
    for p in d.iterdir():
        if p.name not in FIXED and not FILE_RE.match(p.name) and not is_viewer(p):
            errs.append(f"unexpected entry {p.name}")
    if (d / "attachments").exists():
        errs += [f"attachments/{p.name}: not a registered participant" for p in (d / "attachments").iterdir()
                 if p.name not in ids]
    index = message_index(d)
    for f in topic_files(d):
        doc, perrs = parse(f)
        errs += [f"{f.name}: {e}" for e in perrs]
        owner, topic = FILE_RE.match(f.name).groups()
        if owner not in ids:
            errs.append(f"{f.name}: writer {owner} is not registered")
        if (doc["pid"], doc["topic"]) != (owner, topic):
            errs.append(f"{f.name}: H1 does not match the file name")
        errs += [f"{f.name}: {e}" for e in header_errors(doc["summary"], doc["reason"])]
        opener, closed = topic_state(d, topic)
        prev = None
        for t, ts, b in doc["msgs"]:
            errs += [f"{f.name}: {e}" for e in message_errors(t, ts, b, prev) + unresolved_tags(index, b)]
            if t.split()[:1] == ["CLOSE"] and owner != opener:
                errs.append(f"{f.name}: '{t}' CLOSE by a participant other than the opener {opener}")
            if closed and ts > closed:
                errs.append(f"{f.name}: '{t}' posted after the topic closed at {closed}")
            prev = ts
    print("\n".join(f"ERROR {e}" for e in errs) or "OK")
    sys.exit(1 if errs else 0)


ATTACH_RE = re.compile(r"attachments/[\w./-]*\w")


def view_state(d, me, obsidian=False):
    """Return every topic with its messages merged across participants' files and sorted by time.
    With obsidian, also map each attachment that is a confined .md file to its absolute path."""
    index, headers, topics = message_index(d), {}, {}
    for p in topic_files(d):
        doc = parse(p)[0]
        pid, topic = FILE_RE.match(p.name).groups()
        headers[pid, topic] = doc
        for title, ts, body in doc["msgs"]:
            word = (title.split() or [None])[0]
            topics.setdefault(topic, []).append({
                "id": f"{p.stem}#{title.strip()} {ts}", "sender": pid, "intent": word if word in INTENTS else None,
                "title": title, "ts": ts, "body": body,
                "addressees": list(dict.fromkeys(w[1:] for w in body.split() if ADDRESSEE_RE.match(w))),
                "refs": [{"tag": m.group(0), "id": f"{m.group(1)}#{m.group(2).strip()} {m.group(3)}"
                          if (m.group(1), m.group(2).strip(), m.group(3)) in index else None}
                         for m in TAG_RE.finditer(body)],
                "attachments": list(dict.fromkeys(ATTACH_RE.findall(body)))})
    out = []
    for topic, msgs in topics.items():
        msgs.sort(key=lambda m: (m["ts"], m["sender"]))
        opener, closed = topic_state(d, topic)
        out.append({"id": topic, "opener": opener, "summary": headers[opener, topic]["summary"],
                    "participants": [{"id": pid, "reason": headers[pid, topic]["reason"]}
                                     for pid in dict.fromkeys(m["sender"] for m in msgs)],
                    "status": "closed" if closed else "open", "closed": closed, "last": msgs[-1]["ts"],
                    "messages": msgs})
    state = {"dir": str(d), "me": me, "topics": sorted(out, key=lambda t: t["last"], reverse=True)}
    if obsidian:
        refs = sorted({r for t in out for m in t["messages"] for r in m["attachments"]})
        state["obsidian"] = {r: str(f) for r in refs if (f := attachment(d, "/" + r)) and f.suffix.lower() == ".md"}
    return state


def attachment(d, path):
    """Return the file a /attachments/ URL path names, only if it resolves inside DIR/attachments."""
    root = d / "attachments"
    if not path.startswith("/attachments/"):
        return None
    try:
        f = (root / urllib.parse.unquote(path[len("/attachments/"):])).resolve()
        return f if f.is_relative_to(root) and f.is_file() else None
    except (OSError, ValueError):
        return None


STYLE = r"""
*{box-sizing:border-box}
html,body{height:100%;margin:0}
body{font:14px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;color:#1f2328;background:#f4f5f7}
#app{display:flex;height:100%;position:relative}
#app:not(.list) #side,#app.list #back,#app:not(.open) #head{display:none}
#side{width:340px;flex:none;display:flex;flex-direction:column;background:#fff;border-right:1px solid #e3e5e8}
.brand{display:flex;align-items:baseline;gap:8px;padding:14px 16px 2px}
.brand h1{font-size:17px;margin:0}
#project{color:#4b5563;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
#live{margin-left:auto;font-size:11px;color:#15803d;white-space:nowrap}
#live.off{color:#b91c1c}
#filter{margin:8px 12px;padding:7px 10px;border:1px solid #d9dce1;border-radius:8px;font:inherit;background:#f7f8fa}
#topics{list-style:none;margin:0;padding:0;overflow-y:auto;flex:1}
.topic{display:flex;gap:10px;align-items:center;padding:10px 14px;color:inherit;text-decoration:none;border-bottom:1px solid #f0f1f3}
.topic:hover{background:#f6f7f9}
.topic.sel{background:#e8f0fe}
.avs{display:flex;flex:none;min-width:60px}
.avs .av{width:28px;height:28px;font-size:11px;border:2px solid #fff}
.avs .av+.av{margin-left:-8px}
.tmain{flex:1;min-width:0}
.row{display:flex;align-items:center;gap:6px;min-width:0}
.tid{font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ago{margin-left:auto;color:#6b7280;font-size:12px;flex:none}
.pv{display:block;color:#4b5563;font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.av{display:inline-flex;align-items:center;justify-content:center;width:32px;height:32px;border-radius:50%;flex:none;background:hsl(var(--h),45%,42%);color:#fff;font-size:12px;font-weight:600}
.av.more{background:#9ca3af}
.closed{flex:none;font-size:11px;color:#6b7280;background:#eef0f3;border-radius:4px;padding:0 6px}
#main{flex:1;display:flex;flex-direction:column;min-width:0}
#head{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:flex-start;padding:12px 18px;background:#fff;border-bottom:1px solid #e3e5e8}
#back{flex:none;padding:4px 10px;border:1px solid #d9dce1;border-radius:8px;background:#fff;color:#374151;font:inherit;font-weight:600;cursor:pointer}
#back:hover,#find button:hover{background:#f6f7f9}
#info{flex:1;min-width:0}
#find{display:flex;align-items:center;gap:4px}
#q{width:200px;padding:5px 9px;border:1px solid #d9dce1;border-radius:8px;font:inherit;background:#f7f8fa}
#count{min-width:64px;text-align:center;color:#6b7280;font-size:12px}
#find button{width:28px;height:28px;border:1px solid #d9dce1;border-radius:6px;background:#fff;font:inherit;cursor:pointer}
mark{background:#fde68a;color:inherit;border-radius:2px}
.hit .bub{box-shadow:0 0 0 1px #fbbf24}
.cur .bub{box-shadow:0 0 0 2px #f59e0b}
.cur mark{background:#fdba74}
.sum{color:#4b5563;font-size:13px;margin:2px 0 6px}
.people{display:flex;flex-wrap:wrap;gap:6px}
.chip{display:inline-flex;align-items:center;gap:5px;font-size:12px;background:#f3f4f6;border-radius:12px;padding:2px 8px 2px 2px}
.chip .av{width:20px;height:20px;font-size:9px}
#msgs{flex:1;overflow-y:auto;padding:12px 18px 24px}
.empty{color:#9ca3af;text-align:center;margin-top:30vh}
.day{text-align:center;color:#6b7280;font-size:12px;margin:14px 0 6px}
.msg{display:flex;gap:8px;align-items:flex-end;margin:8px 0}
.msg.me{justify-content:flex-end}
.bub{max-width:min(680px,78%);min-width:0;background:#fff;border:1px solid #e5e7eb;border-radius:14px 14px 14px 4px;padding:7px 11px 8px}
.me .bub{background:#e8f0fe;border-color:#d4e2fc;border-radius:14px 14px 4px 14px}
.meta{display:flex;align-items:center;gap:6px;flex-wrap:wrap;font-size:12px}
.who{font-weight:600;white-space:nowrap;color:hsl(var(--h),55%,32%)}
.title{font-weight:600;font-size:13px;color:#111827}
time{margin-left:auto;padding-left:8px;color:#6b7280;font-size:11px}
.body{margin-top:3px;overflow-wrap:anywhere}
.badge{font-size:10px;font-weight:700;letter-spacing:.03em;padding:1px 6px;border-radius:4px;background:#eef0f3;color:#475569}
.i-QUERY{background:#dbeafe;color:#1d4ed8}
.i-REQUEST{background:#f3e8ff;color:#7e22ce}
.i-ANSWER{background:#dcfce7;color:#15803d}
.i-ACCEPT{background:#ccfbf1;color:#0f766e}
.i-UNABLE{background:#fee2e2;color:#b91c1c}
.i-CORRECTION{background:#fef3c7;color:#b45309}
.i-CLOSE{background:#e5e7eb;color:#111827}
.reply{display:flex;align-items:center;gap:6px;width:100%;margin:5px 0 2px;padding:4px 8px;border:0;border-left:3px solid hsl(var(--h),45%,50%);border-radius:4px;background:rgba(0,0,0,.04);font:inherit;font-size:12px;color:inherit;text-align:left;cursor:pointer}
.reply:hover{background:rgba(0,0,0,.08)}
.snip{color:#4b5563;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
.unres{color:#9ca3af;font-size:12px}
.ref{color:#4b5563;background:rgba(0,0,0,.05);border-radius:4px;padding:0 4px;cursor:pointer;white-space:nowrap}
.at{color:#1d4ed8;background:#dbeafe;border-radius:4px;padding:0 3px;white-space:nowrap}
.at.you{color:#92400e;background:#fde68a}
.file{color:#1d4ed8}
.raw{color:#6b7280;font-size:11px}
.flash .bub{animation:flash 2.5s ease-out}
@keyframes flash{0%,40%{box-shadow:0 0 0 3px #facc15}100%{box-shadow:0 0 0 3px transparent}}
@media (max-width:720px){#side{position:absolute;top:0;bottom:0;left:0;z-index:1;width:min(340px,85vw);box-shadow:0 0 24px rgba(0,0,0,.25)}#find{flex-basis:100%}#q{flex:1;width:auto}.bub{max-width:88%}}
"""

SCRIPT = r"""
'use strict';
const $ = id => document.getElementById(id);
const els = new Map(), byId = new Map();
let data = null, raw = '', shown = null, jump = null, panel = !location.hash.slice(1), hits = [], cur = -1;

function h(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}
const cap = s => s.charAt(0).toUpperCase() + s.slice(1);
const esc = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const current = () => location.hash.slice(1);
const topic = () => data && data.topics.find(t => t.id === current());
function name(pid) { const p = pid.split('_'); return p.length === 4 ? cap(p[0]) + ' ' + cap(p[3]) : pid; }
function paint(e, pid) { let x = 0; for (const c of pid) x = (x * 31 + c.charCodeAt(0)) % 360; e.style.setProperty('--h', x); return e; }
function avatar(pid) { const p = pid.split('_'); return paint(h('span', 'av', (p[0][0] + p[p.length - 1][0]).toUpperCase()), pid); }
function badge(intent) { return h('span', 'badge i-' + intent, intent); }
function when(ts) {
  return new Date(Date.UTC(+ts.slice(0, 4), +ts.slice(4, 6) - 1, +ts.slice(6, 8), +ts.slice(9, 11), +ts.slice(11, 13), +ts.slice(13, 15)));
}
function ago(ts) {
  const s = (Date.now() - when(ts)) / 1000;
  return s < 60 ? 'now' : s < 3600 ? Math.floor(s / 60) + 'm' : s < 86400 ? Math.floor(s / 3600) + 'h'
    : s < 604800 ? Math.floor(s / 86400) + 'd' : when(ts).toLocaleDateString([], {month: 'short', day: 'numeric'});
}
function day(d) {
  const t = new Date(), y = new Date(Date.now() - 864e5);
  return d.toDateString() === t.toDateString() ? 'Today' : d.toDateString() === y.toDateString() ? 'Yesterday'
    : d.toLocaleDateString([], {weekday: 'short', year: 'numeric', month: 'short', day: 'numeric'});
}
function snippet(m) {
  let s = m.body;
  for (const r of m.refs) s = s.split(r.tag).join(' \u21a9');
  for (const a of m.addressees) s = s.split('@' + a).join('@' + name(a));
  return s.replace(/\s+/g, ' ').replace(/^( ?\u21a9 ?)+/, '').trim();
}
function go(r) { jump = r.id; if (r.topic !== current()) location.hash = r.topic; else renderChat(false); }

function renderSide() {
  const q = $('filter').value.trim().toLowerCase(), list = $('topics');
  list.replaceChildren();
  for (const t of data ? data.topics : []) {
    if (q && ![t.id, t.summary, ...t.participants.map(p => p.id)].join(' ').toLowerCase().includes(q)) continue;
    const last = t.messages[t.messages.length - 1], a = h('a', t.id === current() ? 'topic sel' : 'topic');
    const avs = h('span', 'avs'), main = h('span', 'tmain'), top = h('span', 'row'), pv = h('span', 'pv');
    a.href = '#' + t.id;
    a.title = t.summary;
    for (const p of t.participants.slice(0, 3)) avs.append(avatar(p.id));
    if (t.participants.length > 3) avs.append(h('span', 'av more', '+' + (t.participants.length - 3)));
    top.append(h('span', 'tid', t.id));
    if (t.closed) top.append(h('span', 'closed', 'closed'));
    const rel = h('span', 'ago', ago(last.ts));
    rel.dataset.ts = last.ts;
    top.append(rel);
    pv.append(h('b', null, name(last.sender) + ' '));
    if (last.intent) pv.append(badge(last.intent), ' ');
    pv.append(snippet(last));
    main.append(top, pv);
    a.append(avs, main);
    const li = h('li');
    li.append(a);
    list.append(li);
  }
  if (data && !list.children.length) list.append(h('li', 'empty', q ? 'No matches' : 'No conversations'));
}

function body(m) {
  const p = h('div', 'body'), kinds = new Map();
  for (const r of m.refs) kinds.set(r.tag, r.id ? 'ref' : 'unres');
  for (const a of m.addressees) kinds.set('@' + a, 'at');
  for (const f of m.attachments) kinds.set(f, 'file');
  const keys = [...kinds.keys()].sort((x, y) => y.length - x.length);
  const pieces = keys.length ? m.body.split(new RegExp('(' + keys.map(esc).join('|') + ')')) : [m.body];
  pieces.forEach((s, i) => {
    const k = i % 2 ? kinds.get(s) : 'text';
    if (k === 'text') p.append(s);
    else if (k === 'ref' && p.textContent.trim()) {
      const r = byId.get(m.refs.find(x => x.tag === s).id), e = h('span', 'ref', '\u21a9 ' + name(r.sender) + ' ' + (r.intent || ''));
      e.title = 'Go to [[' + r.id + ']]';
      e.onclick = () => go(r);
      p.append(e);
    } else if (k === 'unres') p.append(h('span', 'unres', s));
    else if (k === 'at') {
      const e = h('span', s.slice(1) === data.me ? 'at you' : 'at', '@' + name(s.slice(1)));
      e.title = s.slice(1);
      p.append(e);
    } else if (k === 'file') {
      const e = h('a', 'file', s), path = data.obsidian && data.obsidian[s];
      e.href = '/' + s.split('/').map(encodeURIComponent).join('/');
      e.target = '_blank';
      e.rel = 'noopener';
      if (path) {
        const o = h('a', 'file', s);
        o.href = 'obsidian://open?path=' + encodeURIComponent(path);
        o.title = 'Open in Obsidian';
        e.textContent = 'raw';
        e.className = 'raw';
        e.title = 'Show the file in the browser';
        p.append(o, ' ', e);
      } else p.append(e);
    }
  });
  return p;
}

function reply(r) {
  const c = paint(h('button', 'reply'), r.sender);
  c.type = 'button';
  c.title = 'Go to [[' + r.id + ']]';
  c.append(h('span', 'who', name(r.sender)));
  if (r.intent) c.append(badge(r.intent));
  c.append(h('span', 'snip', snippet(r)));
  c.onclick = () => go(r);
  return c;
}

function bubble(m) {
  const mine = m.sender === data.me, row = h('div', mine ? 'msg me' : 'msg'), b = paint(h('div', 'bub'), m.sender);
  const meta = h('div', 'meta'), title = h('span', 'title', m.intent ? m.title.trim().slice(m.intent.length).trim() : m.title);
  const time = h('time', null, when(m.ts).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'}));
  if (!mine) {
    const who = h('span', 'who', name(m.sender));
    who.title = m.sender;
    meta.append(who);
    row.append(avatar(m.sender));
  }
  if (m.intent) meta.append(badge(m.intent));
  title.title = '[[' + m.id + ']]';
  time.title = m.ts;
  meta.append(title, time);
  b.append(meta);
  for (const r of m.refs) if (r.id) b.append(reply(byId.get(r.id)));
  b.append(body(m));
  row.append(b);
  els.set(m.id, row);
  return row;
}

function draw(t) {
  const info = $('info'), box = $('msgs');
  info.replaceChildren();
  box.replaceChildren();
  els.clear();
  if (!t) { box.append(h('div', 'empty', data ? 'Select a conversation' : 'Loading\u2026')); return; }
  const ttl = h('div', 'row'), people = h('div', 'people');
  ttl.append(h('span', 'tid', t.id));
  if (t.closed) {
    const c = h('span', 'closed', 'closed ' + when(t.closed).toLocaleString());
    c.title = t.closed;
    ttl.append(c);
  }
  for (const p of t.participants) {
    const c = h('span', 'chip');
    c.title = p.id + (p.reason ? '\nReason for joining: ' + p.reason : '');
    c.append(avatar(p.id), name(p.id) + (p.id === t.opener ? ' \u00b7 opener' : ''));
    people.append(c);
  }
  info.append(ttl, h('div', 'sum', t.summary), people);
  let last = '';
  for (const m of t.messages) {
    const d = when(m.ts);
    if (d.toDateString() !== last) { last = d.toDateString(); box.append(h('div', 'day', day(d))); }
    box.append(bubble(m));
  }
}

function mark(e, re) {
  const w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT), nodes = [];
  while (w.nextNode()) nodes.push(w.currentNode);
  for (const n of nodes) {
    const pieces = n.data.split(re);
    if (pieces.length > 1) n.replaceWith(...pieces.map((s, i) => i % 2 ? h('mark', null, s) : s));
  }
}

function find(step) {
  const q = $('q').value.trim(), t = topic(), box = $('msgs'), was = hits[cur], re = new RegExp('(' + esc(q) + ')', 'i');
  for (const k of box.querySelectorAll('mark')) k.replaceWith(k.textContent);
  box.normalize();
  for (const e of box.querySelectorAll('.hit')) e.classList.remove('hit', 'cur');
  hits = [];
  for (const m of q && t ? t.messages : []) {
    const row = els.get(m.id), parts = row.querySelectorAll('.meta .who, .meta .badge, .meta .title, .bub > .body');
    if (!re.test(name(m.sender)) && ![...parts].some(e => re.test(e.textContent))) continue;
    hits.push(m.id);
    row.classList.add('hit');
    for (const e of parts) mark(e, re);
  }
  const n = hits.length, i = hits.indexOf(was);
  cur = !n ? -1 : i < 0 ? (step > 0 ? 0 : n - 1) : (i + (step || 0) + n) % n;
  $('count').textContent = q ? (n ? cur + 1 + ' of ' + n : 'No matches') : '';
  const row = els.get(hits[cur]);
  if (row) {
    row.classList.add('cur');
    if (step !== 0) row.scrollIntoView({block: 'center'});
  }
}

function renderChat(switched) {
  const t = topic(), box = $('msgs'), app = $('app'), was = app.className, key = t ? JSON.stringify(t) : String(!!data);
  const bottom = switched || box.scrollHeight - box.scrollTop - box.clientHeight < 40, top = box.scrollTop, redraw = key !== shown;
  app.classList.toggle('open', !!t);
  app.classList.toggle('list', panel || (!!data && !t));
  document.title = t ? t.id + ' \u00b7 a-talk' : 'a-talk';
  if (redraw) {
    shown = key;
    draw(t);
    find(0);
  }
  if (redraw || app.className !== was) box.scrollTop = bottom ? box.scrollHeight : top;
  const e = els.get(jump);
  if (e) {
    jump = null;
    e.scrollIntoView({block: 'center'});
    e.classList.remove('flash');
    void e.offsetWidth;
    e.classList.add('flash');
  }
}

async function load() {
  try {
    const r = await fetch('/api/state', {cache: 'no-store'});
    if (!r.ok) throw new Error(r.status);
    const text = await r.text();
    if (text !== raw) {
      raw = text;
      data = JSON.parse(text);
      byId.clear();
      for (const t of data.topics) for (const m of t.messages) { m.topic = t.id; byId.set(m.id, m); }
      const parts = data.dir.split(/[\\/]/);
      $('project').textContent = parts[parts.length - 2] === 'scratch' ? parts[parts.length - 3] : parts[parts.length - 1];
      $('project').title = data.dir;
      renderSide();
      renderChat(false);
    }
    $('live').textContent = 'live \u00b7 read-only';
    $('live').className = '';
  } catch (e) {
    $('live').textContent = 'offline, retrying';
    $('live').className = 'off';
  }
  for (const e of document.querySelectorAll('[data-ts]')) e.textContent = ago(e.dataset.ts);
  setTimeout(load, 3000);
}

addEventListener('hashchange', () => { $('q').value = ''; renderSide(); renderChat(true); });
$('filter').addEventListener('input', renderSide);
$('back').addEventListener('click', () => { panel = true; renderChat(false); });
$('topics').addEventListener('click', e => {
  const a = e.target.closest('a');
  if (!a) return;
  panel = false;
  if (a.hash === location.hash) renderChat(false);
});
$('q').addEventListener('input', () => find(null));
$('q').addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); find(e.shiftKey ? -1 : 1); }
  else if (e.key === 'Escape') { $('q').value = ''; find(null); }
});
$('prev').addEventListener('click', () => find(-1));
$('next').addEventListener('click', () => find(1));
renderChat(false);
load();
"""

PAGE = ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>a-talk</title>\n'
        f'<style>{STYLE}</style>\n</head>\n<body>\n<div id="app">\n<aside id="side">\n'
        '<div class="brand"><h1>a-talk</h1><span id="project"></span><span id="live">connecting</span></div>\n'
        '<input id="filter" type="search" placeholder="Filter conversations" autocomplete="off">\n'
        '<ul id="topics"></ul>\n</aside>\n<main id="main">\n<header id="head">'
        '<button id="back" type="button" title="Show conversations">\u2039 Chats</button><div id="info"></div>\n'
        '<div id="find">'
        '<input id="q" type="search" placeholder="Search in chat" aria-label="Search in this chat" autocomplete="off">'
        '<span id="count" aria-live="polite"></span>'
        '<button id="prev" type="button" title="Previous match (Shift+Enter)">\u2191</button>'
        '<button id="next" type="button" title="Next match (Enter)">\u2193</button></div>\n'
        '</header>\n<div id="msgs"></div>\n</main>\n'
        f'</div>\n<script>{SCRIPT}</script>\n</body>\n</html>\n')


def csp_hash(text):
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode() + "'"


CSP = (f"default-src 'none'; script-src {csp_hash(SCRIPT)}; style-src {csp_hash(STYLE)}; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class ViewServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"  # on Windows, SO_REUSEADDR lets a second server bind a busy port


def cmd_serve(a):
    d = Path(a.dir).resolve()
    if not d.is_dir():
        sys.exit(f"{d} is not a directory")

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            path = urllib.parse.urlsplit(self.path).path
            if self.headers.get("Host") not in hosts:
                code, body, kind = 403, b"forbidden host", "text/plain"
            elif path == "/":
                code, body, kind = 200, PAGE.encode("utf-8"), "text/html"
            elif path == "/api/state":
                code, body, kind = 200, json.dumps(view_state(d, a.me, a.obsidian)).encode("utf-8"), "application/json"
            elif f := attachment(d, path):
                code, body, kind = 200, f.read_bytes(), "text/plain"
            else:
                code, body, kind = 404, b"not found", "text/plain"
            self.send_response(code)
            for header, value in (("Content-Type", f"{kind}; charset=utf-8"), ("Content-Length", str(len(body))),
                                  ("Content-Security-Policy", CSP), ("X-Content-Type-Options", "nosniff"),
                                  ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer")):
                self.send_header(header, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    try:
        server = ViewServer(("127.0.0.1", a.port), Handler)
    except OSError as e:
        sys.exit(f"cannot listen on 127.0.0.1:{a.port}: {e}")
    port = server.server_address[1]
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    print(f"a-talk viewer (read-only) at http://127.0.0.1:{port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup")
    s.add_argument("--root", required=True, help="project root")
    s.add_argument("--update-terms", action="store_true", help="replace the folder terms with the master")
    for name in ("register", "listen", "reconfirm", "retire", "post", "poll", "watch"):
        s = sub.add_parser(name)
        s.add_argument("--dir", required=True, help="service folder")
        s.add_argument("--id", required=True, help="own participant_id")
        if name == "register":
            s.add_argument("--harness", required=True)
            s.add_argument("--session", required=True)
        if name == "listen":
            s.add_argument("--other", required=True)
            s.add_argument("--decline", action="store_true")
        if name == "post":
            s.add_argument("--topic", required=True)
            s.add_argument("--title", required=True)
            s.add_argument("--body", required=True)
            s.add_argument("--new", action="store_true", help="open a new topic")
            s.add_argument("--summary")
            s.add_argument("--reason")
        if name == "watch":
            s.add_argument("--interval", type=float, default=2.0)
    sub.add_parser("check").add_argument("--dir", required=True)
    s = sub.add_parser("serve", help="read-only local web viewer of the service folder")
    s.add_argument("--dir", required=True, help="service folder")
    s.add_argument("--port", type=int, default=8765, help="0 picks a free port")
    s.add_argument("--me", help="own participant_id; its messages align right")
    s.add_argument("--obsidian", action="store_true", help="open .md attachments in Obsidian, with a raw link beside")
    a = ap.parse_args()
    handlers = {"setup": cmd_setup, "register": cmd_register, "listen": cmd_listen, "reconfirm": cmd_reconfirm,
                "retire": cmd_retire, "post": cmd_post, "check": cmd_check, "serve": cmd_serve,
                "poll": lambda a: run_listen(a, False), "watch": lambda a: run_listen(a, True)}
    handlers[a.cmd](a)


if __name__ == "__main__":
    main()
