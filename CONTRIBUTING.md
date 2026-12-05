# Contributing to ORBIT

ORBIT is built by a small college team. The lead or co-lead assigns each task directly, so you do not need to browse or claim GitHub Issues.

## Setup

```bash
git clone https://github.com/HetalSavarde/ORBIT && cd ORBIT
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest -q && ruff check .
orbit --help
```

## Workflow

1. The lead or co-lead assigns you a task. Ask them if the goal or scope is unclear.
2. Create a feature branch from `main`: `git checkout -b feat/short-name`. Never commit directly to `main`.
3. Implement the task. Keep changes focused and commits small.
4. Run the checks: `ruff format .`, `ruff check .`, and `pytest -q`.
5. Open a pull request using the template. Describe what you changed and how you tested it.
6. The lead or co-lead reviews and merges the PR. Fix review comments on the same branch.

## Rules

- Keep changes aligned with the existing schemas and safety requirements.
- Changes to a contract (`schemas/`, REST endpoints, WebSocket messages, `orbit.yaml`) need lead approval and a decision file in `docs/decisions/`.
- Nothing may delete containers, volumes, or images, or edit a user's Compose file.
- Ask early. Small PRs are easier to review than large ones.

## Reference documents

You do not need to read everything before starting. Use these when your task needs them:

- `README.md` — project overview
- `docs/ORBIT_SRS.md` — requirements
- `docs/architecture/` — architecture notes
- `docs/decisions/` — decision records
- `docs/architecture/safety-model.md` — read before working on Docker or fault-injection code
