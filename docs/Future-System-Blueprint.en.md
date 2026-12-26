# J-DIT Future System Blueprint

> Version: 2026-12-26, first edition
> Status: a direction blueprint, not an implementation commitment. This document separates three tiers — "already exists", "direction decided, not implemented", and "idea, not approved"; unapproved items do not enter development automatically.
> One line: **humans set the boundaries, the system keeps state, agents only move inside the authorized box.**

## 1. Why build a system

J-DIT today solves data-layer problems: merging script sheets with camera sheets, anomaly lists, OK lists, the material index, Silverstack metadata export, JD-ID, CLI/MCP, Analyzer and marker frame grabs.

The future system is not about "letting AI take over the set". It targets three long-standing on-set losses:

1. **Relying on memory**: which card is copied to which step, which drive holds which day's media, whether proxies are out, whether the daily report was sent.
2. **Relying on manual matching**: whether A/B camera settings agree, whether script and camera sheets line up, whether media and proxies correspond.
3. **Relying on manual ferrying**: CSVs, PDFs, proxies and indexes being carried back and forth between software and people.

System value is counted in this order: fewer hand-offs, fewer mismatches, less reliance on memory. Unified power-on and AI camera control are only far-future optional capabilities, not the reason to build this.

## 2. Core principles

### 2.1 Humans are the final authority

- Card insertion/removal, starting a copy, verification sign-off, card-erasure decisions, proxy specs: done by humans.
- Agents may prepare, check, remind, archive, and execute already-authorized deterministic steps.
- Every automation must be stoppable, auditable, and reversible to the manual workflow.

### 2.2 Read-only by default, operations need authorization

Borrowing the two-mode pattern from Osmo Film Set MCP:

- `observe`: read state, check, alert, generate lists. The default mode.
- `operate`: perform writes or trigger actions. Only a human can enable it, in project or day configuration; an agent cannot enable it itself.
- `never`: no code path exists. This includes card erasure, formatting, deleting media, changing authorizations, changing networking, shutting down, and an AI deciding on its own that media may be erased.

### 2.3 Every change must be read back and confirmed

After every write or trigger, the system must read the result back from the target software, device or filesystem:

- After importing into Resolve, read back the media pool and timeline, verify counts and JD-IDs.
- After archiving, read back the target directory listing and hash or MHL state.
- After changing a camera setting, read the setting back.
- If success is not confirmed, mark `confirmed: false`; never report "done" to the user.

### 2.4 Evidence grading

Every key field and conclusion carries a source and a confidence level:

- `seen`: measured on real hardware, real files or a real project.
- `read`: official documentation or source code, not measured.
- `guess`: inference.
- Data fields also carry their source: camera-reported, Silverstack, script-sheet OCR, camera sheet, human confirmation, agent inference.

A guess must never silently upgrade into a fact; on conflict, keep the conflict and put it on the anomaly list.

### 2.5 Local first, works offline

- Core on-set functions do not depend on cloud accounts or external network.
- Dual channels, CLI and MCP: the CLI guarantees callability across agents and models; MCP provides structured tools.
- Keys, passwords and authorization material stay in local config or secure storage, never enter agent context, never appear in plaintext logs.
- The cloud is only for sync, backup, remote viewing and delivery — never a single point of dependency on set.

### 2.6 Configuration is the template

Each production sets its project configuration once, before shooting, covering at least:

- Route A or Route B (see section 6); the two routes are mutually exclusive.
- Camera positions, camera models, reel-numbering rules, day-package naming.
- Backup targets and relay order, verification method, MHL requirements.
- Proxy specs, LUT/CDL sources, burn-in info, delivery recipients.
- Sources and column mappings for script sheets, camera sheets and call sheets.
- Thresholds: slow cards, remaining capacity, parameter jumps, stalled jobs.
- Which automations are in observe, and which are allowed operate.

When someone else takes over, they read the configuration instead of relying on verbal hand-off.

## 3. System layers

```text
Humans (DIT / camera / script / production)
        │ authorization, confirmation, anomaly rulings
        ▼
Agent interface layer: CLI / MCP / Workbench
        │
        ▼
Safety kernel: observe / operate / never, state locks, rate limits, read-back confirmation, audit
        │
        ▼
Unified state & event layer: JD-ID, event log, relations, versions, receipts, anomalies
        │
        ▼
Driver layer: Silverstack / Resolve / cameras / lighting / drives / QTAKE / files
        │
        ▼
On-set software and devices
```

### 3.1 Agent interface layer

- Every capability is offered over both CLI and MCP, avoiding lock-in to a single AI client.
- Tool names use on-set language: check, merge, archive, import, verify, deliver; underlying protocol names are not exposed to everyday users.
- Every tool declares: read-only or write, what authorization it needs, how failure rolls back, and how success is read back and confirmed.

### 3.2 Safety kernel

All writes pass through the safety kernel; drivers may not bypass it:

