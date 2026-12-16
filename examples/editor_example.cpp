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

  constexpr uint32_t panel_strip_width = 360;
  const mr::Extent window_extent {options.width, options.height};
  const mr::Extent scene_extent {
    window_extent.width > panel_strip_width ? window_extent.width - panel_strip_width : window_extent.width,
    window_extent.height,
  };

  auto render_context = app.create_render_context(scene_extent, config);
  auto scene = render_context->create_scene();
  scene->create_directional_light(mr::Norm3f(1, 1, -1));
  scene->create_directional_light(mr::Norm3f(-1, 1, -1));

  for (const auto &model_path : options.models) {
    scene->create_model(model_path);
  }

  auto window = render_context->create_window(window_extent);
  window->scene_viewport(mr::SceneViewport {
    .x = static_cast<int32_t>(panel_strip_width),
    .y = 0,
    .extent = scene_extent,
  });

  auto hooks = render_context->create_overlay_hooks(*window);
  auto editor = mr::editor::Editor::create(*hooks);
  editor->create_stats_panel();
  editor->create_render_options_panel();

  std::println("mr-editor example: scene viewport {}x{} at x={}, UI strip width {}",
               scene_extent.width, scene_extent.height, panel_strip_width, panel_strip_width);

  while (not window->window().shouldClose().value) {
    vkfw::pollEvents();
    window->update_state();

    editor->update(*render_context);

    const auto input = hooks->want_capture_input()
      ? std::nullopt
      : std::optional(std::reference_wrapper(window->input_state()));
    scene->update(input);

    const auto surface = window->extent();
    const uint32_t strip = std::min(panel_strip_width, surface.width);
    window->scene_viewport(mr::SceneViewport {
      .x = static_cast<int32_t>(strip),
      .y = 0,
      .extent = {
        surface.width > strip ? surface.width - strip : surface.width,
        surface.height,
      },
    });

    render_context->render(scene, *window);
  }

  return 0;
}
