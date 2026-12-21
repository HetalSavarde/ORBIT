# ORBIT

**A hands-on resilience lab for distributed systems.**

ORBIT lets developers and students observe how real failures spread through a multi-service system. It runs a target system in Docker, injects bounded and reversible faults, visualizes the cascade, and lets users apply a resilience fix and rerun the same experiment to measure the improvement.

> **Project status:** ORBIT is in early implementation. Reusable Docker and
> Toxiproxy fault-control services are present, but the experiment runner, UI,
> and end-to-end Docker validation are not yet available. Other features and
> commands described here represent the agreed v0.1 direction.

## Why ORBIT?

Distributed-system failures are rarely isolated. A slow database can exhaust API workers, retries can multiply load, and a cache outage can send a flood of requests to the database. ORBIT provides a local environment to explore these behaviours safely before they happen in a real outage.

Guided experiments follow:

**Predict → Break → Observe → Understand → Fix**

## v0.1 MVP scope

The first release is local-first and is planned to include:

- A built-in, four-container sample system.
- Six reversible fault types: service crash, network latency, dropped connections, traffic spike, CPU limit, and memory limit.
- A live service graph, metrics charts, and failure timeline.
- An experiment runner with saved runs, replay, JSON export, and before/after comparison.
- Five guided scenarios.
- Bring Your Own (BYO) mode for a user's Docker Compose project, described through `orbit.yaml`.
- A host-side CLI that starts ORBIT and serves the local web interface.
- One-command installation and a separate command to start the lab.

### Guided scenarios

| Scenario | Failure being explored | Resilience fix to test |
|---|---|---|
| Slow Database | Database latency increases until API latency rises and the connection pool fills | Timeout and connection-pool limits |
| Database Crash | PostgreSQL becomes unavailable | Circuit breaker and fallback |
| Cache Failure | Redis becomes unavailable and traffic falls back to the database | Redis fail-open and stampede lock |
| Traffic Spike | Incoming load exceeds service capacity | Load shedding |
| Retry Storm | Latency and retries amplify downstream load | Retry cap, backoff, and jitter |

## Architecture at a glance

ORBIT is a **control plane** that operates on a separate **target system**. The browser UI communicates with the ORBIT server. The experiment runner coordinates load generation, fault injection, metrics collection, and persistence.

The built-in sample target contains four containers:

1. API
2. PostgreSQL
3. Redis (cache only)
4. Toxiproxy

In BYO mode, the user's Compose stack is the target. Both modes use the same target-description contract, `orbit.yaml`.

See [Architecture overview](docs/architecture/overview.md) for the component model and data flow.

## Technology direction

| Area | Selected technology |
|---|---|
| Web UI | Vite + React (JavaScript) |
| Service graph | React Flow |
| Charts | Recharts |
| Control API and sample API | FastAPI |
| Sample database | PostgreSQL |
| Sample cache | Redis (cache only) |
| ORBIT experiment storage | SQLite with SQLAlchemy |
| Sample network fault injection | Toxiproxy |
| BYO network fault injection | `netem` sidecar |
| Container control and metrics | Docker SDK for Python |
| Load generation | Python asyncio + httpx |
| Live updates | WebSocket |
| CLI | Python CLI (Typer or Click; final choice pending) |
| Configuration | YAML + JSON Schema |
| Testing and quality | pytest, GitHub Actions, Ruff, Prettier |
| Documentation | MkDocs Material |

Redis is not a message broker in the MVP. Celery/RQ and a background worker are not part of the initial scope. Experiment results are stored in SQLite, not the sample PostgreSQL database.

## Experiment lifecycle

A standard experiment moves through:

`IDLE → PREPARE → BASELINE → FAULT → RECOVERY → DONE`

If an error occurs, the run moves to `FAILED`, but cleanup still runs. ORBIT snapshots the target before fault injection, applies one bounded fault, observes recovery, restores the original state, and saves the run's events and metrics.

Metrics are sampled once per second and include:

- p50 and p95 latency
- Error rate
- CPU and memory usage
- Availability

Degradation is measured relative to the run's own baseline. The current specification marks a service as degraded when p95 latency exceeds 3× baseline, error rate exceeds 5%, or the service is down.

## Safety is a core requirement

ORBIT is designed to make experiments reversible and bounded:

- It never deletes a user's containers, volumes, or images, and never edits their Compose file.
- It snapshots original container state before injecting a fault.
- Every fault has a timer and a hard maximum duration.
- Only services declared in `orbit.yaml` may be faulted.
- Only one fault runs at a time in the MVP.
- ORBIT restores state during normal completion, errors, shutdown, and reset.
- ORBIT-managed resources are labelled for recovery and cleanup.
- Docker control is restricted to an explicit target allowlist and refuses
  remote Docker hosts; Toxiproxy management must also use a local endpoint and
  explicit proxy allowlist.
- Dry-run mode reports planned actions without applying them.
- Users are warned before stopping a database and should use development/test data only.

Read the [Safety model](docs/architecture/safety-model.md) before working on fault injection or Docker control.

## Repository documentation

- [Architecture overview](docs/architecture/overview.md)
- [Experiment lifecycle](docs/architecture/experiment-lifecycle.md)
- [Safety model](docs/architecture/safety-model.md)
- [Interface contracts](docs/architecture/interface-contracts.md)
- [Fault-control services](docs/architecture/fault-control.md)
- [MVP boundaries](docs/architecture/mvp-scope.md)

## Development status

The repository includes early core logic and reusable, allowlist-bound Docker
and Toxiproxy fault-control services. The experiment runner, durable snapshot
recovery, API, and UI are not yet integrated; follow the documented contracts
and safety requirements when implementing them.

## Out of scope for v0.1

- Background-job queue and worker scenarios (Celery or RQ).
- Hosted live sandbox and hosting of BYO targets.
- Multiple simultaneous faults.
- Chaos mode before the five guided scenarios are complete.
- Standalone executable builds.
- User accounts, authentication, and multi-user features.

BYO targets will not be hosted. Running arbitrary Compose projects on shared infrastructure would create an unacceptable remote-code-execution risk.

## Contributing

Start with [CONTRIBUTING.md](CONTRIBUTING.md).

Contributions are welcome in scenarios, UI, tests, documentation, and example stacks. Please keep changes aligned with the architecture contracts and safety requirements. Changes to `orbit.yaml`, scenario YAML, WebSocket messages, or REST endpoints require lead approval and an entry in the decision log.

See [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) for team expectations and [LICENSE](LICENSE) for the project licence.

## License

MIT. See [LICENSE](LICENSE).
