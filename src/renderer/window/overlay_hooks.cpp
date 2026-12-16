#include "overlay_hooks.hpp"
#include "render_context.hpp"
#include "window.hpp"
#include "swapchain.hpp"

mr::OverlayHooks::OverlayHooks(RenderContext &render_context, Window &window) noexcept
  : _render_context(&render_context)
  , _window(&window)
{
}

const mr::VulkanState & mr::OverlayHooks::vulkan_state() const noexcept
{
  return _render_context->vulkan_state();
}

vk::Format mr::OverlayHooks::surface_format() const noexcept
{
  return Swapchain::default_format;
}

void mr::OverlayHooks::record(vk::CommandBuffer command_buffer, Extent surface_extent) const noexcept
{
  if (_record_callback) {
    _record_callback(command_buffer, surface_extent);
  }
  if (_extension_callback) {
    _extension_callback(command_buffer, surface_extent);
  }
}
