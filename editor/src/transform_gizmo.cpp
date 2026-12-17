#include <system.hpp>

#include "mr/editor/transform_gizmo.hpp"

#include <imgui.h>
#include <ImGuizmo.h>

namespace {

// Camera view/proj: Matr row memory matches the UBO upload. GLSL (and ImGuizmo
// reading the same float[16] as column-major) both see transpose(CPU), which is
// the conventional OpenGL view/proj this engine intends. Flat copy is correct.
void camera_to_gizmo(const mr::Matr4f &engine, float out[16]) noexcept
{
  for (int row = 0; row < 4; ++row) {
    for (int column = 0; column < 4; ++column) {
      out[row * 4 + column] = engine[row][column];
    }
  }
}

// Model transforms match importer/simple_bench: mathematical OpenGL (translation
// in column 3). Pack/unpack that matrix to ImGuizmo's column-major float[16].
void model_to_gizmo(const mr::Matr4f &engine, float out[16]) noexcept
{
  for (int row = 0; row < 4; ++row) {
    for (int column = 0; column < 4; ++column) {
      out[column * 4 + row] = engine[row][column];
    }
  }
}

void gizmo_to_model(const float in[16], mr::Matr4f &engine) noexcept
{
  engine = mr::Matr4f {
    in[0], in[4], in[8], in[12],
    in[1], in[5], in[9], in[13],
    in[2], in[6], in[10], in[14],
    in[3], in[7], in[11], in[15],
  };
}

ImGuizmo::OPERATION to_imguizmo(mr::editor::GizmoOperation operation) noexcept
{
  switch (operation) {
    case mr::editor::GizmoOperation::Rotate: return ImGuizmo::ROTATE;
    case mr::editor::GizmoOperation::Scale: return ImGuizmo::SCALE;
    case mr::editor::GizmoOperation::Translate:
    default: return ImGuizmo::TRANSLATE;
  }
}

ImGuizmo::MODE to_imguizmo(mr::editor::GizmoMode mode) noexcept
{
  return mode == mr::editor::GizmoMode::World ? ImGuizmo::WORLD : ImGuizmo::LOCAL;
}

} // namespace

void mr::editor::TransformGizmo::on_update(const mr::graphics::SceneViewport &viewport,
                                           const mr::Matr4f &view,
                                           const mr::Matr4f &proj,
                                           mr::Matr4f &matrix)
{
  _edited = false;
  _using = false;

  if (!_visible) {
    return;
  }

  const auto extent = viewport.resolve_extent({
    static_cast<uint32_t>(ImGui::GetIO().DisplaySize.x),
    static_cast<uint32_t>(ImGui::GetIO().DisplaySize.y),
  });
  if (extent.width == 0 || extent.height == 0) {
    return;
  }

  if (!ImGui::GetIO().WantCaptureKeyboard) {
    if (ImGui::IsKeyPressed(ImGuiKey_W)) {
      _operation = GizmoOperation::Translate;
    }
    if (ImGui::IsKeyPressed(ImGuiKey_E)) {
      _operation = GizmoOperation::Rotate;
    }
    if (ImGui::IsKeyPressed(ImGuiKey_R)) {
      _operation = GizmoOperation::Scale;
    }
  }

  float view16[16];
  float proj16[16];
  float matrix16[16];
  camera_to_gizmo(view, view16);
  camera_to_gizmo(proj, proj16);
  model_to_gizmo(matrix, matrix16);

  // Do not flip proj Y here. ImGuizmo maps OpenGL NDC into ImGui's Y-down
  // screen space; the engine's `gl_Position.y = -y` does the same for Vulkan,
  // so an extra proj[5] *= -1 inverted the gizmo axes on screen.

  ImGui::SetNextWindowPos(ImVec2(static_cast<float>(viewport.x), static_cast<float>(viewport.y)));
  ImGui::SetNextWindowSize(ImVec2(static_cast<float>(extent.width), static_cast<float>(extent.height)));
  ImGui::PushStyleVar(ImGuiStyleVar_WindowPadding, ImVec2(0.f, 0.f));
  constexpr ImGuiWindowFlags host_flags =
    ImGuiWindowFlags_NoTitleBar | ImGuiWindowFlags_NoResize | ImGuiWindowFlags_NoScrollbar |
    ImGuiWindowFlags_NoCollapse | ImGuiWindowFlags_NoBackground | ImGuiWindowFlags_NoSavedSettings |
    ImGuiWindowFlags_NoFocusOnAppearing | ImGuiWindowFlags_NoBringToFrontOnFocus |
    ImGuiWindowFlags_NoNav | ImGuiWindowFlags_NoInputs;
  ImGui::Begin("##mr-editor-gizmo-host", nullptr, host_flags);
  ImGui::PopStyleVar();

  ImGuizmo::SetOrthographic(false);
  ImGuizmo::SetGizmoSizeClipSpace(0.15f);
  ImGuizmo::SetDrawlist(ImGui::GetForegroundDrawList());
  ImGuizmo::SetRect(ImGui::GetWindowPos().x, ImGui::GetWindowPos().y,
                    ImGui::GetWindowWidth(), ImGui::GetWindowHeight());

  const bool changed = ImGuizmo::Manipulate(
    view16, proj16, to_imguizmo(_operation), to_imguizmo(_mode), matrix16);
  _using = ImGuizmo::IsUsing() || ImGuizmo::IsOver();
  if (changed) {
    gizmo_to_model(matrix16, matrix);
    _edited = true;
  }

  ImGui::End();
}
