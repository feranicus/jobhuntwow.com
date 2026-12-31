#!/usr/bin/env python3
"""deploy/everjobs_pins.py - raise the packages Ever Jobs' own lockfile still holds at a version with an
open CRITICAL/HIGH advisory, before its image is built.

    python3 deploy/everjobs_pins.py ever-jobs-src

Runs on the droplet between "fetch the pinned source" and "docker compose build" (deploy_direct.py::
everjobs_lines). Upstream installs with `npm ci`, which refuses a package.json and a lockfile that
disagree, so BOTH are edited: an `overrides` entry and the exact lockfile entries npm itself wrote for it
(npm 12.2.3 install, 22 Dec 2026; integrity hashes from the registry). An entry that is already at or
above the version here is left alone, so a later upstream commit that fixes it makes this a no-op.

22 Dec 2026, ever-co/jobs@9ef12fdb: npm audit of the whole tree went from 8 HIGH to 0 with these three.
24 Dec 2026: domutils has no fixed 3.x release, and version 4 dropped seven names cheerio still calls:
443 of 463 operations threw. BRIDGE gives the names back; then all 463 gave the same bytes as version 3 and 4,561
of upstream's own tests passed on Node 26. The build itself is made lighter too, see build_files().
29 Dec 2026: the running image showed 7 HIGH that are not in the lockfile at all: busybox, busybox-binsh and ssl_client
1.37.0-r31 from the Alpine base (fixed in r35), and tar, undici, http-cache-semantics and brace-expansion inside the npm
the node base image bundles. The service starts with `node dist/apps/api/main.js` and never calls npm, so the runtime
stage upgrades its Alpine packages and drops the bundled npm (critfix did the same on the droplet, and it was undone by
every jobhw.org deploy). See RUNTIME_SLIM.
30 Dec 2026: the 29 Dec scan still showed MEDIUM semver 6.3.1 (CVE-2026-137201) in the running image. It is not the
top-level semver (7.8.6) but two copies NESTED under @babel/core and @babel/helper-compilation-targets, build tools
that the runtime stage copies with the whole node_modules. 6.3.2 is the fix in the same major, so the override names
the parent (npm's nested override form). See NESTED.
"""
import json
import os
import re
import sys

