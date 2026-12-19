#include <system.hpp>
#include <cmath>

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
  options.print();

  mr::Application app(options.mode == mr::CliOptions::Mode::Default);

  mr::Extent render_context_extent = {};
  if (options.mode == mr::CliOptions::Mode::Default) {
    auto [vkfw_res, monitors] = vkfw::getMonitors();
    ASSERT(vkfw_res == vkfw::Result::eSuccess);
    uint32_t max_height = 0, max_width = 0;
    for (const auto &monitor : monitors) {
      max_height = std::max(max_height, static_cast<uint32_t>(monitor.getWorkareaHeight().value));
      max_width = std::max(max_width, static_cast<uint32_t>(monitor.getWorkareaWidth().value));
    }
    render_context_extent = {max_width, max_height};
  } else {
    render_context_extent = {options.width, options.height};
  }
  // TODO(dk6) - if remove this i have bug on my pc on 2k in with occlusion culling - depth pyramid become 2048x1024
  // and occlusion culling works incorrectly. But when use FullHD - dp is 1024x1024 and this trouble doesn't exists.
  // But once i saw small object disappear - i think trouble is in first scale from 1920x1080 -> 1024x1024
  // Similar trouble described here: https://github.com/bevyengine/bevy/pull/17413 (crtl+f to "precision").
  // Also there is potential solution: https://github.com/Themaister/Granite/blob/master/assets/shaders/post/hiz.comp
  render_context_extent = {options.width, options.height};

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
  if (options.enable_culling_visualization) {
    config.options |= mr::RenderOptions::EnableCullingVisualiztion;
  }
  if (options.read_gbuf || options.save_gbuffer_frame.has_value()) {
    config.options |= mr::RenderOptions::CollectPosInstanceId;
  }
  if (options.hash_coloring) {
    config.options |= mr::RenderOptions::HashColoring;
  }
  if (options.msoc_with_hiz_coarse) {
    config.options |= mr::RenderOptions::MsocWithHizCoarseCheck;
  }
  if (options.oc_draw_always) {
    config.options |= mr::RenderOptions::OcDrawAlways;
  }

  if (options.bounds_state.has_value()) {
    config.bounds_state = options.bounds_state.value();
  }
  if (options.oc_bounds.has_value()) {
    config.oc_bounds = options.oc_bounds.value();
  }
  if (options.oc_type.has_value()) {
    config.oc_type = options.oc_type.value();
  }
  config.msoc_tile_size = options.msoc_tile_size;
  config.msoc_tiles_per_thread = options.msoc_tiles_per_thread;
  uint32_t models_number = options.bench_instances_number.value_or(1'000);
  config.max_instance_number_per_object = models_number;
  if (models_number > config.max_scene_instances) {
    config.max_scene_instances = models_number;
  }

  auto render_context = app.create_render_context(render_context_extent, config);

  if (options.enable_bound_boxes) {
    render_context->render_bounds_state(mr::RenderBoundsState::BoundBoxes);
  }

  auto scene = render_context->create_scene();
  scene->create_directional_light(mr::Norm3f(1, 1, -1));
  scene->create_directional_light(mr::Norm3f(-1, 1, -1));
  scene->create_directional_light(mr::Norm3f(-1, 1, 1));
  scene->create_directional_light(mr::Norm3f(0.3, 1, 0.3));

  auto models = options.models | std::views::transform(
    [&](const auto model_path) {
      return scene->create_model(model_path);
    }) | std::ranges::to<std::vector>();

  for (uint32_t i = 0; i < models_number - models.size(); i++) {
    auto rnd = [](float min, float max) -> float {
      float v = float(rand()) / RAND_MAX; // between 0 and 1
      // [0, 1] -> [min, max]:
      return v * (max - min) + min;
    };

    auto model = models[i % models.size()];

    // This for 1000 kittens models
    float max_dist = 20;
    auto scale = rnd(0.7, 2.3);

    auto pos = mr::Vec4f(rnd(-max_dist, max_dist), rnd(-max_dist, max_dist), rnd(-max_dist, max_dist), 0);
    auto scale_vec = mr::Vec4f(scale, scale, scale, 1);
    auto rot_axis_opt = mr::Vec3f(rnd(-1, 1), rnd(-1, 1), rnd(-1, 1)).normalized();
    while (not rot_axis_opt) {
      rot_axis_opt = mr::Vec3f(rnd(-1, 1), rnd(-1, 1), rnd(-1, 1)).normalized();
    }
    auto rot_axis = *rot_axis_opt;
    auto rot_angle = mr::Radiansf(rnd(0, 2 * std::numbers::pi));

    auto translate = (mr::Matr4f::identity() * mr::translate(pos)).transposed();
    auto transform = (translate * mr::scale(scale_vec)) * mr::rotate(rot_axis, rot_angle);

    // std::cout << transform << std::endl << "\n\n";

    scene->add_model_instance(model, transform);
  }

  if (options.camera.has_value()) {
    scene->camera().cam().set(options.camera->position(), options.camera->direction(), options.camera->up());
  }
  if (options.projection.has_value()) {
    scene->camera().cam().projection() = *options.projection;
  }

  if (options.mode == mr::CliOptions::Mode::Frames) {
    auto file_writer = render_context->create_file_writer({options.width, options.height});
    app.render_frames(*render_context, scene, file_writer,
                      options.dst_dir, "frame", options.frames_number);
    return 0;
  }

  auto window = render_context->create_window({options.width, options.height});
  if (options.print_stat) {
    std::ofstream stat_file("stats.json");
    app.start_render_loop(*render_context, scene, window, stat_file, options.frames_number,
                          options.save_gbuffer_frame, options.save_gbuffer_image_path);
  } else {
    app.start_render_loop(*render_context, scene, window, std::nullopt, options.frames_number,
                          options.save_gbuffer_frame, options.save_gbuffer_image_path);
  }
}

