# Capture watcher: new microscope captures into Viking volumes

Status: decided by James 2026-12-10 (via Dispatcher), build started. Coordinator: Nornir: General.

## Goal

When a new TEM capture lands in a microscope drop folder, add it as a section to its lab's volume (or create the
lab's volume), build its mosaic, and register a new volume's URL with the Identity server. A Slack bot announces
each capture and asks a person only when the lab or the target volume is unclear.

## James's decisions

1. **Complete** = the `.idoc` exists and every tile it lists exists. A tile still being copied can exist at a partial
   size, so each tile's size must be unchanged across two polls.
2. **Metadata** = the operator's file beside the `.idoc`: `<capture>.json` (same fields as `<capture>.txt`; fall
   back to the `.txt`, "Key: value" lines). Fields used: `Investigator` (lab). All the others (Block, Experiment,
   Grid, Notes, ...) are only copied into the section, where Viking shows them.
3. **Slack** = a new Slack app and bot, wired like the Viking Server / Viking Client bots: a Claude session with the
   claude-code-slack-channel server, Socket Mode. James creates the app and types the tokens.
4. **Identity** = a service client with a scope limited to named labs, a create-volume endpoint, deployed (approved,
   including the ~30 s restart). Widened 2026-12-10: for a new lab approved in Slack, the bot also creates the
   organization, given the owner's email from the Slack thread, and the owner can read its volumes. A human may still
   create the organization by hand; the watcher picks up either. An existing volume only gets the section added: no
   Identity write.
5. **Labs** = a lab → Identity organization map. It starts with only exact matches to organization names and grows
   from Slack answers. A map hit runs with no hold. A miss asks in Slack which organization it is, or whether it is a
   new lab (any member of the captures channel may answer, including approving a new lab).
6. **Volumes per organization:** one volume → the capture goes there; none → create `/<Lab>` at the first capture;
   more than one → hold and ask in Slack (a button per volume, plus "new volume"). Changed 2026-12-10 (James: "you'd
   have to keep a map"): a person's answer is remembered per capture parent folder (`<state>/folder_map.json`: folder →
   organization and volume), so later captures in that folder (e.g. `Dominic/<capture>`, a dataset) go to the same
   volume with no question. The folder map is checked before the lab map.
   The prompt offers the default section below; a person may answer another.
7. **Core-facility captures are 2-D; section = block number** (James, 2026-12-11, after Dominic__2616568 was given
   section 1): a capture's section is its metadata `Block` number when that is free in the volume; when the block
   is already in the volume (imported by hand), the bot asks; with no numeric Block, the next free number. Used
   numbers come from the volume's and its blocks' `VolumeData.xml` (`Section_Link`). The build stops after the
   per-section mosaic and VikingXML: no TEMAlign.
8. **Only new captures:** captures present when the watcher first starts are recorded as `ignored` and never imported.
9. **Exclude list** of volumes, empty at start. No live-volume check. An answer reopens an excluded capture; it is excluded again if its volume still is.

## Parts and owners

| Part | Owner | Where |
|---|---|---|
| A. Watcher core: discovery, completeness, metadata, lab map, state, section numbering, staging, job requests, Slack events, answers CLI, Identity calls | Nornir: General | `nornir-docker/capture-watcher/` (Python 3.14, stdlib + `requests`) |
| B. Deployment: container, mounts, stack entry, job runner with the build lock, event forwarding to the bot session, serving check | Build2: Host | `nornir-docker/capture-watcher/` deploy files, srv `Run/capture-watcher/` |
| C. Slack bot: Linux setup script, bot session instructions (post, buttons, answers) | the Slack bot session (slack-channels) | `slack-channels` repo + a skill |
| D. Identity: service client and scope, organization/volume read, create-volume endpoint, deploy, secret to srv | Viking Server | Viking `Servers/IdentityServer` |

## Interfaces (the contract every part builds against)

All files are JSON, UTF-8, written atomically (write `*.tmp`, then rename). `<state>` is the watcher's state folder on
srv local disk (`/srv/docker/Data/capture-watcher/`), mounted into the watcher container and readable by the bot
session and the runner.

### Capture id and state: `<state>/captures/<id>.json`

`id` = the drop-folder-relative path of the folder holding the `.idoc`, with `/` → `__` (stable, unique).

