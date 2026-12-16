# mr-editor Design

## Goal

Add a Scene-like editor layer (`mr::editor`) as a separate CMake target that consumes public overlay hooks from `mr-graphics-lib`. First milestone: debug overlay (stats + render options) with Hazelnut (Hazel) dark theme. ImGuizmo is deferred to a documented extension point only.

## Architecture

- **`mr::graphics::OverlayHooks`** (in `mr-graphics-lib`): public integration hooks for frame overlay recording, GLFW/Vulkan accessors, input capture flags, and a post-widgets extension callback (future ImGuizmo).
- **`mr::editor::Editor`** (target `mr-editor`): high-level owner of panels; `create_*` / `remove` / `update` mirror `Scene`.
- Engine does not depend on `mr-editor`.

## Scene subsection present

`Presenter` exposes `SceneViewport` (offset + extent). Default is full presenter surface. `RenderContext::render` sizes internal targets to the scene viewport extent and draws the light pass with viewport/scissor set to that rectangle so the rest of the swapchain/window remains free for editor chrome.

## Naming

Namespace/target: `mr::editor` / `mr-editor` only. No `Ui` / `::ui` type or namespace names. Engine hook type: `OverlayHooks`.

## Out of scope (v1)

- ImGuizmo dependency
- Full docking editor shell
- Offscreen viewport texture / ImGui image display
