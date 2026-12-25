#!/usr/bin/env python3
"""ci_key.py - prove the CI deploy key WORKS before it becomes a GitHub secret.

THE INCIDENT, 2026-10-14. Every GitHub Actions deploy this repo has ever attempted died at the
first ssh with:

    Load key "/home/runner/.ssh/deploy_key": error in libcrypto
    root@64.225.108.200: Permission denied (publickey,password).

The workflow writes the secret correctly (`printf '%s\\n'`), so the SECRET'S OWN CONTENT is not a
usable OpenSSH private key. It was uploaded by setup_github_cicd.py, which read a file and handed
it to `gh secret set` WITHOUT EVER PROVING IT WAS A KEY, let alone that it could authenticate. An
unverifiable write to a place nobody can read back is how a credential rots silently for weeks.

WHAT THIS DOES, in order, and it refuses to continue the moment one step fails:
  1. SHAPE   - reads the file and says what is wrong with it IN WORDS (a PuTTY .ppk, the PUBLIC
               half, a passphrase-protected key, newlines collapsed into one line, no trailing
               newline). This is the step that turns "error in libcrypto" into a sentence.
  2. PARSES  - `ssh-keygen -y -f <key>`, whose output goes to /dev/null: if OpenSSH itself cannot
               derive the public half, GitHub's runner will not either. Same binary, same verdict.
  3. WORKS   - one BatchMode ssh to the droplet. A syntactically perfect key that is not in
               authorized_keys is still a broken deploy.
  4. UPLOADS - `gh secret set DROPLET_SSH_KEY`, value on STDIN, never argv (the set_secret.py rule:
               argv is visible in the process table and in shell history).

NOTHING is uploaded unless 1-3 all passed, because the only thing worse than a missing secret is a
secret that looks present and has never worked. Key material is never printed: step 2's output is
discarded and only the FINGERPRINT is shown, which is public information by construction.

    python ci_key.py                 # check only, change nothing
    python ci_key.py --push          # check, then upload if every check passed
    python ship.py --fix-ci-key      # the same, then the normal ship (ONE command, not two)
"""
import argparse
import base64
import os
import shutil
import struct
import subprocess
import sys

# THE ONLY DELTA FROM THE SIBLING'S FILE IS THIS LINE: the repository. Copied one-to-one, never re-derived.
REPO = os.environ.get("REPO", "feranicus/jobhuntwow.com")
HOST = os.environ.get("DROPLET_HOST", "64.225.108.200")
USER = os.environ.get("DROPLET_USER", "root")

# The key --fix-ci-key mints for GitHub, then the one setup_github_cicd.py generates, then the general-purpose ones.
# colt_ci was missing here until 24 Dec 2026: the ship found the operator's own key first, which has a passphrase, and
# said "no usable key on this PC" while the right one lay beside it.
CANDIDATES = [os.path.join(os.path.expanduser("~"), ".ssh", "colt_ci"),
              os.path.join(os.path.expanduser("~"), ".ssh", "colt_deploy"),
              os.path.join(os.path.expanduser("~"), ".ssh", "id_ed25519"),
              os.path.join(os.path.expanduser("~"), ".ssh", "id_rsa")]

SECRET = "DROPLET_SSH_KEY"

_OPENSSH_BEGIN = "-----BEGIN OPENSSH PRIVATE KEY-----"
_PEM_BEGINS = ("-----BEGIN RSA PRIVATE KEY-----", "-----BEGIN EC PRIVATE KEY-----",
               "-----BEGIN PRIVATE KEY-----", "-----BEGIN DSA PRIVATE KEY-----")


