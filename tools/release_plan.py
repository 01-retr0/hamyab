"""Decides whether a push becomes a release, which version it gets, and writes the notes.

Version rule, from the commits since the last v* tag:
  "type!: ..." or a "BREAKING CHANGE" line  -> major
  "feat: ..."                               -> minor
  anything else (fix:, free text, ...)      -> patch
A last commit containing [skip release] publishes nothing; its changes join the next release.
"""
import argparse
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
ENGINE = "Comparison engine and Excel / موتور مقایسه و Excel"
BUILD = "Build and release / ساخت و انتشار"
AREAS = [
    ("gui/", "Interface / رابط کاربری"), ("core/", ENGINE), ("excel/", ENGINE),
    ("updater/", "Updater / به‌روزرسانی"),
    ("localization/", "Texts and translations / متن‌ها و ترجمه"),
    ("assets/", "Icons and fonts / آیکون و فونت"), ("tests/", "Tests / تست‌ها"),
    (".github/", BUILD), ("tools/", BUILD), ("HamYab.spec", BUILD),
]
OTHER_AREA = "Other / سایر"
SECTIONS = [
    ("breaking", "Breaking changes / تغییرات ناسازگار"),
    ("feat", "New features / قابلیت‌های جدید"),
    ("fix", "Fixes / رفع اشکال"),
    ("improve", "Improvements / بهبودها"),
    ("other", "Other changes / سایر تغییرات"),
    ("maintenance", "Maintenance / نگهداری"),
]
KIND = {"feat": "feat", "feature": "feat", "fix": "fix", "bugfix": "fix", "perf": "improve",
        "refactor": "improve", "style": "improve", "docs": "maintenance", "test": "maintenance",
        "tests": "maintenance", "chore": "maintenance", "ci": "maintenance",
        "build": "maintenance"}
TYPED = re.compile(r"^(?P<type>[A-Za-z]+)(\([^)]*\))?(?P<bang>!)?:\s*(?P<text>\S.*)$")
SKIP = "[skip release]"


@dataclass
class Plan:
    release: bool
    reason: str = ""
    version: str = ""
    last_tag: str = ""
    notes: str = ""
    commits: list = field(default_factory=list)


def git(*args, cwd=None, check=True):
    done = subprocess.run(
        ["git", "-c", "core.quotepath=off", *args], cwd=cwd, capture_output=True, check=False)
    if check and done.returncode:
        sys.exit(done.stderr.decode("utf-8", "replace"))
    return done.returncode, done.stdout.decode("utf-8", "replace")


def parse_version(text):
    numbers = [int(n) for n in re.findall(r"\d+", text)][:3]
    return tuple(numbers + [0] * (3 - len(numbers)))


def bump(version, level):
    major, minor, patch = version
    if level == "major":
        return (major + 1, 0, 0)
    return (major, minor + 1, 0) if level == "minor" else (major, minor, patch + 1)


def area_of(path):
    for prefix, name in AREAS:
        if path == prefix or path.startswith(prefix):
            return name
    return OTHER_AREA


def classify(subject, body):
    """Returns (kind, text, breaking)."""
    breaking = "BREAKING CHANGE" in body
    match = TYPED.match(subject)
    if not match:
        return "other", subject, breaking
    breaking = breaking or bool(match["bang"])
    return KIND.get(match["type"].lower(), "other"), match["text"], breaking


def build_notes(commits, numstat, last_tag, version, repo):
    sections = {key: {} for key, _ in SECTIONS}
    for c in commits:
        text = c["text"].replace(SKIP, "").strip()
        sections["breaking" if c["breaking"] else c["kind"]].setdefault(text, []).append(c["hash"][:7])
    lines = ["## What's changed / تغییرات", ""]
    for key, title in SECTIONS:
        if sections[key]:
            lines += [f"### {title}"]
            for text, hashes in sections[key].items():
                times = f" (×{len(hashes)})" if len(hashes) > 1 else ""
                lines.append(f"- {text}{times} ({hashes[-1]})")
            lines.append("")
    areas = {}
    for line in numstat.splitlines():
        added, deleted, path = line.split("\t", 2)
        files, plus, minus = areas.get(area_of(path), (0, 0, 0))
        areas[area_of(path)] = (files + 1, plus + (int(added) if added.isdigit() else 0),
                                minus + (int(deleted) if deleted.isdigit() else 0))
    if areas:
        lines.append("### Where / کجا")
        for name, (files, plus, minus) in sorted(areas.items()):
            lines.append(f"- {name}: {files} {'file' if files == 1 else 'files'} (+{plus} −{minus})")
        lines.append("")
    if last_tag:
        lines.append(f"Full changelog: https://github.com/{repo}/compare/{last_tag}...v{version}")
    return "\n".join(lines).rstrip() + "\n"


def plan(cwd=None, repo="", last=None, base_version="0.1.0") -> Plan:
    if last is None:
        code, out = git("describe", "--tags", "--abbrev=0", "--match", "v[0-9]*",
                        cwd=cwd, check=False)
        last = out.strip() if code == 0 else ""
    span = f"{last}..HEAD" if last else "HEAD"
    _, log = git("log", span, "--no-merges", "--format=%H%x1f%s%x1f%b%x1e", cwd=cwd)
    commits = []
    for record in filter(str.strip, log.split("\x1e")):
        sha, subject, body = (record.strip("\n").split("\x1f") + ["", ""])[:3]
        kind, text, breaking = classify(subject.strip(), body)
        commits.append({"hash": sha.strip(), "subject": subject, "body": body,
                        "kind": kind, "text": text, "breaking": breaking})
    if not commits:
        return Plan(False, "no new commits since " + (last or "the beginning"), last_tag=last)
    head = commits[0]
    if SKIP in head["subject"] + head["body"]:
        return Plan(False, "the latest commit says [skip release]", last_tag=last)

    if last:
        level = ("major" if any(c["breaking"] for c in commits)
                 else "minor" if any(c["kind"] == "feat" for c in commits) else "patch")
        version = ".".join(map(str, bump(parse_version(last), level)))
    else:
        version = ".".join(map(str, parse_version(base_version)))
    _, numstat = git("diff", "--numstat", "--no-renames", last or EMPTY_TREE, "HEAD", cwd=cwd)
    return Plan(True, "ok", version, last, build_notes(commits, numstat, last, version, repo),
                commits)


def read_base_version(cwd):
    try:
        text = open(os.path.join(cwd or ".", "config.py"), encoding="utf-8").read()
        return re.search(r'^VERSION = "([^"]+)"', text, re.M).group(1)
    except (OSError, AttributeError):
        return "0.1.0"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--notes", default="release_notes.md")
    parser.add_argument("--last", help="pretend this was the last release tag (dry runs)")
    args = parser.parse_args()
    repo = os.environ.get("GITHUB_REPOSITORY", "01-retr0/hamyab")
    result = plan(repo=repo, last=args.last, base_version=read_base_version(None))
    print(f"release={str(result.release).lower()}  version={result.version}  "
          f"last={result.last_tag or '-'}  ({result.reason})")
    if result.release:
        with open(args.notes, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(result.notes)
        print(result.notes)
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as handle:
            handle.write(f"release={str(result.release).lower()}\nversion={result.version}\n")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(result.notes if result.release else f"No release: {result.reason}\n")


if __name__ == "__main__":
    main()
