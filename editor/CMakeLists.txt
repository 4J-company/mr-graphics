cmake_minimum_required(VERSION 3.27)

set(MR_EDITOR_LIB_NAME mr-editor)

# Dear ImGui (docking branch for Hazelnut tab colors + dockspace shell)
CPMAddPackage(
  NAME imgui
  GITHUB_REPOSITORY ocornut/imgui
  GIT_TAG v1.91.8-docking
  DOWNLOAD_ONLY YES
)

CPMAddPackage(
  NAME imguizmo
  GITHUB_REPOSITORY CedricGuillemet/ImGuizmo
  # Tip of master: ImGui 1.91+ API (SetNextFrameWantCaptureMouse); layout moved under src/
  GIT_TAG 5b473bc30438dc128520b90b688745bca85c4a91
  DOWNLOAD_ONLY YES
)

# FreeType for ImGui's higher-quality font rasterizer (IBM Plex).
find_package(Freetype QUIET)
if (NOT Freetype_FOUND)
  CPMAddPackage(
    NAME freetype
    GITHUB_REPOSITORY freetype/freetype
    GIT_TAG VER-2-13-3
    OPTIONS
      "FT_DISABLE_ZLIB TRUE"
      "FT_DISABLE_BZIP2 TRUE"
      "FT_DISABLE_PNG TRUE"
      "FT_DISABLE_HARFBUZZ TRUE"
      "FT_DISABLE_BROTLI TRUE"
      "SKIP_INSTALL_ALL TRUE"
  )
  set(MR_EDITOR_FREETYPE_TARGET freetype)
else()
  set(MR_EDITOR_FREETYPE_TARGET Freetype::Freetype)
endif()

add_library(imgui STATIC
  ${imgui_SOURCE_DIR}/imgui.cpp
  ${imgui_SOURCE_DIR}/imgui_draw.cpp
  ${imgui_SOURCE_DIR}/imgui_tables.cpp
  ${imgui_SOURCE_DIR}/imgui_widgets.cpp
  ${imgui_SOURCE_DIR}/misc/freetype/imgui_freetype.cpp
  ${imgui_SOURCE_DIR}/backends/imgui_impl_glfw.cpp
  ${imgui_SOURCE_DIR}/backends/imgui_impl_vulkan.cpp
)
target_include_directories(imgui PUBLIC
  ${imgui_SOURCE_DIR}
  ${imgui_SOURCE_DIR}/backends
)
target_link_libraries(imgui PUBLIC glfw Vulkan::Vulkan ${MR_EDITOR_FREETYPE_TARGET})
target_compile_definitions(imgui PUBLIC
  IMGUI_DEFINE_MATH_OPERATORS
  IMGUI_ENABLE_FREETYPE
)

add_library(imguizmo STATIC
  ${imguizmo_SOURCE_DIR}/src/ImGuizmo.cpp
)
target_include_directories(imguizmo PUBLIC ${imguizmo_SOURCE_DIR}/src)
target_link_libraries(imguizmo PUBLIC imgui)

add_library(${MR_EDITOR_LIB_NAME} STATIC
  src/editor.cpp
  src/theme.cpp
  src/fonts.cpp
  src/stats_panel.cpp
  src/render_options_panel.cpp
  src/transform_gizmo.cpp
)

add_library(mr::editor ALIAS ${MR_EDITOR_LIB_NAME})

target_include_directories(${MR_EDITOR_LIB_NAME}
  PUBLIC
    ${CMAKE_CURRENT_LIST_DIR}/include
)

target_link_libraries(${MR_EDITOR_LIB_NAME}
  PUBLIC
    ${MR_GRAPHICS_LIB_NAME}
    imgui
    imguizmo
)

target_compile_definitions(${MR_EDITOR_LIB_NAME}
  PRIVATE
    MR_EDITOR_FONTS_DIR="${CMAKE_CURRENT_SOURCE_DIR}/assets/fonts"
)

target_compile_features(${MR_EDITOR_LIB_NAME} PUBLIC cxx_std_23)
