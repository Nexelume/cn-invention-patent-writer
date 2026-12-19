#!/usr/bin/env python3
"""Build the installable skill ZIP from the repository files."""

import argparse
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New .zip file")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".zip":
        parser.error("output must be a .zip file")

    root = Path(__file__).resolve().parents[1]
    files = {
        "SKILL.md": root / "SKILL.md",
        "agents/openai.yaml": root / "agents" / "openai.yaml",
        "references/LICENSE": root / "LICENSE",
        "scripts/candidate-dashboard.html": root / "scripts" / "candidate-dashboard.html",
    }
    for folder, pattern in (("references", "*.md"), ("scripts", "*.py")):
        for source in sorted((root / folder).glob(pattern)):
            if source.name.casefold() not in {"readme.md", "user_guide.md"}:
                files[source.relative_to(root).as_posix()] = source

    for filename in ("gen_draft.py", "check_patent.py", "disclosure-example.md", "LICENSE"):
        name = "scripts/disclosure_tools/" + filename
        files[name] = root / name

    try:
        archive = BytesIO()
        with ZipFile(archive, "w", compression=ZIP_DEFLATED) as bundle:
            for name, source in sorted(files.items()):
                if not source.is_file() or source.is_symlink():
                    raise ValueError(f"Expected a regular file: {source}")
                bundle.writestr(name, source.read_bytes())
        with args.output.open("xb") as output:
            output.write(archive.getbuffer())
    except (OSError, ValueError) as exc:
        print(f"Skill package could not be built: {exc}", file=sys.stderr)
        return 1
    print(args.output.resolve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
