---
name: pyre-stos-rigid-transform-ui
description: >-
  Documents Pyre STOS rigid-transform UI semantics across Source (mapped),
  Target (control), and Composite views: command space, registration vs
  display strategy, interactive-edit freeze rules, cross-view sync, and repaint.
  Use when editing rigid translate/rotate/zoom in nornir-pyre, debugging view
  mismatch, or before changing transformcontroller, transform_display,
  imagetransformview, texture_shader, or navigation commands.
---

# Pyre STOS rigid transform UI

One **shared** `TransformController` / `IRigidTransform` model drives all STOS windows. Display is
resolved by **`RigidDisplayStrategy`** (`pyre/controllers/transform_display.py`): **model-authoritative**
matrices from `forward_matrix`; gesture snapshots only **freeze the non-editing layer** during a drag
or wheel notch.

## Vocabulary

| Term | Meaning |
|------|---------|
| **Space.Source** | Mapped / moving image native coordinates (`SourcePoints`) |
| **Space.Target** | Control / reference image native coordinates (`TargetPoints`) |
| **ViewType.Source** | Standalone mapped-image panel (`Space.Source` commands) |
| **ViewType.Target** | Standalone control-image panel (`Space.Target` commands) |
| **ViewType.Composite** | Overlay in target display space (`Space.Source` commands for rigid) |
| **Registration** | `TransformModel` fields: `angle`, `target_offset`, `source_space_center_of_rotation`, `forward_matrix` |
| **Display strategy** | `TransformDisplayStrategy.resolve_draw_state()` — GPU uniforms per panel pass |

Composite overlay shader colors: **magenta = source**, **green = target**.

### Composite display invariant

- **Target layer**: native target coordinates; does not move on screen.
- **Source layer**: warped into target display space; moves during alignment.
- **Camera `lookat`** (mesh / grid / RBF): stored in source space and drawn at
  `Transform(lookat)`. Pan converts display deltas with the inverse of the forward
  warp's local Jacobian (`apply_composite_display_pan_delta`), never an
  `InverseTransform` solve per move; plain translate when that Jacobian is degenerate.

### Image tile mesh (mesh / grid / RBF)

| View | Tile mesh | Draw tween |
|------|-----------|------------|
| Target panel | Static quads (native target) | `Space.Target` |
| Source panel | Static quads (native source) | `Space.Source` |
| Composite target FBO | Static quads | `Space.Target` |
| Composite source FBO | Deformable CP mesh (`warp_into_target_display`) | `Space.Source` (tween 0 → TargetPoints) |

**Tears** (`TransformController.mesh_display`, display only): while the user has drawn tear lines, the Composite
source FBO uses `views/cut_tiles.py` instead of the deformable CP mesh. It draws the control-point triangles left by
`mesh_tears.cut_mesh`, and every window's mesh lines show those same triangles. The transform model never changes.
Caching: `MeshDisplayState.cut_mesh` answers from its cache until `tile_mesh_cache.generation` changes, then
`MeshCutter` re-tests only what the edit can affect and returns the same `CutMesh` object when the result is the same;
clipped tiles are cached against that object. Tears are saved beside the `.stos` (`tears_file.py`), so every code path
that opens a `.stos` calls `mesh_display.open_stos` before installing its transform.

The installed Pyre has no CuPy, and host meshes gain virtual corner points at the end of the point array during a drag
(`_inject_virtual_boundary_points`). Test display changes with `cupy` and `cupyx` blocked as well as with a GPU.

During control-point drag, patch existing tile-mesh **Target XY** from live `TargetPoints` (grid: bilinear lattice; mesh: source Delaunay). Do **not** call `Transform()` / rebuild interpolators / Delaunay on mouse-move; full remesh runs on mouse-up.

Texture shader: `mix(target_pos, source_pos, tween)` with packed `(TargetPoints, SourcePoints)`. **Do not** draw the Target image with a CP warp mesh: moving `TargetPoints` folds Delaunay and shatters the green layer.

### Control point space (mesh / grid / RBF)

Pyre `Space.Source` = `SourcePoints` and `Space.Target` = `TargetPoints` (registration column names). `MovePoint`, `GetPoints`, `SetPoint`, `ControlPointMap`, control-point glyph tween, `NearestPoint`, `TryDrag`, and `Translate` (`TranslateWarped` / `TranslateFixed`) all use this mapping.

