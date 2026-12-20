"""Rewrites relative links in README.md to full GitHub links, so images and links work on PyPI.

Run by the publish workflow right before building. It changes only the copy used for the package.
"""
import re
from pathlib import Path

REPO = "https://github.com/Claniel/Vidwright"
RAW = "https://raw.githubusercontent.com/Claniel/Vidwright/main/"
IMAGE = re.compile(r"\.(png|jpe?g|gif|svg|webp)$", re.I)


def absolute(path: str) -> str:
    if re.match(r"^(https?:|mailto:|#)", path):
        return path
    clean = path.lstrip("./")
    return RAW + clean if IMAGE.search(clean.split("#")[0]) else f"{REPO}/blob/main/{clean}"


def fix(text: str) -> str:
    text = re.sub(r'(src=")([^"]+)(")', lambda m: m.group(1) + absolute(m.group(2)) + m.group(3), text)
    return re.sub(r"(\]\()([^)\s]+)(\))", lambda m: m.group(1) + absolute(m.group(2)) + m.group(3), text)


if __name__ == "__main__":
    readme = Path("README.md")
    readme.write_text(fix(readme.read_text(encoding="utf-8")), encoding="utf-8")
