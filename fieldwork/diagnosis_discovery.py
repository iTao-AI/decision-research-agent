"""Business discovery artifacts and their project-local revision contract."""

import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator

from fieldwork.service import FieldworkError
from fieldwork.store import json_text


DISCOVERY_SCHEMA = """
CREATE TABLE IF NOT EXISTS diagnosis_intake (
    key TEXT PRIMARY KEY, fingerprint TEXT NOT NULL,
    project TEXT NOT NULL REFERENCES diagnosis_project(id)
);
CREATE TABLE IF NOT EXISTS diagnosis_discovery_run (
    id TEXT PRIMARY KEY, project TEXT NOT NULL REFERENCES diagnosis_project(id),
    key TEXT NOT NULL, question TEXT NOT NULL, destination TEXT NOT NULL,
    basis TEXT NOT NULL, status TEXT NOT NULL, error TEXT, proposal TEXT,
    UNIQUE(project, key)
);
CREATE UNIQUE INDEX IF NOT EXISTS diagnosis_single_active_discovery
    ON diagnosis_discovery_run(project) WHERE status = 'running';
CREATE TABLE IF NOT EXISTS diagnosis_discovery_revision (
    project TEXT NOT NULL REFERENCES diagnosis_project(id),
    revision INTEGER NOT NULL, payload TEXT NOT NULL,
    PRIMARY KEY(project, revision)
);
"""

MAX_BUNDLE_BYTES = 128 * 1024
MAX_INITIAL_MATERIALS = 6
DEFAULT_QUESTION = "理解当前业务实际怎么运作、关键未知和可检验的假设，并为下一次访谈准备问题。"

_Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
_Paragraph = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=900)]
_Id = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")]
_Locator = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,179}$")]
_Status = Literal["verified", "bottleneck", "fog", "hypothesis", "compliance_locked"]


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class EvidenceLocator(_Record):
    material_id: _Locator
    anchor: _Locator


_Citations = Annotated[list[EvidenceLocator], Field(max_length=8)]
_Targets = Annotated[list[_Id], Field(max_length=32)]


class _Observation(_Record):
    status: _Status = "hypothesis"
    citations: _Citations = Field(default_factory=list)

    @model_validator(mode="after")
    def require_grounding(self):
        if self.status in {"verified", "bottleneck", "compliance_locked"} and not self.citations:
            raise ValueError("Evidence-backed observations must cite a source locator.")
        return self


class Entity(_Observation):
    id: _Id
    kind: Literal["system", "role", "rule", "metric"]
    name: _Label
    summary: _Paragraph


class ProcessNode(_Observation):
    id: _Id
    order: int = Field(ge=1, le=999)
    title: _Label
    owner: _Label | None = None
    system_ids: _Targets = Field(default_factory=list)
    metric_summary: _Paragraph | None = None
    unknowns: list[_Paragraph] = Field(default_factory=list, max_length=8)


class ProcessEdge(_Observation):
    from_node_id: _Id
    to_node_id: _Id
    label: _Label
    friction_note: _Paragraph | None = None


class BusinessHypothesis(_Record):
    id: _Id
    statement: _Paragraph
    disconfirming_check: _Paragraph
    target_node_ids: _Targets = Field(default_factory=list)
    citations: _Citations = Field(default_factory=list)


class WorldModel(_Record):
    suggested_title: _Label
    summary: _Paragraph
    entities: list[Entity] = Field(max_length=48)
    nodes: list[ProcessNode] = Field(max_length=32)
    edges: list[ProcessEdge] = Field(max_length=64)
    hypotheses: list[BusinessHypothesis] = Field(max_length=12)


class InterviewQuestion(_Record):
    id: _Id
    text: _Paragraph
    why_it_matters: _Paragraph
    citations: _Citations = Field(default_factory=list)


class InterviewGroup(_Record):
    id: _Id
    stakeholder_role: _Label
    target_node_ids: _Targets = Field(default_factory=list)
    questions: list[InterviewQuestion] = Field(min_length=1, max_length=10)
    completed: bool = False
    linked_transcript_material_id: _Locator | None = None


