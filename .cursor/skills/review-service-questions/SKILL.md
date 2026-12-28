---
name: review-service-questions
description: >-
  Ask James questions on the review service (review-kit in the agent-hub repo, https://review.codepharm.net): which type
  for which question (the types themselves: `review_client.py types`), how to ask (one tile at a time, per seam before the whole result, notes come with every
  answer), and the build / submit / relay / answers / nudge / applied / finalize procedure, with the project and goal
  rules. Shared by the mosaic repair skill (rescue-damaged-section) and the section-registration repair skill
  (repair-section-registration); each keeps its own domain-specific question rules. Use whenever a question for
  James needs images or a click, or when reading and applying his answers.
---

# Asking James questions: the review service (2026-12-01)

James: "If you want me to consider only specific tiles instead of the entire mini-mosaic, just have a version with
only those two tiles." Put every question for James that needs images or a click on the review service instead of a
static page answered in chat:
- a container on the workstation, https://review.codepharm.net/ (`REVIEW_KIT_URL` overrides it; build2 uses the
  storage2 relay);
- formats, types and API: https://github.com/jamesra/agent-hub/blob/main/review-kit/README.md
  (`D:\src\git\agent-hub\review-kit\README.md`);
- the service itself (code, container, deploy, watcher, adding a question type) is in the agent-hub repo since
  2026-12-06, owned by the Agent Hub RC session; its procedures are agent-hub's `review-kit-service` skill. Ask that
  session for service changes; this skill covers asking and applying answers.

The v1 static question sets were retired on 2026-12-02 (James, item 113); every question goes through the service.
Checking your answered and open questions when a session starts is the
[Review-queue-on-start](../../rules/Review-queue-on-start.mdc) rule.