def openssh_cipher(text):
    """The cipher an OPENSSH-format private key is encrypted with, or None if it cannot be read.

    "none" means no passphrase. ANYTHING ELSE means a passphrase, and a CI runner cannot type one.

    THIS IS WHY THE WHOLE CI PATH WAS BROKEN and why the first version of this file missed it: a
    modern OpenSSH key says nothing about encryption in its ARMOUR. There is no "ENCRYPTED" header
    and no `Proc-Type: 4,ENCRYPTED` line - those belong to the old PEM format. The cipher name sits
    inside the base64 body, in the clear, right after the "openssh-key-v1\\0" magic:

        magic "openssh-key-v1\\0" | uint32 len | ciphername | uint32 len | kdfname | ...

    So the only honest way to answer "does this key have a passphrase" without ASKING FOR THE
    PASSPHRASE is to decode the body and read that field. Measured against real keys:
    `ssh-keygen -N ""` gives "none", `ssh-keygen -N "x"` gives "aes256-ctr".
    """
    if not text or "-----BEGIN OPENSSH PRIVATE KEY-----" not in text:
        return None
    try:
        body = text.split("-----BEGIN OPENSSH PRIVATE KEY-----", 1)[1].split("-----END", 1)[0]
        raw = base64.b64decode("".join(body.split()), validate=False)
    except Exception:
        return None
    magic = b"openssh-key-v1\x00"
    if not raw.startswith(magic):
        return None
    off = len(magic)
    if len(raw) < off + 4:
        return None
    n, = struct.unpack(">I", raw[off:off + 4])
    off += 4
    if n <= 0 or n > 64 or len(raw) < off + n:
        return None
    try:
        return raw[off:off + n].decode("ascii")
    except UnicodeDecodeError:
        return None


def key_shape(text):
    """(ok, why) from the TEXT alone - no subprocess, no network, so it is testable and fast.

    Every branch names a cause the operator can act on. A wildcard that shrugs is worse than no
    check at all (defect class 6: an unrecognised answer must FAIL, never score as a pass), so the
    fall-through here is a PASS only after the positive OpenSSH/PEM evidence has been found.
    """
    if text is None:
        return False, "the key file could not be read"
    if not text.strip():
        return False, "the key is EMPTY (0 bytes of content)"
    if "PuTTY-User-Key-File" in text:
        return False, ("this is a PuTTY .ppk file, which OpenSSH cannot read. In PuTTYgen: "
                       "Conversions -> Export OpenSSH key, and use THAT file")
    if text.lstrip().startswith(("ssh-rsa ", "ssh-ed25519 ", "ecdsa-sha2-", "ssh-dss ")):
        return False, ("this is the PUBLIC half (a .pub file). The secret needs the PRIVATE key - "
                       "the same path WITHOUT the .pub extension")
    has_openssh = _OPENSSH_BEGIN in text
    has_pem = any(b in text for b in _PEM_BEGINS)
    if not (has_openssh or has_pem):
        return False, ("no BEGIN line found, so this is not a private key in any format OpenSSH "
                       "reads. First 24 characters: %r" % text[:24])
    if "-----END " not in text:
        return False, ("the BEGIN line is present but the END line is MISSING - the key was "
                       "truncated when it was pasted")
    # PASSPHRASE. Two formats, two completely different tells: the old PEM armour announces it in
    # a header, the modern OpenSSH armour says nothing and keeps the cipher name in the base64.
    # Reading only the header is how a passphrase-protected key reached GitHub in the first place.
    cipher = openssh_cipher(text)
    if "Proc-Type: 4,ENCRYPTED" in text or "DEK-Info:" in text or (
            cipher is not None and cipher != "none"):
        return False, ("this key is PROTECTED BY A PASSPHRASE (cipher: %s). A GitHub runner has no "
                       "keyboard, so it can never unlock it - that is the 'error in libcrypto' this "
                       "repo has been seeing. A CI deploy key must have no passphrase; mint a "
                       "dedicated one with --mint, which leaves this key untouched"
                       % (cipher or "PEM-encrypted"))
    # CARRIAGE RETURNS. The key is read by a LINUX runner, and Linux OpenSSH refuses a CR inside
    # the base64 body with "error in libcrypto". Win32 OpenSSH TOLERATES it (measured 2026-10-15:
    # the same bytes give rc=0 on Windows and rc=255 on Linux), so `ssh-keygen -y` on this
    # operator's box cannot catch this class at all - it is the reason a mangled key looked healthy
    # locally and died only on the runner. This check therefore encodes the RUNNER's rule, not the
    # local binary's, and it works identically on every platform.
    if "\r" in text:
        return False, ("this key contains CARRIAGE RETURNS (CRLF line endings). The Linux OpenSSH "
                       "on a GitHub runner refuses that with 'error in libcrypto' - even though "
                       "Windows OpenSSH reads it happily, which is why it looks fine here. Any "
                       "path that touched it as TEXT rewrote its newlines")
    if text.count("\n") < 3:
        return False, ("the key is on ONE line (%d newlines). Its line breaks were collapsed on "
                       "the way into the secret; paste the file verbatim" % text.count("\n"))
    if not text.endswith("\n"):
        return False, ("the key has NO TRAILING NEWLINE. OpenSSH rejects the final base64 line "
                       "without it, and that is exactly the 'error in libcrypto' signature")
    return True, ("looks like a %s private key, %d lines, trailing newline present"
                  % ("OpenSSH" if has_openssh else "PEM", text.count("\n")))


