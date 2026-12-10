#pragma once

#ifdef USE_ESP32

#include "esphome/components/audio/audio.h"
#include "esphome/components/audio/audio_reader.h"
#include "esphome/components/audio/audio_decoder.h"
#include "esphome/components/ring_buffer/ring_buffer.h"
#include "esphome/components/speaker/speaker.h"

#include "esphome/core/static_task.h"

#include "hatch_stream_reader.h"  // HATCH PATCH (#60)
#include "esphome/core/helpers.h"

#include "esp_err.h"

#include <freertos/event_groups.h>
#include <freertos/queue.h>

namespace esphome::speaker {

// HATCH PATCH: the decode task runs on core 0 (with Wi-Fi) instead of wherever FreeRTOS puts it. Opus decoding takes
// about half a core on this chip; at the pipeline's priority 5 it starved the main loop (core 1) for 3.9 s at the start
// of a stream (11-02). Same stack handling as StaticTask::create, only pinned.
class HatchPinnedTask : public StaticTask {
 public:
  bool create_pinned(TaskFunction_t fn, const char *name, uint32_t stack_size, void *param, UBaseType_t priority,
                     bool use_psram, BaseType_t core) {
    if (this->handle_ != nullptr)
      return false;
    using Alloc = RAMAllocator<StackType_t>;
    if (this->stack_buffer_ != nullptr && (stack_size > this->stack_size_ || use_psram != this->use_psram_)) {
      Alloc old(this->use_psram_ ? Alloc::ALLOC_EXTERNAL : Alloc::ALLOC_INTERNAL);
      old.deallocate(this->stack_buffer_, this->stack_size_);
      this->stack_buffer_ = nullptr;
    }
    if (this->stack_buffer_ == nullptr) {
      this->stack_size_ = stack_size;
      this->use_psram_ = use_psram;
      Alloc alloc(use_psram ? Alloc::ALLOC_EXTERNAL : Alloc::ALLOC_INTERNAL);
      this->stack_buffer_ = alloc.allocate(stack_size);
    }
    if (this->stack_buffer_ == nullptr)
      return false;
    this->handle_ = xTaskCreateStaticPinnedToCore(fn, name, this->stack_size_, param, priority, this->stack_buffer_,
                                                  &this->tcb_, core);
    if (this->handle_ == nullptr) {
      this->deallocate();
      return false;
    }
    return true;
  }
};

// HATCH PATCH (#56): where the stream reader runs. true (the default): pinned to core 0, one priority step below the
// decoder; false: ESPHome's placement (any core, the pipeline's priority). Test builds switch it to compare.
inline volatile bool hatch_reader_on_core0 = true;

// Internal sink/source buffers for reader and decoder
static const size_t DEFAULT_TRANSFER_BUFFER_SIZE = 24 * 1024;

enum class AudioPipelineType : uint8_t {
  MEDIA,
  ANNOUNCEMENT,
};

enum class AudioPipelineState : uint8_t {
  STARTING_FILE,
  STARTING_URL,
  PLAYING,
  STOPPING,
  STOPPED,
  PAUSED,
  ERROR_READING,
  ERROR_DECODING,
};

enum class InfoErrorSource : uint8_t {
  READER = 0,
  DECODER,
};

enum class DecodingError : uint8_t {
  FAILED_HEADER = 0,
  INCOMPATIBLE_BITS_PER_SAMPLE,
  INCOMPATIBLE_CHANNELS,
};

// Used to pass information from each task.
struct InfoErrorEvent {
  InfoErrorSource source;
  optional<esp_err_t> err;
  optional<audio::AudioFileType> file_type;
  optional<audio::AudioStreamInfo> audio_stream_info;
  optional<DecodingError> decoding_err;
};

class AudioPipeline final {
 public:
  /// @param speaker ESPHome speaker component for pipeline's audio output
  /// @param buffer_size Size of the buffer in bytes between the reader and decoder
  /// @param task_stack_in_psram True if the task stack should be allocated in PSRAM, false otherwise
  /// @param task_name FreeRTOS task base name
  /// @param priority FreeRTOS task priority
  AudioPipeline(speaker::Speaker *speaker, size_t buffer_size, bool task_stack_in_psram, std::string base_name,
                UBaseType_t priority);

  /// @brief Starts an audio pipeline given a media url
  /// @param uri media file url
  /// @return ESP_OK if successful or an appropriate error if not
  void start_url(const std::string &uri);

  /// @brief Starts an audio pipeline given a AudioFile pointer
  /// @param audio_file pointer to an AudioFile object
  /// @return ESP_OK if successful or an appropriate error if not
  void start_file(audio::AudioFile *audio_file);

  /// @brief Stops the pipeline. Sends a stop signal to each task (if running) and clears the ring buffers.
  /// @return ESP_OK if successful or ESP_ERR_TIMEOUT if the tasks did not indicate they stopped
  esp_err_t stop();

  /// @brief Processes the state of the audio pipeline based on the info_error_queue_ and event_group_. Handles creating
  /// and stopping the pipeline tasks. Needs to be regularly called to update the internal pipeline state.
  /// @return AudioPipelineState
  AudioPipelineState process_state();

  /// @brief Suspends any running tasks
  void suspend_tasks();
  /// @brief Resumes any running tasks
  void resume_tasks();

  uint32_t get_playback_ms() { return this->playback_ms_; }

  void set_pause_state(bool pause_state);

 protected:
  /// @brief Allocates the event group and info error queue.
  /// @return ESP_OK if successful or ESP_ERR_NO_MEM if it is unable to allocate all parts
  esp_err_t allocate_communications_();

  /// @brief Common start code for the pipeline, regardless if the source is a file or url.
  /// @return ESP_OK if successful or an appropriate error if not
  esp_err_t start_tasks_();

  std::string base_name_;
  UBaseType_t priority_;

  uint32_t playback_ms_{0};

  bool hard_stop_{false};
  bool is_playing_{false};
  bool is_finishing_{false};
  uint32_t error_ms_{0};  // HATCH PATCH (#38): when a reader/decoder error was reported (0 = none)
  bool pause_state_{false};
  bool task_stack_in_psram_;

  // Pending file start state used to ensure the pipeline fully stops before attempting to start the next file
  bool pending_url_{false};
  bool pending_file_{false};

  speaker::Speaker *speaker_{nullptr};

  std::string current_uri_{};
  audio::AudioFile *current_audio_file_{nullptr};

  audio::AudioFileType current_audio_file_type_;
  audio::AudioStreamInfo current_audio_stream_info_;

  size_t buffer_size_;           // Ring buffer between reader and decoder
  size_t transfer_buffer_size_;  // Internal source/sink buffers for the audio reader and decoder

  std::weak_ptr<ring_buffer::RingBuffer> raw_file_ring_buffer_;

  // Handles basic control/state of the three tasks
  EventGroupHandle_t event_group_{nullptr};

  // Receives detailed info (file type, stream info, resampling info) or specific errors from the three tasks
  QueueHandle_t info_error_queue_{nullptr};

  // Handles reading the media file from flash or a url
  static void read_task(void *params);
  HatchPinnedTask read_task_;  // HATCH PATCH (#56): pinned to core 0, below the decoder

  // Decodes the media file into PCM audio
  static void decode_task(void *params);
  HatchPinnedTask decode_task_;  // HATCH PATCH: pinned to core 0
};

}  // namespace esphome::speaker

#endif
