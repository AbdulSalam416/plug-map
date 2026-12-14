"""README reader: match vocabulary patterns line by line, after removing badges, images, code blocks,
link targets and the tool's own name."""
import os
import re

from .deps import read_text


def clean(text):
    text = re.sub(r"```.*?```", " ", text, flags=re.S)                                  # code blocks
    text = re.sub(r"\[!\[[^\]]*\][^\]]*\]\([^)]*\)", " ", text)                         # badges
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)                                   # images
    text = re.sub(r"<[^>]+>", " ", text)                                                # html tags
    text = re.sub(r"(?m)^\s*\.\. (image|figure|\|[^|]*\| image)::.*$", " ", text)       # rst images
    text = re.sub(r"https?://\S+\.(png|svg|jpe?g|gif)\S*", " ", text, flags=re.I)       # image urls
    # Link targets: a name in a URL (an organisation, a docs host, a CI workflow file) is not a
    # statement about the tool. The link text stays.
    text = re.sub(r"(?m)^\s+:(target|alt|width|height|scale|align|class|name):.*$", " ", text)  # rst options
    text = re.sub(r"(?m)^\s*\[[^\]]+\]:\s*\S+.*$", " ", text)                          # [ref]: url
    text = re.sub(r"\]\([^)\s]*\)", "] ", text)                                         # [text](url)
    text = re.sub(r"\b(https?|ftp)://\S+|\bwww\.\S+", " ", text)                        # bare urls
    return text


def without_names(line, names):
    """The line without the tool's own names: "PyPSA-USA is a model" says nothing about PyPSA."""
    for n in names:
        line = re.sub(r"(?<![\w.-])" + re.escape(n) + r"(?![\w-])", " ", line, flags=re.I)
    return line


def readme_file(files):
    names = sorted(f for f in files if f.lower().startswith("readme"))
    return names[0] if names else None


def claims(vocab, repo_dir, files, home_of=(), own_names=()):
    """One claim per term found, with the first matching line as evidence.

    Ecosystem names are often mentioned without being used (community links, citations),
    so for kind "ecosystem" the line must also contain a usage word from the settings.
    `own_names` (the tool's name, its repository name) are taken out of each line first, so a
    term is never found only in the tool's own name.
    """
    name = readme_file(files)
    if not name:
        return []
    own_names = sorted({n for n in own_names if n and n.strip()}, key=len, reverse=True)
    found = {}
    for line in clean(read_text(os.path.join(repo_dir, name))).splitlines():
        if not line.strip():
            continue
        text = without_names(line, own_names)
        for term, rx in vocab.readme.items():
            if term in found or term in home_of:
                continue
            if rx.search(text) and (vocab.kind(term) != "ecosystem" or vocab.usage_words.search(text)):
                found[term] = {"term": term, "role": "uses", "method": "readme", "weak": False,
                               "evidence": line.strip()[:220], "file": name}
    return list(found.values())