def read_key(path):
    """The key as TEXT, for inspection only. Never for upload - see read_key_bytes."""
    b = read_key_bytes(path)
    return None if b is None else b.decode("utf-8", "replace")


def read_key_bytes(path):
    """The key as the EXACT BYTES on disk. This is what must reach GitHub.

    An SSH private key is a byte-exact artifact: OpenSSH parses the base64 body strictly and a
    stray CR makes it unreadable. Any path that reads it as text and writes it back through a
    newline-translating layer silently rewrites the file. So the upload path never decodes.
    """
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        return None


def parses(path):
    """(ok, fingerprint_or_error). OpenSSH's own verdict, from OpenSSH's own binary.

    `-y` writes the PUBLIC key to stdout; it is captured and immediately thrown away so no key
    material can reach a log. Only the fingerprint, which is published in authorized_keys, is kept.
    """
    if not shutil.which("ssh-keygen"):
        return None, "ssh-keygen is not on PATH, so the key could not be parsed here"
    # NEVER PROMPT. The first version of this ran `ssh-keygen -y -f <key>` with an inherited stdin,
    # so on a passphrase-protected key it stopped and asked the OPERATOR to type the passphrase -
    # then reported "incorrect passphrase" as if the key were corrupt. A check that interrogates
    # the human has stopped measuring and started negotiating, and its answer was wrong twice over:
    # the key is fine, it is simply unusable BY CI. `-P ""` plus a closed stdin fails immediately.
    try:
        r = subprocess.run(["ssh-keygen", "-y", "-f", path, "-P", ""],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=30)
    except (OSError, subprocess.SubprocessError) as e:
        return None, "ssh-keygen could not be run (%s)" % type(e).__name__
    if r.returncode != 0 and "passphrase" in ((r.stderr or "") + (r.stdout or "")).lower():
        return False, ("this key needs a passphrase, so GitHub Actions can never use it "
                       "(the passphrase is correct; a runner has nobody to type it)")
    if r.returncode != 0:
        said = ((r.stderr or "") + (r.stdout or "")).strip().splitlines()
        return False, (said[-1] if said else "ssh-keygen exited %d" % r.returncode)
    f = subprocess.run(["ssh-keygen", "-l", "-f", path], stdin=subprocess.DEVNULL,
                       capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=30)
    return True, (f.stdout or "").strip() or "parsed"