```
{"id", "path", "idoc", "first_seen", "status", "tiles_listed", "tiles_present", "sizes": {...},
 "metadata": {...}, "override": {...}, "lab": "<Investigator>", "org": {"id", "name"} | null,
 "volume": {"name", "dir", "url", "new": bool} | null, "section": int | null,
 "job": {"request", "result"} | null, "history": [{"at", "status", "note"}]}
```

`status`: `ignored` (present at first start) → `copying` → `complete` → `needs_org` / `needs_volume` (held) →
`ready` → `queued` → `importing` → `built` → `registered` → `done`; or `failed` (with a reason) or `excluded`.

### Lab map: `<state>/lab_map.json`

`{"<Investigator value>": {"org_id", "org_name", "by": "<slack user_id>" | "exact-match", "at"}}`. Exact matches are
added automatically, from Identity's organization list (organization names with and without a trailing " Lab").

### Slack events (watcher → bot session): `<state>/outbox/<seq>-<id>.json`

`{"type": "arrived" | "needs_org" | "needs_volume" | "queued" | "done" | "failed", "capture": <id>, "summary": "...",
"choices": [{"label", "value"}], "suggested"?: "<volume name>"}`. A `needs_volume` with `suggested` (James 2026-12-10)
asks "Does this go in volume <name>?": that volume is named like the capture's folder, its choice is listed first, and
the bot asks Yes/No (Yes = that choice; No = all choices). It is asked even when it is the lab's only volume; a lab
whose single volume doesn't match the folder still gets it with no question. The runner forwards each file to the bot session (`notify_session.sh`) and moves it to
`outbox/sent/`. Each `choices[].value` is the answer's options as a JSON argv array string (e.g.
`["--org","12"]`, `["--volume","Marc Lab","--section","41"]`, `["--new-volume","Smith"]`), since names can hold
spaces; the bot sends `<capture id>|<value>` as the button value, so a click survives restarts, and appends the decoded
array to `answer <id> --by <user_id>` as argv (never through a shell). Free text (a new lab's name,
the owner's email, a corrected lab) comes from typed thread replies. The bot keeps its own capture id → thread_ts map;
the watcher does not store Slack threads.

### Answers (bot session → watcher): CLI

`capture-watcher answer <id> --by <slack user_id> (--org <org_id> | --new-lab <name> --owner-email <email> [--storage N] |
--volume <name> [--section N] | --new-volume <name> [--storage N] | --lab <corrected Investigator>)`.
Anyone in the captures channel (#builds) may answer (James 2026-12-10): the bot checks live channel membership, and
the watcher only checks that `--by` is a Slack user id and records it. It writes
`<state>/answers/<id>.json`, and the next poll applies it. `--org` and `--lab` also add a map entry.

### Job requests (watcher → runner): `<state>/jobs/<id>.json`

`{"capture", "volume_dir", "staging_dir", "section", "command": [...]}`, where `command` is
`TEMBuild-import <volume_dir> <staging_dir> -Sections <N>` (the name on nornir-build's PATH), run inside nornir-build. The runner takes the build
lock, runs it in tmux with `watch_job.sh` at reduced threads and nice, and writes `<state>/jobs/<id>.result.json`
(`{"exit", "log", "started", "finished"}`). It never interrupts running jobs.

### Staging

The importer takes the section number from the capture folder's name, so the watcher builds
`<work>/capture-staging/<id>/<N>/` holding symlinks to the capture's files (no copy), and passes `<work>/capture-staging/<id>`
as the import folder. The staging folder and the drop folders must have the same paths in the watcher container and in
nornir-build.

### Identity (watcher → Identity, client credentials)

Agreed with Viking Server 2026-12-10. Token: client credentials at `https://identity.codepharm.net:5001/connect/token`,
client `capture-watcher`, scopes `identity.volumes.create` (volume POST and both GETs) and
`identity.organizations.create` (unit POST); reference tokens, 1 h. WebApi base `https://identity.codepharm.net:6001/`
(live 2026-12-10, Viking dev f663966de). Both POSTs take a required `"approvedBySlackUserId"` (the authorized
person's answer), which Identity logs with every create; without it, 400.

Unknown owners (James 2026-12-10, q001361: "Invite the person"): Identity creates the unit and a 14-day invite and
emails a one-use registration link to `ownerEmail` (the link never comes back to the caller or Slack); the person
picks a user name and password and types their own names when registering, then becomes the unit's Administrator
with Read on its volumes. So the bot collects only the lab name and owner email (prompting for whichever is missing).
Responses: 201/200 `"owner": "invited"` (a repeat sends no second email while an invite is open; an expired one is
re-sent); 502 `invite_email_failed` creates nothing (the watcher waits and retries the same POST); 422
`invalid_owner_email` (the bot asks for another email). Identity Viking dev, live with the pyre-review deploy. POST
/api/volumes also gives 409 when the volume name is taken. URL matching ignores case and includes mirrors. The unit
list leaves out volumes whose VikingXML was never read. A repeated unit name gives 200 only for units the client
manages. Bot-created units join the Identity group "Capture watcher units", which makes them allowed. POST
/api/volumes grants Access on the volume and Read on its annotation server to every direct Administrator of the unit,
and a new unit's owner becomes its Administrator.

- `GET {base}/api/organizationalUnits` → `[{"organizationalUnitId", "name", "allowed", "volumes": [{"volumeId",
  "name", "vikingXmlUrl"}]}]`; `volumes` is filled only for allowed units; `vikingXmlUrl` is the highest-priority
  enabled mirror.
- `POST {base}/api/volumes` `{"organizationalUnitId", "name", "description", "vikingXmlUrl"}` → 201
  `{"volumeId", "annotationContextId", "created": true}`; 200 `"created": false` if that URL already exists under that
  unit (idempotent, safe to retry); 409 URL registered under another unit; 403 unit not allowed; 422 the VikingXML
  could not be fetched or parsed (publish first, then retry).
- `GET {base}/api/volumes?vikingXmlUrl=…` → the same body, or 404.
- Allowed units are an Identity-side config list (all current lab units except the test lab).
- New lab: `POST {base}/api/organizationalUnits` `{"name", "ownerEmail", "approvedBySlackUserId"}` → 201
  `{"organizationalUnitId", "created": true, "owner": "granted" | "invited"}` / 200 `"created": false` (idempotent on
  the exact name); 409 on a collision that can't be idempotent. The unit is allowed for the bot automatically; the
  owner becomes its admin, or is invited by email if they have no account (above). Called only after a channel
  member's `--new-lab ... --owner-email` answer. Volumes created under it are readable by the owner. A unit
  created by hand also works: the watcher waits in `needs_org` until the unit shows up as allowed.
- The owner's email is kept only in the state file on srv, never in the repo, logs or Slack posts beyond the thread.
- A new volume is registered only after its VikingXML URL answers 200 (publish first, then register).
- The client secret lives only in srv `Run/capture-watcher/secrets/secrets.env` (key `VIKING_CAPTURE_WATCHER_CLIENT_SECRET`); it is never written into messages or logs.

## Rules inside the watcher

- The drop folder is the dropbox share's TEMXcopy folder (`/dropbox/TEMXcopy`, already mounted on srv; James
  2026-12-10). Nothing else is watched. Poll every 5 minutes, at most 3 levels below a lab/person folder; a capture is
  a folder that holds `<name>.idoc`.
- Volume dir and URL: `/storage<N>/<Lab folder>/`, served as
  `https://storage<N>.connectomes.pitt.edu/<Lab folder>/Mosaic.VikingXML`. For an existing volume both come from its
  Identity endpoint. New volumes default to the storage host of the organization's existing volumes, else storage2; a
  new lab's prompt offers the choice.
- Next free section = the highest section number in the volume's `VolumeData.xml`, and in captures already assigned
  to it in state, + 1.
- Never write into the drop folders or the operator's files. Corrections live in `override` in the state file.
- Every hold is asked once, then reminded after 24 h; nothing proceeds without an answer.
- Log every transition to the state file's `history`, and to MQTT `nornir/capture/<id>` on the dashboard broker.

## Test

Unit tests for every interface with temp folders (no share access). Then the first real new capture end to end: the
bot asks in Slack before importing it if anything is uncertain.

## Milestones (reported to Dispatcher)

1. Interfaces agreed (this plan).
2. Each part built and unit-tested.
3. Slack app created by James; bot running on srv.
4. Identity endpoint deployed; client secret on srv.
5. Watcher deployed in `ignored`-only mode (records the existing captures, imports nothing).
6. First real capture end to end.
