"""Turn generated markdown into plain .txt (for resume and cover letter downloads)."""

from __future__ import annotations

import re


def strip_comments(md: str) -> str:
    return re.sub(r"<!--.*?-->", "", md, flags=re.S)


def md_to_txt(md: str) -> str:
    lines: list[str] = []
    for line in strip_comments(md).splitlines():
        heading = re.match(r"^(#{1,6})\s+(.*)", line)
        if heading:
            level, title = len(heading.group(1)), heading.group(2).strip()
            if lines and lines[-1] != "":
                lines.append("")
            lines.append(title.upper() if level <= 2 else title)
            continue
        if re.match(r"^\s*([-*_])\1{2,}\s*$", line):  # --- horizontal rule
            continue
        lines.append(re.sub(r"^(\s*)[*+]\s+", r"\1- ", line))

    text = "\n".join(lines)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)  # **bold**
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", text)  # *italic*
    text = re.sub(r"\[([^\]]+)\]\((\S+?)\)", r"\1 (\2)", text)  # [text](url)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"
