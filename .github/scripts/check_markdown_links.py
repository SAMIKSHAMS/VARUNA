"""Fail if a tracked Markdown file links to a missing file or to a missing heading anchor (standard library only).

Usage (from the repository root):  python .github/scripts/check_markdown_links.py
External links (http/https/mailto) are not fetched.
"""
import os
import re
import subprocess
import sys
import unicodedata

ROOT = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True).stdout.strip()
CODE_BLOCK = re.compile(r"```.*?```", re.S)
LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
HTML_REF = re.compile(r'(?:src|href)="([^"]+)"')


def github_slug(heading):
    text = re.sub(r"<[^>]+>", "", heading).strip().lower()
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text).replace("`", "")
    out = []
    for ch in text:
        if ch == " ":
            out.append("-")
        elif ch in "-_" or ch.isalnum():
            out.append(ch)
        elif unicodedata.category(ch)[0] in "PS":
            continue
    return "".join(out)


def anchors(path, cache={}):
    if path not in cache:
        text = CODE_BLOCK.sub("", open(path, encoding="utf-8").read())
        found, seen = set(re.findall(r'<a id="([^"]+)"', text)), {}
        for m in re.finditer(r"^#{1,6}\s+(.*)$", text, flags=re.M):
            slug = github_slug(m.group(1))
            n = seen.get(slug, 0)
            found.add(slug if n == 0 else f"{slug}-{n}")
            seen[slug] = n + 1
        cache[path] = found
    return cache[path]


def main():
    files = subprocess.run(["git", "ls-files", "*.md"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    problems = 0
    for rel in files:
        path = os.path.join(ROOT, rel)
        text = CODE_BLOCK.sub("", open(path, encoding="utf-8").read())
        for link in LINK.findall(text) + HTML_REF.findall(text):
            if re.match(r"^(https?:|mailto:)", link):
                continue
            target, _, fragment = link.partition("#")
            target_path = os.path.normpath(os.path.join(os.path.dirname(path), target)) if target else path
            if target and not os.path.exists(target_path):
                print(f"::error file={rel}::missing link target: {link}")
                problems += 1
            elif fragment and target_path.endswith(".md") and fragment not in anchors(target_path):
                print(f"::error file={rel}::missing anchor: {link}")
                problems += 1
    print(f"checked {len(files)} Markdown files: {problems} broken link(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
