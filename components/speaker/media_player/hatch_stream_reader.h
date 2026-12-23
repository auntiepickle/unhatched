#pragma once

#ifdef USE_ESP32

// HATCH PATCH (#60): a URL stream that drops is picked up again instead of ending the item.
//
// ESPHome's AudioReader ends an item at the first connection error (or after 30 s without a byte), and the media player
// then goes idle, which Home Assistant takes for the end of the story. On 11-18 a one-second Wi-Fi drop ended a
// 45-minute story after 9 minutes. This reader (a subclass, so ESPHome's own code stays untouched) does what ESPHome's
// does, plus:
//  - A file (the answer had a Content-Length) that drops is fetched again from the byte where it broke off, with an
//    HTTP Range request. Only a 206 answer whose Content-Range starts at that byte, for a file of the same length, is
//    accepted, so the decoder sees one unbroken file.
//  - A live MP3 stream (no length, not chunked, and an `icy-*` header, as internet radio and this project's Spotify
//    bridge send) is opened again and goes on from about "now" (the bridge first repeats its last few seconds); the MP3
//    decoder finds the next frame by itself. Such a stream is reopened when the server closes it too: the bridge's
//    stream never ends by itself (Home Assistant stops the Hatch at the end of a story). An MP3 without the header is
//    treated as a file that can't come back, so a finite one is never replayed.
//  - Anything else ends as before: Home Assistant's proxy (chunked Opus/FLAC/MP3) would start over from the beginning.
// A drop is a connection error, or STALL_MS without a byte while there is room for one. Attempts: at once, then every
// RETRY_GAP_MS, for WINDOW_MS from the first drop (a stream that comes back but drops again within 30 s keeps the first
// drop's window). Meanwhile the pipeline's rebuffering pauses the output (logged) and the media player stays
// "playing". A try blocks the reader for up to three RETRY_HTTP_TIMEOUT_MS waits (connect, request, headers) plus a
// DNS lookup if the URL has a host name: a stop is seen between tries, so at worst about 10 s later.
//
// Also (not #60): ESPHome's 30 s "Timed out" counted from the last byte even while the buffer was full (a long pause),
// so a read right after a pause could time out at once. Here it counts only time spent waiting with room to spare.

#include "esphome/components/audio/audio.h"
#include "esphome/components/audio/audio_reader.h"
#include "esphome/components/audio/audio_transfer_buffer.h"
#include "esphome/core/hal.h"
#include "esphome/core/log.h"

#include <esp_http_client.h>
#if CONFIG_MBEDTLS_CERTIFICATE_BUNDLE
#include "esp_crt_bundle.h"
#endif

#include <cctype>
#include <cinttypes>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <strings.h>
#include <string>

namespace esphome::speaker {

// Test builds set this to drop the connection the way a network failure would (tests/device/streamdiag.h).
inline volatile bool hatch_test_cut_stream = false;
// Drops that came back, since boot (test builds show it as a sensor).
inline volatile uint32_t hatch_stream_reconnects = 0;

class HatchStreamReader : public audio::AudioReader {
 public:
  static constexpr uint32_t STALL_MS = 10000;
  static constexpr uint32_t WINDOW_MS = 60000;
  static constexpr uint32_t RETRY_GAP_MS = 2000;
  static constexpr uint32_t HEALTHY_MS = 30000;   // good data for this long after a comeback: the next drop is new
  static constexpr uint32_t TIMEOUT_MS = 30000;   // ESPHome's "Timed out" for streams that can't come back
  static constexpr int FIRST_HTTP_TIMEOUT_MS = 5000;  // as ESPHome's reader
  static constexpr int RETRY_HTTP_TIMEOUT_MS = 3000;

  explicit HatchStreamReader(size_t buffer_size) : audio::AudioReader(buffer_size) {}

