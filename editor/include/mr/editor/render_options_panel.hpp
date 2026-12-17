#ifndef MR_EDITOR_RENDER_OPTIONS_PANEL_HPP_
#define MR_EDITOR_RENDER_OPTIONS_PANEL_HPP_

#include "mr/editor/panel.hpp"

namespace mr::editor {

class RenderOptionsPanel final : public Panel {
public:
  const char * name() const noexcept override { return "Render Options"; }
  void on_update(mr::graphics::RenderContext &render_context) override;
};

} // namespace mr::editor

#endif // MR_EDITOR_RENDER_OPTIONS_PANEL_HPP_
