"""Parse and lint the policy corpus in ``apps/api/policies``.

File format (one Markdown file per document)::

    ---
    document_id: POL-01
    title: ...
    owner_team: ...
    versions:
      - {version: 1, label: "2025.1", kind: ORIGINAL, effective_from: 2025-04-01,
         published_on: 2025-03-15, recorded_at: 2025-03-15T10:00:00Z, summary: "..."}
    ---

    ### POL-01-2.1 Standard return window
    <!-- clause: {reason: CHANGE_OF_MIND, params: {return_window_days: 30}} -->
    Clause text, up to the next heading.

Clause metadata keys (all optional): ``version`` (default 1), ``priority`` (default 50),
``region``, ``tier``, ``category``, ``reason`` (default ``ALL``), ``effective_from`` and
``effective_to`` (default: the version's), ``params``, ``supersedes``, ``conflicts_with``
(list of ``{clause, resolution, note}``) and ``references``.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.enums import (
    ALL,
    AccountTierCode,
    ConflictResolution,
    PolicyVersionKind,
    ProductCategory,
    RefundReason,
    RegionCode,
)

DEFAULT_POLICY_DIR = Path(__file__).resolve().parents[2] / "policies"
EXPECTED_DOCUMENT_COUNT = 10

CLAUSE_HEADING = re.compile(r"^### (POL-\d{2}-[A-Z0-9]+(?:\.\d+)*) (.+)$")
CLAUSE_META = re.compile(r"^<!-- clause: (\{.*\}) -->$")
FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)

ParamValue = int | str | bool


class CorpusError(ValueError):
    """The corpus cannot be parsed or breaks a lint rule."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ConflictDecl(_Strict):
    clause: str
    resolution: ConflictResolution
    note: str = Field(min_length=10)


class _VersionMeta(_Strict):
    version: int = Field(ge=1)
    label: str
    kind: PolicyVersionKind
    effective_from: date
    effective_to: date | None = None
    published_on: date
    recorded_at: datetime
    summary: str = Field(min_length=10)

    @field_validator("recorded_at")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("recorded_at needs a timezone (use Z for UTC)")
        return value.astimezone(UTC)


class _FrontMatter(_Strict):
    document_id: str = Field(pattern=r"^POL-\d{2}$")
    title: str
    owner_team: str
    versions: list[_VersionMeta] = Field(min_length=1)


class _ClauseMeta(_Strict):
    version: int = 1
    priority: int = Field(default=50, ge=0, le=100)
    region: str = ALL
    tier: str = ALL
    category: str = ALL
    reason: str = ALL
    effective_from: date | None = None
    effective_to: date | None = None
    params: dict[str, ParamValue] = Field(default_factory=dict)
    supersedes: list[str] = Field(default_factory=list)
    conflicts_with: list[ConflictDecl] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)

    @field_validator("region", "tier", "category", "reason", mode="before")
    @classmethod
    def _scope(cls, value: Any, info: Any) -> str:
        enums: dict[str, type[Any]] = {
            "region": RegionCode,
            "tier": AccountTierCode,
            "category": ProductCategory,
            "reason": RefundReason,
        }
        text = str(value)
        if text != ALL:
            enums[info.field_name](text)  # raises ValueError for unknown values
        return text


@dataclass(frozen=True)
class VersionSource:
    document_id: str
    number: int
    label: str
    kind: PolicyVersionKind
    effective_from: date
    effective_to: date | None
    published_on: date
    recorded_at: datetime
    summary: str


@dataclass(frozen=True)
class ClauseSource:
    clause_id: str
    document_id: str
    version: int
    section: str
    heading: str
    content: str
    effective_from: date
    effective_to: date | None
    recorded_at: datetime
    priority: int
    region: str
    tier: str
    category: str
    reason: str
    parameters: dict[str, ParamValue]
    supersedes: tuple[str, ...]
    conflicts_with: tuple[ConflictDecl, ...]
    references: tuple[str, ...]

    @property
    def content_sha256(self) -> str:
        return sha256_text(self.content)

    @property
    def specificity(self) -> int:
        """Number of scope dimensions the clause restricts (POL-10-2.4)."""
        return sum(v != ALL for v in (self.region, self.tier, self.category, self.reason))