- Mode check: writes are refused under observe.
- State locks: no camera setting changes while recording; no target-structure changes during copy or verification; no key timeline setting changes during rendering.
- Rate limiting and debouncing: device writes have a minimum interval, so high-frequency calls cannot push a device into a bad state.
- Idempotency: the same event triggering twice does not re-import, re-archive or re-generate proxies.
- Audit: who or which agent changed what, when, and what the read-back showed — all recorded.
- Emergency stop: a human can switch back to observe in one action and see queued or running actions.

### 3.3 Unified state and event layer

This is the backbone of the future system. Do not store only "current state"; store an event ledger:

- Shooting events: roll, cut, scene/take entry, parameter changes, warnings.
- Media events: card inserted, copy start/finish, verification pass/fail, MHL generated.
- Processing events: sync-sound merge done, proxy generated, still exported, Resolve import, timeline created.
- Delivery events: index updated, daily report generated, file uploaded, production confirmation, drive hand-over.
- Human events: anomaly rulings, authorization on/off, card-erasure confirmation, configuration changes.

Each event carries at least: time, project, shooting day, camera position, reel, clip, JD-ID, source, evidence grade, confirmation state.

JD-ID is the starting point for stable media identity. To be added later, after approval:

- Explicit relations: correspondences between original media, proxies, stills, audio, script-sheet rows and camera-sheet rows.
- Version/derivation classification: different Representations and Derivations of the same media, not guessed from filenames.

These two items correspond to MovieLabs OMC borrowings 2 and 3; before Jamie approves them they stay in this blueprint only and are not implemented.

### 3.4 Driver layer

The upper layers speak a common language; below, each brand or application gets one driver:

| Driver | Reads | Writes | Boundary |
|---|---|---|---|
| Silverstack Lab | Job state, media, metadata, MHL, export results | Official CSV import, Lua post-copy triggers for external actions | Lua cannot create projects, design or command workflows |
| DaVinci Resolve | Media pool, timelines, render queue, clip metadata | Import, timeline assembly, markers, frame grabs, render jobs | Proxy specs confirmed by humans; only Route B takes over sync-sound/transcode |
| Cameras | Settings, TC, card capacity, battery, temperature, clip lists | Scene/take, limited settings, roll/cut | Far future; locked while recording; official protocols first |
| Lighting | Brightness, color temperature, group state | Brightness, color temperature, blackout | Read-only and presets first; no unattended operation |
| Drives/files | Directories, capacity, hashes, MHL, offline catalog | Archiving, receipts, search index | No deleting, no formatting, no sole authority over card erasure |
| QTAKE / Reeltime | Monitoring and playback state (interface to be verified) | To be verified | Without an official interface, simulation and training only; no forced integration |

Drivers must declare a capability matrix: supported models, firmware, measured features, unmeasured features, known risks. "Probably supported by the same protocol" must not be written up as supported.

## 4. Pre-shoot check (the J-DIT version of set_check)

The future system's first value is not control but unified checking. Before shooting, or after a card change, generate one checklist:

- Cameras A/B/C: frame rate, shutter, EI/ISO, white balance, ND, TC, scene/take — do they match project configuration?
- Cards and drives: remaining capacity, target drives mounted, relay backup order, previous card's verification state.
- Software: Silverstack project and presets, Resolve project and timelines, LUTs, proxy specs.
- Data: script/camera sheets present, column mappings confirmed, yesterday's anomalies cleared.
- Delivery: today's proxies, stills, daily report and index — target locations and recipients.

Results come in three grades: pass, warning, blocking. Blocking items must be ruled on by a human; the system does not auto-change cameras or workflows to "fix" them.

## 5. Receipts and the offline catalog

Borrowing the Card Receipt concept, adapted to Jamie's three-backup relay reality:

- A receipt records each card's state at each stage: card → array → 3.5-inch mechanical drive, the actual chain.
- A receipt is not a card-erasure permit. Erasure is still decided by a human together with Silverstack verification results.
- By default verify existence, size and MHL manifests; when content-level confirmation is needed, recompute hashes explicitly and state the time cost and scope.
- The offline drive catalog is searchable: which drive, which day package, which reels and JD-IDs, last verification time.
- The material index answers "what was shot"; the offline catalog answers "which drive is it on"; JD-ID connects the two.

## 6. Two routes

### Route A: series route, Silverstack Lab as the workhorse

- Lab handles backup, sync-sound merge, transcode and export delivery.
- Proxies go straight to editorial, not through Resolve.
- J-DIT handles script/camera sheet merging, metadata write-back, the index, anomalies and receipts.
- Lua only triggers external actions after a job completes: archiving, merging, parameter checks, index updates.

### Route B: feature route, Resolve takes over processing

- Lab mainly handles card copy, backup and verification.
- Resolve imports original media and takes over sync-sound merge, LUT application, proxy rendering and daily timelines.
- The Import & Append idea hangs on this route only, adapted to J-DIT day-package naming and JD-ID, not installed as-is.
- After import, read back the media pool and timeline to confirm; if card completion order and timeline order disagree, it goes on the anomaly list, never silently accepted.

The two routes are selected mutually exclusively in project configuration, preventing proxies being made twice. Current state: direction decided; concrete implementation follows the current J-DIT release and Jamie's calls; the Import & Append adaptation and the DIT Monitor trial are explicitly shelved, to be picked up only if Jamie raises them again.

