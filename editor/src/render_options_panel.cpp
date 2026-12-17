#include <system.hpp>

#include "mr/editor/render_options_panel.hpp"

#include <imgui.h>

#include "renderer/window/render_context.hpp"
#include "renderer/window/render_context_options.hpp"

namespace {

bool toggle_option(mr::graphics::RenderOptions &options, mr::graphics::RenderOptions flag, const char *label)
{
  bool enabled = mr::graphics::is_render_option_enabled(options, flag);
  if (ImGui::Checkbox(label, &enabled)) {
    if (enabled) {
      options = options | flag;
    } else {
      options = mr::enum_cast<mr::graphics::RenderOptions>(
        mr::enum_cast(options) & ~mr::enum_cast(flag));
    }
    return true;
  }
  return false;
}

} // namespace

void mr::editor::RenderOptionsPanel::on_update(mr::graphics::RenderContext &render_context)
{
  if (!visible()) {
    return;
  }

  auto &config = render_context.config();
  ImGui::SetNextWindowPos(ImVec2(8.f, 280.f), ImGuiCond_FirstUseEver);
  ImGui::SetNextWindowSize(ImVec2(340.f, 320.f), ImGuiCond_FirstUseEver);
  if (!ImGui::Begin(name(), &visibility())) {
    ImGui::End();
    return;
  }

  toggle_option(config.options, mr::graphics::RenderOptions::DisableCulling, "Disable culling");
  toggle_option(config.options, mr::graphics::RenderOptions::DisableOcclusionCulling, "Disable occlusion culling");
  toggle_option(config.options, mr::graphics::RenderOptions::EnableVsync, "Enable vsync");
  toggle_option(config.options, mr::graphics::RenderOptions::EnableCullingStats, "Enable culling stats");
  toggle_option(config.options, mr::graphics::RenderOptions::EnableCullingVisualiztion, "Enable culling visualization");
  toggle_option(config.options, mr::graphics::RenderOptions::HashColoring, "Hash coloring");
  toggle_option(config.options, mr::graphics::RenderOptions::MsocWithHizCoarseCheck, "MSOC + HiZ coarse");
  toggle_option(config.options, mr::graphics::RenderOptions::OcDrawAlways, "OC draw always");

  ImGui::Separator();

  int bounds_state = static_cast<int>(config.bounds_state);
  const char *bounds_items[] = {
    "Disable",
    "Bound boxes",
    "Bound box rectangles",
    "Bound spheres",
    "Bound sphere rectangles",
    "Dynamic best",
    "Dynamic best rectangles",
  };
  if (ImGui::Combo("Bounds state", &bounds_state, bounds_items, IM_ARRAYSIZE(bounds_items))) {
    config.bounds_state = static_cast<mr::graphics::RenderBoundsState>(bounds_state);
    render_context.render_bounds_state(config.bounds_state);
  }

  int oc_bounds = static_cast<int>(config.oc_bounds);
  const char *oc_bounds_items[] = {"Box", "Sphere", "Dynamic best", "Both"};
  if (ImGui::Combo("OC bounds", &oc_bounds, oc_bounds_items, IM_ARRAYSIZE(oc_bounds_items))) {
    config.oc_bounds = static_cast<mr::graphics::OcclusionCullingBounds>(oc_bounds);
  }

  int oc_type = static_cast<int>(config.oc_type);
  const char *oc_type_items[] = {"Two-phase HiZ", "Masked software", "MSOC adaptive tile"};
  if (ImGui::Combo("OC type", &oc_type, oc_type_items, IM_ARRAYSIZE(oc_type_items))) {
    config.oc_type = static_cast<mr::graphics::OcclusionCullingType>(oc_type);
  }

  ImGui::End();
}
