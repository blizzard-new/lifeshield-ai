from app.agents.base import Agent
from app.agents.fact_checker import FactCheckerAgent
from app.agents.investigator import InvestigatorAgent
from app.agents.memory import MemoryAgent
from app.agents.profiler import ProfilerAgent
from app.agents.sentinel import SentinelAgent
from app.models.schemas import RiskType


class AgentRouter:
    def __init__(self) -> None:
        self.sentinel = SentinelAgent()
        self.fact_checker = FactCheckerAgent()
        self.investigator = InvestigatorAgent()
        self.profiler = ProfilerAgent()
        self.memory = MemoryAgent()

    def pipeline_for(self, risk_type: RiskType) -> list[Agent]:
        mapping: dict[RiskType, list[Agent]] = {
            "fake_news": [self.sentinel, self.fact_checker],
            "scam": [self.sentinel, self.profiler],
            "phishing": [self.sentinel, self.profiler],
            "job": [self.sentinel, self.profiler],
            "investment": [self.sentinel, self.investigator, self.profiler],
            "social": [self.sentinel, self.profiler],
        }
        pipeline = list(mapping[risk_type])
        if self.memory.available:
            pipeline.append(self.memory)
        return pipeline
