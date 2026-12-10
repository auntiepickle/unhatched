#include "audio_pipeline.h"

#ifdef USE_ESP32

#include "esphome/core/defines.h"
#include "esphome/core/hal.h"
#include "esphome/core/helpers.h"
#include "esphome/core/log.h"

// HATCH PATCH: optional level tap, implemented in hatch_sd.h (weak: the component still links without it).
extern "C" void hatch_audio_tap(const uint8_t *data, size_t len, uint8_t channels) __attribute__((weak));

namespace {
class HatchTapSink : public esphome::audio::AudioSinkCallback {
 public:
  esphome::speaker::Speaker *speaker{nullptr};
  uint8_t channels{1};
  // Streams are played at half scale, like the stock firmware plays its own (mono) files, so that volume
  // 100 % is the same ceiling (-6 dBFS) for every source. The data must not be scaled in place: whatever the
  // speaker does not accept stays in the caller's buffer and is offered again.
  size_t audio_sink_write(uint8_t *data, size_t length, TickType_t ticks_to_wait) override {
    static int16_t scaled[512];
    size_t n = length < sizeof(scaled) ? length : sizeof(scaled);
    n &= ~(size_t) 1;
    if (n == 0) return 0;
    const int16_t *in = (const int16_t *) data;
    for (size_t i = 0; i < n / 2; i++) scaled[i] = (int16_t) (in[i] / 2);
    size_t written = this->speaker->play((const uint8_t *) scaled, n, ticks_to_wait);
    if (written > 0 && hatch_audio_tap != nullptr) {
      hatch_audio_tap((const uint8_t *) scaled, written, this->channels);
    }
    return written;
  }
};
}  // namespace

namespace esphome::speaker {

static const uint32_t INITIAL_BUFFER_MS = 1000;  // Start playback after buffering this duration of the file
// HATCH PATCH: ride out a slow or uneven Wi-Fi link. A stream (not a file that is already complete) starts only after
// about 6 s are buffered, and when the buffer runs low while the stream is still arriving, output pauses until about
// 4 s are buffered again: one clean pause instead of choppy audio. Each refill is logged (rebuffering / resumed).
static const uint32_t HATCH_STREAM_PREBUFFER_MS = 6000;
static const uint32_t HATCH_REBUFFER_LOW_MS = 500;
static const uint32_t HATCH_REBUFFER_RESUME_MS = 4000;

static const uint32_t READ_TASK_STACK_SIZE = 5 * 1024;
// Opus decoding uses more stack than other codecs
#ifdef USE_AUDIO_OPUS_SUPPORT
static const uint32_t DECODE_TASK_STACK_SIZE = 5 * 1024;
#else
static const uint32_t DECODE_TASK_STACK_SIZE = 3 * 1024;
#endif

static const uint32_t INFO_ERROR_QUEUE_COUNT = 5;

static const char *const TAG = "speaker_media_player.pipeline";

enum EventGroupBits : uint32_t {
  // MESSAGE_* bits are only set by their respective tasks

  // Stops all activity in the pipeline elements; cleared by process_state() and set by stop() or by each task
  PIPELINE_COMMAND_STOP = (1 << 0),

  // Read audio from an HTTP source; cleared by reader task and set by start_url
  READER_COMMAND_INIT_HTTP = (1 << 4),
  // Read audio from an audio file from the flash; cleared by reader task and set by start_file
  READER_COMMAND_INIT_FILE = (1 << 5),

  // Audio file type is read after checking it is supported; cleared by decoder task
  READER_MESSAGE_LOADED_MEDIA_TYPE = (1 << 6),
  // Reader is done (either through a failure or just end of the stream); cleared by reader task
  READER_MESSAGE_FINISHED = (1 << 7),
  // Error reading the file; cleared by process_state()
  READER_MESSAGE_ERROR = (1 << 8),

