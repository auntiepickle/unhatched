#include <atomic>  // HATCH PATCH
#include "TrackPlayer.h"

#include <mutex>        // for mutex, scoped_lock
#include <string>       // for string
#include <type_traits>  // for remove_extent_t
#include <vector>       // for vector, vector<>::value_type

#include "BellLogger.h"        // for AbstractLogger
#include "BellUtils.h"         // for BELL_SLEEP_MS
#include "Logger.h"            // for CSPOT_LOG
#include "Packet.h"            // for cspot
#include "TrackQueue.h"        // for CDNTrackStream, CDNTrackStream::TrackInfo
#include "WrappedSemaphore.h"  // for WrappedSemaphore

#ifdef BELL_VORBIS_FLOAT
#define VORBIS_SEEK(file, position) \
  (ov_time_seek(file, (double)position / 1000))
#define VORBIS_READ(file, buffer, bufferSize, section) \
  (ov_read(file, buffer, bufferSize, 0, 2, 1, section))
#else
#define VORBIS_SEEK(file, position) (ov_time_seek(file, position))
#define VORBIS_READ(file, buffer, bufferSize, section) \
  (ov_read(file, buffer, bufferSize, section))
#endif

namespace cspot {
struct Context;
struct TrackReference;
}  // namespace cspot

using namespace cspot;

static size_t vorbisReadCb(void* ptr, size_t size, size_t nmemb,
                           TrackPlayer* self) {
  return self->_vorbisRead(ptr, size, nmemb);
}

static int vorbisCloseCb(TrackPlayer* self) {
  return self->_vorbisClose();
}

static int vorbisSeekCb(TrackPlayer* self, int64_t offset, int whence) {

  return self->_vorbisSeek(offset, whence);
}

static long vorbisTellCb(TrackPlayer* self) {
  return self->_vorbisTell();
}

TrackPlayer::TrackPlayer(std::shared_ptr<cspot::Context> ctx,
                         std::shared_ptr<cspot::TrackQueue> trackQueue,
                         EOFCallback eof, TrackLoadedCallback trackLoaded)
    : bell::Task("cspot_player", 48 * 1024, -2, 0)  /* HATCH PATCH: decoder on core 0 just above the other Spotify tasks (was +5 on core 1, the main loop's core) */ {
  this->ctx = ctx;
  this->eofCallback = eof;
  this->trackLoaded = trackLoaded;
  this->trackQueue = trackQueue;
  this->playbackSemaphore = std::make_unique<bell::WrappedSemaphore>(5);

  // Initialize vorbis callbacks
  vorbisFile = {};
  vorbisCallbacks = {
      (decltype(ov_callbacks::read_func))&vorbisReadCb,
      (decltype(ov_callbacks::seek_func))&vorbisSeekCb,
      (decltype(ov_callbacks::close_func))&vorbisCloseCb,
      (decltype(ov_callbacks::tell_func))&vorbisTellCb,
  };
}

// HATCH PATCH: upstream's task held a std::mutex from start to end, and stop() locked it to wait for the end.
// A FreeRTOS task gives an inherited priority back only when it holds no mutex at all, so whatever priority
// the task once inherited (the Wi-Fi task, priority 23, waits for the shared crypto hardware now and then)
// stayed for good: the decoder and the fetches ran above the speaker task and stalled it. A flag instead.
static std::atomic<bool> hatchPlayerAlive{false};

// HATCH PATCH: true while the player has nothing to decode because the track it needs is not loaded yet.
// The queue then loads that track at once (TrackQueue.cpp, stepLoadCDNUrl()).
static std::atomic<bool> hatchPlayerWaiting{false};
bool hatch_cspot_player_waiting() {
  return hatchPlayerWaiting;
}
static void hatchWaitPlayerEnd() {
  while (hatchPlayerAlive)
    BELL_SLEEP_MS(10);
  BELL_SLEEP_MS(20);  // bell's task wrapper reads the object once more after runTask() has returned
}

TrackPlayer::~TrackPlayer() {
  isRunning = false;
  resetState();
  hatchWaitPlayerEnd();
}

void TrackPlayer::start() {
  if (!isRunning) {
    isRunning = true;
    hatchPlayerAlive = true;  // HATCH PATCH: set here, not in the task, so that stop() cannot come first
    if (!startTask())
      hatchPlayerAlive = false;
  }
}

void TrackPlayer::stop() {
  isRunning = false;
  resetState();
  hatchWaitPlayerEnd();  // HATCH PATCH
}

void TrackPlayer::resetState(bool paused) {
  // Mark for reset
  this->pendingReset = true;
  this->currentSongPlaying = false;
  this->startPaused = paused;

  std::scoped_lock lock(dataOutMutex);

  CSPOT_LOG(info, "Resetting state");
}

