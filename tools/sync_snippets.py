#!/usr/bin/env python3
"""Fill the code blocks of the skills from the example projects.

The code in skills/fix-flaky-test/references is the same code that CI runs. A
block is marked with a comment that names the file and the region:

  <!-- snippet: examples/pytest/fixed/test_order.py helper -->

  python3 tools/sync_snippets.py           write the blocks
  python3 tools/sync_snippets.py --check   exit code 1 if a block is out of date
"""
import glob
import os
import re
import sys
import textwrap

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANGUAGES = {".py": "python", ".cjs": "js", ".ts": "ts", ".go": "go", ".java": "java", ".rs": "rust"}
BLOCK = re.compile(r"(<!-- snippet: (\S+) (\S+) -->\n)(?:```.*?\n```\n)?", re.S)


def region(path, name):
    with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
        text = fh.read()
    m = re.search(r"^[ \t]*(?:#|//) region %s\n(.*?)^[ \t]*(?:#|//) endregion" % re.escape(name), text, re.S | re.M)
    if not m:
        raise SystemExit("no region '%s' in %s" % (name, path))
    body = textwrap.dedent(m.group(1)).strip("\n").expandtabs(4)
    return "```%s\n%s\n```\n" % (LANGUAGES[os.path.splitext(path)[1]], body)


def main():
    check, stale, blocks = "--check" in sys.argv[1:], 0, 0
    for path in sorted(glob.glob(os.path.join(ROOT, "skills", "*", "**", "*.md"), recursive=True)):
        with open(path, encoding="utf-8") as fh:
            old = fh.read()
        blocks += len(BLOCK.findall(old))
        new = BLOCK.sub(lambda m: m.group(1) + region(m.group(2), m.group(3)), old)
        if new != old:
            stale += 1
            print("%s: %s" % ("out of date" if check else "updated", os.path.relpath(path, ROOT)))
            if not check:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(new)
    print("%d code blocks checked against the examples" % blocks)
    return 1 if check and stale else 0


if __name__ == "__main__":
    sys.exit(main())
