from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import get_settings
from app.services.agent_router import AgentRouter


def main() -> None:
    settings = get_settings()
    router = AgentRouter()

    enabled_names = {agent.name for agent in router.registry.list_enabled(settings)}
    print("Registered agents:")
    for agent in router.registry.list_all():
        flag_name = agent.feature_flag or "-"
        status = "enabled" if agent.name in enabled_names else "disabled"
        print(f"- order={agent.order:03d} name={agent.name:16s} flag={flag_name:34s} status={status}")


if __name__ == "__main__":
    main()
