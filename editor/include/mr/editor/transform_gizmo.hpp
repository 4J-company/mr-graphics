#ifndef MR_EDITOR_TRANSFORM_GIZMO_HPP_
#define MR_EDITOR_TRANSFORM_GIZMO_HPP_

#include "renderer/window/presenter.hpp"

namespace mr::editor {

enum class GizmoOperation {
  Translate,
  Rotate,
  Scale,
};

enum class GizmoMode {
  Local,
  World,
};

// Draws ImGuizmo into the current ImGui frame over the scene viewport.
// Matrices are mr::Matr4f (row-major); conversion to ImGuizmo is internal.
class TransformGizmo {
public:
  bool visible() const noexcept { return _visible; }
  void visible(bool value) noexcept { _visible = value; }

  GizmoOperation operation() const noexcept { return _operation; }
  void operation(GizmoOperation value) noexcept { _operation = value; }

  GizmoMode mode() const noexcept { return _mode; }
  void mode(GizmoMode value) noexcept { _mode = value; }

  // True if the last on_update() call modified the matrix.
  bool edited() const noexcept { return _edited; }

  // True while the user is dragging the gizmo (block camera look).
  bool using_gizmo() const noexcept { return _using; }

  // view = camera.cam().perspective(), proj = camera.cam().frustum().
  // matrix is read/written as the model world transform.
  void on_update(const mr::graphics::SceneViewport &viewport,
                 const mr::Matr4f &view,
                 const mr::Matr4f &proj,
                 mr::Matr4f &matrix);

private:
  GizmoOperation _operation = GizmoOperation::Translate;
  // World axes match the engine camera up; Local follows a possibly rotated mesh node.
  GizmoMode _mode = GizmoMode::World;
  bool _visible = true;
  bool _edited = false;
  bool _using = false;
};

} // namespace mr::editor

#endif // MR_EDITOR_TRANSFORM_GIZMO_HPP_