  /// Like AudioReader::start(uri, file_type), and remembers what a comeback needs.
  esp_err_t start_stream(const std::string &uri, audio::AudioFileType &file_type) {
    file_type = audio::AudioFileType::NONE;
    this->uri_ = uri;
    if (uri.empty())
      return ESP_ERR_INVALID_ARG;
    esp_err_t err = this->connect_(0, FIRST_HTTP_TIMEOUT_MS, true);
    if (err != ESP_OK)
      return err;
    if (this->audio_file_type_ == audio::AudioFileType::NONE) {
      // No usable Content-Type: go by the URL, as ESPHome does
      char url[500];
      if (esp_http_client_get_url(this->client_, url, sizeof(url)) != ESP_OK) {
        this->cleanup_connection_();
        return ESP_FAIL;
      }
      this->audio_file_type_ = audio::detect_audio_file_type(nullptr, url);
      if (this->audio_file_type_ == audio::AudioFileType::NONE) {
        this->cleanup_connection_();
        return ESP_ERR_NOT_SUPPORTED;
      }
    }
    file_type = this->type_ = this->audio_file_type_;
    int64_t len = esp_http_client_get_content_length(this->client_);
    this->length_ = (!this->resp_chunked_ && len > 0) ? len : -1;
    this->live_mp3_ = false;
#ifdef USE_AUDIO_MP3_SUPPORT
    this->live_mp3_ = this->length_ < 0 && !this->resp_chunked_ && this->resp_icy_ &&
                      this->type_ == audio::AudioFileType::MP3;
#endif
    this->received_ = 0;
    this->last_data_read_ms_ = millis();
    this->output_transfer_buffer_ = audio::AudioSinkTransferBuffer::create(this->buffer_size_);
    if (this->output_transfer_buffer_ == nullptr)
      return ESP_ERR_NO_MEM;
    ESP_LOGD(TAG, "Stream: %s, %s", this->length_ > 0 ? "a file (resumable)" : "no length",
             this->live_mp3_ ? "live MP3 (reopened if it drops)" : (this->length_ > 0 ? "" : "not resumable"));
    return ESP_OK;
  }

  /// Like AudioReader::read() for a URL started with start_stream().
  audio::AudioReaderState read_stream() {
    if (this->output_transfer_buffer_ == nullptr)
      return audio::AudioReaderState::FAILED;
    // Whatever has arrived goes on to the ring buffer, connected or not
    this->output_transfer_buffer_->transfer_data_to_sink(pdMS_TO_TICKS(20), false);
    if (this->retrying_)
      return this->retry_();
    if (this->client_ == nullptr)
      return audio::AudioReaderState::FAILED;

    if (hatch_test_cut_stream) {
      hatch_test_cut_stream = false;
      if (this->can_come_back_())
        return this->dropped_("cut by a test");
      ESP_LOGW(TAG, "Stream cut by a test (this stream can't come back)");
      this->cleanup_connection_();
      return audio::AudioReaderState::FAILED;
    }

    if (esp_http_client_is_complete_data_received(this->client_)) {
      // The client may still hold bytes that came in with the headers (a short answer: the end of a file after a
      // resume, or a small file); it counts them as received already. Take them first, then judge the end.
      if (this->output_transfer_buffer_->free() > 0) {
        int n = esp_http_client_read(this->client_, (char *) this->output_transfer_buffer_->get_buffer_end(),
                                     this->output_transfer_buffer_->free());
        if (n > 0) {
          this->output_transfer_buffer_->increase_buffer_length(n);
          this->received_ += (uint64_t) n;
          this->last_data_read_ms_ = millis();
          return audio::AudioReaderState::READING;
        }
      } else {
        return audio::AudioReaderState::READING;  // room first
      }
      if (this->live_mp3_)
        return this->dropped_("closed by the server");
      if (this->length_ > 0 && this->received_ < (uint64_t) this->length_)
        return this->dropped_("the answer ended early");  // e.g. a short 206
      if (this->output_transfer_buffer_->available() == 0) {
        this->cleanup_connection_();
        return audio::AudioReaderState::FINISHED;
      }
      return audio::AudioReaderState::READING;
    }

    uint32_t now = millis();
    if (this->output_transfer_buffer_->free() == 0) {
      this->waiting_ = false;  // full (paused, or the decoder is behind): not waiting for the network
      return audio::AudioReaderState::READING;
    }
    int n = esp_http_client_read(this->client_, (char *) this->output_transfer_buffer_->get_buffer_end(),
                                 this->output_transfer_buffer_->free());
    now = millis();
    if (n > 0) {
      this->output_transfer_buffer_->increase_buffer_length(n);
      this->received_ += (uint64_t) n;
      this->last_data_read_ms_ = now;
      this->waiting_ = false;
      if (this->in_spell_ && now - this->back_ms_ > HEALTHY_MS)
        this->in_spell_ = false;  // good again for a while: a later drop gets a window of its own
      return audio::AudioReaderState::READING;
    }
    if (n < 0 && n != -ESP_ERR_HTTP_EAGAIN) {
      // A true connection error
      if (this->can_come_back_())
        return this->dropped_("connection lost");
      this->cleanup_connection_();
      return audio::AudioReaderState::FAILED;
    }
    // Nothing arrived in time
    if (!this->waiting_) {
      this->waiting_ = true;
      this->want_since_ = now;
    }
    if (this->can_come_back_() && now - this->want_since_ > STALL_MS)
      return this->dropped_("no data for 10 s");
    if (now - this->want_since_ > TIMEOUT_MS) {
      ESP_LOGE(TAG, "Timed out");
      this->cleanup_connection_();
      return audio::AudioReaderState::FAILED;
    }
    delay(20);
    return audio::AudioReaderState::READING;
  }

