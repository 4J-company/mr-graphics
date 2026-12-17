#ifndef MR_EDITOR_FONTS_HPP_
#define MR_EDITOR_FONTS_HPP_

namespace mr::editor {

// Load IBM Plex (FreeType-rasterized) into the current ImGui context.
// Falls back to ImGui's default font if TTFs are missing.
void load_fonts() noexcept;

} // namespace mr::editor

#endif // MR_EDITOR_FONTS_HPP_
