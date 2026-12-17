#include <system.hpp>

#include <optional>
#include <print>

#include <mr/editor/editor.hpp>

#include "scene/scene.hpp"
#include "renderer/window/render_context.hpp"
#include "render_options/render_options.hpp"

int main(int argc, const char **argv)
{
  auto options_opt = mr::CliOptions::parse(argc, argv);
  if (options_opt == std::nullopt) {
    return 1;
  }
  auto options = *options_opt;

  mr::Application app(true);

  mr::RenderContextConfig config;
  if (options.disable_culling) {
    config.options |= mr::RenderOptions::DisableCulling;
  }
  if (options.disable_occlusion_culling) {
    config.options |= mr::RenderOptions::DisableOcclusionCulling;
  }
  if (options.enable_vsync) {
    config.options |= mr::RenderOptions::EnableVsync;
  }
  if (options.enable_culling_stat) {
    config.options |= mr::RenderOptions::EnableCullingStats;
  }

  const mr::Extent window_extent {options.width, options.height};

  auto render_context = app.create_render_context(window_extent, config);
  auto scene = render_context->create_scene();
  scene->create_directional_light(mr::Norm3f(1, 1, -1));
  scene->create_directional_light(mr::Norm3f(-1, 1, -1));

  mr::ModelHandle gizmo_model;
  mr::Matr4f gizmo_transform = mr::Matr4f::identity();
  for (const auto &model_path : options.models) {
    auto model = scene->create_model(model_path);
    if (!gizmo_model) {
      gizmo_model = model;
      gizmo_transform = model->transform(0);
    }
  }

  // Pull the camera back so the first model and its gizmo are visible.
  scene->camera().cam().set(
    mr::Vec3f(2.5f, 2.0f, 4.0f),
    mr::Vec3f(0.f, 0.f, 0.f),
    mr::Norm3f(mr::unchecked, mr::axis::y));

  auto window = render_context->create_window(window_extent);

  auto hooks = render_context->create_overlay_hooks(*window);
  auto editor = mr::editor::Editor::create(*hooks);
  editor->create_stats_panel();
  editor->create_render_options_panel();
  editor->create_transform_gizmo();
  editor->set_load_scene_callback([&](const std::filesystem::path &path) {
    std::println(stderr, "mr-editor: loading scene {}", path.string());
    auto model = scene->create_model(path);
    gizmo_model = model;
    gizmo_transform = model ? model->transform(0) : mr::Matr4f::identity();
  });

  std::println(stderr,
               "mr-editor example: File/Window menus; panels closed by default; "
               "ImGuizmo (W/E/R); RMB looks, LMB manipulates");

  while (not window->window().shouldClose().value) {
    vkfw::pollEvents();
    window->update_state();

    const auto &view = scene->camera().cam().perspective();
    const auto &proj = scene->camera().cam().frustum();
    editor->update(*render_context, &view, &proj, gizmo_model ? &gizmo_transform : nullptr);
    window->scene_viewport(editor->scene_viewport());

    if (gizmo_model && editor->transform_gizmo() && editor->transform_gizmo()->edited()) {
      scene->update_model_transform(gizmo_model, gizmo_transform, 0);
    }

    // Keep keyboard camera move; only look when RMB is held so LMB gizmo drags
    // (and plain cursor motion over the scene) do not yaw/pitch the view.
    const bool pass_input = not hooks->want_capture_keyboard();
    const bool mouse_look = not hooks->want_capture_mouse()
      && window->input_state().mouse_button_pressed(vkfw::MouseButton::eRight);
    const auto input = pass_input
      ? std::optional(std::reference_wrapper(window->input_state()))
      : std::nullopt;
    scene->update(input, mouse_look);

    render_context->render(scene, *window);
  }

  return 0;
}
