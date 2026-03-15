from app.agents.base import AgentContext


class FactCheckerAgent:
    name = "agent2_fact_checker"

    def run(self, context: AgentContext) -> None:
        # TODO: integrate external fact-check APIs and source reputation scoring.
        context.sources.append("agent://fact-checker-placeholder")