# package -> (version, advisory, who pulls it in)
PINS = {
    "parse5": ("8.1.1", "CVE-2026-133245", "cheerio, the HTML parser of the job sources"),
    "deepmerge-ts": ("8.0.3", "CVE-2026-40345", "@prisma/config, the Prisma command line"),
    "effect": ("3.22.6", "CVE-2026-121707", "@prisma/config, the Prisma command line"),
    "domutils": ("4.1.2", "CVE-2026-145164", "cheerio, css-select and htmlparser2"),
}
LOCK = {
    "node_modules/deepmerge-ts": {
        "version": "8.0.3",
        "resolved": "https://registry.npmjs.org/deepmerge-ts/-/deepmerge-ts-8.0.3.tgz",
        "integrity": "sha512-akKjGyLp+T+3Qri8/wwvjtQl6AeQFd2Md9+N0l3Qn0Mf1YjM4GtruoE8ZuF8/KEH1dQJN905XhEFTDd9yAuF/Q==",
        "devOptional": True, "license": "BSD-3-Clause", "engines": {"node": ">=16.9.0"}},
    "node_modules/effect": {
        "version": "3.22.6",
        "resolved": "https://registry.npmjs.org/effect/-/effect-3.22.6.tgz",
        "integrity": "sha512-9BPRUonaI5QXfm7Ce64XuNtLGuCnOnc/1WtNohCArIPm2MWI9B4X7H4rbcF1hGxRb7pC0l9+7qoftkOfW0zfeg==",
        "devOptional": True, "license": "MIT",
        "dependencies": {"@standard-schema/spec": "^1.0.0", "fast-check": "^3.23.1"}},
    "node_modules/parse5": {
        "version": "8.1.1",
        "resolved": "https://registry.npmjs.org/parse5/-/parse5-8.1.1.tgz",
        "integrity": "sha512-EcR/6WDcU7b2N3vQSxKALCk9lXGtUMQxXio008OEMBE0kavu/7JLfBEeFPzi43nMqVDSbEn3QCK+BMCc9zO//w==",
        "license": "MIT", "dependencies": {"entities": "^9.0.0"}},
    "node_modules/parse5/node_modules/entities": {
        "version": "9.0.0",
        "resolved": "https://registry.npmjs.org/entities/-/entities-9.0.0.tgz",
        "integrity": "sha512-oJFNDJg3kTPwAD1cNn2+WmUq4wFoo09npc3Ydf1D7ED4smRiWrsKnaLxykrTWgyGEcusc87P5dxlAleol9kpkg==",
        "license": "BSD-2-Clause", "engines": {"node": ">=20.19.0"}},
    "node_modules/domutils": {
        "version": "4.1.2",
        "resolved": "https://registry.npmjs.org/domutils/-/domutils-4.1.2.tgz",
        "integrity": "sha512-oSgrKh9KaGyxAsJSThQksmgAExC1H+pns6jiR63KYshmOIO96L5mt77RwcjsVT9SyRH/AyjLOVqORK49HQ+XAg==",
        "license": "BSD-2-Clause", "dependencies": {"dom-serializer": "^3.2.0", "domelementtype": "^3.0.0", "domhandler": "^6.0.0"},
        "engines": {"node": ">=20.19.0"}},
    "node_modules/domutils/node_modules/dom-serializer": {
        "version": "3.2.0",
        "resolved": "https://registry.npmjs.org/dom-serializer/-/dom-serializer-3.2.0.tgz",
        "integrity": "sha512-qSwy2wBIDAEcElArdIvo2TIarfWJuyKrtmNFPQ43l3ADeEdvXxTcmjFKb+Xw+1ryolATMQLCsecVnypTnFeHKg==",
        "license": "MIT", "dependencies": {"domelementtype": "^3.0.0", "domhandler": "^6.0.0", "entities": "^9.0.0"},
        "engines": {"node": ">=20.19.0"}},
    "node_modules/domutils/node_modules/domelementtype": {
        "version": "3.0.0",
        "resolved": "https://registry.npmjs.org/domelementtype/-/domelementtype-3.0.0.tgz",
        "integrity": "sha512-umCQid3jKbDmVjx8jGaW7uUykm4DEUeyV21hPxNMo2nV955DhUThwqyOIDtreepP31hl84X7G5U9ZfsWvIB3Pg==",
        "license": "BSD-2-Clause",
        "engines": {"node": ">=20.19.0"}},
    "node_modules/domutils/node_modules/domhandler": {
        "version": "6.0.1",
        "resolved": "https://registry.npmjs.org/domhandler/-/domhandler-6.0.1.tgz",
        "integrity": "sha512-gYzvtM72ZtxQO0T048kd6HWSbbGCNOUwcnfQ01cqIJ4X2IYKFFHZ5mKvrQETcFXxsRObZulDaKmy//R7TPtsBg==",
        "license": "BSD-2-Clause", "dependencies": {"domelementtype": "^3.0.0"},
        "engines": {"node": ">=20.19.0"}},
    "node_modules/domutils/node_modules/entities": {
        "version": "9.0.0",
        "resolved": "https://registry.npmjs.org/entities/-/entities-9.0.0.tgz",
        "integrity": "sha512-oJFNDJg3kTPwAD1cNn2+WmUq4wFoo09npc3Ydf1D7ED4smRiWrsKnaLxykrTWgyGEcusc87P5dxlAleol9kpkg==",
        "license": "BSD-2-Clause",
        "engines": {"node": ">=20.19.0"}},
}

# A package that sits NESTED under one parent at an older major than the top-level copy: the override names the parent.
# lockfile key -> (version, advisory, parent). The entry is the one npm itself wrote for it (30 Dec 2026).
SEMVER_6_3_2 = {
    "version": "6.3.2",
    "resolved": "https://registry.npmjs.org/semver/-/semver-6.3.2.tgz",
    "integrity": "sha512-GYrCADwpu6yV5OAvchkQ27Z5wwMxWAEMg5NNWjyHh/5DboFFqbdbvYNIvZouQpxXyeMPoTOh0vdPYKlf0ZswdQ==",
    "dev": True, "license": "ISC", "bin": {"semver": "bin/semver.js"}}
NESTED = {
    "node_modules/@babel/core/node_modules/semver": ("6.3.2", "CVE-2026-137201", "@babel/core"),
    "node_modules/@babel/helper-compilation-targets/node_modules/semver":
        ("6.3.2", "CVE-2026-137201", "@babel/helper-compilation-targets"),
}
for _k in NESTED:
    LOCK[_k] = SEMVER_6_3_2

# The first line is empty on purpose: the file ends in a comment without a line end.
BRIDGE = ('', 'export { isTag, isCDATA, isText, isComment, isDocument, hasChildren } from "domhandler";',
          'export function findOneChild(test, nodes) { return nodes.find(test); }')