void TrackPlayer::seekMs(size_t ms) {
  if (inFuture) {
    // We're in the middle of the next track, so we need to reset the player in order to seek
    resetState();
  }

  CSPOT_LOG(info, "Seeking...");
  this->pendingSeekPositionMs = ms;
}

void TrackPlayer::runTask() {
  // HATCH PATCH: no mutex held for the task's life (see hatchPlayerAlive above)
  struct HatchAlive {
    ~HatchAlive() {
      hatchPlayerWaiting = false;
      hatchPlayerAlive = false;
    }
  } hatchAlive;

  std::shared_ptr<QueuedTrack> track, newTrack = nullptr;

  int trackOffset = 0;
  bool eof = false;
  bool endOfQueueReached = false;
  std::shared_ptr<QueuedTrack> hatchPrevTrack;  // HATCH PATCH: see the catch below
  int hatchUnanswered = 0;        // HATCH PATCH: waits of 5 s in a row for a request without an answer
  bool hatchAnnounced = false;    // HATCH PATCH: a track of this session has been reported as loaded

  while (isRunning) {
    // Ensure we even have any tracks to play
    if (!this->trackQueue->hasTracks() ||
        (!pendingReset && endOfQueueReached && trackQueue->isFinished())) {
      hatchPlayerWaiting = false;  // HATCH PATCH
      this->trackQueue->playableSemaphore->twait(300);
      continue;
    }

    // Last track was interrupted, reset to default
    if (pendingReset) {
      track = nullptr;
      pendingReset = false;
      inFuture = false;
    }

    endOfQueueReached = false;

    // Wait 800ms. If next reset is requested in meantime, restart the queue.
    // Gets rid of excess actions during rapid queueing
    BELL_SLEEP_MS(50);

    if (pendingReset) {
      continue;
    }

    newTrack = trackQueue->consumeTrack(track, trackOffset);

    if (newTrack == nullptr) {
      if (trackOffset == -1) {
        // Reset required
        track = nullptr;
      }

      hatchPlayerWaiting = false;  // HATCH PATCH
      BELL_SLEEP_MS(100);
      continue;
    }

    hatchPrevTrack = track;  // HATCH PATCH
    track = newTrack;

    inFuture = trackOffset > 0;

    if (track->state != QueuedTrack::State::READY) {
      hatchPlayerWaiting = true;  // HATCH PATCH
      // HATCH PATCH: in slices, so that a skip or a new playlist does not wait for a track nobody wants any more
      for (int i = 0; i < 25 && isRunning && !pendingReset &&
                      track->state != QueuedTrack::State::READY &&
                      track->state != QueuedTrack::State::FAILED;
           i++)
        track->loadedSemaphore->twait(200);
      if (pendingReset || !isRunning)
        continue;

      if (track->state == QueuedTrack::State::PENDING_META ||
          track->state == QueuedTrack::State::PENDING_KEY) {
        // Spotify has not answered on a working connection. Lost requests are repeated (MercurySession.cpp,
        // failAllPending()); this is the limit for what is left: 20 s, then the next track.
        if (++hatchUnanswered >= 4) {
          CSPOT_LOG(error, "No answer about this track for 20 s");
          track->expire();
        }
      } else {
        hatchUnanswered = 0;
      }

      if (track->state != QueuedTrack::State::READY) {
        // HATCH PATCH: only a track that has FAILED is skipped. One that is still loading (slow network, no
        // token yet) comes up again; upstream skipped it after 5 s, and after it every track behind it.
        if (track->state != QueuedTrack::State::FAILED) {
          track = hatchPrevTrack;
          continue;
        }
        hatchPlayerWaiting = false;
        hatchUnanswered = 0;
        CSPOT_LOG(error, "Track failed to load, skipping it");
        this->eofCallback();
        continue;
      }
    }
    hatchPlayerWaiting = false;  // HATCH PATCH
    hatchUnanswered = 0;

    CSPOT_LOG(info, "Got track ID=%s", track->identifier.c_str());

    currentSongPlaying = true;

    bool hatchFailed = false;
    {
      // HATCH PATCH: upstream locked playbackMutex here for the whole track. Nothing else ever takes it,
      // and holding it kept an inherited priority for the length of the track (see hatchPlayerAlive).

      // HATCH PATCH: opening the stream does a TLS handshake and two requests, and throws when the
      // network is away. Upstream let that end the task (and the program). Here the same track is
      // tried again a few times, then skipped.
      try {

      currentTrackStream = track->getAudioFile();

      // Open the stream
      currentTrackStream->openStream();

      if (pendingReset || !currentSongPlaying) {
        continue;
      }

      // HATCH PATCH: upstream reported no track while a seek was waiting. For the first track of a session
      // that left the receiver silent: nothing had told it that playback had begun.
      if (trackOffset == 0 && (pendingSeekPositionMs == 0 || !hatchAnnounced)) {
        if (pendingSeekPositionMs > 0)
          track->requestedPosition = pendingSeekPositionMs;
        this->trackLoaded(track, startPaused);
        startPaused = false;
        hatchAnnounced = true;
      }

      int32_t r =
          ov_open_callbacks(this, &vorbisFile, NULL, 0, vorbisCallbacks);

      if (pendingSeekPositionMs > 0) {
        track->requestedPosition = pendingSeekPositionMs;
      }

      if (track->requestedPosition > 0) {
        VORBIS_SEEK(&vorbisFile, track->requestedPosition);
      }

      eof = false;
      track->loading = true;

      CSPOT_LOG(info, "Playing");

      while (!eof && currentSongPlaying) {
        // Execute seek if needed
        if (pendingSeekPositionMs > 0) {
          uint32_t seekPosition = pendingSeekPositionMs;

          // Reset the pending seek position
          pendingSeekPositionMs = 0;

          // Seek to the new position
          VORBIS_SEEK(&vorbisFile, seekPosition);
        }

        long ret = VORBIS_READ(&vorbisFile, (char*)&pcmBuffer[0],
                               pcmBuffer.size(), &currentSection);

        if (ret == 0) {
          CSPOT_LOG(info, "EOF");
          // and done :)
          eof = true;
        } else if (ret < 0) {
          CSPOT_LOG(error, "An error has occured in the stream %d", ret);
          currentSongPlaying = false;
        } else {
          if (this->dataCallback != nullptr) {
            auto toWrite = ret;

            while (!eof && currentSongPlaying && !pendingReset && toWrite > 0) {
              int written = 0;
              {
                std::scoped_lock dataOutLock(dataOutMutex);
                // If reset happened during playback, return
                if (!currentSongPlaying || pendingReset)
                  break;

                written = dataCallback(pcmBuffer.data() + (ret - toWrite),
                                       toWrite, track->identifier);
              }
              if (written == 0) {
                BELL_SLEEP_MS(50);
              }
              toWrite -= written;
            }
          }
        }
      }
      ov_clear(&vorbisFile);

      CSPOT_LOG(info, "Playing done");

      // always move back to LOADING (ensure proper seeking after last track has been loaded)
      currentTrackStream = nullptr;
      track->loading = false;

      } catch (const std::exception& e) {
        CSPOT_LOG(error, "Track stream failed: %s", e.what());
        hatchFailed = true;
      } catch (...) {
        CSPOT_LOG(error, "Track stream failed");
        hatchFailed = true;
      }
      if (hatchFailed) {
        currentTrackStream = nullptr;
        track->loading = false;
      }
    }

    if (hatchFailed) {
      // The same track again, for as long as it takes. Skipping it would leave the queue one track behind
      // (a track counts as played when its audio is heard, and this one never is). If the network stays
      // away, the receiver ends the session by itself (the watchdog in hatch_spotify_cspot.cc).
      eof = false;
      if (!pendingReset) {
        track = hatchPrevTrack;  // the same track comes up again
        BELL_SLEEP_MS(3000);
      }
      continue;
    }

    if (eof) {
      if (trackQueue->isFinished()) {
        endOfQueueReached = true;
      }

      this->eofCallback();
    }
  }
}

