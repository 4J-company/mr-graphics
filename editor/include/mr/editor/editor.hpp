#ifndef MR_EDITOR_EDITOR_HPP_
#define MR_EDITOR_EDITOR_HPP_

#include <memory>
#include <vector>

#include "mr/editor/panel.hpp"
#include "mr/editor/render_options_panel.hpp"
#include "mr/editor/stats_panel.hpp"

#include "renderer/window/presenter.hpp"

namespace mr {
inline namespace graphics {
  class OverlayHooks;
  class RenderContext;
  class Window;
}
}

namespace mr::editor {

// High-level editor owner, peer to mr::graphics::Scene in app code.
// Mutate via create_* / remove; call update() each frame before render().
class Editor {
public:
  static std::unique_ptr<Editor> create(mr::graphics::OverlayHooks &hooks);

  Editor(const Editor &) = delete;
  Editor &operator=(const Editor &) = delete;
  Editor(Editor &&) = delete;
  Editor &operator=(Editor &&) = delete;
  ~Editor();

  StatsPanel & create_stats_panel();
  RenderOptionsPanel & create_render_options_panel();

  void remove(Panel &panel);

  // Builds ImGui widgets from public engine state and publishes draw data
  // through OverlayHooks for the upcoming light/overlay pass.
  void update(mr::graphics::RenderContext &render_context);

  // Central dock-node rect for the 3D scene (window-local). Updated each update().
  // Apply to Presenter::scene_viewport() before render().
  mr::graphics::SceneViewport scene_viewport() const noexcept { return _scene_viewport; }

  mr::graphics::OverlayHooks & hooks() noexcept { return *_hooks; }
  const mr::graphics::OverlayHooks & hooks() const noexcept { return *_hooks; }

private:
  explicit Editor(mr::graphics::OverlayHooks &hooks);

  void init_imgui();
  void shutdown_imgui();
  void draw_dockspace();
  void setup_default_dock_layout(unsigned int dockspace_id);
  void draw_panels(mr::graphics::RenderContext &render_context);

  mr::graphics::OverlayHooks *_hooks = nullptr;
  std::vector<std::unique_ptr<Panel>> _panels;
  mr::graphics::SceneViewport _scene_viewport {};
  bool _imgui_initialized = false;
};

} // namespace mr::editor

#endif // MR_EDITOR_EDITOR_HPP_