## 7. Simulators and testing

Every driver gets a simulator or fake device:

- Fake camera: settings, recording state, card capacity, warnings, refused writes, timeouts.
- Fake Silverstack: job success/failure, missing MHL, CSV export.
- Fake Resolve: import success/failure, timeline already holding media, render failure.
- Fake drive: not mounted, insufficient capacity, missing files, hash mismatch.

Rules:

- New features pass on simulators and synthetic fixtures first, then go to real projects.
- Real-hardware tests only on isolated networks, outside formal shooting, with a human present.
- Tests cover the safety boundaries: observe refuses writes, recording locks, never-paths do not exist, repeat triggers are idempotent, failed read-back never reports success.
- QTAKE/Reeltime simulator experience is reusable: UI and state close to real hardware, misuse warnings anchored at the error location, soft warnings separated from hard blocks.

## 8. Reference list

### 8.1 Direct reference implementations and designs

- Osmo Film Set MCP (MIT): device abstraction, safety modes, read-back confirmation, evidence grading, fake-device testing. https://github.com/osmo-media/osmo-film-set-mcp
- Briantoma DaVinci Resolve Import & Append (MIT): Resolve import and same-day timeline ideas, Route B adaptation reference. https://github.com/Briantoma/Davinci-resolve-import-append
- Pomfort Silverstack Scripting: Lua's official boundaries, ingest and post-step. https://github.com/pomfort/silverstack-scripting
- DIT Monitor: read-only observation, slow-card warnings, job-state presentation. Non-standard license; borrow ideas only, no code copying. https://github.com/Briantoma/DITMonitor
- Card Receipt: receipt and offline drive catalog concepts. No clear license; borrow ideas only, no code copying. https://github.com/jamjoedit/card-receipt
- ChristyKail Resolve Auto Import: early per-card media-pool/timeline idea, superseded by Import & Append, not a main reference. https://github.com/ChristyKail/resolve_auto_import

### 8.2 Standards and official protocols

- MovieLabs OMC: stable IDs, explicit relations, Representation/Derivation.
- MovieLabs Creative Vocabulary: camera and image tag vocabulary, usable for AI tagging and media search.
- ASC MHL: manifest standard for copy and verification chains.
- ARRI CAP: official control path for cameras such as the Alexa 35; partner qualification to be verified.
- RED RCP2: RED's public control protocol.
- Sony PTP/IP and Access Authentication: Sony network control and login.
- Art-Net / DMX: lighting control.
- The MCP specification: agent tool interface; CLI kept alongside to avoid single-point lock-in.

### 8.3 Not referenced, not copied

- No writing directly into the Silverstack database to bypass official import.
- No relying on unpublished web remote-control interfaces on formal projects; reverse engineering is for research and isolated testing only.
- No copying code from unlicensed repositories into J-DIT.
- No cloud single-point control of on-set devices.
- "AI unified power-on" is not a system selling point or acceptance criterion.

## 9. Phased roadmap

### Phase 0: data layer (foundation exists)

- Workbench, CLI/MCP, JD-ID, merging, material index, Silverstack CSV, Analyzer, frame grabs.
- Acceptance: one real shooting day runs end to end, anomalies are traceable, delivery formats unchanged.

### Phase 1: read-only observation and pre-shoot check

- Aggregate Silverstack jobs, Resolve renders, drive capacity, card state and parameter consistency.
- Alerts and checklists only; no device writes, no workflow changes.
- Acceptance: no false alarms on key items over consecutive days; works offline; check results pinpoint the camera, card or drive.

### Phase 2: post-copy triggers, receipts and archiving

- Silverstack Lua post-step triggers J-DIT: archive CSVs, merge, parameter check, update the index, generate receipts.
- Routes A/B split by project configuration.
- Acceptance: repeat triggers idempotent; failures lose no data; every step read back and confirmed; humans can take over.

### Phase 3: Resolve Route B automation

- Original-media import, media pool, daily timelines, sync-sound checks, LUT and proxy render state read-back.
- Acceptance: counts, JD-IDs, TC and order verifiable; anomalies listed; existing editorial or color work never overwritten.

### Phase 4: narrow-scope operate

- Only low-risk writes open up: scene/take, take markers, lighting presets, limited settings while not recording.
- Authorized per project, locked while recording, rate-limited writes with read-back.
- Preconditions: official protocol or thorough real-hardware verification for the target model, isolated network, someone who knows the camera present.

### Never on the roadmap

- AI autonomously erasing cards, formatting, or deleting media.
- AI alone deciding that copy or verification is safe enough.
- Unattended camera control for formal shooting.
- Changing the original data structure of delivered media for the sake of automation.

## 10. Acceptance criteria

Before any new capability of the future system ships, answer five questions:

1. Which manual hand-off does it remove, or which real error does it prevent?
2. On failure, can it lose media, falsely report success, or block the set?
3. Can a human see at a glance what it did, and take over immediately?
4. Are there simulator tests and real-fixture regression tests?
5. What is the evidence grade: seen, read, or guess?

If these cannot be answered clearly, it does not go on set. The system proves itself reliable first, then earns wider authority.
