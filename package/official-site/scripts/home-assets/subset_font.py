"""Regenerate the display font subset used by the home, download and CLI pages.

The pages render headings with a subset of Noto Serif SC (SIL Open Font License 1.1).
Run this after changing any copy under `.vitepress/theme/components/night/`, otherwise new
characters fall back to the visitor's system serif.

Usage:
    pip install fonttools brotli
    python scripts/home-assets/subset_font.py --font /path/to/NotoSerifSC-VF.ttf

The variable font can be downloaded from https://github.com/notofonts/noto-cjk (Serif, Variable OTF/TTF).
"""
from __future__ import annotations

import argparse
import glob
import os

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
SOURCES = [
    os.path.join(ROOT, '.vitepress', 'theme', 'components', 'night', '*.vue'),
]
EXTRA = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz，。、；：？！「」『』“”‘’（）—…·《》 .,:;!?-()/\'"→¥%'
OUTPUT = os.path.join(ROOT, 'public', 'home', 'fonts', 'ts-display.woff2')


def collect_text() -> str:
    text = ''
    for pattern in SOURCES:
        for path in glob.glob(pattern):
            with open(path, encoding='utf8') as fh:
                text += fh.read()
    chars = {c for c in text if ord(c) > 0x2E80} | set(EXTRA)
    return ''.join(sorted(chars))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--font', required=True, help='Path to NotoSerifSC-VF.ttf')
    parser.add_argument('--weight', type=int, default=700, help='Static weight to instantiate (default 700)')
    args = parser.parse_args()

    text = collect_text()
    font = TTFont(args.font, lazy=False)
    options = subset.Options()
    options.layout_features = ['*']
    subsetter = subset.Subsetter(options)
    subsetter.populate(text=text)
    subsetter.subset(font)
    font = instancer.instantiateVariableFont(font, {'wght': args.weight})
    font.flavor = 'woff2'
    os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
    font.save(OUTPUT)
    print(f'{len(text)} glyphs -> {OUTPUT} ({os.path.getsize(OUTPUT) // 1024} KB)')


if __name__ == '__main__':
    main()