 protected:
  static constexpr const char *TAG = "speaker_media_player.pipeline";

  bool can_come_back_() const {
    return (this->length_ > 0 && this->received_ < (uint64_t) this->length_) || this->live_mp3_;
  }

  audio::AudioReaderState dropped_(const char *why) {
    this->cleanup_connection_();
    uint32_t now = millis();
    if (this->in_spell_ && now - this->back_ms_ > HEALTHY_MS)
      this->in_spell_ = false;  // long enough since the last comeback (e.g. a pause since then): a new spell
    // The first drop of a spell is tried again at once; a comeback that drops again (within HEALTHY_MS) waits
    // RETRY_GAP_MS first, so a server that answers and closes at once is not hammered for the whole window.
    this->next_try_ms_ = this->in_spell_ ? now + RETRY_GAP_MS : now;
    this->this_drop_ms_ = now;
    if (!this->in_spell_) {
      this->in_spell_ = true;
      this->drop_ms_ = now;
    }
    this->retrying_ = true;
    this->waiting_ = false;
    this->attempts_ = 0;
    if (this->length_ > 0) {
      ESP_LOGW(TAG, "Stream dropped (%s) at byte %" PRIu64 " of %" PRId64 "; reconnecting", why, this->received_,
               this->length_);
    } else {
      ESP_LOGW(TAG, "Live stream dropped (%s); reconnecting", why);
    }
    return audio::AudioReaderState::READING;
  }

  audio::AudioReaderState retry_() {
    uint32_t now = millis();
    if (now - this->drop_ms_ > WINDOW_MS) {
      ESP_LOGE(TAG, "Stream did not come back within %u s (%u tries)", (unsigned) (WINDOW_MS / 1000),
               (unsigned) this->attempts_);
      this->retrying_ = false;
      return audio::AudioReaderState::FAILED;
    }
    if ((int32_t) (now - this->next_try_ms_) < 0) {
      delay(50);
      return audio::AudioReaderState::READING;
    }
    this->attempts_++;
    uint64_t offset = this->live_mp3_ ? 0 : this->received_;
    esp_err_t err = this->connect_(offset, RETRY_HTTP_TIMEOUT_MS, false);
    if (err == ESP_OK)
      err = this->check_comeback_(offset);
    if (err == ESP_ERR_NOT_SUPPORTED) {
      this->retrying_ = false;
      return audio::AudioReaderState::FAILED;
    }
    if (err != ESP_OK) {
      this->next_try_ms_ = millis() + RETRY_GAP_MS;
      return audio::AudioReaderState::READING;
    }
    this->retrying_ = false;
    this->waiting_ = false;
    this->last_data_read_ms_ = this->back_ms_ = millis();
    hatch_stream_reconnects = hatch_stream_reconnects + 1;
    if (offset > 0) {
      ESP_LOGI(TAG, "Stream back after %u ms (try %u), resuming at byte %" PRIu64,
               (unsigned) (this->back_ms_ - this->this_drop_ms_), (unsigned) this->attempts_, offset);
    } else {
      ESP_LOGI(TAG, "Live stream back after %u ms (try %u)", (unsigned) (this->back_ms_ - this->this_drop_ms_),
               (unsigned) this->attempts_);
    }
    return audio::AudioReaderState::READING;
  }

