"""Allow ``python -m llm_cost_tracker <subcommand>``."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
