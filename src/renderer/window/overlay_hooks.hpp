#ifndef __MR_OVERLAY_HOOKS_HPP_
#define __MR_OVERLAY_HOOKS_HPP_

#include "pch.hpp"
#include "vulkan_state.hpp"

namespace mr {
inline namespace graphics {
  class Window;
  class RenderContext;

  // Public integration surface for frame overlays (Dear ImGui via mr-editor, etc.).
  // Engine owns the hooks; editor packages consume them. No panel content lives here.
  class OverlayHooks {
  public:
    using RecordCallback = std::function<void(vk::CommandBuffer command_buffer, Extent surface_extent)>;
    // Called after the ImGui record callback and before the dynamic rendering pass ends.
    // For custom Vulkan overlay draws. ImGuizmo itself records into ImGui draw lists during Editor::update.
    using ExtensionCallback = std::function<void(vk::CommandBuffer command_buffer, Extent surface_extent)>;

  private:
    RenderContext *_render_context = nullptr;
    Window *_window = nullptr;
    RecordCallback _record_callback;
    ExtensionCallback _extension_callback;
    bool _want_capture_keyboard = false;
    bool _want_capture_mouse = false;

  public:
    OverlayHooks(RenderContext &render_context, Window &window) noexcept;

    OverlayHooks(const OverlayHooks &) = delete;
    OverlayHooks &operator=(const OverlayHooks &) = delete;
    OverlayHooks(OverlayHooks &&) noexcept = default;
    OverlayHooks &operator=(OverlayHooks &&) noexcept = default;

    RenderContext & render_context() noexcept { return *_render_context; }
    const RenderContext & render_context() const noexcept { return *_render_context; }
    Window & window() noexcept { return *_window; }
    const Window & window() const noexcept { return *_window; }

    const VulkanState & vulkan_state() const noexcept;
    vk::Format surface_format() const noexcept;

    void set_record_callback(RecordCallback callback) noexcept { _record_callback = std::move(callback); }
    void set_extension_callback(ExtensionCallback callback) noexcept { _extension_callback = std::move(callback); }

    void set_want_capture_input(bool keyboard, bool mouse) noexcept
    {
      _want_capture_keyboard = keyboard;
      _want_capture_mouse = mouse;
    }

    bool want_capture_keyboard() const noexcept { return _want_capture_keyboard; }
    bool want_capture_mouse() const noexcept { return _want_capture_mouse; }
    bool want_capture_input() const noexcept
    {
      return _want_capture_keyboard || _want_capture_mouse;
    }

    // Invoked by RenderContext during the light pass (after shading, before endRendering).
    void record(vk::CommandBuffer command_buffer, Extent surface_extent) const noexcept;
  };
}
} // namespace mr

#endif // __MR_OVERLAY_HOOKS_HPP_