  // After a comeback: the right part of the same file, or the same kind of live stream.
  esp_err_t check_comeback_(uint64_t offset) {
    int status = esp_http_client_get_status_code(this->client_);
    if (offset > 0) {
      if (status != 206 || this->range_start_ != (int64_t) offset ||
          (this->range_total_ >= 0 && this->range_total_ != this->length_)) {
        ESP_LOGE(TAG, "The server can't resume this file at byte %" PRIu64 " (HTTP %d, from %" PRId64 " of %" PRId64 ")",
                 offset, status, this->range_start_, this->range_total_);
        this->cleanup_connection_();
        return ESP_ERR_NOT_SUPPORTED;
      }
      return ESP_OK;
    }
    if (status != 200 ||
        (this->audio_file_type_ != audio::AudioFileType::NONE && this->audio_file_type_ != this->type_)) {
      this->cleanup_connection_();
      return ESP_FAIL;
    }
    return ESP_OK;
  }

  void reset_response_info_() {
    this->resp_chunked_ = false;
    this->resp_icy_ = false;
    this->range_start_ = this->range_total_ = -1;
    this->audio_file_type_ = audio::AudioFileType::NONE;
  }

  // Open the URL (from `offset` with a Range request), follow redirects and read the headers, as ESPHome's reader does.
  // A first connection gets ESPHome's retries for missing headers; a comeback tries once (retry_() tries again later).
  // On a comeback a 4xx answer is final (ESP_ERR_NOT_SUPPORTED); anything else that fails may work on the next try.
  esp_err_t connect_(uint64_t offset, int timeout_ms, bool first) {
    esp_http_client_config_t cfg = {};
    cfg.url = this->uri_.c_str();
    cfg.cert_pem = nullptr;
    cfg.disable_auto_redirect = false;
    cfg.max_redirection_count = 5;
    cfg.event_handler = &HatchStreamReader::on_http_event_;
    cfg.user_data = this;
    cfg.buffer_size = 2048;
    cfg.keep_alive_enable = true;
    cfg.timeout_ms = timeout_ms;
#if CONFIG_MBEDTLS_CERTIFICATE_BUNDLE
    if (this->uri_.find("https:") != std::string::npos)
      cfg.crt_bundle_attach = esp_crt_bundle_attach;
#endif
    char range[40];
    if (offset > 0)
      snprintf(range, sizeof(range), "bytes=%" PRIu64 "-", offset);

    int64_t header_length = -1;
    const int fetches = first ? 7 : 1;  // ESPHome: one fetch plus up to 6 more on EAGAIN
    for (int i = 0; i < fetches; i++) {
      this->cleanup_connection_();
      this->reset_response_info_();
      this->client_ = esp_http_client_init(&cfg);
      if (this->client_ == nullptr)
        return ESP_FAIL;
      if (offset > 0)
        esp_http_client_set_header(this->client_, "Range", range);
      esp_err_t err = esp_http_client_open(this->client_, 0);
      if (err != ESP_OK && i == 0) {
        if (first)
          ESP_LOGE(TAG, "Failed to open URL");
        this->cleanup_connection_();
        return err;
      }
      header_length = esp_http_client_fetch_headers(this->client_);
      if (header_length >= 0 || header_length != -ESP_ERR_HTTP_EAGAIN)
        break;
    }
    if (header_length < 0) {
      if (first)
        ESP_LOGE(TAG, "Failed to fetch headers");
      this->cleanup_connection_();
      return ESP_FAIL;
    }
    esp_err_t bad = this->check_status_(first);
    if (bad != ESP_OK)
      return bad;
    int redirects = 0;
    while (esp_http_client_set_redirection(this->client_) == ESP_OK && redirects < 5) {
      this->reset_response_info_();
      if (esp_http_client_open(this->client_, 0) != ESP_OK || esp_http_client_fetch_headers(this->client_) < 0) {
        this->cleanup_connection_();
        return ESP_FAIL;
      }
      bad = this->check_status_(first);
      if (bad != ESP_OK)
        return bad;
      redirects++;
    }
    return ESP_OK;
  }

