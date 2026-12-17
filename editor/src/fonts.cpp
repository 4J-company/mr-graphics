#include <system.hpp>

#include "mr/editor/fonts.hpp"

#include <imgui.h>
#include <misc/freetype/imgui_freetype.h>

#include <filesystem>
#include <print>

#ifndef MR_EDITOR_FONTS_DIR
#error "MR_EDITOR_FONTS_DIR must be defined (path to editor/assets/fonts)"
#endif

namespace {

ImFont *add_font(ImGuiIO &io, const std::filesystem::path &path, float size_px,
                 ImFontConfig config) noexcept
{
  if (!std::filesystem::is_regular_file(path)) {
    std::println(stderr, "mr-editor: font missing: {}", path.string());
    return nullptr;
  }
  ImFont *font = io.Fonts->AddFontFromFileTTF(path.string().c_str(), size_px, &config);
  if (font == nullptr) {
    std::println(stderr, "mr-editor: AddFontFromFileTTF failed: {}", path.string());
  }
  return font;
}

} // namespace

void mr::editor::load_fonts() noexcept
{
  ImGuiIO &io = ImGui::GetIO();
  io.Fonts->Clear();
  // Prefer FreeType explicitly (also selected by IMGUI_ENABLE_FREETYPE).
  io.Fonts->FontBuilderIO = ImGuiFreeType::GetBuilderForFreeType();
  io.Fonts->FontBuilderFlags = ImGuiFreeTypeBuilderFlags_LightHinting;

  const std::filesystem::path fonts_root {MR_EDITOR_FONTS_DIR};
  const std::filesystem::path sans_dir = fonts_root / "ibm-plex-sans";
  const std::filesystem::path mono_dir = fonts_root / "ibm-plex-mono";

  ImFontConfig config {};
  config.FontBuilderFlags = ImGuiFreeTypeBuilderFlags_LightHinting;

  constexpr float ui_size = 17.f;
  constexpr float mono_size = 15.f;

  ImFont *regular = add_font(io, sans_dir / "IBMPlexSans-Regular.ttf", ui_size, config);
  add_font(io, sans_dir / "IBMPlexSans-Medium.ttf", ui_size, config);
  add_font(io, sans_dir / "IBMPlexSans-SemiBold.ttf", ui_size, config);
  add_font(io, sans_dir / "IBMPlexSans-Bold.ttf", ui_size, config);
  add_font(io, mono_dir / "IBMPlexMono-Regular.ttf", mono_size, config);

  if (regular == nullptr) {
    std::println(stderr, "mr-editor: falling back to ImGui default font (IBM Plex missing under {})",
                 fonts_root.string());
    io.Fonts->AddFontDefault();
  } else {
    io.FontDefault = regular;
  }

  if (!io.Fonts->Build()) {
    std::println(stderr, "mr-editor: ImFontAtlas::Build failed");
  }
}
