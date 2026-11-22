"""Versioned prompt files (FR-AGENT-002): prompts/<name>/v<N>.md, with a SHA-256 kept in prompt_registry.

A published version is immutable. If the file for a registered version changes, sync() refuses to start,
so a prompt can only change by adding v<N+1>.md.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import text

_VERSION = re.compile(r"^v(\d+)\.md$")


@dataclass(frozen=True)
class Prompt:
    name: str
    version: int
    sha256: str
    text: str

    def ref(self) -> dict:
        return {"name": self.name, "version": self.version, "sha256": self.sha256}


def wrap_data(content: str) -> str:
    """Mark untrusted text (job descriptions, resumes, form labels) as data. The closing tag cannot be forged."""
    return "<data>" + re.sub(r"(?i)</?\s*data\s*>", "", content) + "</data>"


class PromptRegistry:
    def __init__(self, directory: str | Path) -> None:
        self.prompts: dict[str, dict[int, Prompt]] = {}
        for path in sorted(Path(directory).glob("*/v*.md")):
            match = _VERSION.match(path.name)
            if not match:
                continue
            raw = path.read_bytes().replace(b"\r\n", b"\n")
            prompt = Prompt(path.parent.name, int(match.group(1)), hashlib.sha256(raw).hexdigest(), raw.decode("utf-8"))
            self.prompts.setdefault(prompt.name, {})[prompt.version] = prompt

    def get(self, name: str, version: int | None = None) -> Prompt:
        versions = self.prompts.get(name)
        if not versions:
            raise KeyError(f"no prompt named {name}")
        return versions[version if version is not None else max(versions)]

    def all(self) -> list[Prompt]:
        return [p for versions in self.prompts.values() for p in versions.values()]

    async def sync(self, conn) -> None:
        """Register new versions; fail if a registered version's text changed."""
        for prompt in self.all():
            row = (await conn.execute(text("SELECT sha256 FROM prompt_registry WHERE name = :n AND version = :v"),
                                      {"n": prompt.name, "v": prompt.version})).first()
            if row is None:
                await conn.execute(text("INSERT INTO prompt_registry (name, version, sha256) VALUES (:n, :v, :s) "
                                        "ON CONFLICT DO NOTHING"),
                                   {"n": prompt.name, "v": prompt.version, "s": prompt.sha256})
            elif row.sha256 != prompt.sha256:
                raise RuntimeError(f"prompt {prompt.name} v{prompt.version} changed after it was registered; "
                                   f"add v{prompt.version + 1}.md instead")