size_t TrackPlayer::_vorbisRead(void* ptr, size_t size, size_t nmemb) {
  if (this->currentTrackStream == nullptr) {
    return 0;
  }
  // HATCH PATCH: called from the decoder, which is C: an exception must not travel through it. A read
  // that fails (the audio file's own reconnect did not help) ends the track like its end would.
  try {
    return this->currentTrackStream->readBytes((uint8_t*)ptr, nmemb * size);
  } catch (const std::exception& e) {
    CSPOT_LOG(error, "Audio read failed: %s", e.what());
  } catch (...) {
    CSPOT_LOG(error, "Audio read failed");
  }
  return 0;
}

size_t TrackPlayer::_vorbisClose() {
  return 0;
}

int TrackPlayer::_vorbisSeek(int64_t offset, int whence) {
  if (this->currentTrackStream == nullptr) {
    return 0;
  }
  switch (whence) {
    case 0:
      this->currentTrackStream->seek(offset);  // Spotify header offset
      break;
    case 1:
      this->currentTrackStream->seek(this->currentTrackStream->getPosition() +
                                     offset);
      break;
    case 2:
      this->currentTrackStream->seek(this->currentTrackStream->getSize() +
                                     offset);
      break;
  }

  return 0;
}

long TrackPlayer::_vorbisTell() {
  if (this->currentTrackStream == nullptr) {
    return 0;
  }
  return this->currentTrackStream->getPosition();
}

void TrackPlayer::setDataCallback(DataCallback callback) {
  this->dataCallback = callback;
}
