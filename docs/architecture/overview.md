# ORBIT Architecture Overview

## 1. Architectural goal

ORBIT is a local control layer that injects faults into a separate target system and measures the result. A target is described by `orbit.yaml`; the built-in sample system is the first target, and a user's own Docker Compose project can be loaded through the same target abstraction.

This keeps the experiment engine independent of the particular application being tested.

## 2. High-level system boundary

```mermaid
flowchart TB
    U[User] --> UI[Browser UI<br/>Vite + React]
    UI <-->|REST + WebSocket| API[ORBIT Control API<br/>FastAPI]
    API --> RUN[Experiment Runner]
    RUN --> FI[Fault Injectors]
    RUN --> LOAD[Load Generator]
    RUN --> MET[Metrics Collector]
    RUN --> DB[(SQLite<br/>Runs, events, metrics, snapshots)]

    LOAD --> TARGET[Target System]
    FI --> TARGET
    TARGET --> MET

    subgraph Sample Target
      SAPI[Sample API]
      PG[(PostgreSQL)]
      REDIS[(Redis cache)]
      TP[Toxiproxy]
      SAPI --> TP
      TP --> PG
      SAPI --> REDIS
    end
    TARGET --- SAPI
```

The diagram is conceptual. Exact container networking and dependency edges are defined by the target configuration.

## 3. Control-plane components

| Component | Responsibility |
|---|---|
| Browser UI | Scenario picker, fault controls, live graph, charts, timeline, run comparison, and replay |
| Experiment runner | Executes the experiment state machine, applies runtime toggles, and saves runs |
| Fault injectors | Apply reversible crash, latency, dropped-connection, CPU, and memory disturbances |
| Load generator | Sends steady or spike traffic to the target entrypoint |
| Metrics collector | Collects one sample per service per second from Docker stats, probes, and the sample API `/metrics` |
| SQLite store | Persists runs, events, metrics, and pre-experiment snapshots |
| Target system | The sample API/PostgreSQL/Redis/Toxiproxy stack or a user's BYO stack |

## 4. Sample target

The built-in target is four containers:

- **API:** exposes order endpoints, `/health`, `/metrics`, and runtime configuration toggles.
- **PostgreSQL:** sample system's relational database.
- **Redis:** cache only; it is deliberately not used as a message broker.
- **Toxiproxy:** provides network fault injection for the sample system.
- **Fault-control services:** reusable local Docker and Toxiproxy controls are
  implemented in `src/orbit/`; runner integration and durable recovery remain
  future work. See [Fault-control services](fault-control.md).

The sample API uses synchronous endpoints, a capped thread pool, and a fixed connection pool. This makes worker and connection-pool exhaustion visible during the experiments.

## 5. BYO target

A user describes their Compose project through `orbit.yaml`, including the services, dependency edges, entrypoint, and load profile. ORBIT validates the file and may only fault services listed in it.

For BYO network faults, the architecture uses a `netem` sidecar rather than host-level network tooling. The user's application and Compose file should not need to be edited.

BYO is local-only. It is not a hosted feature.

## 6. Technology choices

- Vite + plain React (JavaScript) for the UI.
- React Flow for the service graph and Recharts for charts.
- FastAPI for the control API and sample API.
- PostgreSQL and Redis for the sample target; Redis is cache-only.
- SQLite with SQLAlchemy for ORBIT's local experiment records.
- Toxiproxy for sample network faults and a `netem` sidecar for BYO network faults.
- Docker SDK for Python for container control and stats.
- Python asyncio + httpx for load generation.
- WebSocket for one-second live metric updates and replay streaming.
- YAML + JSON Schema for target and scenario configuration.
- pytest, GitHub Actions, Ruff, Prettier, and MkDocs Material for quality and documentation.

The CLI library is not finalized: Typer or Click remains open.

## 7. Persistence boundary

The sample PostgreSQL database belongs to the target application. ORBIT's own experiment history is stored separately in SQLite: runs, events, metrics, and pre-experiment snapshots.

This separation prevents the target's database failure from also destroying the experiment record.

## 8. Local operating model

ORBIT is installed as a host-side command-line tool. The CLI starts the local server and opens or serves the browser UI. The control server binds to `127.0.0.1` only and refuses remote Docker hosts because Docker access is highly privileged.

## 9. Related contracts

The following contracts are frozen before feature implementation and require lead approval to change:

- `orbit.yaml` target description
- Scenario YAML schema
- WebSocket message schema
- REST API endpoints

See [Interface contracts](interface-contracts.md).
