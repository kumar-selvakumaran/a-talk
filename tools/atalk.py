"""Reference implementation of the a-talk agent correspondence service (TERMS_OF_USAGE.md v1.1.0)."""
import argparse
import hashlib
import json
import os
import re
import sys
import time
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
    a = ap.parse_args()
    handlers = {"setup": cmd_setup, "register": cmd_register, "listen": cmd_listen, "reconfirm": cmd_reconfirm,
                "retire": cmd_retire, "post": cmd_post, "check": cmd_check,
                "poll": lambda a: run_listen(a, False), "watch": lambda a: run_listen(a, True)}
    handlers[a.cmd](a)


if __name__ == "__main__":
    main()
