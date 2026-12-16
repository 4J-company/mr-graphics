#include <system.hpp>

#include "mr/editor/editor.hpp"
#include "mr/editor/theme.hpp"

#include <imgui.h>
#include <imgui_impl_glfw.h>
#include <imgui_impl_vulkan.h>

#include "renderer/window/overlay_hooks.hpp"
#include "renderer/window/render_context.hpp"
#include "renderer/window/window.hpp"
#include "renderer/vulkan_state.hpp"

#include <GLFW/glfw3.h>

namespace {

void check_vk_result(VkResult result)
{
  ASSERT(result == VK_SUCCESS, "ImGui Vulkan call failed", static_cast<int>(result));
}

void chain_glfw_callbacks(GLFWwindow *glfw_window, vkfw::Window &vkfw_window)
{
  // Keep existing InputState callbacks and also feed Dear ImGui.
  auto *callbacks = vkfw_window.callbacks();

  const auto prev_key = callbacks->on_key;
  callbacks->on_key = [prev_key, glfw_window](vkfw::Window const &window, vkfw::Key key, int32_t scancode,
                                               vkfw::KeyAction action, vkfw::ModifierKeyFlags mods) {
    ImGui_ImplGlfw_KeyCallback(glfw_window, static_cast<int>(key), scancode, static_cast<int>(action),
                               static_cast<int>(mods));
    if (prev_key) {
      prev_key(window, key, scancode, action, mods);
    }
  };

  const auto prev_mouse_button = callbacks->on_mouse_button;
  callbacks->on_mouse_button = [prev_mouse_button, glfw_window](vkfw::Window const &window, vkfw::MouseButton button,
                                                                vkfw::MouseButtonAction action,
                                                                vkfw::ModifierKeyFlags mods) {
    ImGui_ImplGlfw_MouseButtonCallback(glfw_window, static_cast<int>(button), static_cast<int>(action),
                                       static_cast<int>(mods));
    if (prev_mouse_button) {
      prev_mouse_button(window, button, action, mods);
    }
  };

  const auto prev_scroll = callbacks->on_scroll;
  callbacks->on_scroll = [prev_scroll, glfw_window](vkfw::Window const &window, double x, double y) {
    ImGui_ImplGlfw_ScrollCallback(glfw_window, x, y);
    if (prev_scroll) {
      prev_scroll(window, x, y);
    }
  };

  const auto prev_cursor = callbacks->on_cursor_move;
  callbacks->on_cursor_move = [prev_cursor, glfw_window](vkfw::Window const &window, double x, double y) {
    ImGui_ImplGlfw_CursorPosCallback(glfw_window, x, y);
    if (prev_cursor) {
      prev_cursor(window, x, y);
    }
  };

  const auto prev_enter = callbacks->on_cursor_enter;
  callbacks->on_cursor_enter = [prev_enter, glfw_window](vkfw::Window const &window, bool entered) {
    ImGui_ImplGlfw_CursorEnterCallback(glfw_window, entered);
    if (prev_enter) {
      prev_enter(window, entered);
    }
  };

  const auto prev_focus = callbacks->on_window_focus;
  callbacks->on_window_focus = [prev_focus, glfw_window](vkfw::Window const &window, bool focused) {
    ImGui_ImplGlfw_WindowFocusCallback(glfw_window, focused);
    if (prev_focus) {
      prev_focus(window, focused);
    }
  };
}

} // namespace

std::unique_ptr<mr::editor::Editor> mr::editor::Editor::create(mr::graphics::OverlayHooks &hooks)
{
  return std::unique_ptr<Editor>(new Editor(hooks));
}

mr::editor::Editor::Editor(mr::graphics::OverlayHooks &hooks)
  : _hooks(&hooks)
{
  init_imgui();
}

mr::editor::Editor::~Editor()
{
  shutdown_imgui();
}