class InterviewKit(_Record):
    groups: list[InterviewGroup] = Field(max_length=12)


def _ids(items):
    identities = {item.id for item in items}
    if len(identities) != len(items):
        raise ValueError("Each ID in this collection must be unique.")
    return identities


class BusinessDiscovery(_Record):
    """Evidence-linked workflow, falsifiable hypotheses, and interview questions for human review."""

    world_model: WorldModel
    interview_kit: InterviewKit

    @model_validator(mode="after")
    def verify_links(self):
        world = self.world_model
        groups = self.interview_kit.groups
        node_ids = _ids(world.nodes)
        _ids(world.entities)
        systems = {item.id for item in world.entities if item.kind == "system"}
        _ids(world.hypotheses)
        _ids(groups)
        _ids([question for group in groups for question in group.questions])
        if any(not set(node.system_ids) <= systems for node in world.nodes):
            raise ValueError("Every system ID must refer to a declared system.")
        if any({edge.from_node_id, edge.to_node_id} - node_ids for edge in world.edges):
            raise ValueError("Both endpoints of an edge must refer to declared nodes.")
        if any(not set(item.target_node_ids) <= node_ids for item in [*world.hypotheses, *groups]):
            raise ValueError("Hypothesis and interview targets must refer to declared nodes.")
        if len(self.locators()) > 64:
            raise ValueError("Use at most 64 distinct source locators.")
        return self

    def locators(self):
        world = self.world_model
        questions = [question for group in self.interview_kit.groups for question in group.questions]
        return {(ref.material_id, ref.anchor)
                for item in [*world.entities, *world.nodes, *world.edges, *world.hypotheses, *questions]
                for ref in item.citations}


def parse_bundle(value) -> BusinessDiscovery:
    try:
        bundle = BusinessDiscovery.model_validate(value)
        if len(json_text(bundle.model_dump(mode="json")).encode()) > MAX_BUNDLE_BYTES:
            raise ValueError("size")
        return bundle
    except (ValidationError, ValueError):
        raise FieldworkError(
            "invalid_discovery_bundle", "请核对业务脉络、访谈、引用、关联编号和产物大小。", 422,
        ) from None


class DiscoveryConflict(FieldworkError):
    def __init__(self, latest_revision, *, code="discovery_conflict",
                 message="业务脉络或访谈已有更新。请保留编辑并核对最新修订。"):
        super().__init__(code, message, 409)
        self.latest_revision = latest_revision


def revision_number(value):
    if type(value) is not int or not 0 <= value < 2**53:
        raise FieldworkError("invalid_discovery_revision", "请提供有效的业务产物修订号。", 422)
    return value


def read_revision(db, project, revision=None):
    if revision is None:
        row = db.execute("""
            SELECT revision,payload FROM diagnosis_discovery_revision WHERE project=?
            ORDER BY revision DESC LIMIT 1
            """, (project,)).fetchone()
        if row is None:
            return None
    else:
        row = db.execute("""
            SELECT revision,payload FROM diagnosis_discovery_revision WHERE project=? AND revision=?
            """, (project, revision_number(revision))).fetchone()
        if row is None:
            raise FieldworkError("discovery_revision_not_found", "找不到这个项目的该份业务产物修订。", 404)
    return {"revision": row["revision"], **json.loads(row["payload"])}


def check_revision(snapshot, revision):
    current = snapshot["revision"] if snapshot is not None else 0
    if current != revision:
        raise DiscoveryConflict(current)


def world_diff(previous, current):
    before = {node["id"]: node for node in (previous or {}).get("nodes", [])}
    after = {node["id"]: node for node in current["nodes"]}
    return {
        "added_node_ids": [identity for identity in after if identity not in before],
        "removed_node_ids": [identity for identity in before if identity not in after],
        "status_changes": [
            {"node_id": identity, "from": before[identity]["status"], "to": node["status"]}
            for identity, node in after.items() if identity in before and before[identity]["status"] != node["status"]
        ],
    }
