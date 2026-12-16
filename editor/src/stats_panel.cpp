#include <system.hpp>

#include "mr/editor/stats_panel.hpp"

#include <imgui.h>

#include "renderer/window/render_context.hpp"

void mr::editor::StatsPanel::on_update(mr::graphics::RenderContext &render_context)
{
  if (!visible()) {
    return;
  }

  const auto &stat = render_context.prev_stat();
  ImGui::SetNextWindowPos(ImVec2(8.f, 8.f), ImGuiCond_FirstUseEver);
  ImGui::SetNextWindowSize(ImVec2(340.f, 260.f), ImGuiCond_FirstUseEver);
  if (!ImGui::Begin(name(), &visibility())) {
    ImGui::End();
    return;
  }

  ImGui::Text("Frame: %u", stat.frame_number);
  ImGui::Text("CPU: %.2f ms (%.1f FPS)", stat.cpu_time_ms, stat.cpu_fps);
  ImGui::Text("GPU: %.2f ms (%.1f FPS)", stat.gpu_time_ms, stat.gpu_fps);
  ImGui::Separator();
  ImGui::Text("Render CPU: %.2f ms", stat.render_cpu_time_ms);
  ImGui::Text("Shading GPU: %.2f ms", stat.shading_gpu_time_ms);
  ImGui::Text("Models GPU: %.2f ms", stat.models_gpu_time_ms);
  ImGui::Text("Culling GPU: %.2f ms", stat.culling_gpu_time_ms);
  ImGui::Text("Late culling GPU: %.2f ms", stat.late_culling_gpu_time_ms);
  ImGui::Text("Occlusion culling GPU: %.2f ms", stat.occlusion_culling_gpu_time_ms);
  ImGui::Separator();
  ImGui::Text("Vertices: %llu", static_cast<unsigned long long>(stat.vertexes_number));
  ImGui::Text("Triangles: %llu", static_cast<unsigned long long>(stat.triangles_number));

  if (stat.total_objects_number > 0) {
    ImGui::Separator();
    ImGui::Text("Objects: %u", stat.total_objects_number);
    ImGui::Text("Outside frustum: %u", stat.outside_frustum_objects_number);
    ImGui::Text("Occluded: %u", stat.occluded_objects_number);
    ImGui::Text("Visible: %u", stat.visible_objects_number);
    ImGui::Text("OC accuracy: %.2f", stat.occlusion_culling_accuracy);
  }

  ImGui::End();
}