  esp_err_t check_status_(bool first) {
    int status = esp_http_client_get_status_code(this->client_);
    if (status >= 200 && status <= 308)
      return ESP_OK;
    if (!first)
      ESP_LOGW(TAG, "Reconnect answered HTTP %d", status);
    this->cleanup_connection_();
    return (!first && status >= 400 && status < 500) ? ESP_ERR_NOT_SUPPORTED : ESP_FAIL;
  }

  static bool contains_nocase_(const char *haystack, const char *needle) {
    size_t n = strlen(needle);
    for (const char *p = haystack; *p != '\0'; p++) {
      if (strncasecmp(p, needle, n) == 0)
        return true;
    }
    return false;
  }

  static esp_err_t on_http_event_(esp_http_client_event_t *evt) {
    auto *self = static_cast<HatchStreamReader *>(evt->user_data);
    if (evt->event_id != HTTP_EVENT_ON_HEADER || self == nullptr || evt->header_key == nullptr ||
        evt->header_value == nullptr)
      return ESP_OK;
    if (strncasecmp(evt->header_key, "icy-", 4) == 0) {
      self->resp_icy_ = true;  // internet radio, or the Spotify bridge: a live stream
    } else if (strcasecmp(evt->header_key, "Content-Type") == 0) {
      self->audio_file_type_ = audio::detect_audio_file_type(evt->header_value, nullptr);
    } else if (strcasecmp(evt->header_key, "Transfer-Encoding") == 0) {
      if (contains_nocase_(evt->header_value, "chunked"))
        self->resp_chunked_ = true;
    } else if (strcasecmp(evt->header_key, "Content-Range") == 0) {
      // bytes <first>-<last>/<total or *>
      const char *v = evt->header_value;
      while (*v == ' ')
        v++;
      if (strncasecmp(v, "bytes", 5) == 0) {
        v += 5;
        while (*v == ' ')
          v++;
        char *end = nullptr;
        unsigned long long from = strtoull(v, &end, 10);
        if (end != v && *end == '-') {
          self->range_start_ = (int64_t) from;
          const char *slash = strchr(end, '/');
          if (slash != nullptr && isdigit((unsigned char) slash[1]))
            self->range_total_ = (int64_t) strtoull(slash + 1, nullptr, 10);
        }
      }
    }
    return ESP_OK;
  }

  std::string uri_;
  audio::AudioFileType type_{audio::AudioFileType::NONE};
  int64_t length_{-1};    // the whole file's length; -1 = none given
  uint64_t received_{0};  // bytes of the file passed on so far = where a comeback resumes
  bool live_mp3_{false};
  // from the last answer's headers
  bool resp_chunked_{false};
  bool resp_icy_{false};
  int64_t range_start_{-1};
  int64_t range_total_{-1};
  // drops (times are millis(); every comparison is a difference, so the 49-day wrap is harmless)
  bool retrying_{false};
  bool in_spell_{false};     // a drop happened and the stream has not been good for HEALTHY_MS since
  uint32_t drop_ms_{0};      // the first drop of this spell (the 60 s window counts from it)
  uint32_t this_drop_ms_{0}; // the latest drop (the log's "back after")
  uint32_t back_ms_{0};      // the last comeback
  uint32_t next_try_ms_{0};
  uint32_t attempts_{0};
  bool waiting_{false};      // waiting for data with room to put it ...
  uint32_t want_since_{0};   // ... since
};

}  // namespace esphome::speaker

#endif
