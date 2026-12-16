#include <system.hpp>

#include <cmath>
#include <cstdlib>
#include <filesystem>
#include <print>
#include <utility>
#include <vector>

#include "scene/scene.hpp"
#include "renderer/window/render_context.hpp"

#define STB_IMAGE_IMPLEMENTATION
#include <stb_image.h>

namespace {

bool pixel_matches(const unsigned char *rgba, float r, float g, float b, int tolerance = 8)
{
  const auto near = [tolerance](int channel, float expected) {
    return std::abs(channel - static_cast<int>(expected * 255.f)) <= tolerance;
  };
  return near(rgba[0], r) && near(rgba[1], g) && near(rgba[2], b);
}

} // namespace

// Headless check: present surface is larger than the scene viewport. Outside the
// viewport the clear color must remain; inside, shading may overwrite it.
int main()
{
  constexpr mr::Extent surface_extent {800, 600};
  constexpr mr::SceneViewport scene_viewport {
    .x = 100,
    .y = 80,
    .extent = {480, 360},
  };
  constexpr std::array<float, 4> outside_clear {0.8f, 0.1f, 0.1f, 1.f};

  mr::Application app(false);
  mr::RenderContextConfig config;
  config.options = mr::RenderOptions::DisableCulling | mr::RenderOptions::DisableOcclusionCulling;
  auto render_context = app.create_render_context(scene_viewport.extent, config);
  auto scene = render_context->create_scene();
  scene->create_directional_light(mr::Norm3f(0.f, 1.f, -1.f));

  auto file_writer = render_context->create_file_writer(surface_extent);
  file_writer->scene_viewport(scene_viewport);
  file_writer->clear_color(outside_clear);

  const std::fs::path out_dir = "subsection_viewport_out";
  std::fs::create_directories(out_dir);
  const std::fs::path frame_stem = out_dir / "frame0";
  const std::fs::path frame_path = out_dir / "frame0.png";
  file_writer->filename(frame_stem.string());

  // Empty scene: skip Scene::update() (empty transform upload asserts today).
  // Light pass still shades the scene viewport and leaves the clear color outside.
  render_context->render(scene, *file_writer);

  int width = 0;
  int height = 0;
  int channels = 0;
  unsigned char *pixels = stbi_load(frame_path.string().c_str(), &width, &height, &channels, 4);
  if (pixels == nullptr) {
    std::println(stderr, "Failed to load written frame {}", frame_path.string());
    return 1;
  }

  const auto sample = [&](int x, int y) {
    return pixels + (static_cast<size_t>(y) * static_cast<size_t>(width) + static_cast<size_t>(x)) * 4;
  };

  const auto dump = [&](const char *label, int x, int y) {
    const unsigned char *p = sample(x, y);
    std::println("{} ({},{}): rgba=({},{},{},{})", label, x, y, p[0], p[1], p[2], p[3]);
  };

  // Static API check: scene viewport resolves to a proper sub-rectangle.
  const auto rect = scene_viewport.resolve_rect(surface_extent);
  if (rect.offset.x != scene_viewport.x || rect.offset.y != scene_viewport.y
      || rect.extent.width != scene_viewport.extent.width
      || rect.extent.height != scene_viewport.extent.height) {
    std::println(stderr, "SceneViewport::resolve_rect mismatch");
    stbi_image_free(pixels);
    return 1;
  }

  bool ok = true;
  dump("outside-tl", 10, 10);
  dump("outside-right", 700, 300);
  dump("outside-bottom", 400, 500);
  const int inside_x = scene_viewport.x + static_cast<int>(scene_viewport.extent.width / 2);
  const int inside_y = scene_viewport.y + static_cast<int>(scene_viewport.extent.height / 2);
  dump("inside-center", inside_x, inside_y);

  // Outside: must keep the clear color (UI strip region stays free).
  for (const auto &[x, y] : {std::pair{10, 10}, {700, 300}, {400, 500}}) {
    if (!pixel_matches(sample(x, y), outside_clear[0], outside_clear[1], outside_clear[2])) {
      std::println(stderr, "Outside viewport pixel ({},{}) lost clear color", x, y);
      ok = false;
    }
  }

  // Inside: light pass writes gbuffer-driven color (empty gbuffer => black), not the clear.
  if (pixel_matches(sample(inside_x, inside_y), outside_clear[0], outside_clear[1], outside_clear[2])) {
    std::println(stderr,
                 "Inside viewport pixel ({},{}) still has clear color; scene subsection may be unused",
                 inside_x, inside_y);
    ok = false;
  } else if (!pixel_matches(sample(inside_x, inside_y), 0.f, 0.f, 0.f, 16)) {
    // Unexpected but still proves the subsection was written.
    std::println("Inside viewport written with non-clear color (ok)");
  }

  stbi_image_free(pixels);

  if (!ok) {
    std::println(stderr, "subsection viewport test FAILED");
    return 1;
  }

  std::println("subsection viewport test PASSED ({}x{}, scene {}x{} at {},{})",
               width, height,
               scene_viewport.extent.width, scene_viewport.extent.height,
               scene_viewport.x, scene_viewport.y);
  return 0;
}
