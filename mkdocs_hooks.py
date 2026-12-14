"""Keep repository-relative source links usable in the built documentation."""
from pathlib import Path
import posixpath
import re

from mkdocs.structure.files import File

ROOT = Path(__file__).resolve().parent
SOURCES = ('harness/count.py', 'harness/f411.py', 'harness/m7.py',
           'examples/cyccnt-checks/README.md', 'examples/division/README.md',
           'examples/division/main.c', 'examples/division/run.sh',
           'examples/division/platformio.ini', 'examples/division/device.sh',
           'examples/division/scaling.py')


def on_files(files, config):
    # Publish only explicitly linked sources, not the worktree or build captures.
    for source in SOURCES:
        files.append(File.generated(config, 'source/' + source,
                                    content=(ROOT / source).read_text()))
    return files


def on_page_markdown(markdown, page, config, files):
    def source_link(match):
        target, separator, fragment = match[1].partition('#')
        if not target or '://' in target or target.startswith(('mailto:', '/')):
            return match[1]
        origin = Path(config.docs_dir) / page.file.src_uri
        if page.file.src_uri.startswith('source/') and page.file.src_uri[7:] in SOURCES:
            origin = ROOT / page.file.src_uri[7:]
        resolved = (origin.parent / target).resolve()
        if resolved.is_dir() and (resolved / 'README.md').is_file():
            resolved /= 'README.md'
        if resolved.is_relative_to(ROOT / 'docs'):
            target = posixpath.relpath(resolved.relative_to(ROOT / 'docs').as_posix(),
                                      posixpath.dirname(page.file.src_uri) or '.')
            return target + (separator + fragment if separator else '')
        for source in SOURCES:
            if resolved == ROOT / source:
                target = posixpath.relpath('source/' + source,
                                          posixpath.dirname(page.file.src_uri) or '.')
                return target + (separator + fragment if separator else '')
        if resolved.is_relative_to(ROOT) and resolved.is_file():
            # Leave sources outside the published subset on the repository site.
            target = 'https://github.com/backgear/ittybench/blob/main/' + resolved.relative_to(ROOT).as_posix()
            return target + (separator + fragment if separator else '')
        return match[1]

    return re.sub(r'(?<=\]\()([^\s)]+)(?=\))', source_link, markdown)