NPM_CI = "RUN npm ci\n"
BRIDGE_RUN = "RUN printf '%s\\n' " + " ".join("'%s'" % ln for ln in BRIDGE) + " >> node_modules/domutils/dist/index.js\n"
# nest starts a second process that only checks types: 2.7 GB at the peak, on a server with 4 GB. 24 Dec 2026, 07:57
# UTC: the build stood still on production and the whole deploy ran into its 30 minutes. Without that process the
# peak is 1.2 GB and the compiled files are byte for byte the same. Upstream checks the types of every commit itself.
OPTIONS = "    ...options,\n"
# The runtime stage: Alpine fixes from the day of the build, and no npm (the server only runs node). The build stage keeps
# npm, it needs it for npm ci.
RUNTIME_FROM = re.compile(r"^FROM [^\n]+ AS runtime\n", re.M | re.I)
RUNTIME_SLIM = ("RUN apk upgrade --no-cache && rm -rf /usr/local/lib/node_modules/npm /usr/local/bin/npm /usr/local/bin/npx\n")
NPM_START = re.compile(r"^(?:CMD|ENTRYPOINT)\b[^\n]*\b(?:npm|npx|yarn|pnpm|corepack)\b", re.M)
NO_TYPE_CHECK = "    plugins: (options.plugins || []).filter((p) => p.constructor.name !== 'ForkTsCheckerWebpackPlugin'),\n"


def build_files(docker, webpack, bridge):
    """The two build files with our lines in them, once however often this runs. Upstream text that no longer looks
    as expected is an error: a package without its bridge would break every source, silently."""
    if bridge and BRIDGE_RUN not in docker:
        if docker.count(NPM_CI) != 1:
            raise ValueError("the Dockerfile has no single 'RUN npm ci'")
        docker = docker.replace(NPM_CI, NPM_CI + BRIDGE_RUN)
    if RUNTIME_SLIM not in docker:
        found = RUNTIME_FROM.findall(docker)
        if len(found) != 1:
            raise ValueError("the Dockerfile has no single 'FROM ... AS runtime' stage")
        if NPM_START.search(docker.split(found[0], 1)[1]):
            raise ValueError("the runtime stage starts with npm, so its npm cannot be dropped")
        docker = docker.replace(found[0], found[0] + RUNTIME_SLIM, 1)
    if NO_TYPE_CHECK not in webpack and webpack.count(OPTIONS) == 1:
        webpack = webpack.replace(OPTIONS, OPTIONS + NO_TYPE_CHECK)
    return docker, webpack


def ver(v):
    return tuple(int(x) for x in re.findall(r"\d+", (v or "0").split("-")[0]))


def apply(pkg, lock):
    """Edit both documents in place. -> the names that were raised."""
    entries = lock["packages"]
    raised = []
    for name, (want, _, _) in PINS.items():
        key = "node_modules/" + name
        if key not in entries or ver(entries[key].get("version")) >= ver(want):
            continue
        pkg.setdefault("overrides", {})[name] = want
        for k, entry in LOCK.items():
            if k == key or k.startswith(key + "/"):
                entries[k] = dict(entry)
        raised.append(name)
    overrides = pkg.get("overrides", {})
    for key, (want, _, parent) in NESTED.items():
        if key not in entries or ver(entries[key].get("version")) >= ver(want):
            continue
        if not isinstance(overrides.get(parent, {}), dict):
            continue                    # upstream overrides the parent itself: leave it, the next scan shows it
        child = key.rsplit("node_modules/", 1)[1]
        pkg.setdefault("overrides", {}).setdefault(parent, {})[child] = want
        overrides = pkg["overrides"]
        entries[key] = dict(LOCK[key])
        raised.append(key)
    lock["packages"] = {k: entries[k] for k in sorted(entries)}
    return raised


def label(n):
    if n in PINS:
        return "%s %s (%s)" % (n, PINS[n][0], PINS[n][1])
    want, cve, parent = NESTED[n]
    return "%s %s under %s (%s)" % (n.rsplit("node_modules/", 1)[1], want, parent, cve)


def main(src):
    paths = [os.path.join(src, f) for f in ("package.json", "package-lock.json")]
    docs = []
    for p in paths:
        with open(p, encoding="utf-8") as fh:
            docs.append(json.load(fh))
    raised = apply(*docs)
    texts = [json.dumps(doc, indent=2, ensure_ascii=False) + "\n" for doc in docs]
    ours = docs[0].get("overrides", {}).get("domutils") == PINS["domutils"][0]
    build = [os.path.join(src, f) for f in ("Dockerfile", "webpack.config.js")]
    old = []
    for p in build:
        with open(p, encoding="utf-8") as fh:
            old.append(fh.read())
    # Everything is decided before anything is written: a half-applied set would not build, or worse, would.
    texts += build_files(old[0], old[1], ours)
    for p, text in zip(paths + build, texts):
        with open(p + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(p + ".tmp", p)
    print("  ever-jobs pins: " + (", ".join(label(n) for n in raised)
                                  or "nothing to raise, the source already has them"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
