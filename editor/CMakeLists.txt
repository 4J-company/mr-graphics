cmake_minimum_required(VERSION 3.27)

set(MR_EDITOR_LIB_NAME mr-editor)

# Dear ImGui (docking branch for Hazelnut tab colors; docking itself is optional at runtime)
CPMAddPackage(
  NAME imgui
  GITHUB_REPOSITORY ocornut/imgui
  GIT_TAG v1.91.8-docking
  DOWNLOAD_ONLY YES
)

add_library(imgui STATIC
  ${imgui_SOURCE_DIR}/imgui.cpp
  ${imgui_SOURCE_DIR}/imgui_draw.cpp
  ${imgui_SOURCE_DIR}/imgui_tables.cpp
  ${imgui_SOURCE_DIR}/imgui_widgets.cpp
  ${imgui_SOURCE_DIR}/backends/imgui_impl_glfw.cpp
  ${imgui_SOURCE_DIR}/backends/imgui_impl_vulkan.cpp
)
target_include_directories(imgui PUBLIC
  ${imgui_SOURCE_DIR}
  ${imgui_SOURCE_DIR}/backends
)
target_link_libraries(imgui PUBLIC glfw Vulkan::Vulkan)
target_compile_definitions(imgui PUBLIC IMGUI_DEFINE_MATH_OPERATORS)

add_library(${MR_EDITOR_LIB_NAME} STATIC
  src/editor.cpp
  src/theme.cpp
  src/stats_panel.cpp
  src/render_options_panel.cpp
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
)

target_compile_features(${MR_EDITOR_LIB_NAME} PUBLIC cxx_std_23)
