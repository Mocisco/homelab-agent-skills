#!/usr/bin/env python3
"""Validate homelab-agent-skills repository content.

Checks (standard library only):
- every skills/<name>/SKILL.md has YAML frontmatter with name and description,
  and the frontmatter name matches the directory name;
- every skill contains the four required sections: required permissions,
  supported systems, dangerous operations, approval steps
  (所需权限 / 适用系统 / 危险操作 / 审批步骤 / Risk / Approval / Rollback);
- Risk / Approval / Rollback sections contain at least 10 non-whitespace characters;
- no real-looking IPv4 addresses (127.0.0.1 / 0.0.0.0 allowed), email
  addresses, or token-like secrets anywhere in the repo text files.

Exit code 0 when clean, 1 when any problem is found.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUIRED_SECTIONS = ("所需权限", "适用系统", "危险操作", "审批步骤")
SAFETY_SECTIONS = ("Risk", "Approval", "Rollback")
MIN_SAFETY_CONTENT = 10
ALLOWED_IPS = {"127.0.0.1", "0.0.0.0"}
TEXT_SUFFIXES = {".md", ".py", ".yml", ".yaml", ".txt", ".json", ".toml", ".sh"}

IP_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
TOKEN_RES = [
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"\b\d{8,}:[A-Za-z0-9_-]{30,}\b"),  # bot-token shape
]


def parse_frontmatter(text):
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---", 4)
    if end == -1:
        return None
    fields = {}
    for line in text[4:end].splitlines():
        if ":" in line and not line.startswith((" ", "\t")):
            key, _, value = line.partition(":")
            fields[key.strip()] = value.strip()
    return fields


def markdown_headings(text):
    headings = []
    fence = None
    paragraph = []
    offset = 0
    for line in text.splitlines(keepends=True):
        bare = line.rstrip("\r\n")
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", bare)
        if marker:
            delimiter = marker.group(1)
            if fence is None:
                fence = delimiter
            elif delimiter[0] == fence[0] and len(delimiter) >= len(fence) \
                    and not bare[marker.end():].strip():
                fence = None
            paragraph = []
        elif fence is None:
            atx = re.match(r"^ {0,3}(#{1,6})(?:[ \t]+(.*)|[ \t]*)$", bare)
            setext = re.match(r"^ {0,3}(=+|-+)[ \t]*$", bare)
            if atx:
                title = re.sub(r"[ \t]+#+[ \t]*$", "", atx.group(2) or "").strip()
                headings.append((offset, offset + len(line), len(atx.group(1)), title))
            elif setext and paragraph:
                headings.append((paragraph[0][0], offset + len(line),
                                 1 if setext.group(1)[0] == "=" else 2,
                                 " ".join(part for _, part in paragraph)))
            if atx or setext or not bare.strip() or re.match(r"^\s*(?:[-*+] |\d+[.)] )", bare):
                paragraph = []
            elif not bare.startswith(("    ", "\t")):
                paragraph.append((offset, bare.strip()))
            else:
                paragraph = []
        offset += len(line)
    return headings


def check_safety_sections(text, rel, problems):
    headings = markdown_headings(text)
    for section in SAFETY_SECTIONS:
        matches = [index for index, (_, _, level, title) in enumerate(headings)
                   if level == 2 and re.fullmatch(rf"{section}(?:（[^）]*）)?", title)]
        if len(matches) != 1:
            problems.append(f"{rel}: expected one heading for '{section}'")
            continue
        index = matches[0]
        next_heading = next((start for start, _, level, _ in headings[index + 1:]
                             if level <= 2), len(text))
        body = text[headings[index][1]:next_heading]
        if len(re.sub(r"\s", "", body)) < MIN_SAFETY_CONTENT:
            problems.append(f"{rel}: '{section}' content too short (min {MIN_SAFETY_CONTENT} characters)")


def check_skills(problems):
    skills_dir = ROOT / "skills"
    skill_files = sorted(skills_dir.glob("*/SKILL.md"))
    if not skill_files:
        problems.append("no skills found under skills/*/SKILL.md")
        return 0
    for path in skill_files:
        rel = path.relative_to(ROOT)
        text = path.read_text(encoding="utf-8")
        fm = parse_frontmatter(text)
        if fm is None:
            problems.append(f"{rel}: missing YAML frontmatter")
            continue
        for key in ("name", "description"):
            if not fm.get(key):
                problems.append(f"{rel}: frontmatter missing '{key}'")
        if fm.get("name") and fm["name"] != path.parent.name:
            problems.append(
                f"{rel}: frontmatter name '{fm['name']}' != directory '{path.parent.name}'"
            )
        for section in REQUIRED_SECTIONS:
            if section not in text:
                problems.append(f"{rel}: missing required section '{section}'")
        check_safety_sections(text, rel, problems)
    return len(skill_files)


def check_secrets(problems):
    scanned = 0
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or path.suffix not in TEXT_SUFFIXES:
            continue
        if ".git" in path.parts:
            continue
        rel = path.relative_to(ROOT)
        text = path.read_text(encoding="utf-8", errors="replace")
        scanned += 1
        for ip in IP_RE.findall(text):
            if ip not in ALLOWED_IPS:
                problems.append(f"{rel}: possible real IPv4 address {ip}")
        for email in EMAIL_RE.findall(text):
            if not email.endswith("@example.com"):
                problems.append(f"{rel}: possible real email {email}")
        for pattern in TOKEN_RES:
            if pattern.search(text):
                problems.append(f"{rel}: token-like secret matching {pattern.pattern!r}")
    return scanned


def main():
    problems = []
    skill_count = check_skills(problems)
    scanned = check_secrets(problems)
    if problems:
        print("VALIDATION FAILED")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print(
        f"validation ok: {skill_count} skills, {scanned} text files scanned, "
        "frontmatter/sections complete, no real IP/email/token found"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