@dataclass(frozen=True)
class DocumentSource:
    document_id: str
    title: str
    owner_team: str
    source_path: str
    versions: tuple[VersionSource, ...]
    clauses: tuple[ClauseSource, ...]

    def version_sha256(self, number: int) -> str:
        """Hash of one version's clauses in file order: detects any silent edit."""
        parts = [
            f"{c.clause_id}\n{c.heading}\n{c.content}" for c in self.clauses if c.version == number
        ]
        return sha256_text("\n\n".join(parts))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def parse_document(path: Path, *, root: Path | None = None) -> DocumentSource:
    raw = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    match = FRONT_MATTER.match(raw)
    if not match:
        raise CorpusError(f"{path.name}: missing YAML front matter")
    try:
        front = _FrontMatter.model_validate(yaml.safe_load(match.group(1)))
    except Exception as exc:
        raise CorpusError(f"{path.name}: invalid front matter: {exc}") from exc

    versions = tuple(
        VersionSource(
            document_id=front.document_id,
            number=v.version,
            label=v.label,
            kind=v.kind,
            effective_from=v.effective_from,
            effective_to=v.effective_to,
            published_on=v.published_on,
            recorded_at=v.recorded_at,
            summary=v.summary,
        )
        for v in front.versions
    )
    by_number = {v.number: v for v in versions}

    clauses: list[ClauseSource] = []
    lines = raw[match.end() :].split("\n")
    i = 0
    while i < len(lines):
        heading = CLAUSE_HEADING.match(lines[i])
        if not heading:
            if lines[i].startswith("### "):
                raise CorpusError(f"{path.name}: malformed clause heading: {lines[i]!r}")
            i += 1
            continue
        clause_id, title = heading.group(1), heading.group(2).strip()
        meta_line = lines[i + 1].strip() if i + 1 < len(lines) else ""
        meta_match = CLAUSE_META.match(meta_line)
        if not meta_match:
            raise CorpusError(f"{path.name}: {clause_id} has no clause metadata comment")
        try:
            meta = _ClauseMeta.model_validate(yaml.safe_load(meta_match.group(1)) or {})
        except Exception as exc:
            raise CorpusError(f"{path.name}: {clause_id} metadata invalid: {exc}") from exc
        body: list[str] = []
        i += 2
        while i < len(lines) and not lines[i].startswith("#"):
            body.append(lines[i])
            i += 1
        content = "\n".join(body).strip()
        if not content:
            raise CorpusError(f"{path.name}: {clause_id} has no text")
        version = by_number.get(meta.version)
        if version is None:
            raise CorpusError(f"{path.name}: {clause_id} names unknown version {meta.version}")
        clauses.append(
            ClauseSource(
                clause_id=clause_id,
                document_id=front.document_id,
                version=meta.version,
                section=clause_id.split("-", 2)[2],
                heading=title,
                content=content,
                effective_from=meta.effective_from or version.effective_from,
                effective_to=meta.effective_to
                if meta.effective_to is not None
                else version.effective_to,
                recorded_at=version.recorded_at,
                priority=meta.priority,
                region=str(meta.region),
                tier=str(meta.tier),
                category=str(meta.category),
                reason=str(meta.reason),
                parameters=dict(meta.params),
                supersedes=tuple(meta.supersedes),
                conflicts_with=tuple(meta.conflicts_with),
                references=tuple(meta.references),
            )
        )
    relative = path.relative_to(root) if root else Path(path.name)
    return DocumentSource(
        document_id=front.document_id,
        title=front.title,
        owner_team=front.owner_team,
        source_path=relative.as_posix(),
        versions=versions,
        clauses=tuple(clauses),
    )


