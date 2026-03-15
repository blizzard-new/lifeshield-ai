from app.agents.base import AgentContext


class InvestigatorAgent:
    name = "agent3_investigator"

    def run(self, context: AgentContext) -> None:
        # TODO: integrate wallet/domain/identity investigation workflows.
        context.sources.append("agent://investigator-placeholder")