def authenticates(path, user=USER, host=HOST, timeout=40):
    """(ok, detail). None means we could not tell - a probe that cannot see its subject must not
    answer about it (defect class 1), so an unknown NEVER counts as a pass on the way to --push."""
    cmd = ["ssh", "-i", path, "-o", "StrictHostKeyChecking=accept-new", "-o", "BatchMode=yes",
           "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=15", "-o", "IdentitiesOnly=yes",
           "%s@%s" % (user, host), "echo __ci_key_ok__"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, "ssh to %s@%s timed out after %ds - nothing concluded" % (user, host, timeout)
    except OSError as e:
        return None, "ssh could not be run (%s)" % type(e).__name__
    out = (r.stdout or "") + (r.stderr or "")
    if "__ci_key_ok__" in out:
        return True, "authenticated to %s@%s" % (user, host)
    low = out.lower()
    if "permission denied" in low:
        return False, ("the key PARSES but %s@%s rejected it: its public half is not in "
                       "/root/.ssh/authorized_keys" % (user, host))
    if "connection timed out" in low or "connection refused" in low or "no route" in low:
        return None, "the droplet did not answer on port 22 - nothing concluded about the key"
    return False, (out.strip().splitlines() or ["ssh exited %d" % r.returncode])[-1]


CI_KEY = os.path.join(os.path.expanduser("~"), ".ssh", "colt_ci")


def deploy_hosts():
    """Every droplet a CI deploy touches: [(user, host, label)] - DERIVED, never retyped here.

    THE 2026-10-15 STAGING FAILURE. `provision()` minted the dedicated CI key and authorized it on
    the default host, which is production. Nothing ever put it on the staging twin. So the first
    run of the real pipeline sailed through gate, build and three image scans and then died at
    `staging unreachable: Permission denied (publickey)` - the one hop nobody
    had authorized. Production was never touched, which is the gate working correctly; it just
    took the whole pipeline to discover a missing line in one authorized_keys file.

    ONE HOME (defect class 32): production is ci_key.HOST, staging is stagegate.STAGING, and each
    stays the single home of its own address. Writing either address into this file - even in a
    comment - creates the second home that always drifts, so neither appears here and a test
    asserts that. `stagegate` is import-safe: its top level is nothing but constants and defs,
    also asserted by test.

    If staging cannot be derived the list SAYS SO rather than quietly returning production alone
    (defect class 37): a key silently authorized on half the estate is exactly this incident.
    """
    hosts = [(USER, HOST, "production")]
    staging, why = "", ""
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        import stagegate                                   # constants + defs only
        staging = (getattr(stagegate, "STAGING", "") or "").strip()
        if not staging:
            why = "stagegate.STAGING is empty"
    except Exception as e:                                 # noqa: BLE001 - reported, never silent
        why = "could not import stagegate (%s)" % type(e).__name__
    if staging and staging != HOST:
        hosts.append((USER, staging, "staging"))
    elif staging == HOST:
        why = "stagegate.STAGING equals production, so there is no separate twin"
    if why:
        print("  [!] staging host could not be derived (%s). The CI key will be proven on "
              "production ONLY, and pipeline.yml's staging job will fail on publickey." % why)
    return hosts


def authorize_everywhere(path=CI_KEY):
    """Append the public half on EVERY deploy host. (all_ok, [(label, host, ok, detail)])."""
    rows = []
    for user, host, label in deploy_hosts():
        ok, detail = authorize(path, user=user, host=host)
        rows.append((label, host, ok, detail))
    return all(r[2] for r in rows), rows


def mint(path=CI_KEY):
    """Create a DEDICATED passphrase-less key for CI. (ok, detail).

    A separate key, never a copy of the operator's own with the passphrase stripped, because the
    two have different blast radii: this one lives unencrypted in a GitHub secret and can be
    revoked on its own by deleting one line from authorized_keys. His personal key is never read,
    never copied and never modified. An existing file is NEVER overwritten - that would silently
    orphan a key already in authorized_keys.
    """
    if os.path.exists(path):
        return True, "already exists: %s" % path
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
    except OSError as e:
        return False, "could not create %s (%s)" % (os.path.dirname(path), type(e).__name__)
    r = subprocess.run(["ssh-keygen", "-t", "ed25519", "-f", path, "-N", "", "-q",
                        "-C", "github-actions-deploy-cybergod"],
                       stdin=subprocess.DEVNULL, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=60)
    if r.returncode != 0 or not os.path.exists(path):
        return False, ((r.stderr or r.stdout or "").strip()[:200]
                       or "ssh-keygen exited %d" % r.returncode)
    return True, "minted a passphrase-less CI key at %s" % path


def authorize(path=CI_KEY, user=USER, host=HOST, timeout=60):
    """Append the PUBLIC half to the droplet's authorized_keys, idempotently. (ok, detail).

    Uses whatever identity already works from this PC (ssh-agent or the default key), which is the
    same thing `python ship.py` deploys with, so if a direct deploy works this does too. Only the
    PUBLIC half ever travels, and `grep -qxF` makes a re-run a no-op.
    """
    pub = path + ".pub"
    if not os.path.exists(pub):
        return False, "no public half at %s" % pub
    with open(pub, encoding="utf-8") as fh:
        pk = fh.read().strip()
    if not pk.startswith(("ssh-ed25519 ", "ssh-rsa ", "ecdsa-sha2-")):
        return False, "%s does not look like a public key" % pub
    remote = ("mkdir -p ~/.ssh && chmod 700 ~/.ssh && touch ~/.ssh/authorized_keys && "
              "chmod 600 ~/.ssh/authorized_keys && "
              "grep -qxF %(k)s ~/.ssh/authorized_keys || printf '%%s\\n' %(k)s "
              ">> ~/.ssh/authorized_keys; "
              "grep -qxF %(k)s ~/.ssh/authorized_keys && echo __authorized__"
              % {"k": "'" + pk.replace("'", "") + "'"})
    try:
        r = subprocess.run(["ssh", "-o", "StrictHostKeyChecking=accept-new", "-o", "BatchMode=yes",
                            "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=15",
                            "%s@%s" % (user, host), remote],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, "ssh to %s@%s timed out; the key was NOT authorized" % (user, host)
    out = (r.stdout or "") + (r.stderr or "")
    if "__authorized__" in out:
        return True, "public half present in %s@%s:~/.ssh/authorized_keys" % (user, host)
    return False, ("could not authorize it from this PC: %s"
                   % ((out.strip().splitlines() or ["ssh exited %d" % r.returncode])[-1]))


def _gh_json(args, runner=None):
    """`gh api ...` -> parsed JSON, or None if it could not be read. Never raises."""
    if runner is not None:
        rc, out = runner(args)
    else:
        if not shutil.which("gh"):
            return None
        try:
            r = subprocess.run(["gh"] + args, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=60)
        except (OSError, subprocess.SubprocessError):
            return None
        rc, out = r.returncode, (r.stdout or "")
    if rc != 0:
        return None
    try:
        import json as _json
        return _json.loads(out or "null")
    except ValueError:
        return None


def scopes(repo=REPO, runner=None):
    """Every place DROPLET_SSH_KEY is defined, in the order GitHub resolves them.

    WHY THIS EXISTS. `gh secret set --repo <r>` writes the REPOSITORY secret. But deploy.yml's
    deploy job declares `environment: production`, and an ENVIRONMENT secret of the same name
    OVERRIDES the repository one. setup_github_cicd.py created that environment months ago. So the
    secret was set, correctly, into a scope the job never reads - the workflow kept installing the
    old passphrase-protected key and kept failing with the same message, which looks exactly like
    "the fix did not work" and is in fact ONE HOME violated by GitHub's own resolution order
    (defect class 32: a value with several homes drifts, and the newer one always loses).

    Returns a list of (scope_label, where) ordered LEAST to MOST specific, so the last entry is the
    one that actually wins. An empty list means nothing could be read, which is not the same as
    "the secret is only in one place" - the caller must not treat it as proof.
    """
    owner, _, name = repo.partition("/")
    found = []
    org = _gh_json(["api", "orgs/%s/actions/secrets" % owner, "--jq", ".secrets[].name"],
                   runner) if runner else None
    if org and SECRET in org:
        found.append(("organisation", "orgs/%s" % owner))
    rs = _gh_json(["api", "repos/%s/actions/secrets" % repo], runner)
    if rs and any(s.get("name") == SECRET for s in (rs.get("secrets") or [])):
        found.append(("repository", repo))
    envs = _gh_json(["api", "repos/%s/environments" % repo], runner)
    for e in ((envs or {}).get("environments") or []):
        en = e.get("name")
        if not en:
            continue
        es = _gh_json(["api", "repos/%s/environments/%s/secrets" % (repo, en)], runner)
        if es and any(s.get("name") == SECRET for s in (es.get("secrets") or [])):
            found.append(("environment:%s" % en, en))
    return found


def environments_used_by_workflows(root=None):
    """Which environments the DEPLOY jobs actually declare, read from the workflows themselves.

    DERIVE N FROM SOMETHING AUTHORITATIVE (defect class 35). Counting the scopes by hand is how the
    one that matters gets missed; the workflow files are the authority on which environment a
    deploy job runs in, so they are what gets read.
    """
    import glob
    import re as _re
    root = root or os.path.dirname(os.path.abspath(__file__))
    out = []
    for f in sorted(glob.glob(os.path.join(root, ".github", "workflows", "*.yml"))):
        src = open(f, encoding="utf-8", errors="replace").read()
        if "DROPLET_SSH_KEY" not in src:
            continue
        for m in _re.finditer(r"^\s{4}environment:\s*([A-Za-z0-9._-]+)\s*$", src, _re.M):
            if m.group(1) not in out:
                out.append(m.group(1))
    return out


#: The GitHub environment that holds everything able to reach a server. Only main may use it, so a branch of a
#: developer (whose workflow file he can edit) never sees the key.
ENV = "droplets"


def secret_names(repo=REPO, runner=None, env=None):
    """The repository (or environment) secret NAMES (never values - GitHub cannot return them). None = unknown."""
    where = "environments/%s" % env if env else "actions"
    d = _gh_json(["api", "repos/%s/%s/secrets?per_page=100" % (repo, where)], runner=runner)
    if not isinstance(d, dict):
        return None
    return {s.get("name") for s in d.get("secrets") or [] if s.get("name")}


#: What a failed write may say on a console: fixed sentences, chosen by what the answer contains. The answer itself
#: comes out of a call that had the secret in hand, so it is compared and never printed (CodeQL, PR 27).
_WHY = (("not installed", "the GitHub CLI is not installed here: winget install GitHub.cli"),
        ("not authenticated", "the GitHub CLI is not signed in: gh auth login"),
        ("disappeared", "the key file disappeared"), ("no value", "there is no value to write"),
        ("403", "GitHub refused it: this account may not write it"), ("404", "GitHub does not know that place"))


def why(answer):
    for needle, sentence in _WHY:
        if needle in (answer or ""):
            return sentence
    return "GitHub did not accept it"


def places(rows):
    """The labels of scopes() or push_everywhere(), rebuilt from a fixed list for the same reason."""
    have = {r[0] for r in rows}
    return [p for p in ("organization", "repository", "environment:production", "environment:staging", "environment:droplets")
            if p in have]


def push_value(name, value, repo=REPO, runner=None, env=None):
    """gh secret set NAME, for a plain value. Same doctrine as push(): BYTES on stdin, never argv
    (argv is visible in `ps` and shell history) and never text mode (a TextIOWrapper rewrites
    "\\n" as "\\r\\n" on Windows - the 2026-10-15 libcrypto incident). (ok, detail)."""
    if not value:
        return False, "no value to push for %s" % name
    data = value.encode("utf-8") if isinstance(value, str) else value
    if runner is None:
        if not shutil.which("gh"):
            return False, "the GitHub CLI 'gh' is not installed here"
        if subprocess.run(["gh", "auth", "status"], capture_output=True).returncode != 0:
            return False, "gh is installed but not authenticated (gh auth login)"

        def runner(cmd, stdin_bytes):
            r = subprocess.run(cmd, input=stdin_bytes, capture_output=True, timeout=120)
            return r.returncode, ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")
    rc, out = runner(["gh", "secret", "set", name, "--repo", repo] + (["--env", env] if env else []), data)
    if rc != 0:
        return False, (out or "gh exited %d" % rc).strip()[:300]
    return True, "%s set on %s%s" % (name, repo, " (environment: %s)" % env if env else "")


def push(path, repo=REPO, runner=None, env=None):
    """gh secret set, VALUE ON STDIN. Returns (ok, detail). `env` targets one environment."""
    if runner is None:
        if not shutil.which("gh"):
            return False, ("the GitHub CLI 'gh' is not installed, so the secret cannot be set from "
                           "here. Install: winget install GitHub.cli   then: gh auth login")
        st = subprocess.run(["gh", "auth", "status"], capture_output=True)
        if st.returncode != 0:
            return False, "gh is installed but not authenticated. Run: gh auth login"

        def runner(cmd, stdin_bytes):
            # BYTES, NEVER text=True. THIS IS THE WHOLE BUG (defect class 21: line endings are the
            # platform's business). subprocess wraps stdin in io.TextIOWrapper with newline=None,
            # which on WRITE translates every "\n" into os.linesep. On the operator's Windows box
            # os.linesep is "\r\n", so a perfectly good key was uploaded to GitHub with CRLF line
            # endings, and OpenSSH refuses CR inside the base64 body with - exactly -
            # "error in libcrypto". MEASURED on a real ed25519 key: LF parses, the same bytes with
            # CRLF give rc=255 and that message.
            #
            # setup_github_cicd.py had this same shape from the first day, which is why the secret
            # has never once worked, and why minting a proven passphrase-less key still produced a
            # runner that said "not a key": the file on disk was fine every time; the UPLOAD was not.
            r = subprocess.run(cmd, input=stdin_bytes, capture_output=True, timeout=120)
            out = (r.stdout or b"") + (r.stderr or b"")
            return r.returncode, out.decode("utf-8", "replace")

    text = read_key_bytes(path)
    if text is None:
        return False, "the key file disappeared between the check and the upload"
    cmd = ["gh", "secret", "set", SECRET, "--repo", repo]
    if env:
        cmd += ["--env", env]
    rc, out = runner(cmd, text)
    if rc != 0:
        return False, (out or "gh exited %d" % rc).strip()[:300]
    return True, "%s set on %s%s" % (SECRET, repo, " (environment: %s)" % env if env else "")


def jobs_without_environment(root=None):
    """["file.yml"] whose key-reading jobs outnumber its environments: they read the repository's copy."""
    import glob
    import re as _re
    root = root or os.path.dirname(os.path.abspath(__file__))
    res = []
    for f in sorted(glob.glob(os.path.join(root, ".github", "workflows", "*.yml"))):
        with open(f, encoding="utf-8", errors="replace") as fh:
            src = fh.read()
        # one block per job: two spaces, a name, a colon
        for job in _re.split(r"(?m)^  (?=[A-Za-z0-9_-]+:\s*$)", src.split("\njobs:", 1)[-1])[1:]:
            if "secrets.DROPLET_SSH_KEY" in job and not _re.search(r"(?m)^    environment:", job):
                res.append(os.path.basename(f))
    return res


def push_everywhere(path, repo=REPO, runner=None, api=None):
    """Set the secret in EVERY scope the deploy jobs can read. (ok, [detail, ...]).

    The repository scope is written only while a job reads the key without naming an environment. Every environment a DROPLET_SSH_KEY-using workflow
    declares is ALSO written, because an environment secret silently overrides the repository one
    and that is exactly how a correct fix kept failing. Writing the same proven key into each scope
    makes them agree, which is the only way to have one effective value when GitHub insists on
    several homes.
    """
    details = []
    ok_all = True
    if jobs_without_environment():
        ok_all, detail = push(path, repo, runner)
        details.append(("repository", ok_all, detail))
    targets = list(environments_used_by_workflows())
    for label, where in scopes(repo, api):
        if label.startswith("environment:") and where not in targets:
            targets.append(where)
    for e in targets:
        ok, d = push(path, repo, runner, env=e)
        details.append(("environment:%s" % e, ok, d))
        ok_all = ok_all and ok
    return ok_all, details


def find_key(explicit=None):
    if explicit:
        return explicit if os.path.exists(explicit) else None
    here = [c for c in CANDIDATES if os.path.exists(c)]
    # One GitHub can use, if there is one; else the first, so the caller can say what is wrong with it.
    return next((c for c in here if parses(c)[0] is True), here[0] if here else None)


def check(path):
    """Run every read-only check and print the comparison made, not a bare verdict.

    Returns True only when the key is PROVEN usable: shape ok, OpenSSH parses it, and the droplet
    accepted it. An UNKNOWN at any step returns False, because --push must never upload a secret
    on the strength of a check that did not run.
    """
    print("  key file : %s" % path)
    ok_shape, why = key_shape(read_key(path))
    print("  %s shape: %s" % ("[ok]" if ok_shape else "[X] ", why))
    if not ok_shape:
        return False
    ok_parse, detail = parses(path)
    print("  %s parse: %s" % ("[ok]" if ok_parse else "[X] " if ok_parse is False else "[?] ",
                              detail))
    if ok_parse is not True:
        return False
    # EVERY HOST THE PIPELINE DEPLOYS TO, not just production. Proving one and pushing the secret
    # is what let `staging unreachable: Permission denied (publickey)` reach a live pipeline run
    # after the gate, the build and three scans had already passed. An UNKNOWN is not a pass here
    # either - this file's own rule - because --push must never upload a credential on the
    # strength of a check that did not run.
    every = True
    for user, host, label in deploy_hosts():
        ok_auth, detail = authenticates(path, user=user, host=host)
        print("  %s auth : %-10s %s" % ("[ok]" if ok_auth else "[X] " if ok_auth is False
                                        else "[?] ", label, detail))
        if ok_auth is not True:
            every = False
    return every


def provision(path=CI_KEY):
    """Mint a dedicated passphrase-less CI key, authorize it, prove it. (ok, path).

    This is the automated answer to "the only key on this PC has a passphrase". It is full
    automation with no console step, and it touches nothing that already works: a new file, one
    appended line in authorized_keys, and the operator's own key left exactly as it was.
    """
    print("\n  minting a DEDICATED CI key (your own key is not read, copied or changed)")
    ok, detail = mint(path)
    print("  %s mint : %s" % ("[ok]" if ok else "[X] ", detail))
    if not ok:
        return False, path
    ok, rows = authorize_everywhere(path)
    for label, host, row_ok, detail in rows:
        print("  %s authz: %-10s %s" % ("[ok]" if row_ok else "[X] ", label, detail))
    if not ok:
        return False, path
    print("")
    return check(path), path


def ensure_usable(path=None):
    """Make the CI key usable on EVERY deploy host, by the least destructive repair that works.

    ORDER MATTERS, and it is why this is a function rather than a line in ship.py. Once `check()`
    started proving staging as well as production, the existing and perfectly good CI key began
    failing the check - it simply was not in staging's authorized_keys yet - and the old flow
    answered that by MINTING A NEW KEY. Rotating a working credential to fix a missing line in one
    authorized_keys file is a far bigger act than the problem warrants, and it would have to be
    re-pushed to every secret scope.

    So: a key that PARSES is authorized on every host first (idempotent - `grep -qxF` makes a
    re-run a no-op) and re-proved. Minting is reserved for the case the repair cannot reach: no
    key at all, or one OpenSSH refuses - which on this PC means the passphrase.
    """
    path = path or find_key()
    if path and parses(path)[0] is True:
        print("\n  authorizing the existing CI key on every deploy host "
              "(idempotent; your own key is not read, copied or changed)")
        _ok, rows = authorize_everywhere(path)
        for label, host, row_ok, detail in rows:
            print("  %s authz: %-10s %s" % ("[ok]" if row_ok else "[X] ", label, detail))
        if check(path):
            return True, path
        print("  the existing key still cannot reach every host; minting a dedicated one")
    return provision()


def main():
    ap = argparse.ArgumentParser(description="prove the CI deploy key works, then set the secret")
    ap.add_argument("--key", default=None, help="path to the PRIVATE key (default: autodetect)")
    ap.add_argument("--repo", default=REPO)
    ap.add_argument("--push", action="store_true",
                    help="upload it as the %s secret, but only if every check passed" % SECRET)
    ap.add_argument("--mint", action="store_true",
                    help="create a DEDICATED passphrase-less CI key at %s and authorize it on the "
                         "droplet (your own key is never read, copied or changed)" % CI_KEY)
    a = ap.parse_args()

    print("=" * 74)
    print("  ci_key.py - the GitHub Actions deploy key")
    print("=" * 74)

    if a.mint:
        ok, path = provision(a.key or CI_KEY)
        if not ok:
            return 1
        if a.push:
            ok_push, detail = push(path, a.repo)
            print("  %s %s" % ("[ok]" if ok_push else "[X] ", detail))
            return 0 if ok_push else 1
        return 0

    path = find_key(a.key)
    if not path:
        print("  [X] no private key found. Looked at:")
        for c in CANDIDATES:
            print("        %s" % c)
        print("\n  Generate a passphrase-less deploy key and authorize it on the droplet:")
        print("      python setup_github_cicd.py --no-guardrails")
        return 1

    ok = check(path)
    print("")
    if not ok:
        print("  VERDICT: this key is NOT usable by GitHub Actions. Nothing was uploaded.")
        print("  Fix what is named above, then re-run. The secret is unchanged, so CI keeps")
        print("  failing the same legible way rather than half-working.")
        return 1

    print("  VERDICT: usable. OpenSSH parses it and %s@%s accepts it." % (USER, HOST))
    if not a.push:
        print("")
        print("  The secret itself cannot be read back from GitHub by anyone, so a passing check")
        print("  here does NOT prove the secret matches this file. Upload it to be certain:")
        print("      python ship.py --fix-ci-key")
        return 0

    print("")
    print("  uploading (value on stdin, never argv)...")
    ok_push, detail = push(path, a.repo)
    print("  %s %s" % ("[ok]" if ok_push else "[X] ", detail))
    if not ok_push:
        return 1
    print("")
    print("  Re-run the workflow. The first ssh either says 'reachable' or names its own cause.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