void mr::editor::Editor::init_imgui()
{
  IMGUI_CHECKVERSION();
  ImGui::CreateContext();
  ImGuiIO &io = ImGui::GetIO();
  io.ConfigFlags |= ImGuiConfigFlags_NavEnableKeyboard;

  apply_hazelnut_theme();

  auto vkfw_window = _hooks->window().window();
  GLFWwindow *glfw_window = vkfw_window;
  ImGui_ImplGlfw_InitForVulkan(glfw_window, /*install_callbacks=*/false);
  chain_glfw_callbacks(glfw_window, vkfw_window);

  const auto &vk = _hooks->vulkan_state();

  // Must outlive Init's copy of PipelineRenderingCreateInfo pointers.
  static VkFormat color_format = VK_FORMAT_B8G8R8A8_UNORM;
  color_format = static_cast<VkFormat>(_hooks->surface_format());

  ImGui_ImplVulkan_InitInfo init_info {};
  init_info.Instance = static_cast<VkInstance>(vk.instance());
  init_info.PhysicalDevice = static_cast<VkPhysicalDevice>(vk.phys_device());
  init_info.Device = static_cast<VkDevice>(vk.device());
  init_info.QueueFamily = vk.queue_family();
  init_info.Queue = static_cast<VkQueue>(vk.queue());
  init_info.DescriptorPool = VK_NULL_HANDLE;
  init_info.DescriptorPoolSize = 64;
  init_info.MinImageCount = 2;
  init_info.ImageCount = 3;
  init_info.MSAASamples = VK_SAMPLE_COUNT_1_BIT;
  init_info.PipelineCache = static_cast<VkPipelineCache>(vk.pipeline_cache());
  init_info.UseDynamicRendering = true;
#ifdef IMGUI_IMPL_VULKAN_HAS_DYNAMIC_RENDERING
  init_info.PipelineRenderingCreateInfo = {
    .sType = VK_STRUCTURE_TYPE_PIPELINE_RENDERING_CREATE_INFO_KHR,
    .colorAttachmentCount = 1,
    .pColorAttachmentFormats = &color_format,
  };
#endif
  init_info.CheckVkResultFn = check_vk_result;

  ImGui_ImplVulkan_Init(&init_info);

  _hooks->set_record_callback([](vk::CommandBuffer command_buffer, mr::Extent /*surface_extent*/) {
    ImDrawData *draw_data = ImGui::GetDrawData();
    if (draw_data != nullptr) {
      ImGui_ImplVulkan_RenderDrawData(draw_data, static_cast<VkCommandBuffer>(command_buffer));
    }
  });

  _imgui_initialized = true;
}

void mr::editor::Editor::shutdown_imgui()
{
  if (!_imgui_initialized || _hooks == nullptr) {
    return;
  }

  _hooks->set_record_callback({});
  _hooks->set_extension_callback({});

  const auto &vk = _hooks->vulkan_state();
  vk.device().waitIdle();

  ImGui_ImplVulkan_Shutdown();
  ImGui_ImplGlfw_Shutdown();
  ImGui::DestroyContext();
  _imgui_initialized = false;
}

mr::editor::StatsPanel & mr::editor::Editor::create_stats_panel()
{
  auto panel = std::make_unique<StatsPanel>();
  auto &ref = *panel;
  _panels.push_back(std::move(panel));
  return ref;
}

mr::editor::RenderOptionsPanel & mr::editor::Editor::create_render_options_panel()
{
  auto panel = std::make_unique<RenderOptionsPanel>();
  auto &ref = *panel;
  _panels.push_back(std::move(panel));
  return ref;
}

void mr::editor::Editor::remove(Panel &panel)
{
  std::erase_if(_panels, [&](const std::unique_ptr<Panel> &candidate) {
    return candidate.get() == &panel;
  });
}

void mr::editor::Editor::draw_panels(mr::graphics::RenderContext &render_context)
{
  for (auto &panel : _panels) {
    panel->on_update(render_context);
  }
}

void mr::editor::Editor::update(mr::graphics::RenderContext &render_context)
{
  ImGui_ImplVulkan_NewFrame();
  ImGui_ImplGlfw_NewFrame();
  ImGui::NewFrame();

  draw_panels(render_context);

  ImGui::Render();

  const ImGuiIO &io = ImGui::GetIO();
  _hooks->set_want_capture_input(io.WantCaptureKeyboard, io.WantCaptureMouse);
}
