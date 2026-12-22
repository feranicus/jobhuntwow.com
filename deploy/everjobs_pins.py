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
}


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
    lock["packages"] = {k: entries[k] for k in sorted(entries)}
    return raised


def main(src):
    paths = [os.path.join(src, f) for f in ("package.json", "package-lock.json")]
    docs = []
    for p in paths:
        with open(p, encoding="utf-8") as fh:
            docs.append(json.load(fh))
    raised = apply(*docs)
    for p, doc in zip(paths, docs):
        with open(p + ".tmp", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        os.replace(p + ".tmp", p)
    print("  ever-jobs pins: " + (", ".join("%s %s (%s)" % (n, PINS[n][0], PINS[n][1]) for n in raised)
                                  or "nothing to raise, the source already has them"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
