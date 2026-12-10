"""Specialist agents. Each reads only the raw pieces matching its role."""

from vericlaim.agents.audio import AudioAgent
from vericlaim.agents.base import Agent, AgentResult, AgentStatus
from vericlaim.agents.document import DocumentAgent
from vericlaim.agents.form import FormAgent
from vericlaim.agents.image import ImageAgent
from vericlaim.agents.policy import PolicyAgent

__all__ = [
    "AudioAgent",
    "Agent",
    "AgentResult",
    "AgentStatus",
    "DocumentAgent",
    "FormAgent",
    "ImageAgent",
    "PolicyAgent",
]
