"""The colour themes live in app/static/css/app.css; these tests read it as it ships.

A theme is a block of CSS variables on any element with a data-theme attribute. A theme that
forgets a variable would silently show the colour of whatever it inherits, and a pretty palette
can still be unreadable, so the blocks are checked for completeness and for WCAG contrast.
"""

import re

import pytest

from app.main import STATIC_DIR

CSS = (STATIC_DIR / "css" / "app.css").read_text(encoding="utf-8")
BLOCK_RE = re.compile(
    r"(?:^|\n)(?::root,\n)?\[data-theme='(?P<id>[\w-]+)'\] \{(?P<body>.*?)\n\}", re.DOTALL
)
TOKEN_RE = re.compile(r"^\s*(--[\w-]+):\s*([^;]+);", re.MULTILINE)
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

COLOUR_TOKENS = {
    "--bg", "--surface", "--surface-2", "--text", "--muted", "--accent", "--chord", "--section",
    "--danger", "--margin", "--column", "--column-edge", "--on-accent", "--on-chord", "--border",
    "--border-strong", "--shadow",
}  # fmt: skip


def parse_themes() -> dict[str, dict[str, str]]:
    themes: dict[str, dict[str, str]] = {}
    for block in BLOCK_RE.finditer(CSS):
        body = re.sub(r"/\*.*?\*/", "", block["body"], flags=re.DOTALL)
        themes[block["id"]] = {name: value.strip() for name, value in TOKEN_RE.findall(body)}
    return themes


THEMES = parse_themes()


def luminance(colour: str) -> float:
    channels = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(a: str, b: str) -> float:
    lighter, darker = sorted((luminance(a), luminance(b)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


# (what, foreground, background, the least ratio)
READABILITY = [
    ("text on the column", "--text", "--column", 7.0),
    ("chords on the column", "--chord", "--column", 4.5),
    ("section names on the column", "--section", "--column", 4.5),
    ("muted text on the column", "--muted", "--column", 4.5),
    ("text on the page", "--text", "--bg", 7.0),
    ("muted text on the page", "--muted", "--bg", 4.5),
    ("text on a card", "--text", "--surface", 7.0),
    ("muted text on a card", "--muted", "--surface", 4.5),
    ("errors on the page", "--danger", "--bg", 4.5),
    ("button label on the accent", "--on-accent", "--accent", 4.5),
    ("banner label on the chord colour", "--on-chord", "--chord", 4.5),
    ("text on the margin", "--text", "--margin", 4.5),
    ("muted text on the margin", "--muted", "--margin", 3.0),
    ("accent on the column", "--accent", "--column", 3.0),
    ("accent on the margin", "--accent", "--margin", 3.0),
    # the column has to stand out from the margin, or a tap area is not visible
    ("column against the margin", "--column", "--margin", 1.1),
]


def test_the_expected_themes_exist() -> None:
    assert set(THEMES) == {"night", "graphite", "forest", "paper", "contrast"}


@pytest.mark.parametrize("theme", sorted(THEMES))
def test_every_theme_sets_every_colour(theme: str) -> None:
    assert set(THEMES[theme]) >= COLOUR_TOKENS, COLOUR_TOKENS - set(THEMES[theme])
    for token in COLOUR_TOKENS - {"--shadow"}:
        assert HEX_RE.match(THEMES[theme][token]), (theme, token, THEMES[theme][token])


@pytest.mark.parametrize("theme", sorted(THEMES))
def test_every_theme_is_readable(theme: str) -> None:
    failures = [
        f"{what}: {contrast(THEMES[theme][fg], THEMES[theme][bg]):.2f} < {least}"
        for what, fg, bg, least in READABILITY
        if contrast(THEMES[theme][fg], THEMES[theme][bg]) < least
    ]
    assert not failures, f"{theme}: " + "; ".join(failures)


def test_the_light_theme_tells_the_browser_so() -> None:
    schemes = {
        m["id"]: re.search(r"color-scheme:\s*(\w+)", m["body"]) for m in BLOCK_RE.finditer(CSS)
    }
    assert {theme: (found[1] if found else None) for theme, found in schemes.items()} == {
        "night": "dark",
        "graphite": "dark",
        "forest": "dark",
        "paper": "light",
        "contrast": "dark",
    }


def test_no_colour_is_hard_coded_outside_the_themes() -> None:
    outside = BLOCK_RE.sub("", CSS)
    outside = re.sub(r"/\*.*?\*/", "", outside, flags=re.DOTALL)
    literals = re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", outside)
    assert not literals, f"use a theme variable instead of: {literals}"


def test_theme_script_and_css_agree_on_the_names() -> None:
    script = (STATIC_DIR / "js" / "theme.js").read_text(encoding="utf-8")
    ids = set(re.findall(r"\{ id: '([\w-]+)'", script))
    assert ids == set(THEMES)
    assert "var DEFAULT = 'night'" in script
    assert "var AUTO = 'auto'" in script


def test_the_theme_script_runs_before_the_page_is_painted() -> None:
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    tag = re.search(r'<script src="/js/theme.js"([^>]*)></script>', html)
    assert tag is not None
    # a classic, blocking script: neither a module nor deferred, or the page would flash
    assert not re.search(r"module|defer|async", tag[1])
    assert tag.start() < html.index('<link rel="stylesheet"')