  // Decoder is done (either through a faiilure or the end of the stream); cleared by decoder task
  DECODER_MESSAGE_FINISHED = (1 << 12),
  // Error decoding the file; cleared by process_state() by decoder task
  DECODER_MESSAGE_ERROR = (1 << 13),
};

AudioPipeline::AudioPipeline(speaker::Speaker *speaker, size_t buffer_size, bool task_stack_in_psram,
                             std::string base_name, UBaseType_t priority)
    : base_name_(std::move(base_name)),
      priority_(priority),
      task_stack_in_psram_(task_stack_in_psram),
      speaker_(speaker),
      buffer_size_(buffer_size) {
  this->allocate_communications_();
  this->transfer_buffer_size_ = std::min(buffer_size_ / 4, DEFAULT_TRANSFER_BUFFER_SIZE);
}

void AudioPipeline::start_url(const std::string &uri) {
  if (this->is_playing_) {
    xEventGroupSetBits(this->event_group_, PIPELINE_COMMAND_STOP);
  }
  this->current_uri_ = uri;
  this->current_audio_file_ = nullptr;  // HATCH PATCH: marks a URL stream for the rebuffering below
  this->pending_url_ = true;
}

void AudioPipeline::start_file(audio::AudioFile *audio_file) {
  if (this->is_playing_) {
    xEventGroupSetBits(this->event_group_, PIPELINE_COMMAND_STOP);
  }
  this->current_audio_file_ = audio_file;
  this->pending_file_ = true;
}

esp_err_t AudioPipeline::stop() {
  xEventGroupSetBits(this->event_group_, EventGroupBits::PIPELINE_COMMAND_STOP);

  return ESP_OK;
}
void AudioPipeline::set_pause_state(bool pause_state) {
  this->speaker_->set_pause_state(pause_state);

  this->pause_state_ = pause_state;
}

void AudioPipeline::suspend_tasks() {
  if (this->read_task_.is_created()) {
    vTaskSuspend(this->read_task_.get_handle());
  }
  if (this->decode_task_.is_created()) {
    vTaskSuspend(this->decode_task_.get_handle());
  }
}

void AudioPipeline::resume_tasks() {
  if (this->read_task_.is_created()) {
    vTaskResume(this->read_task_.get_handle());
  }
  if (this->decode_task_.is_created()) {
    vTaskResume(this->decode_task_.get_handle());
  }
}

AudioPipelineState AudioPipeline::process_state() {
  /*
   * Log items from info error queue
   */
  InfoErrorEvent event;
  if (this->info_error_queue_ != nullptr) {
    while (xQueueReceive(this->info_error_queue_, &event, 0)) {
      switch (event.source) {
        case InfoErrorSource::READER:
          if (event.err.has_value()) {
            ESP_LOGE(TAG, "Media reader encountered an error: %s", esp_err_to_name(event.err.value()));
          } else if (event.file_type.has_value()) {
            ESP_LOGD(TAG, "Reading %s file type", audio_file_type_to_string(event.file_type.value()));
          }

          break;
        case InfoErrorSource::DECODER:
          if (event.err.has_value()) {
            ESP_LOGE(TAG, "Decoder encountered an error: %s", esp_err_to_name(event.err.value()));
          }

          if (event.audio_stream_info.has_value()) {
            ESP_LOGD(TAG, "Decoded audio has %d channels, %" PRId32 " Hz sample rate, and %d bits per sample",
                     event.audio_stream_info.value().get_channels(), event.audio_stream_info.value().get_sample_rate(),
                     event.audio_stream_info.value().get_bits_per_sample());
          }

          if (event.decoding_err.has_value()) {
            switch (event.decoding_err.value()) {
              case DecodingError::FAILED_HEADER:
                ESP_LOGE(TAG, "Failed to parse the file's header.");
                break;
              case DecodingError::INCOMPATIBLE_BITS_PER_SAMPLE:
                ESP_LOGE(TAG, "Incompatible bits per sample. Only 16 bits per sample is supported");
                break;
              case DecodingError::INCOMPATIBLE_CHANNELS:
                ESP_LOGE(TAG, "Incompatible number of channels. Only 1 or 2 channel audio is supported.");
                break;
            }
          }
          break;
      }
    }
  }

  /*
   * Determine the current state based on the event group bits and tasks' status
   */

  EventBits_t event_bits = xEventGroupGetBits(this->event_group_);

  if (this->pending_url_ || this->pending_file_) {
    // Init command pending
    if (!(event_bits & EventGroupBits::PIPELINE_COMMAND_STOP)) {
      // Only start if there is no pending stop command
      if (!this->read_task_.is_created() || !this->decode_task_.is_created()) {
        // At least one task isn't running
        this->start_tasks_();
      }

      if (this->pending_url_) {
        xEventGroupSetBits(this->event_group_, EventGroupBits::READER_COMMAND_INIT_HTTP);
        this->playback_ms_ = 0;
        this->pending_url_ = false;
      } else if (this->pending_file_) {
        xEventGroupSetBits(this->event_group_, EventGroupBits::READER_COMMAND_INIT_FILE);
        this->playback_ms_ = 0;
        this->pending_file_ = false;
      }

      this->is_playing_ = true;
      this->error_ms_ = 0;  // HATCH PATCH (#38): a new item starts clean
      return AudioPipelineState::PLAYING;
    }
  }

  if ((event_bits & EventGroupBits::READER_MESSAGE_ERROR)) {
    xEventGroupClearBits(this->event_group_, EventGroupBits::READER_MESSAGE_ERROR);
    this->error_ms_ = millis() | 1;  // HATCH PATCH (#38)
    return AudioPipelineState::ERROR_READING;
  }

  if ((event_bits & EventGroupBits::DECODER_MESSAGE_ERROR)) {
    xEventGroupClearBits(this->event_group_, EventGroupBits::DECODER_MESSAGE_ERROR);
    this->error_ms_ = millis() | 1;  // HATCH PATCH (#38)
    return AudioPipelineState::ERROR_DECODING;
  }

  // HATCH PATCH (#38): after a reader/decoder error the pipeline must reach STOPPED. On 10-09 19:46 a stream's reader
  // failed and the media player stayed ANNOUNCING for 11 min (the i2s speaker also had its error flag set). If we are
  // still not stopped 10 s after the error, say where we are (once) and, if it is only the speaker that hasn't
  // finished, stop it.
  if (this->error_ms_ != 0 && (int32_t) (millis() - this->error_ms_) > 10000) {  // signed: error_ms_ may be now + 1
    ESP_LOGW(TAG, "Still not stopped 10 s after an error: tasks %d/%d, finishing %d, speaker running %d, bits 0x%06x",
             (int) this->read_task_.is_created(), (int) this->decode_task_.is_created(), (int) this->is_finishing_,
             (int) this->speaker_->is_running(), (unsigned) event_bits);
    if (this->is_finishing_ && !this->read_task_.is_created() && !this->decode_task_.is_created()) {
      this->speaker_->stop();
      this->is_finishing_ = false;
    }
    this->error_ms_ = 0;  // one report per error; the watchdog does not repeat
  }

  if ((event_bits & EventGroupBits::READER_MESSAGE_FINISHED) &&
      (!(event_bits & EventGroupBits::READER_MESSAGE_LOADED_MEDIA_TYPE) &&
       (event_bits & EventGroupBits::DECODER_MESSAGE_FINISHED))) {
    // Tasks are finished and there's no media in between the reader and decoder

    if (event_bits & EventGroupBits::PIPELINE_COMMAND_STOP) {
      // Stop command is fully processed, so clear the command bit
      xEventGroupClearBits(this->event_group_, EventGroupBits::PIPELINE_COMMAND_STOP);
      this->hard_stop_ = true;
    }

    // HATCH PATCH: only treat a running speaker as "our audio finishing" if this pipeline actually had
    // tasks. Otherwise something else sharing the speaker (hatch_sd) is misread as an announcement.
    bool had_tasks = this->read_task_.is_created() || this->decode_task_.is_created();
    // HATCH PATCH: a stop that arrived with no tasks alive must not linger and cut the tail of the next stream;
    // apply it now (stop a still-draining speaker) and forget it.
    if (!had_tasks && this->hard_stop_) {
      if (this->is_finishing_) {
        this->speaker_->stop();
      }
      this->hard_stop_ = false;
    }
    if (!this->is_playing_) {
      // The tasks have been stopped for two ``process_state`` calls in a row, so delete the tasks
      if (this->read_task_.is_created() || this->decode_task_.is_created()) {
        this->read_task_.deallocate();
        this->decode_task_.deallocate();
        if (this->hard_stop_) {
          // Stop command was sent, so immediately end the playback
          this->speaker_->stop();
          this->hard_stop_ = false;
        } else {
          // Decoded all the audio, so let the speaker finish playing before stopping
          this->speaker_->finish();
        }
      }
    }
    this->is_playing_ = false;
    if (!this->speaker_->is_running()) {
      this->is_finishing_ = false;  // HATCH PATCH: do not leave a stale flag behind
      this->error_ms_ = 0;          // HATCH PATCH (#38)
      return AudioPipelineState::STOPPED;
    } else if (had_tasks || this->is_finishing_) {
      this->is_finishing_ = true;
    } else {
      this->error_ms_ = 0;                 // HATCH PATCH (#38)
      return AudioPipelineState::STOPPED;  // HATCH PATCH: speaker is busy with someone else's audio
    }
  }

  if (this->pause_state_) {
    return AudioPipelineState::PAUSED;
  }

  if (this->is_finishing_) {
    if (!this->speaker_->is_running()) {
      this->is_finishing_ = false;
    } else {
      return AudioPipelineState::PLAYING;
    }
  }

  if (!this->read_task_.is_created() && !this->decode_task_.is_created()) {
    // No tasks are running, so the pipeline is stopped.
    xEventGroupClearBits(this->event_group_, EventGroupBits::PIPELINE_COMMAND_STOP);
    this->error_ms_ = 0;  // HATCH PATCH (#38)
    return AudioPipelineState::STOPPED;
  }

  this->is_playing_ = true;
  return AudioPipelineState::PLAYING;
}

esp_err_t AudioPipeline::allocate_communications_() {
  if (this->event_group_ == nullptr)
    this->event_group_ = xEventGroupCreate();

  if (this->event_group_ == nullptr) {
    return ESP_ERR_NO_MEM;
  }

  if (this->info_error_queue_ == nullptr)
    this->info_error_queue_ = xQueueCreate(INFO_ERROR_QUEUE_COUNT, sizeof(InfoErrorEvent));

  if (this->info_error_queue_ == nullptr)
    return ESP_ERR_NO_MEM;

  return ESP_OK;
}

esp_err_t AudioPipeline::start_tasks_() {
  if (!this->read_task_.is_created()) {
    // Reader task uses the AudioReader class which uses esp_http_client. This crashes on IDF 5.4 if the task stack is
    // in PSRAM. As a workaround, always allocate the read task in internal memory.
    // HATCH PATCH (#56): the reader goes on core 0 with Wi-Fi and the decoder, one priority step below the decoder.
    // Unpinned at priority 5 it ran on the main loop's core (1) whenever core 0 was busy and, while a stream filled its
    // 2.5 MB buffer at link speed, held the main loop up 150-620 ms at every stream start (clock, buttons, light).
    // Below the decoder it can't starve the audio either: the decoder blocks on the speaker most of the time.
    bool ok;
    if (hatch_reader_on_core0) {
      ok = this->read_task_.create_pinned(read_task, (this->base_name_ + "_read").c_str(), READ_TASK_STACK_SIZE,
                                          (void *) this, this->priority_ > 1 ? this->priority_ - 1 : 1, false, 0);
    } else {
      ok = this->read_task_.create(read_task, (this->base_name_ + "_read").c_str(), READ_TASK_STACK_SIZE, (void *) this,
                                   this->priority_, false);
    }
    if (!ok) {
      return ESP_ERR_NO_MEM;
    }
  }

  if (!this->decode_task_.is_created()) {
    // HATCH PATCH: pinned to core 0 (see HatchPinnedTask)
    if (!this->decode_task_.create_pinned(decode_task, (this->base_name_ + "_decode").c_str(), DECODE_TASK_STACK_SIZE,
                                          (void *) this, this->priority_, this->task_stack_in_psram_, 0)) {
      return ESP_ERR_NO_MEM;
    }
  }

  return ESP_OK;
}

void AudioPipeline::read_task(void *params) {
  AudioPipeline *this_pipeline = (AudioPipeline *) params;

  while (true) {
    xEventGroupSetBits(this_pipeline->event_group_, EventGroupBits::READER_MESSAGE_FINISHED);

    // Wait until the pipeline notifies us the source of the media file
    EventBits_t event_bits = xEventGroupWaitBits(
        this_pipeline->event_group_,
        EventGroupBits::READER_COMMAND_INIT_FILE | EventGroupBits::READER_COMMAND_INIT_HTTP,  // Bit message to read
        pdFALSE,                                                                              // Clear the bit on exit
        pdFALSE,                                                                              // Wait for all the bits,
        portMAX_DELAY);  // Block indefinitely until bit is set

    if (!(event_bits & EventGroupBits::PIPELINE_COMMAND_STOP)) {
      xEventGroupClearBits(this_pipeline->event_group_, EventGroupBits::READER_MESSAGE_FINISHED |
                                                            EventGroupBits::READER_COMMAND_INIT_FILE |
                                                            EventGroupBits::READER_COMMAND_INIT_HTTP);
      InfoErrorEvent event;
      event.source = InfoErrorSource::READER;
      esp_err_t err = ESP_OK;

      // HATCH PATCH (#60): a URL stream that drops comes back (hatch_stream_reader.h); files from flash as before.
      std::unique_ptr<HatchStreamReader> reader = make_unique<HatchStreamReader>(this_pipeline->transfer_buffer_size_);
      const bool is_url = !(event_bits & EventGroupBits::READER_COMMAND_INIT_FILE);

      if (!is_url) {
        err = reader->start(this_pipeline->current_audio_file_, this_pipeline->current_audio_file_type_);
      } else {
        err = reader->start_stream(this_pipeline->current_uri_, this_pipeline->current_audio_file_type_);
      }

      if (err == ESP_OK) {
        size_t file_ring_buffer_size = this_pipeline->buffer_size_;

        std::shared_ptr<ring_buffer::RingBuffer> temp_ring_buffer;

        if (!this_pipeline->raw_file_ring_buffer_.use_count()) {
          temp_ring_buffer = ring_buffer::RingBuffer::create(file_ring_buffer_size);
          this_pipeline->raw_file_ring_buffer_ = temp_ring_buffer;
        }

        if (!this_pipeline->raw_file_ring_buffer_.use_count()) {
          err = ESP_ERR_NO_MEM;
        } else {
          reader->add_sink(this_pipeline->raw_file_ring_buffer_);
        }
      }

      if (err != ESP_OK) {
        // Send specific error message
        event.err = err;
        xQueueSend(this_pipeline->info_error_queue_, &event, portMAX_DELAY);

        // Setting up the reader failed, stop the pipeline
        xEventGroupSetBits(this_pipeline->event_group_,
                           EventGroupBits::READER_MESSAGE_ERROR | EventGroupBits::PIPELINE_COMMAND_STOP);
      } else {
        // Send the file type to the pipeline
        event.file_type = this_pipeline->current_audio_file_type_;
        xQueueSend(this_pipeline->info_error_queue_, &event, portMAX_DELAY);
        xEventGroupSetBits(this_pipeline->event_group_, EventGroupBits::READER_MESSAGE_LOADED_MEDIA_TYPE);
      }

      while (true) {
        event_bits = xEventGroupGetBits(this_pipeline->event_group_);

        if (event_bits & EventGroupBits::PIPELINE_COMMAND_STOP) {
          break;
        }

        audio::AudioReaderState reader_state = is_url ? reader->read_stream() : reader->read();

        if (reader_state == audio::AudioReaderState::FINISHED) {
          break;
        } else if (reader_state == audio::AudioReaderState::FAILED) {
          xEventGroupSetBits(this_pipeline->event_group_,
                             EventGroupBits::READER_MESSAGE_ERROR | EventGroupBits::PIPELINE_COMMAND_STOP);
          break;
        }
      }
      event_bits = xEventGroupGetBits(this_pipeline->event_group_);
      if ((event_bits & EventGroupBits::READER_MESSAGE_LOADED_MEDIA_TYPE) ||
          (this_pipeline->raw_file_ring_buffer_.use_count() == 1)) {
        // Decoder task hasn't started yet, so delay a bit before releasing ownership of the ring buffer
        delay(10);
      }
    }
  }
}

void AudioPipeline::decode_task(void *params) {
  AudioPipeline *this_pipeline = (AudioPipeline *) params;

  while (true) {
    xEventGroupSetBits(this_pipeline->event_group_, EventGroupBits::DECODER_MESSAGE_FINISHED);

    // Wait until the reader notifies us that the media type is available
    EventBits_t event_bits =
        xEventGroupWaitBits(this_pipeline->event_group_,
                            EventGroupBits::READER_MESSAGE_LOADED_MEDIA_TYPE,  // Bit message to read
                            pdFALSE,                                           // Clear the bit on exit
                            pdFALSE,                                           // Wait for all the bits,
                            portMAX_DELAY);                                    // Block indefinitely until bit is set

    xEventGroupClearBits(this_pipeline->event_group_,
                         EventGroupBits::DECODER_MESSAGE_FINISHED | EventGroupBits::READER_MESSAGE_LOADED_MEDIA_TYPE);

    if (!(event_bits & EventGroupBits::PIPELINE_COMMAND_STOP)) {
      InfoErrorEvent event;
      event.source = InfoErrorSource::DECODER;

      std::unique_ptr<audio::AudioDecoder> decoder =
          make_unique<audio::AudioDecoder>(this_pipeline->transfer_buffer_size_, this_pipeline->transfer_buffer_size_);

      esp_err_t err = decoder->start(this_pipeline->current_audio_file_type_);
      decoder->add_source(this_pipeline->raw_file_ring_buffer_);

      if (err != ESP_OK) {
        // Send specific error message
        event.err = err;
        xQueueSend(this_pipeline->info_error_queue_, &event, portMAX_DELAY);

        // Setting up the decoder failed, stop the pipeline
        xEventGroupSetBits(this_pipeline->event_group_,
                           EventGroupBits::DECODER_MESSAGE_ERROR | EventGroupBits::PIPELINE_COMMAND_STOP);
      }

      bool has_stream_info = false;
      bool started_playback = false;

      size_t initial_bytes_to_buffer = 0;
      // HATCH PATCH: rebuffering state (see HATCH_STREAM_PREBUFFER_MS)
      size_t hatch_low_bytes = 0, hatch_resume_bytes = 0;
      bool hatch_rebuffering = false;
      uint32_t hatch_rebuffer_since = 0, hatch_rebuffer_count = 0;

      while (true) {
        event_bits = xEventGroupGetBits(this_pipeline->event_group_);

        if (event_bits & EventGroupBits::PIPELINE_COMMAND_STOP) {
          break;
        }

        // Update pause state
        if (!started_playback) {
          if (!(event_bits & EventGroupBits::READER_MESSAGE_FINISHED)) {
            decoder->set_pause_output_state(true);
          } else {
            started_playback = true;
          }
        } else {
          // HATCH PATCH: pause output while the stream refills; resume at the high mark or when the reader is done.
          bool reader_done = event_bits & EventGroupBits::READER_MESSAGE_FINISHED;
          std::shared_ptr<ring_buffer::RingBuffer> hatch_rb = this_pipeline->raw_file_ring_buffer_.lock();
          if (hatch_rb != nullptr && hatch_low_bytes > 0) {
            size_t avail = hatch_rb->available();
            if (!hatch_rebuffering && !reader_done && avail < hatch_low_bytes) {
              hatch_rebuffering = true;
              hatch_rebuffer_since = millis();
              hatch_rebuffer_count++;
              ESP_LOGI(TAG, "Stream buffer low (%u bytes); rebuffering (%u)", (unsigned) avail, (unsigned) hatch_rebuffer_count);
            } else if (hatch_rebuffering && (reader_done || avail >= hatch_resume_bytes)) {
              hatch_rebuffering = false;
              ESP_LOGI(TAG, "Stream resumed after %u ms of rebuffering", (unsigned) (millis() - hatch_rebuffer_since));
            }
          }
          decoder->set_pause_output_state(this_pipeline->pause_state_ || hatch_rebuffering);
        }

        // Stop gracefully if the reader has finished
        audio::AudioDecoderState decoder_state = decoder->decode(event_bits & EventGroupBits::READER_MESSAGE_FINISHED);

        if ((decoder_state == audio::AudioDecoderState::DECODING) ||
            (decoder_state == audio::AudioDecoderState::FINISHED)) {
          this_pipeline->playback_ms_ = decoder->get_playback_ms();
        }

        if (decoder_state == audio::AudioDecoderState::FINISHED) {
          break;
        } else if (decoder_state == audio::AudioDecoderState::FAILED) {
          if (!has_stream_info) {
            event.decoding_err = DecodingError::FAILED_HEADER;
            xQueueSend(this_pipeline->info_error_queue_, &event, portMAX_DELAY);
          }
          xEventGroupSetBits(this_pipeline->event_group_,
                             EventGroupBits::DECODER_MESSAGE_ERROR | EventGroupBits::PIPELINE_COMMAND_STOP);
          break;
        }

        if (!has_stream_info && decoder->get_audio_stream_info().has_value()) {
          has_stream_info = true;

          this_pipeline->current_audio_stream_info_ = decoder->get_audio_stream_info().value();

          // Send the stream information to the pipeline
          event.audio_stream_info = this_pipeline->current_audio_stream_info_;

          if (this_pipeline->current_audio_stream_info_.get_bits_per_sample() != 16) {
            // Error state, incompatible bits per sample
            event.decoding_err = DecodingError::INCOMPATIBLE_BITS_PER_SAMPLE;
            xEventGroupSetBits(this_pipeline->event_group_,
                               EventGroupBits::DECODER_MESSAGE_ERROR | EventGroupBits::PIPELINE_COMMAND_STOP);
          } else if ((this_pipeline->current_audio_stream_info_.get_channels() > 2)) {
            // Error state, incompatible number of channels
            event.decoding_err = DecodingError::INCOMPATIBLE_CHANNELS;
            xEventGroupSetBits(this_pipeline->event_group_,
                               EventGroupBits::DECODER_MESSAGE_ERROR | EventGroupBits::PIPELINE_COMMAND_STOP);
          } else {
            // Send audio directly to the speaker
            this_pipeline->speaker_->set_audio_stream_info(this_pipeline->current_audio_stream_info_);
            // HATCH PATCH: route the decoded audio through a tap so the light can react to it.
            static HatchTapSink hatch_tap_sink;
            hatch_tap_sink.speaker = this_pipeline->speaker_;
            hatch_tap_sink.channels = this_pipeline->current_audio_stream_info_.get_channels();
            decoder->add_sink(&hatch_tap_sink);
          }

          initial_bytes_to_buffer = std::min(this_pipeline->current_audio_stream_info_.ms_to_bytes(INITIAL_BUFFER_MS),
                                             this_pipeline->buffer_size_ * 3 / 4);
          // HATCH PATCH: a URL stream buffers longer before it starts and gets the rebuffer marks (same compression
          // estimates as below, applied after the switch).
          if (this_pipeline->current_audio_file_ == nullptr) {
            initial_bytes_to_buffer = std::min(this_pipeline->current_audio_stream_info_.ms_to_bytes(HATCH_STREAM_PREBUFFER_MS),
                                               this_pipeline->buffer_size_ * 3 / 4);
            hatch_low_bytes = this_pipeline->current_audio_stream_info_.ms_to_bytes(HATCH_REBUFFER_LOW_MS);
            hatch_resume_bytes = std::min(this_pipeline->current_audio_stream_info_.ms_to_bytes(HATCH_REBUFFER_RESUME_MS),
                                          this_pipeline->buffer_size_ * 3 / 4);
          }

          switch (this_pipeline->current_audio_file_type_) {
#ifdef USE_AUDIO_MP3_SUPPORT
            case audio::AudioFileType::MP3:
              initial_bytes_to_buffer /= 8;  // Estimate the MP3 compression factor is 8
              break;
#endif
#ifdef USE_AUDIO_FLAC_SUPPORT
            case audio::AudioFileType::FLAC:
              initial_bytes_to_buffer /= 2;  // Estimate the FLAC compression factor is 2
              break;
#endif
#ifdef USE_AUDIO_OPUS_SUPPORT
            case audio::AudioFileType::OPUS:
              initial_bytes_to_buffer /= 8;  // Estimate the Opus compression factor is 8
              break;
#endif
            default:
              break;
          }
          // HATCH PATCH: the rebuffer marks are compressed bytes too: scale them like initial_bytes_to_buffer.
          if (hatch_low_bytes > 0) {
            size_t pcm_initial = std::min(this_pipeline->current_audio_stream_info_.ms_to_bytes(HATCH_STREAM_PREBUFFER_MS),
                                          this_pipeline->buffer_size_ * 3 / 4);
            if (pcm_initial > 0 && initial_bytes_to_buffer < pcm_initial) {
              size_t factor = pcm_initial / (initial_bytes_to_buffer > 0 ? initial_bytes_to_buffer : 1);
              hatch_low_bytes /= factor;
              hatch_resume_bytes /= factor;
            }
          }
          xQueueSend(this_pipeline->info_error_queue_, &event, portMAX_DELAY);
        }

        if (!started_playback && has_stream_info) {
          // Verify enough data is available before starting playback
          std::shared_ptr<ring_buffer::RingBuffer> temp_ring_buffer = this_pipeline->raw_file_ring_buffer_.lock();
          if (temp_ring_buffer != nullptr && temp_ring_buffer->available() >= initial_bytes_to_buffer) {
            started_playback = true;
          }
        }
      }
    }
  }
}

}  // namespace esphome::speaker

#endif
