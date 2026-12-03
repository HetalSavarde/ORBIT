# MVP Scope and Delivery Boundaries

## 1. v0.1 objective

Deliver a local-first resilience lab that can run a built-in sample target and a user's local Docker Compose target, inject controlled faults, visualize the resulting cascade, and compare a run before and after a resilience fix.

## 2. Included in v0.1

- Built-in sample system with API, PostgreSQL, Redis cache, and Toxiproxy.
- Six fault types: service crash, network latency, dropped connections, traffic spike, CPU limit, and memory limit.
- Live React Flow service graph.
- Recharts metrics views and failure timeline.
- Experiment runner with baseline, fault, recovery, saved runs, replay, JSON export, and comparison.
- Five guided YAML scenarios.
- BYO Compose mode described through `orbit.yaml`.
- Local CLI and local web UI.
- One-second metric stream.
- Safety snapshot, restore, cleanup, and reset behaviour.

## 3. Explicitly excluded from v0.1

- Background-job queue and worker scenarios (Celery or RQ).
- Hosted live sandbox.
- Hosting BYO targets.
- Multiple simultaneous faults.
- Chaos mode before the five guided scenarios are complete.
- Standalone executable builds.
- User accounts, authentication, and multi-user features.

## 4. Release tiers

| Tier | User experience | Timing |
|---|---|---|
| Local-first | Run ORBIT on the user's own machine, including BYO | MVP |
| Hosted replay | Explore pre-recorded real runs without installing ORBIT | After MVP |
| Hosted live sandbox | Break the sample system in an isolated browser session | Only if demand is proven |

BYO is never hosted. Running arbitrary Compose files on shared servers would effectively expose a remote-code-execution service.

## 5. Risks and validation

| Risk | Planned mitigation / validation |
|---|---|
| BYO is the hardest feature | Build it after the sample system is stable; validate at least two external stacks |
| A fault remains applied after a crash | Snapshot before injection, label managed resources, reconcile on startup |
| Windows and macOS differ from Linux | Run platform spikes, keep LF line endings, and use a smoke test |
| Sample system does not cascade realistically | Manually verify failure propagation before building ORBIT around it |
| Scope creep | Move anything outside the specification to a post-MVP backlog |

## 6. Implementation sequencing

1. Validate the sample target and its failure cascades.
2. Freeze and test `orbit.yaml`, scenario YAML, WebSocket, and REST contracts.
3. Implement the experiment runner and safety/cleanup path.
4. Implement sample-target fault injectors and metrics.
5. Build the UI and live/replay stream.
6. Add BYO after the sample system is stable.
7. Complete cross-platform and external-stack validation.

This sequence reflects the architecture's dependency order; it is not a claim that these implementation stages are already complete.