def load_corpus(directory: Path = DEFAULT_POLICY_DIR) -> list[DocumentSource]:
    paths = sorted(directory.glob("POL-*.md"))
    if not paths:
        raise CorpusError(f"no policy documents found in {directory}")
    docs = [parse_document(p, root=directory.parent) for p in paths]
    errors = lint_corpus(docs)
    if errors:
        raise CorpusError("policy corpus failed lint:\n- " + "\n- ".join(errors))
    return docs


def _param_appears(key: str, value: ParamValue, content: str) -> bool:
    """A parameter value must be stated in the clause prose (prose and logic agree)."""
    if isinstance(value, bool):
        return True  # booleans are stated in words; not checkable mechanically
    flat = content.replace(",", "")
    if key.endswith("_amount"):
        try:
            amount = Decimal(str(value))
        except InvalidOperation:
            return False
        text = f"{amount:f}".removesuffix(".00")
        return re.search(rf"₹{re.escape(text)}(?![0-9])", flat) is not None
    if key.endswith("_bps"):
        percent = Decimal(int(value)) / 100
        text = f"{percent:f}"
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return re.search(rf"(?<![0-9.]){re.escape(text)}%", flat) is not None
    return re.search(rf"(?<![0-9.]){re.escape(str(value))}(?![0-9])", flat) is not None


def lint_corpus(docs: list[DocumentSource]) -> list[str]:
    errors: list[str] = []
    ids = [d.document_id for d in docs]
    expected = [f"POL-{n:02d}" for n in range(1, EXPECTED_DOCUMENT_COUNT + 1)]
    if sorted(ids) != expected:
        errors.append(f"expected documents {expected}, found {sorted(ids)}")

    clauses: dict[str, ClauseSource] = {}
    for doc in docs:
        if not Path(doc.source_path).name.startswith(doc.document_id):
            errors.append(f"{doc.source_path}: file name must start with {doc.document_id}")
        numbers = [v.number for v in doc.versions]
        if numbers != list(range(1, len(numbers) + 1)):
            errors.append(f"{doc.document_id}: versions must be numbered 1..n in order")
        if doc.versions and doc.versions[0].kind != PolicyVersionKind.ORIGINAL:
            errors.append(f"{doc.document_id}: version 1 must be ORIGINAL")
        for v in doc.versions:
            if v.effective_to is not None and v.effective_to <= v.effective_from:
                errors.append(f"{doc.document_id} v{v.number}: empty effective range")
            if not any(c.version == v.number for c in doc.clauses):
                errors.append(f"{doc.document_id} v{v.number}: version has no clauses")
        versions = {v.number: v for v in doc.versions}
        for c in doc.clauses:
            if c.clause_id in clauses:
                errors.append(f"duplicate clause id {c.clause_id}")
            clauses[c.clause_id] = c
            if not c.clause_id.startswith(doc.document_id + "-"):
                errors.append(f"{c.clause_id}: id does not match document {doc.document_id}")
            v = versions[c.version]
            if c.effective_from < v.effective_from or (
                v.effective_to is not None
                and (c.effective_to is None or c.effective_to > v.effective_to)
            ):
                errors.append(f"{c.clause_id}: effective range lies outside its version's")
            if c.effective_to is not None and c.effective_to <= c.effective_from:
                errors.append(f"{c.clause_id}: empty effective range")
            for key, value in c.parameters.items():
                if not _param_appears(key, value, c.content):
                    errors.append(f"{c.clause_id}: parameter {key}={value!r} not stated in text")

    for c in clauses.values():
        for target_id in (*c.supersedes, *c.references, *(d.clause for d in c.conflicts_with)):
            if target_id not in clauses:
                errors.append(f"{c.clause_id}: refers to unknown clause {target_id}")
        for target_id in c.supersedes:
            target = clauses.get(target_id)
            if target is None:
                continue
            if not (
                target.recorded_at < c.recorded_at and target.effective_from < c.effective_from
            ):
                errors.append(f"{c.clause_id}: may only supersede an older clause ({target_id})")
    return errors
