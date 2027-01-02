"""Colors shell commands on the documentation site. MkDocs loads this file (see mkdocs.yml).

The usual ``bash`` highlighting only knows the shell's own words, so a line such as
``pip install play-kit-2d`` would have no colors at all. This also marks the program that a
line runs, and its options.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from pygments.lexer import RegexLexer
from pygments.lexers.shell import BashLexer
from pygments.token import Comment, Name, Operator, Text


def _with_commands(lexer: BashLexer, text: str, *args: Any) -> Iterator[tuple[int, Any, str]]:
    starts = True  # the next word is the program to run
    for index, kind, value in RegexLexer.get_tokens_unprocessed(lexer, text, *args):
        if not value.strip() or kind in Comment:
            starts = starts or "\n" in value
        elif kind in Operator:
            starts = value in {"&&", "||", "|", ";"}
        else:
            if kind is Text and starts:
                kind = Name.Function
            elif kind is Text and value.startswith("-"):
                kind = Name.Tag
            starts = False
        yield index, kind, value


BashLexer.get_tokens_unprocessed = _with_commands
