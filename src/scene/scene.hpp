#ifndef __MR_SCENE_HPP_
#define __MR_SCENE_HPP_

#include <filesystem>
#include <array>
#include "lights/lights.hpp"
#include "model/model.hpp"
#include "manager/resource.hpp"
#include "camera/camera.hpp"
#include "renderer/window/input_state.hpp"

namespace mr {
inline namespace graphics {
  // forward declaration of render context class
  class RenderContext;
  class Model;

  class Scene : public ResourceBase<Scene> {
    friend class RenderContext;
    friend class Model;

  private:
    struct MeshInstanceCullingData {
      uint32_t transform_index;
      uint32_t visible_last_frame;
      uint32_t mesh_culling_data_index;
    };

    struct MeshCullingData {
      vk::DrawIndexedIndirectCommand draw_command;
      Mesh::RenderInfo render_info; // just for copy

      uint32_t instance_counter_index; // index of visible instances number counter in counters buffer
      uint32_t bound_box_index;
    };

    // TODO(dk6): destruct all this stuff in Scene destructor
    struct MsocTileBuffers {
      StorageBuffer tile_count_buffer;
      StorageBuffer tile_dims_buffer;
      StorageBuffer tile_offset_buffer;
      StorageBuffer visible_flag_buffer;
      StorageBuffer screen_rect_buffer;
      StorageBuffer query_depth_buffer;

      uint32_t tile_count_buffer_id = BindlessDescriptorSet::invalid_id;
      uint32_t tile_dims_buffer_id = BindlessDescriptorSet::invalid_id;
      uint32_t tile_offset_buffer_id = BindlessDescriptorSet::invalid_id;
      uint32_t visible_flag_buffer_id = BindlessDescriptorSet::invalid_id;
      uint32_t screen_rect_buffer_id = BindlessDescriptorSet::invalid_id;
      uint32_t query_depth_buffer_id = BindlessDescriptorSet::invalid_id;

      // 3 consecutive uint32 slots in scene counters buffer for vk::DispatchIndirectCommand
      uint32_t msoc_dispatch_cmd_index = BindlessDescriptorSet::invalid_id;
    };

    struct MeshesWithSamePipeline {
      std::vector<const Mesh *> meshes;

      std::optional<MsocTileBuffers> msoc_buffers;

      // TODO(dk6): Use dynamic sizable VectorBuffer
      StorageBuffer instances_data_buffer; // Data for each drawed instance
      StorageBuffer meshes_data_buffer; // Draw commands for all rendering meshes
      StorageBuffer draw_commands_buffer; // It must have same size as meshes_data_buffer
      StorageBuffer draw_visibility_buffer; // 0/1 visibility flag per mesh draw
      StorageBuffer draw_prefix_buffer; // exclusive prefix sum for visible draws
      // TODO(dk6): If we will have problems with memory usage, we can share this buffers
      // between all pipelines. But it reqires more complex logic for zeroing and synchronization and also
      // it costs some time.
      std::array<StorageBuffer, 3> scan_aux_buffers; // temporary scan storages

      uint32_t draw_counter_index; // index of draws number counter in counters buffer

      std::vector<MeshInstanceCullingData> instances_data_buffer_data;
      std::vector<MeshCullingData> meshes_data_buffer_data;

      uint32_t instances_data_buffer_id = BindlessDescriptorSet::invalid_id;
      uint32_t meshes_data_buffer_id = BindlessDescriptorSet::invalid_id;
      uint32_t draw_commands_buffer_id = BindlessDescriptorSet::invalid_id;
      uint32_t draw_visibility_buffer_id = BindlessDescriptorSet::invalid_id;
      uint32_t draw_prefix_buffer_id = BindlessDescriptorSet::invalid_id;
      std::array<uint32_t, 3> scan_aux_buffer_ids {
        BindlessDescriptorSet::invalid_id,
        BindlessDescriptorSet::invalid_id,
        BindlessDescriptorSet::invalid_id,
      };

      // It must have same elements as 'meshes_data_buffer'
      StorageBuffer meshes_render_info; // render data for each mesh
      uint32_t meshes_render_info_id = BindlessDescriptorSet::invalid_id;
    };

  public:
    static inline constexpr int max_scene_instances = 1'000'000;

  private:
    RenderContext *_parent = nullptr;

    // For statistic
    std::atomic_uint64_t _vertexes_number;
    std::atomic_uint64_t _triangles_number;

    // One array for each light type
    // TODO(mt6): Maybe use https://github.com/rollbear/columnist or https://github.com/skypjack/entt here
    std::tuple<
      SmallVector<DirectionalLightHandle>
    > _lights;

    SmallVector<ModelHandle> _models;
    boost::unordered_map<GraphicsPipelineHandle, MeshesWithSamePipeline> _draws;
    boost::unordered_map<const Mesh *, uint32_t> _meshes_id;

    CommandUnit _transfer_command_unit;
    vk::UniqueSemaphore _transfers_semaphore;
    vk::UniqueFence _transfers_fence;
    bool _was_transfer_in_this_frame = false;

    std::atomic_uint32_t _mesh_offset = 0;

    StorageBuffer _transforms; // transform matrix for each instance
    std::vector<mr::Matr4f> _transforms_data;
    uint32_t _transforms_buffer_id = BindlessDescriptorSet::invalid_id;  // id in bindless descriptor set

    // --- This used if EnableCullingVisialization option is enabled ---
    // This buffer save all occluded geometry at stash moment
    StorageBuffer _occluded_instances_state_buffer;
    uint32_t _occluded_instances_state_buffer_id = BindlessDescriptorSet::invalid_id;

    StorageBuffer _bound_boxes;
    uint32_t _bound_boxes_buffer_id = BindlessDescriptorSet::invalid_id;
    std::vector<AABBf> _bound_boxes_data;

    // Now we have bound boxes and bound spheres together - think about this
    StorageBuffer _bound_spheres;
    uint32_t _bound_spheres_buffer_id = BindlessDescriptorSet::invalid_id;
    std::vector<BoundingSphere> _bound_spheres_data;

    ConditionalBuffer _visibility; // u32 visibility mask for each draw call
    std::vector<uint32_t> _visibility_data;

    // Now all counters are collected in one buffer - it simplifies zeroing and syncronization
    // Note: here can be trouble with false sharing, but we don't know, is it actual for GPU atomics
    // TODO: Use VectorBuffer
    StorageBuffer _counters_buffer; // Buffer for different counters in compute shaders
    uint32_t _counters_buffer_id = BindlessDescriptorSet::invalid_id;
    std::atomic_uint32_t _current_counter_index = 0;

    mutable UniformBuffer _camera_uniform_buffer;
    mr::FPSCamera _camera;
    uint32_t _camera_buffer_id = BindlessDescriptorSet::invalid_id;  // id in bindless descriptor set

    mr::FPSCamera _save_camera_on_visibility_save;

    bool _is_buffers_dirty = true;

    template <std::derived_from<Light> L>
    constexpr SmallVector<Handle<L>> & lights() noexcept { return std::get<get_light_type<L>()>(_lights); }

  public:
    // TODO(dk6): maybe change state & light_render_data in light ctr to render_context?
    DirectionalLightHandle create_directional_light(const Norm3f &direction = Norm3f(0, 1, 0),
                                                    const Vec3f &color = Vec3f(1.0)) noexcept;

    ModelHandle create_model(std::fs::path filename) noexcept;

    // Model must be added by `create_model` function
    // Returns instance number
    uint32_t add_model_instance(ModelHandle model, Matr4f transform) noexcept;
    void update_model_transform(ModelHandle model, Matr4f transform, uint32_t instance = 0) noexcept;

    template <std::derived_from<Light> L>
    void remove(Handle<L> light)
    {
      lights<L>().erase(std::ranges::find(lights<L>(), light));
    }

    void remove(ModelHandle model)
    {
      // TODO(dk6): Also we must delete from _draws array...
      _models.erase(std::ranges::find(_models, model));
      MR_WARNING(
        "mr::Scene::remove(ModelHandle) wastes 84 bytes on CPU."
        "To fix this you would need to recompute offset values for all other models in the scene."
        "Currently we don't have that functionality :("
      );
    }

    Scene(Scene &&) = default;
    Scene & operator=(Scene &&) = default;

    Scene(RenderContext &render_context);
    ~Scene();

    RenderContext & render_context() noexcept { return *_parent; }
    const RenderContext & render_context() const noexcept { return *_parent; }
    UniformBuffer & camera_uniform_buffer() const noexcept { return _camera_uniform_buffer; }

    using OptionalInputStateReference = std::optional<std::reference_wrapper<const InputState>>;
    // enable_mouse_look: when false, keyboard move still applies but cursor motion does not yaw/pitch.
    // Useful for editor overlays (ImGuizmo) where free-look on every mouse move fights manipulation.
    void update(OptionalInputStateReference input_state = std::nullopt, bool enable_mouse_look = true) noexcept;

    bool dirty() const noexcept { return _is_buffers_dirty; }
    void dirty(bool d) noexcept { _is_buffers_dirty = d; }

    uint32_t transforms_buffer_id() const noexcept { return _transforms_buffer_id; }
    uint32_t camera_buffer_id() const noexcept { return _camera_buffer_id; }

    FPSCamera & camera() noexcept { return _camera; }

  private:
    void update_camera_buffer() noexcept;
  };

  MR_DECLARE_HANDLE(Scene);
}
} // end of mr namespace

#endif // __MR_SCENE_HPP_
