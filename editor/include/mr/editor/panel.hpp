#ifndef MR_EDITOR_PANEL_HPP_
#define MR_EDITOR_PANEL_HPP_

#include <string>

namespace mr {
inline namespace graphics {
  class RenderContext;
}
}

namespace mr::editor {

class Panel {
public:
  virtual ~Panel() = default;

  virtual const char * name() const noexcept = 0;
  virtual void on_update(mr::graphics::RenderContext &render_context) = 0;

  bool visible() const noexcept { return _visible; }
  void visible(bool value) noexcept { _visible = value; }
  bool & visibility() noexcept { return _visible; }

private:
  // Closed until opened from Window menu (or by the host).
  bool _visible = false;
};

} // namespace mr::editor

#endif // MR_EDITOR_PANEL_HPP_
