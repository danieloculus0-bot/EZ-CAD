# Mandatory confidentiality preflight

**STOP before proceeding with any task.** Read the [authoritative private confidentiality policy](https://github.com/danieloculus0-bot/Proprietary-and-Confidential/blob/main/CONFIDENTIALITY_POLICY.md) using authenticated access and verify its repository is private. This requirement applies to every human-directed or automated agent task, regardless of scope.

Before every write, commit, push, PR, issue, release, deployment or upload, verify the actual inputs, changes and destination comply with the policy. Use only generic fictional company names and synthetic data in this public repository. Never copy the private identifier list or restricted content here, including in logs, screenshots, archives, metadata or history. Restricted materials belong only in the designated private repository with owner authorization. If access, privacy, authorization or compliance cannot be verified, stop the affected write/publication and ask the owner; read-only review may continue without disclosure. Do not bypass this gate.


# Mandatory: Routing & Planning Doctrine (owner-established founding requirement)

**Before modifying manufacturing planning, routing, process or tooling selection, work-instruction or traveler generation, quoting from routings, or equipment availability**, read the [Routing & Planning Doctrine](https://github.com/danieloculus0-bot/Axiom_Beta/blob/main/docs/ROUTING_PLANNING_DOCTRINE.md). Agents with authorized access also read the canonical private Bible in `Proprietary-and-Confidential/routing-planning-bible/` (never copy anything from it into a public repository).

- An operation list is not a routing. Generated instructions are imperative and shop-ready: specific machine and tools, feature quantities with upper/lower limits, drawing number/revision/sheet/view (never invented), setup, sequence dependencies, edge preparation, inspection method, gages and acceptance criteria, separate setup and run time, accept/reject/date/authorization fields, and traceability.
- Pick the simplest economically justified process. Owner defaults: laser flat parts from stock of their own thickness, laser loose holes, knee mill for standalone tapping and countersinking, laser undersize before reaming, and CNC only when justified. Implemented in EZ CAM `ezcam/judgment.py` (`DEFAULT_CONFIG`).
- Overdue or missing PM is a warning only and never blocks quoting, routing, scheduling, release or production.
- Do not remove or weaken these references during later development. Change the doctrine only with owner approval.
