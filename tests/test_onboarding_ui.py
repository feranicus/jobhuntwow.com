"""THE PROFILE IS BUILT WITH ELECTRONIC, IN CHAT (2026-12-14, his order): a user who signs in for the first
time and never pressed "Start Qualifying & Applying" builds their candidate.md through a Q&A with Electronic -
the questions ATS forms ask most, one at a time, asked once. Salary and self-declaration questions ARE asked
here, because the answer is the USER's; the note says Electronic never guesses them. This suite pins the
frontend half: the widget reads /api/profile, asks next.question with option chips, marks sensitive items,
offers Skip only for optional ones, and Job Scout's 409 'profile_incomplete' opens the chat in Profile mode.
Static by necessity (the CI gate runs no node): comments are stripped before every assertion (class 10)."""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   " + str(d)[:160]) if d != "" else ""))
    if not c:
        FAILS.append(m)


def code(*p):
    """the file with /* */, // and {/* */} comments removed - an assertion must never match its own explanation"""
    s = open(os.path.join(ROOT, *p), encoding="utf-8").read()
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
    s = re.sub(r"(?m)(^|[^:\"'])//[^\n]*", r"\1", s)
    return s


api = code("frontend", "src", "api.js")
w = code("frontend", "src", "components", "ElectronicChat.jsx")
sc = code("frontend", "src", "pages", "Scout.jsx")
db = code("frontend", "src", "pages", "Dashboard.jsx")
bn = code("frontend", "src", "components", "ProfileBanner.jsx")
css = open(os.path.join(ROOT, "frontend", "src", "components", "ElectronicChat.css"), encoding="utf-8").read()

print("[1] the api helpers speak the contract, with the session cookie")
m = re.search(r"export async function profileGet\(\)\s*\{(.*?)\n\}", api, re.S)
ck(m and 'fetch("/api/profile"' in m.group(1) and 'credentials: "include"' in m.group(1),
   "profileGet() reads GET /api/profile with credentials:'include'")
ck(re.search(r'profileSend\("POST", "/api/profile/answer", key \? \{ key, answer \} : \{ question, answer \}\)', api),
   "an answer posts {key, answer} - or {question, answer} for a free question")
ck('"/api/profile/skip"' in api and '"/api/profile/answer/" + encodeURIComponent(key)' in api,
   "skip and delete hit their routes, the key URL-encoded")
ck(re.search(r'profileSend\(method, path, body\)[\s\S]*?credentials: "include"', api), "every write carries the session cookie")
ck('PROFILE_MD_URL = "/api/profile/candidate.md"' in api, "the download link is the user's own candidate.md")
ck(re.search(r'new CustomEvent\("electronic:open", \{ detail: \{ mode', api), "openElectronic(mode) dispatches electronic:open")

print("[2] the widget runs the Q&A")
pblock = w.split('tab === "profile" && (() => {', 1)[1].split('tab === "jobs" && !detail', 1)[0] if 'tab === "profile" && (() => {' in w else ""
ck(pblock != "", "there IS a Profile mode in the widget")
ck("txt(nx.question)" in pblock and "txt(nx.help)" in pblock, "Electronic asks next.question, with its help line")
ck(re.search(r"opts\.map\(\(o, i\) => \(\s*<button[^>]*onClick=\{\(\) => answerProfile\(txt\(nx\.key\), o\)\}", pblock),
   "a choice question renders its options as chips, and a chip answers THAT key with THAT option")
ck(re.search(r"\{nx\.sensitive && <small[^>]*>[^<]*\{SENSITIVE_NOTE\}", pblock)
   and "Only you answer this - Electronic never guesses it" in w and "Prefer not to say" in w,
   "a sensitive item (salary, self-declaration) carries the note that only the user answers it")
ck(re.search(r"\{!nx\.required && <button[^>]*onClick=\{\(\) => skipProfile\(txt\(nx\.key\)\)\}", pblock),
   "Skip is offered ONLY for a question that is not required")
ck(re.search(r"answerProfile\(txt\(nx\.key\), pdraft\)", pblock) and 'type={txt(nx.type) === "number" ? "number" : "text"}' in pblock,
   "the input box answers the current key; a number question gets a number box")
ck("answered} of {total} answered" in pblock and "ec-prog-bar" in pblock, "a progress bar shows answered/total")
ck("Your profile is ready - Electronic will use it on every application and keep learning from your answers" in pblock
   and "href={PROFILE_MD_URL}" in pblock, "complete: the ready message and the candidate.md download")
ck("groupAnswers(ans)" in pblock and "deleteProfile(txt(a.key))" in pblock and "answerProfile(txt(a.key), pdraft)" in pblock,
   "every answer can be reviewed by section, edited and deleted")
ck(re.search(r"profile\.complete === false && <span className=\"ec-badge\"", w), "the launcher wears a badge while the profile is incomplete")
ck(re.search(r"open && !greeted\.current && profile && profile\.complete === false[\s\S]{0,120}setTab\(\"profile\"\)", w),
   "the first open with an incomplete profile starts the Q&A, not small talk")

ck(re.search(r'askedMail\.current = true;\s*if \(txt\(profile\.next && profile\.next\.key\) === "mail_consent"\) \{ setTab\("profile"\); setOpen\(true\); \}', w),
   "a member who has not answered the mail question sees it by itself after he signs in")

print("[3] the chat opens from anywhere, and polls only while open")
ck(re.search(r'window\.addEventListener\("electronic:open", onOpen\)', w) and re.search(r'window\.removeEventListener\("electronic:open", onOpen\)', w),
   "ElectronicChat listens for electronic:open (and stops listening on unmount)")
ck(re.search(r'mode === "profile" \? "profile"', w), "...and electronic:open {mode:'profile'} lands on the Profile tab")
ck(w.count("setInterval(") == 1 and re.search(r"if \(!open\) return undefined;[\s\S]{0,900}profileGet\(\)[\s\S]{0,2500}setInterval\(load, POLL_MS\)", w),
   "the profile is re-read by the ONE poll, which runs only while the panel is open")
ck("setInterval" not in bn, "the banners read the profile once - they never poll")

print("[4] Job Scout: no profile, no applications - straight to Electronic")
st = sc.split("const start = async () => {", 1)[1].split("const uploadBaseline", 1)[0] if "const start = async () => {" in sc else ""
ck(re.search(r'"profile_incomplete"[\s\S]{0,300}setNeedProfile\([\s\S]{0,200}openElectronic\("profile"\);\s*return;', st),
   "a 409 profile_incomplete opens the chat in Profile mode and stops there")
ck("typeof r.detail === \"object\"" in st, "...whether the server nests it in FastAPI's detail or not")
ck(re.search(r"\{needProfile && \([\s\S]{0,300}openElectronic\(\"profile\"\)", sc), "the message stays on the page with a button back into the Q&A")
ck("<ProfileBanner />" in sc and "<ProfileBanner />" in db, "the 'set up your profile' banner is on Job Scout and the Dashboard")
ck(re.search(r"if \(!p \|\| p\.complete !== false\) return null;", bn), "the banner shows only for an INCOMPLETE profile (unreadable = nothing)")

print("[5] the phone")
mob = re.search(r"@media \(max-width:(\d+)px\)\{(.*?)\n\}", css, re.S)
ck(mob and ".ec-panel{inset:0" in mob.group(2), "on a phone the Q&A is the full-screen sheet too")

print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
