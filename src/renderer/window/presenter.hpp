#ifndef __MR_PRESENTER_HPP_
#define __MR_PRESENTER_HPP_

#include "pch.hpp"
#include "swapchain.hpp"
#include "input_state.hpp"
#include "resources/images/image.hpp"
#include "resources/framedata/framedata.hpp"

namespace mr {
inline namespace graphics {
  // forward declaration of RenderContext class
  class RenderContext;

  // Sub-rectangle of the presenter surface that receives the 3D scene.
  // A zero extent means "use the full presenter surface" (default).
  struct SceneViewport {
    int32_t x = 0;
    int32_t y = 0;
    Extent extent {};

    [[nodiscard]] constexpr bool uses_full_surface() const noexcept
    {
      return extent.width == 0 || extent.height == 0;
    }

    [[nodiscard]] constexpr Extent resolve_extent(Extent presenter_extent) const noexcept
    {
      return uses_full_surface() ? presenter_extent : extent;
    }

    [[nodiscard]] constexpr vk::Rect2D resolve_rect(Extent presenter_extent) const noexcept
    {
      const Extent resolved = resolve_extent(presenter_extent);
      return vk::Rect2D {
        .offset = {x, y},
        .extent = {resolved.width, resolved.height},
      };
    }
  };

  struct PresenterData {
    Extent _extent;
    Viewport _viewport;
    const Image &_target;
  };

  class Presenter {
  protected:
    Extent _extent;
    SceneViewport _scene_viewport {};
    std::array<float, 4> _clear_color {0.f, 0.f, 0.f, 0.f};

    const RenderContext *_parent = nullptr;

    // Current semaphores used to decrease virtual calls number - derived classes will set them
    // semaphores for waiting swapchain image is ready before light pass
    vk::Semaphore _current_image_available_semaphore;
    // semaphores for waiting frame is ready before presentin
    vk::Semaphore _current_render_finished_semaphore;

  protected:
    Presenter(const RenderContext &parent, Extent extent = {800, 600})
      : _extent(extent), _parent(&parent) {}

    Presenter(Presenter &&other) noexcept = default;
    Presenter &operator=(Presenter &&other) noexcept = default;

    virtual ~Presenter() = default;

  public:
    // Return rendering attachment info with target image
    virtual vk::RenderingAttachmentInfoKHR target_image_info() noexcept = 0;
    virtual void present() noexcept = 0;

    // Pass this semaphore to render pass wait semaphores witch write in image
    // Note what it can be VK_NULL_HANDLE, for details look in FileWriter class
    vk::Semaphore image_available_semaphore() const noexcept { return _current_image_available_semaphore; }
    // Pass this semaphore to render pass signal semaphore witch write in image
    vk::Semaphore render_finished_semaphore() const noexcept { return _current_render_finished_semaphore; }

    Extent extent() const noexcept { return _extent; }
    const RenderContext & render_context() const noexcept { return *_parent; }

    void scene_viewport(SceneViewport viewport) noexcept { _scene_viewport = viewport; }
    SceneViewport scene_viewport() const noexcept { return _scene_viewport; }
    Extent scene_extent() const noexcept { return _scene_viewport.resolve_extent(_extent); }

    void clear_color(std::array<float, 4> color) noexcept { _clear_color = color; }
    std::array<float, 4> clear_color() const noexcept { return _clear_color; }
  };
}
} // namespace mr
#endif // __MR_PRESENTER_HPP_
