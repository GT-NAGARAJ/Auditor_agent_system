"""Data models for audit controls, findings, and evidence."""

from enum import Enum
from pydantic import BaseModel, Field


class FindingStatus(str, Enum):
    NOT_ASSESSED = "not_assessed"
    CONFORMITY = "conformity"
    OBSERVATION = "observation"
    NON_CONFORMITY = "non_conformity"


class Control(BaseModel):
    id: str
    title: str
    description: str
    theme: str = ""


class ControlFinding(BaseModel):
    control_id: str
    control_title: str
    status: FindingStatus = FindingStatus.NOT_ASSESSED
    finding_summary: str = ""
    evasion_detected: bool = False
    evidence_gaps: list[str] = Field(default_factory=list)