- **GL buffer:** columns `0:2` = `TargetPoints`, `2:4` = `SourcePoints` (registration convention). Shader `mix(point_source_offset, point_target_offset, tween)` gives **tween 0 → SourcePoints**, **tween 1 → TargetPoints**. `shader_tween_for_panel_space`: Source panel → 0.0; Target panel → 1.0. Composite mesh/grid draws `Transform(SourcePoints)` in display space (tween 0, source columns overridden).
- **Shared buffer:** all STOS panels share one control-point GL buffer per `TransformController`; composite draw must re-sync from `controller.points` after override (never restore already-swapped XY through the `PointView.points` getter/setter).
- **Composite hit-test (mesh/grid):** uses **target display space** at `Transform(SourcePoints)` via `composite_display.py`; `ControlPointMap` special-cases `ViewType.Composite`. Composite CP drags apply deltas in **Target** space (`TranslateControlPointCommand._edit_space_for_translate`) because glyphs are display-space and grid transforms only edit `TargetPoints`.

Rigid model API (imageregistration); Pyre STOS runtime model is `CenteredSimilarity2DTransform`:

- `TranslateWarped(offset)`: move mapped section in target space
- `TranslateFixed(offset)`: move control/reference in target space
- `RotateSourcePoints` / `RotateFixedAboutSourcePoint`: source vs composite pivot rotation

## Expected user-visible behavior (product invariants)

1. **Single transform**: translate/rotate in any view updates the same registration.
2. **Composite is the alignment truth check**: source and target overlays should match the standalone panels.
3. **Composite default adjusts the mapped (source) layer**: the source overlay warped into target space moves; the target reference stays static. On mouse-up after rigid translate, rebase composite `camera.lookat` so target-display framing does not snap onto the moved source (`display_lookat_for_composite` while frozen → `lookat_from_display_position` after `end_interactive_edit`).
4. **Which layer moves** (rigid):
   - **Composite + translate/rotate** → **source overlay** moves; **target layer frozen** during the gesture.
   - **Source panel + translate** → mapped layer moves (`TranslateWarped`).
   - **Target panel** → whole-layer translate/rotate **blocked** for rigid/grid.
   - **Rigid rotation** → **Composite window only** (`rigid_rotation_locked`).
5. **Rotation pivot** (rigid, composite): Ctrl+scroll passes the **source-space cursor** (`point_pair.source`, already `InverseTransform(display)`) to `Rotate`; `TransformController` calls `RotateFixedAboutSourcePoint` to pin `Transform(pivot)` in target space.
6. **Relative scale**: Shift+scroll on composite/source when the model is `CenteredSimilarity2DTransform` (≈2% per notch). **Alt+Shift+scroll** is the fine version (≈0.5% per notch), mirroring Ctrl+Shift vs Ctrl for rotation. Windows menu-bar Alt activation is swallowed on `PyreWindowBase` so the wheel stays on the GL view. Pivot is the **source-space cursor** (`point_pair.source`); `ScaleWarped` calls `ScaleWarpedAboutSourcePoint` (do not InverseTransform again). Composite then adjusts camera lookat so the pinned target point stays under the cursor.
7. **Zoom**: mouse wheel without Ctrl/Shift zooms about the cursor.

## Command routing

| Window | `view_type` | Command `space` | Rotate (rigid) | Translate API |
|--------|-------------|-----------------|----------------|---------------|
| Source | Source | Source | **Blocked** | `TranslateWarped` |
| Target | Target | Target | **Blocked** | `TranslateFixed` (blocked) |
| Composite | Composite | **Source** | `RotateFixedAboutSourcePoint` | `TranslateWarped` |

Non-rigid transforms use **`MeshLikeDisplayStrategy`** (Delaunay tile path).

## Shader uniforms (rigid)

| Uniform | Semantics |
|---------|-----------|
| `rigid_native_is_target` | Target-slot image drawn in native target coords |
| `rigid_source_in_target_display` | Composite: warp source FBO into target display space |
| `rigid_source_display_matrix` / `rigid_target_display_matrix` | Gesture overlay matrices |

## Related files

- `pyre/controllers/transformcontroller.py` — Space routing
- `pyre/controllers/transform_display.py` — `RigidDisplayStrategy`, freeze logic
- `pyre/views/composite_display.py` — target display space helpers
- `pyre/views/compositetransformview.py` — dual FBO composite draw
- `pyre/gl_engine/shaders/texture_shader.py` — rigid uniforms
- `pyre/transform_edit_policy.py` — panel lock helpers

## Convert to grid

`ConvertToGridDialog` offers **by spacing** (Y/X spacing between control points) or **by dimensions** (rows/columns). Do not expose refine-grid `cell_size` for conversion; pass `grid_spacing` or `grid_dims` to `ConvertTransform`.