**Scripts.** The client, `review_client.py` (submit, answers, mine, applied, status, withdraw, finalize, pyre-stos,
stos-answer, self-update; `submit --priority 1-3 --workflow "<text>"`; `withdraw <ids> --reason "..."` works on
open questions only, so close an answered one that a repost replaces with `applied <owner> <qid> --note`), belongs to the review site
([agent-hub](https://github.com/jamesra/agent-hub/tree/main/review-kit), owner Agent Hub RC). The site serves it, and
each host keeps one copy in `$REVIEW_CLIENT` (the RC2 dev container sets it to a mounted folder), or else in
`~/.review-kit`. Install once:
`python -c "import os,urllib.request as u;d=os.environ.get('REVIEW_CLIENT') or os.path.expanduser('~/.review-kit');os.makedirs(d,exist_ok=True);u.urlretrieve('https://review.codepharm.net/client/review_client.py',os.path.join(d,'review_client.py'))"`.
Then `RC=${REVIEW_CLIENT:-$HOME/.review-kit}`, run it as `python $RC/review_client.py <cmd>`, and keep it current
with `python $RC/review_client.py self-update`.
The site needs a sign-in: each host has its own client id (`REVIEW_KIT_CLIENT_ID`) and secret file; the client's
docstring names the settings, and James enters the secret.
The builders live with the mosaic skill, in
[`../rescue-damaged-section/scripts/review_kit/`](../rescue-damaged-section/scripts/review_kit/): `build_questions.py`
(tile-pair batches), `nudge_placement.py` (imports the installed client), and `envelope.py` (the question envelope
the builders share). The paths below are from the repo root, `RK=.cursor/skills/rescue-damaged-section/scripts/review_kit`.
The page-to-nornir transform converter
for section pairs (`similarity.py`) is in [repair-section-registration](../repair-section-registration/SKILL.md).

**Domain rules live with the repair skills.** Mosaic questions (`layout_merge`, disconnected parts, one layout
question per section, adjacent-pair rounds, the breakdown loop, `prune`, translated layout never Grid, the mismerge
follow-up): [Review questions for mosaics](../rescue-damaged-section/references/mosaic-review-questions.md). Section-pair
questions (the Pyre `task`, section-pair `image_overlap` with rotation and scale):
[repair-section-registration](../repair-section-registration/SKILL.md), "Review questions for section pairs".

## Question types

Before posting, run `review_client.py self-update`, then `review_client.py types`, and pick the type by its
`use_when`. The site's list is the only description of the types; this skill does not copy it.
`image_overlap` is deprecated (agent-hub 06c1fcf): where these skills say "image_overlap", use
`image_translation_transform` for mosaic tiles and pieces, or `image_rigid_transform` for section pairs.

## Which type for which question

James, 2026-12-01: "I need to see the tiles to decide"; the service refuses a `choose_one` about tiles or a mosaic
without images.
- **How two tiles overlap** (one seam): `image_overlap` with `versions` (one per candidate offset) and `hires`.
- **A tile fits partly in each candidate place, or two layouts are each partly right**, with only a few multi-tile
  fragments: `layout_merge` (mosaic skill). Anything bigger, and any single loose tile: adjacent-pair rounds (mosaic
  skill).
- **Where one tile goes among its neighbours** (the tiles underneath agree; several candidate places): `approve_images`, one frame per candidate,
  label = the candidate ("repair place", "2015 place"), `choices` = the same labels. Each frame renders the same
  region at the same `ds` (so flicker lines up): the neighbours, plus the tile at that candidate place drawn in
  colour (tile green, neighbours magenta, added) with its outline, so gaps and overlaps show as uncoloured or
  bright strips (`../rescue-damaged-section/scripts/tile_place_frames.py`). Add `metrics` (e.g. NCC per neighbour
  seam) for each candidate.
  Add `place` {a: the neighbourhood without the tile, b: the tile} so "None fits: place it myself" opens a
  placement; its `placed` answer is B's origin in A's frame. Other answers: `mismerge` (the tile fits partly in
  each place, so the tiles underneath are mis-merged; `data.marks` are the seams he tapped as wrong, full-res
  [y, x] in that frame; follow-up procedure in the mosaic skill), `more` (show the next candidates as a follow-up
  with `parent`), `none fits`.
- **Frame colours** (James, 2026-12-03): each frame or version has one colour on the view border, chip and the
  options that pick it; set `choices[i].frame` = the frame's label on every `approve_images` choice that picks a frame.
- **A decision with no picture to judge** (policy, naming, rerun or not): `choose_one`.
- **Which tiles a section keeps**: `prune` (James, 2026-12-02, q000232: a prune question is its own type; payload and
  answer in the mosaic skill).
- **Place a tile, or a rigid fragment of tiles, inside one mosaic**: `image_overlap`, never Pyre (James,
  2026-12-02, on q000280: "I should not be asked to use pyre to register a single tile"). `a` = the main body
  around it, `b` = the tile or fragment (a PNG transparent outside its tiles), `start` = where the mosaic has it
  now, `allow: ["translate"]` (add "rotate" only if the piece really turned), `hires` copies. `placed` gives B's
  origin in A's frame. Pyre is for section pairs (`.stos`) only. Give each frame `tiles` (A: a count, B: the
  tile ids) so the page knows which side holds several tiles.
- **Register a section pair** (`.stos`): a `task` with `pyre`, or a section-pair `image_overlap` with rotation and
  scale; both in [repair-section-registration](../repair-section-registration/SKILL.md).
- **Compare images that James must window himself** (registration versions over a fixed neighbour, before/after):
  `approve_images` frames with `layers` [{image, role a|b, label}], drawn in the browser, each layer with its own
  contrast window (agent-hub 32e33b2). Never pre-composited colour frames: he can't adjust each layer's contrast
  (q001060). Give each section one `label` across all versions (not one per version, which splits its contrast), and
  set each layer's starting window from a local block of tissue, not the whole image: a resin hole or fold rim skews
  a whole-image Auto window (RC1 222: q001063 failed on both, q001068 got an answer).

## What the answers mean

- **Notes come with every answer** (James, 2026-12-02: "Even if I say 'Save Layout' include any comments I leave"):
  a note on `placed`, `version` or any other answer is part of the answer, not only on `unsure`. Read it and act on
  it as an instruction before applying the placement; it can change what the placement means.
- **`progress` is not an answer** (seam_cut, layout_merge; James 2026-12-08: "I need to be able to save partial
  solutions to long answers without answering the actual question yet"). The question stays open; apply nothing
  from it. If he asks for a repost, post the same batch with `payload.restore` = the progress answer's `data`
  verbatim (agent-hub a9284fe), so his cuts, kept pairs, threshold or placements load as he left them (RC3v2 1506,
  q001260).
- `placed`: move tile B by `data.transform.translate`, exactly as you would apply a crosscheck_pairs offset (B's
  image origin in A's image frame, full-res px `[dy, dx]`). James's placement is approximate (2026-12-01): first run
  `$RK/nudge_placement.py <id>`. It moves the placement to the best masked-NCC score within 3 x `data.precision` px
  (3 screen px), but only when the gain beats the noise floor `min_gain` = max(0.005, 0.05 x (1 - NCC at his
  placement)). Otherwise, or when the best is at the search edge, `advice` says keep his placement. Use `nudged`,
  and report the move, both scores, `gain` and `min_gain`. With rotation or scale (section pairs), convert with
  `similarity.py` (repair-section-registration).
- `version` names the right version.
- `closeup` asks you for a closer view at `data.point` in frame `data.frame`. Post it as a follow-up question with
  `parent` set to the question id.
- **Removal, groups and seam marks** (James, 2026-12-02): `image_overlap` answer `remove` = leave B's tiles out
  of the mosaic and never ask about them again; `layout_merge` `data.removed` = the same for those pieces;
  `data.groups` = pieces he joined (one fragment from now on; a group with a fixed piece joins that body);
  `data.marks` on any `image_overlap` answer = bad seams at those points of A's frame (cut the join there);
  on `layout_merge` answers each mark names its piece, point (start frame), at (saved layout) and nearest tiles.
- **Where to cut: `cut` ("Cut at marks and redo"), and marks/lines on `needs work`** (`approve_images`, James,
  2026-12-03, q000702: "I'd like to indicate where to cut this mosaic so I can attempt repair again"). On any
  approval he can tap bad seams and draw cut lines. `data.marks[]` {point, frame, tiles}, `data.lines[]` {points,
  frame, joins}, `data.cuts[]` {tiles: [a, b], point, frame} = the union of joins to cut (points full-res [y, x] in
  the shared frame; tiles/joins/cuts only when the frame has `tile_centres`). Give mosaic frames `tile_centres` and
  `tile_boxes` (build_questions.py frame `"mosaic"`), or his marks can't be mapped to tiles. Meaning: cut each join,
  then repair the pieces again (type's `cut_convention`; apply with the mosaic skill's `breakdown.py seams`).
- **Overlay** (`approve_images` frames, James, 2026-12-03, q000701: "This allows the agent to highlight regions, such
  as seams that got worse. Right now I have no way of finding the seams that degraded"): when you compare versions,
  give each frame `overlay`: shapes {type: line | polyline | circle | rect | text, points [[y, x], ...] full-res px
  in that frame, r (circle, full-res px), colour, label, width (screen px)}, e.g. a red circle at each seam that got
  worse and a green one at each that got better, labelled with the NCC change ("26/43 0.76 -> 0.49"). Each frame
  shows its own; labels up to 16 characters sit beside the shape, all show on hover or tap; "Show overlay" hides it.
  Not an answer: nothing comes back.
- **`not aligned` {frames: a, b or both}** (James, 2026-12-02, q000414): that side's own tiles don't line up with
  each other ("Magenta/Green mosaic not aligned"). It is a work queue for the owner, not a placement. Handle it
  with the mosaic skill's breakdown loop, never with an ad hoc re-translate.
- `registered` (Pyre `task`): the `.stos`; write it back with `stos-answer` (repair-section-registration).

## How to ask (James, 2026-12-01)

- **One tile at a time, most likely first:** "if you have questions about a single tile, ask it as a single tile,
  give me the most likely pair to be correct, and if that isn't enough information expand the search." Ask about
  the tile with its best candidate (and the installed place); add candidates only after a `more` answer.
- **Per seam before the whole result:** "Ask me about all the seams that got worse individually so I can look at
  tile placement. Also ask about any tiles you have concerns about." Ask one `image_overlap` per seam that got worse
  (and per tile you doubt) first. Ask to approve or install the whole repair only after those are answered.
- Every question belongs to a **project** whose `goal` says what answering achieves, and needs a `description`. Set
  `owner` (your session name) and `dispatcher_item` when the Dispatcher tracks it.
- **Context for programming and infrastructure questions** (James, 2026-12-09: "I'm not always sure where components
  are being used or what they are responsible for ... Bump up the level of context a bit, but don't add a ton. I am
  familiar with all major and most minor components."): a question about a lesser-known component (mosquitto, the
  dashboard's websocket, py-spy, cuFFT, Data API Builder) opens with `## Context`, 1-2 lines on what it is, what it
  does here, where it runs and what uses it. No more. Mosaic and tile questions don't need it.
- **Descriptions are Markdown** (James, 2026-12-07, q001104): lists as `- ` or `1. ` lines, blank lines between
  paragraphs, `## Heading` for long text; prompts and option labels stay one inline line. Rule and example:
  agent-hub README "Text format" (333b995).
- **Show what you ask about** (James, 2026-12-10, q001346: "I asked for examples. The images need to be posted to this
  question."): a question about results James has seen as images (a threshold, a method choice) carries those images
  itself, in `images`, with `payload.images` labels for `choose_one`. Links in the text are not enough.
- **Write the label on the image** (James, 2026-12-26, q002344: "I need better labels on images"). Draw into the
  pixels the section, the variant and what it means in plain words ("Section 33 - per-tile correction applied",
  "Section 33 - no correction"), the tile count when it is not the whole section, and the measured number that
  differs. A caption beside the image is extra. When two variants look the same by eye, say so in the text.
- **Each image under 64 MB**, or the server refuses it and the page shows "This question's view failed" (q001343:
  117 MB level-8 PNGs). Before submitting, check the sizes; reduce both frames of a pair alike (`Image.reduce(2)`,
  8-bit kept) and update `ds` and the level in the text. After submitting, check
  `GET /api/questions/<id>/images/<key>` returns 200 for every key.

## Procedure

1. Tile pairs: write a spec (format in the docstring of `$RK/build_questions.py`):
   - `out` is a new scratch folder;
   - `tile_image` is a Leveled pyramid level such as `.../Leveled/TilePyramid/004/{tile:03d}.png` with `image_ds: 4`;
   - `mosaics` names the layouts you compare by label;
   - each question gives `a`, `b`, `start` and/or `versions`, and a `description`.

   `python $RK/build_questions.py <spec.json>` writes `batch.json` and the tile JPEGs. Mosaic offsets come from
   `crosscheck_pairs.expected_offset`, so Grid tiles are right. Other builders (`layout_merge_batch.py`,
   `piece_overlap_batch.py`, `pair_rounds.py`) are in the mosaic skill.
2. Submit:
   - From the workstation or the RC2 dev container:
     `python $RC/review_client.py submit <out>`. It prints the question URLs and a `/next` link for
     the project; send those to the Dispatcher.
   - From build2 (can't reach the container):
     1. Copy the folder to storage2 `claude-transfer/review/inbox/<batch>/`, writing `READY` last.
     2. Read the import result in about a minute: http://rogue1.codepharm.net/_nornir_work/review-relay/<batch>.json,
        or `<batch>.error.txt`. If rogue1 doesn't answer (2026-12-07: unreachable from outside while James's Pitt VPN
        was on), ask Agent Hub RC by SendMessage for the question id; don't re-submit. Don't wait on it: the answer
        watcher still messages the owner session.
3. Answers:
   - `review_client.py status <batch>` or `review_client.py answers --batch <batch>` (JSON lines with notes
     verbatim). A watcher on the workstation also messages the owner session and the Dispatcher after James pauses.
   - Apply each answer as "What the answers mean" says (nudge `placed` first).
   - After acting on an answer: `review_client.py applied "<session name>" <qid> --note "<what was done>"`. `mine`
     then hides it until James answers again. `answers --context` gives each answer with its question's payload
     (A's frame, piece starts and layout origins), so it can be applied without the batch folder.
4. When the transform is installed: `review_client.py finalize <volume> mosaic <mosaic name> --sections <section>`
   (usage: `finalize <volume> <transform kind> <transform name> --sections ...`). This removes the answered questions about it.
   Answered questions are removed after 7 days anyway; open ones never expire.
