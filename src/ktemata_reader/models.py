"""Shared data contracts for the library, backend, and user interface."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Link:
    """An internal article link displayed by the reader."""

    label: str
    target: str


@dataclass(frozen=True, slots=True)
class Article:
    """Text and navigation links extracted from one ZIM entry."""

    title: str
    path: str
    text: str
    links: tuple[Link, ...] = ()


@dataclass(frozen=True, slots=True)
class Book:
    """A ZIM file available in the library."""

    path: Path
    title: str
    author: str = ""

    @property
    def display_title(self) -> str:
        return f"{self.title}, {self.author}" if self.author else self.title
