# Review questions for mosaics

Part of the [rescue-damaged-section](../SKILL.md) skill; `scripts/...` paths are relative to that skill's folder.

How to ask James, the question types, what each answer means, nudging placements, and the build / submit / answers /
applied / finalize procedure: [review-service-questions](../../review-service-questions/SKILL.md). The rules below are
specific to mosaics. Section-pair (`.stos`) questions, the Pyre task included, are in
[repair-section-registration](../../repair-section-registration/SKILL.md).

- **Tile placement questions use the translated layout, never Grid** (James, 2026-12-02, q000410/q000411: "We
  should never use grid for these question related to translating a tile into position"). `image_overlap`,
  `layout_merge` and candidate frames render from the rigid Translated layout (Assemble/render with
  `Translated_*.mosaic`), so every tile is one rigid piece. Apply the answer as a rigid move of those tiles in the
  Translated layout, then re-run refine to rebuild the Grid.
- **What James placed is fixed input; never ask it again** (James, 2026-12-08: "Once I set the offset I should not be
  asked again. It is fine if relaxation nudges it in the final output mosaic later"). Every tile pair he placed or
  answered "no overlap", and every piece he placed (`image_overlap` piece, `layout_merge`), goes into the section's
  ManualOffsets CSV as rows at once, and every later round, layout and question starts from it. Neither a layout nor a
  relaxation that moved the tiles is a reason to ask again. A piece answer becomes rows on every overlapping pair across
  the piece's edge, scored as for kept pieces. Before posting, check each question against his earlier answers,
  pieces included. A `layout_merge` piece must not split what his answers already join: join those tiles into one
  piece, or leave out a piece his answer ties to another. Re-ask only when the pair's images changed (a reimport),
  and then say so in the question and start from his earlier offset.
- **"No overlap" answers are kept too** (James, 2026-12-08: "I want those kept _unless_ a new layout relaxation shows
  there should be overlap"). A pair's "no overlap", or a piece's (every Stage pair across its edge), becomes a
  `nan nan no overlap` CSV row and is never asked again. Leave out only the edge pairs that he answered again later.
  A pair he placed at any time keeps the placement over any "no overlap", earlier or later (James, Dispatcher #252:
  "If I gave a placement once, and no overlap another time, use the placement, otherwise newer placement is fine").
  The single exception is a relaxed layout built after his answer that puts the two tiles in overlap that matches:
  crosscheck `ncc_at_layout` passes the section's calibrated threshold. Overlap alone isn't enough, because Translate
  places tiles near their Stage neighbours whatever the rows say. Then re-ask with the text "you answered no overlap
  in qNNN; the relaxed layout overlaps them by H x W px and the texture matches (NCC n)", starting at the layout.
- **A tile fits partly in each candidate place, or two layouts (e.g. installed and first repair) are each partly
  right**, and only a few multi-tile fragments are involved (at most 8 movable, no single tiles; anything bigger goes
  to adjacent-pair rounds below): `layout_merge`, not a "which place" question (James, 2026-12-02: the merge of the tiles underneath is
  wrong, and that is what he fixes). Split the region into its rigid fragments (tile groups that are right among
  themselves in either layout); `pieces` = one transparent PNG per fragment with `start` = its origin in the
  installed layout, `fixed: true` on the main body; `versions` = each layout's fragment origins; `focus` = the tile
  that raised it. `placed` gives every fragment's origin: move each fragment's layout tiles by (answer −
  layout_origin), then re-run refine. `no overlap` (James, 2026-12-05, q000874): no movable piece shares tissue with the fixed body or
  another piece; write no join rows, leave them where they are, and don't ask again. In a `placed` answer, `groups`
  also holds pieces that merely touch a piece he moved where he left it; only `grouped` is his own Group selected.
  Score a derived pair (masked NCC) before writing its rows, and drop it when the overlap does not match (RC3 1619
  q000875: f040 sat next to the moved f028, NCC −0.03 to 0.10 on every overlap). Withdraw any open `approve_images` tile-place question it replaces (`supersedes`).
  Builder: `scripts/layout_merge_batch.py <spec.json>` (spec in its docstring: regions of pieces with `tiles`,
  `fixed`, `offset`; `versions` as moves; `focus`); it writes batch.json for `review_client.py submit` and
  pieces.json with each piece's `layout_origin`, so move = answer origin − layout_origin. It refuses a region with
  more than 8 movable pieces or any single-tile movable piece (after splitting disconnected parts) and points to
  `pair_rounds.py`.
  Apply: `layout_merge_batch.py apply <pieces.json> <answers> <offsets.csv> [<region> ...]` (relay answers JSON or
  `review_client.py answers` lines) writes "James qNNN (layout_merge A-B)" ManualOffsets rows for the overlapping tile
  pairs between `moved` (+ his `grouped`) pieces and the fixed or other moved ones, never the derived `groups`;
  replaces that question's earlier rows, leaves other rows alone, and scores each row (masked NCC, best within
  ±400 px), warning when a piece pair is all under the calibrated threshold. A movable piece he left where the
  question put it is kept: its overlap rows ("layout_merge kept A-B") are written only where they reach the
  threshold, so an unmoved piece's place counts as confirmed only where the tissue matches (RC3-v2 1506 q000951: he
  moved body_2 and left p001 at r05, the place he was asked to check; a version answer that moves nothing reads the
  same). Rules in its docstring.
- **Place one piece on the main body** (one tile or a fragment): `image_overlap` (rules in the shared skill);
  builder `scripts/piece_overlap_batch.py <spec.json>`.
- **Which tiles a section keeps** (prune; James, 2026-12-02, q000232: a prune question is its own type): `prune`.
  `tiles` = every Stage tile {id, x, y, w, h in full-res stage px, score from PruneScores, image = its Quantized
  016 tile}, or one `layout` image of the whole Stage under them; `presets` = the candidate sets (legacy, current
  Prune_Thr400 with its `threshold`, all) as {value, label, kept}. He slides the threshold along the score
  histogram and taps tiles to toggle them. The answer `kept` gives `data.kept` (the final tile ids), `threshold`
  (null after a preset without one), `preset` and `toggled` (ids he set by hand). Install that tile set as the
  section's prune result and re-run from there; never compose tile sets in `approve_images` frames.
- **Disconnected parts always move on their own (hard rule)** (James, 2026-12-02: "I 100% need a rule that
  disconnected portions of a .mosaic (not overlapping layouts) are always movable independently in the views"):
  tiles that do not overlap the rest of their piece or body in the layout are a separate part, and every part is a
  separate movable piece in the question. Only the largest part of the body is fixed. The builders do this
  (`scripts/mosaic_parts.py`): `layout_merge_batch.py` splits every piece and the fixed body into parts, and
  `piece_overlap_batch.py` sends a piece to `layout_merge_spec.json` instead of an image_overlap question when B or A
  has more than one part. Never post a question that moves several disconnected parts as one image.
- **One layout question per section** (James, 2026-12-03: "There should only be one, with all accumulated layouts
  that need manual alignment"; 1506 and 516 had 7 each): when a section's open pieces fit a small layout question (at
  most 8 movable pieces, each of several tiles), put them all into a single `layout_merge` question, superseding the
  section's open layout and piece questions; a new round replaces it, never adds a second one beside it. **A bigger
  merge is never one layout question** (James, 2026-12-03, on q000645: "too many tiles to align ... Don't show the
  question type above with a large number of individual tiles. It is too hard for me to get all of the offsets
  balanced with all neighbors"): it goes to adjacent-pair rounds (below), and so does any single loose tile.
- **Which pairs James is asked about.** Three numbers appear in this section and only the first decides that:
  1. *Accepted without asking, checked after registration:* a clean pair (best >= 0.40 and best - second >= 0.10), or
     a pair whose peak agrees with the layout (within `breakdown.MAX_PEAK_SHIFT` of it, best >= 0.50). This holds
     for every repair (James, 2026-12-27: "9. Yes, there should already be a skill/rule that says exactly that").
  2. *Trust floor* (the placement null's p99, never below 0.5): which joins hold a fragment together. A pair below it
     is not proven; it is not bad.
  3. *Peak-start bar* (the best-over-map null's p99): whether a question opens at the peak or at the Stage position.
     It says nothing about whether the pair is right.
  A pair that is neither clean nor in agreement, and is needed to connect a fragment, is asked. After registration, a
  pair more than 150 px from its accepted offset, or below the trust floor, goes back to James (the RC1 session's
  check; PROVISIONAL, not surveyed). Report how many far pairs pass the clean test: they are its false positives
  (RC1 0120: 480 of 34,234, 1.4%).
- **Adjacent-pair rounds for misjoined or fragmented sections** (James, 2026-12-03: "broken down into adjacent pairs.
  Keep collecting offsets (or no overlaps) until you can build a relaxation grid that is run as part of the
  translation step"). `scripts/pair_rounds.py` (rules and config in its docstring) asks two-tile `image_overlap`
  questions about Stage neighbours (no diagonals) across the boundaries between fragments (once a boundary has a
  placed pair, the pairs that overlap with that placement applied, start "joined"), and turns the answers into
  the section's `<OutputTransform>_ManualOffsets.csv` (e.g. `Translated_Prune_ManualOffsets.csv`), which the Translate
  pipeline reads: a placed pair is a known offset (10x weight in the relaxation), a "no overlap" pair is the row
  `A B nan nan no overlap`, and translate drops that pair's measured offset. Changing the CSV changes its checksum, so
  the next Translate rebuilds the mosaic.
  1. `crosscheck_pairs.py` on the current Translated layout; optionally `breakdown.py split` (fragments.json).
  2. `pair_rounds.py plan <config.json>` (with `RESCUE_SECTION_DIR` / `RESCUE_FILTER` set as for crosscheck, so it
     can phase-correlate): the next round (at most 24 pairs). Every fragment not linked to the main body gets
     evenly spaced independent pairs (no shared tile) on one boundary, a single tile 1; versions `stage`,
     `phase correlation <NCC>` and `layout` (only when the layout overlaps the two tiles). Then
     `build_questions.py <out>/round_NN.spec.json` and `review_client.py submit <out>/round_NN`.
     plan reads the review site's answer history first (James, 2026-12-08; `REVIEW_KIT_URL`, stops if unreadable): it
     never asks a pair he answered, or one crossing a piece he placed; carries answers missing from the CSV into the
     answers file; holds a stale piece placement, or a single derived row, under newer answers for James; leaves a
     pair an open question asks waiting on it, and carries no rows of an answer an open question re-asks; re-asks
     pairs whose tiles were reimported from his offset; and prints those counts. Rules: `pair_rounds.py` docstring, "Answer history first".
     It keeps every "no overlap" (a piece's covers its Stage edge pairs) as `nan nan` rows, re-asking one only when
     a layout newer than the answer overlaps the tiles and `ncc_at_layout` passes the calibrated threshold; honours
     pairs the answers file marks `"held"`; and prints one decision line per piece-edge pair (with its px off the
     layout). An open pair re-ask makes only its pair wait; an overlap above 80% of a tile is flagged "possible duplicate".
     Post each pair question as soon as it is ready, at most 24 open, and keep the old questions open until their
     replacements are posted (James, 2026-12, relayed by Build2 RC RC1).
     When he answers an approval "needs work" and marks overlaps, ask exactly those pairs, also ones his earlier
     marks cut: the newer answer wins.
  3. `review_client.py answers --batch <batch>-rNN > answers.jsonl`, then `pair_rounds.py collect <config.json>
     answers.jsonl` (placed or version → offset; no overlap; remove → the tile is left out; unsure and the rest are
     asked again later, at most twice). Read every note it prints.
  4. `pair_rounds.py offsets <config.json>` writes the CSV (rows it wrote before are rewritten; hand rows stay).
  5. Re-run Translate through the pipeline (`nornir-build` on the copy), crosscheck the new layout, and go back to 2.
     `pair_rounds.py status <config.json>` says how many tiles are linked to the body, which groups are open, and
     "ready: rerun Translate, then crosscheck" once every tile is linked.
  Groups with nothing left to ask are listed as stuck: prune or remove them, or one small `layout_merge` question if
  they are multi-tile.

  **Start, spacing and settling** (James, 2026-12-03: "I'd like it if for pairs, phase correlation could be run and
  the suggested offset be the starting point. Run with no limits on min overlap or max overlap"; "If the phase
  correlation is not reasonably higher than stage placement in terms of the overall phase correlation scores of the
  mosaic, then use stage placement when prompting for pairs"; "Large fragments accumulate warping errors that mean two
  attachments at opposite ends can vary widely. We probably want a selection of evenly spaced attachments to feed
  into the relaxation algorithm to distribute the error across many tiles instead of a single overlap"). Each asked
  pair is phase-correlated at the crosscheck's ds (16; 4 for QuantMean) (nornir's FFT phase correlation, no overlap limits), and the peak and the Stage
  offset are scored with crosscheck's masked NCC. The question starts at the peak only when its NCC clears the
  section's trust threshold for its overlap and beats stage by the section's margin (null p99 minus null median of
  that bin, at least 0.1; RC2 1240: 0.22-0.28); otherwise at stage, and the description says which and why. A layout
  that puts the tiles far apart is not shown (q000652, RC3 1506: the layout start (-6998, -6252) put 654 and 655 far
  apart; stage (-3604, 0) was right). A boundary gets about one pair per 4 tiles along it (2-6), spread by
  farthest-point sampling, the clearest pair at each spot. It is settled with 2 answers when they agree within 150
  px, with 3+ when every answer lies within 150 px of the linear trend of the others along the boundary (a smooth
  warp is fine; an outlier is not, and gets one more pair beside it). Every answer stays its own ManualOffsets row, so
  translate's relaxation spreads the error. Rules and numbers: `pair_rounds.py` docstring.

  **Trust is calibrated per section.** `crosscheck_pairs.py` writes `stage_dist`; pairs more than 1.5 Stage pitches
  apart never overlapped, so they are the section's null. Trust asks whether the NCC at the layout's placement is
  high enough, so its null is each far pair scored at a near pair's layout offset (`null_ncc`, `null_frac`), not the
  far pairs' best over the whole NCC map (`best_ncc`): that is a maximum over every placement and sits far higher
  (RC3-v2 1506, crushed: best p99 0.82, which 5 of James's 19 placements cleared, and breakdown left 726 single
  tiles of 868; at join placements the far pairs reach p99 0.33 on 1619 and 0.68 on 1506's smooth tiles). `breakdown.py` and `pair_rounds.py` trust a join only at or above the placement null's p99
  for its overlap_frac (bins <0.07, 0.07-0.10, 0.10-0.15, >=0.15, never below 0.5), and print which rule they used.
  The best-over-the-map null still gates pair_rounds' phase-correlation start and breakdown's proposals, whose peaks
  may lie anywhere. A TSV without `null_ncc` (before 2026-12-05, or RC3's `crosscheck_peak2_local.py`) trusts at the
  fixed 0.5: rerun `crosscheck_pairs.py`. Each round, read `pair_rounds.py status`'s calibration line: James's placements
  should sit high in the null, and any 'no overlap' answer on a trusted join means the rule is too loose. Investigate
  that before the next round. `calibrate.py <config.json>` gives the full table; set
  `RESCUE_SECTION_DIR`/`RESCUE_FILTER` to score placements the layout doesn't match yet.
- **Breakdown loop for misjoined sections** (James, 2026-12-02: "a consistent approach, one that continues to break
  down the problem until we can start rebuilding, with as much automation help as possible without introducing
  mistakes"). `scripts/breakdown.py` (rules in its docstring):
  1. `crosscheck_pairs.py` on the current layout (on a section whose translate is unusable, start from the best
     earlier layout, e.g. a 2022 Translated_Prune, plus Stage for the rest, as RC3 did for 1619).
  2. `breakdown.py split <tsv> fragments.json`: fragments = groups of links: trusted joins (strong peak, layout
     scores as well, peak on the layout) and James's placed ManualOffsets rows that the layout honours (layout offset
     within 150 px of the row). It prints placed rows the layout does not honour; they stay untrusted. "nan nan" rows
     (no overlap, cuts) are never links. The CSV is the pair_rounds config's `offsets_csv`, else
     `RESCUE_SECTION_DIR/Translated_Prune_ManualOffsets.csv`. On RC3-v2 1619 trust alone scattered the seed's 99-tile
     body over 18 fragments (body 41); with his 170 placed rows the body is 73 (2026-12-05).
  3. `breakdown.py propose <tsv> fragments.json proposals.json`: merges that two or more strong joins agree on and
     none contradicts. Never apply them unasked.
  4. A few multi-tile fragments (at most 8 movable, no single tiles): one `layout_merge_batch.py` question, the largest
     fragment fixed, the others movable, the proposals as a version "automatic" next to "layout", so a right proposal
     is one click. More fragments or loose tiles: adjacent-pair rounds (`pair_rounds.py`, above) into
     ManualOffsets.csv and Translate, instead.
  5. Apply his `placed` / `version` answer (or re-run Translate with the new offsets), then go back to 1 with the new
     layout.
  6. "not aligned" on a fragment (or `unsure` saying part of it is wrong): `breakdown.py split <tsv> fragments.json
     <name>` halves it at its weakest joins (no part keeps over half its tiles: a binary search for the
     bad seams). In the next round's question all its parts are movable except one anchor: the part his note says
     is right, else the largest.
     A single tile cannot be misjoined, so the loop always ends; a single tile goes to the pair rounds.
     When his answer shows where it is wrong (the question's region, or bad-seam marks: `data.marks[].tiles`), pass
     those tiles instead: `breakdown.py split <tsv> fragments.json f002:55,56,87` cuts only the links touching
     them and leaves the rest whole (James, 2026-12-03). Don't keep a marked join because it scores well: he saw it wrong.
     A fragment's links are all its neighbour pairs (layout or Stage, no diagonals), not only trusted joins: its
     membership says its tiles are right together. So cutting a few `a-b` joins usually leaves it one fragment (the
     `nan` rows still drop those offsets); a real cut needs a line across it. Breakdown finds the Stage mosaic in a
     pair_rounds config naming the TSV, or `RESCUE_SECTION_DIR/Stage.mosaic`, and fills `stage_dist` from it.
  7. "Cut at marks and redo" (`approve_images` `cut`, or marks/lines on `needs work`; James, 2026-12-03, q000702):
     save the question (`curl <server>/api/questions/<qid>` or an `answers --context` line) and run
     `breakdown.py seams <tsv> fragments.json <answer.json>`. It cuts `data.cuts` (his marks' two nearest tiles and
     the neighbour joins his lines cross, resolved by the page) plus every crosscheck join whose centre segment
     crosses a line, prints the `split` targets (`f001:9-10,28-45`: joins; `split` takes `a-b` items as well as tile
     numbers) and the ManualOffsets rows `a b nan nan` (comment `cut by James qNNN`): add those so Translate drops
     the measured offsets, then redo translate, relax and grid-refine on the pieces. A line that crosses no join is
     reported and cuts nothing. The frames need `tile_centres` (build_questions.py frame `"mosaic"`).
  Same rules for every section; report each round as open fragments, largest sizes and proposals accepted.
- **After a `mismerge` answer** (James, 2026-12-02: "I'd like a follow up where I manually place the overlapping
  tiles, then you generate a new translate layout. While this is happening, remove other questions I have not
  answered that are likely involved in the mis-merge and will possibly be fixed by the new layout."):
  0. Better: give candidate questions `payload.seams` (each seam between two tiles: `label` "886|899", `point` its
     middle in full-res frame [y, x], `frame` when it differs per candidate, `a`/`b` the two tiles' frames, `start`
     their current offset). Then his marks open a placement per seam on the page (item 101, 2026-12-02) and the
     `mismerge` answer carries `placements` [{seam, answer, transform}]; re-translate from those (step 3).
  1. Without `seams`: post one `image_overlap` per marked seam (the two tiles, with `hires`), `parent` = the mismerge question.
     Map each mark to the nearest seam between two tiles in that frame. Older candidate questions have no marks;
     there, take the edges from his note ("top edge", "bottom left").
  2. Withdraw the open questions in that region that the new layout will redo, and say which ones in the follow-ups'
     description.
  3. Re-translate with his placements fixed. Then ask again about the region's seams on the new layout.
