# mr-editor Design

## Goal

Add a Scene-like editor layer (`mr::editor`) as a separate CMake target that consumes public overlay hooks from `mr-graphics-lib`. Debug overlay (stats + render options) with Hazelnut (Hazel) dark theme, hosted in an ImGui docking shell whose central node drives the 3D `SceneViewport`. Transform manipulation via ImGuizmo (`TransformGizmo`, W/E/R).

## Architecture

- **`mr::graphics::OverlayHooks`** (in `mr-graphics-lib`): public integration hooks for frame overlay recording, GLFW/Vulkan accessors, input capture flags, and a post-widgets extension callback (future ImGuizmo).
- **`mr::editor::Editor`** (target `mr-editor`): high-level owner of panels; `create_*` / `remove` / `update` mirror `Scene`. Owns the dockspace host and exposes `scene_viewport()` from the central dock node each frame. Optional `TransformGizmo` draws during `update()` (ImGui draw list) when view/proj/matrix are provided.
- Engine does not depend on `mr-editor`.

## Scene subsection present

`Presenter` exposes `SceneViewport` (offset + extent). Default is full presenter surface. `RenderContext::render` sizes internal targets to the scene viewport extent and draws the light pass with viewport/scissor set to that rectangle so the rest of the swapchain/window remains free for editor chrome.

## Docking shell

- ImGui docking enabled; full-viewport dockspace host with `PassthruCentralNode` so camera input reaches the scene when the pointer is over the central node.
- Default first-run layout: left column split into Stats (top) and Render Options (bottom); center reserved for the 3D scene.
- App code applies `editor->scene_viewport()` to the presenter before `render()`.

## Naming

Namespace/target: `mr::editor` / `mr-editor` only. No `Ui` / `::ui` type or namespace names. Engine hook type: `OverlayHooks`.

## Out of scope (current)

- Object picking / multi-selection
- Offscreen viewport texture / ImGui image display
