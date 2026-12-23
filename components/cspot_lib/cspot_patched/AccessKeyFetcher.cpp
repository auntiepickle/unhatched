#include "AccessKeyFetcher.h"

#include <cstring>           // for strrchr
#include <initializer_list>  // for initializer_list
#include <map>               // for operator!=, operator==
#include <type_traits>       // for remove_extent_t
#include <vector>            // for vector

#include "BellLogger.h"    // for AbstractLogger
#include "CSpotContext.h"  // for Context
#include "HTTPClient.h"
#include "Logger.h"            // for CSPOT_LOG
#include "MercurySession.h"    // for MercurySession, MercurySession::Res...
#include "NanoPBExtensions.h"  // for bell::nanopb::encode...
#include "NanoPBHelper.h"      // for pbEncode and pbDecode
#include "Packet.h"            // for cspot
#include "TimeProvider.h"      // for TimeProvider
#include "Utils.h"             // for string_format

#ifdef BELL_ONLY_CJSON
#include "cJSON.h"
#else
#include "nlohmann/json.hpp"      // for basic_json<>::object_t, basic_json
#include "nlohmann/json_fwd.hpp"  // for json
#endif

#include "protobuf/login5.pb.h"  // for LoginRequest

#include <mutex>
#include "esp_timer.h"  // HATCH PATCH

using namespace cspot;

// HATCH PATCH: one definition for the token request below and for the receiver's announcement
// (LoginBlob.cpp); the two must agree.
extern const char* const hatch_cspot_client_id;
const char* const hatch_cspot_client_id =
    "65b708073fc0480ea92a077233ca87bd";  // Spotify web client's client id
static std::string CLIENT_ID = hatch_cspot_client_id;

static std::string SCOPES =
    "streaming,user-library-read,user-library-modify,user-top-read,user-read-"
    "recently-played";  // Required access scopes

// HATCH PATCH: the token requests of the running session (one session at a time).
//
// Upstream asked again at once and for ever when a request failed: on 2026-12-21 a session whose credential
// the token service refused sent 337 requests in six minutes. Now:
//  - a request that fails, refused or not answered, doubles the wait before the next: 5 s up to 5 minutes;
//  - after two answers INVALID_CREDENTIALS the receiver ends the session (hatch_cspot_token_refused()): that
//    credential will not be accepted later either, and without a token no track can load. The app then shows
//    the Hatch as gone instead of counting through a silent track.
// The receiver calls hatch_cspot_token_reset() at each login, before the session's tasks exist.
static int64_t hatchNextTryUs = 0;
static uint32_t hatchWaitMs = 0;
static std::atomic<int> hatchRefusals{0};

void hatch_cspot_token_reset() {
  hatchNextTryUs = 0;
  hatchWaitMs = 0;
  hatchRefusals = 0;
}

bool hatch_cspot_token_refused() {
  return hatchRefusals >= 2;
}

AccessKeyFetcher::AccessKeyFetcher(std::shared_ptr<cspot::Context> ctx)
    : ctx(ctx) {}

bool AccessKeyFetcher::isExpired() {
  if (accessKey.empty()) {
    return true;
  }

  if (ctx->timeProvider->getSyncedTimestamp() > expiresAt) {
    return true;
  }

  return false;
}

std::string AccessKeyFetcher::getAccessKey() {
  if (!isExpired()) {
    return accessKey;
  }

  updateAccessKey();

  return accessKey;
}

void AccessKeyFetcher::updateAccessKey() {
  // HATCH PATCH: the receiver has a fetcher of its own for playlists, and the messages below are static.
  static std::mutex hatchOneAtATime;
  std::scoped_lock hatchLock(hatchOneAtATime);
  if (keyPending) {
    // Already pending refresh request
    return;
  }

  // HATCH PATCH: not before the wait is over; the wait stands unless this request succeeds.
  const int64_t hatchNow = esp_timer_get_time();
  if (hatchNow < hatchNextTryUs) {
    return;
  }
  hatchWaitMs = hatchWaitMs == 0 ? 5000 : (hatchWaitMs >= 150000 ? 300000 : hatchWaitMs * 2);
  hatchNextTryUs = hatchNow + (int64_t)hatchWaitMs * 1000;

  keyPending = true;
  // HATCH PATCH: the request below throws when the connection fails. Upstream cleared the flag only at the
  // normal end, so after one failed request no token was ever fetched again and no further track loaded.
  struct HatchPending {
    std::atomic<bool>& flag;
    ~HatchPending() { flag = false; }
  } hatchPending{keyPending};

  // Prepare a protobuf login request
  static LoginRequest loginRequest = LoginRequest_init_zero;
  static LoginResponse loginResponse = LoginResponse_init_zero;

  // Assign necessary request fields
  loginRequest.client_info.client_id.funcs.encode = &bell::nanopb::encodeString;
  loginRequest.client_info.client_id.arg = &CLIENT_ID;

  loginRequest.client_info.device_id.funcs.encode = &bell::nanopb::encodeString;
  loginRequest.client_info.device_id.arg = &ctx->config.deviceId;

  loginRequest.login_method.stored_credential.username.funcs.encode =
      &bell::nanopb::encodeString;
  loginRequest.login_method.stored_credential.username.arg =
      &ctx->config.username;

  // Set login method to stored credential
  loginRequest.which_login_method = LoginRequest_stored_credential_tag;
  loginRequest.login_method.stored_credential.data.funcs.encode =
      &bell::nanopb::encodeVector;
  loginRequest.login_method.stored_credential.data.arg = &ctx->config.authData;

  // HATCH PATCH: one request a round (upstream: four in a row, the same each time).
  int retryCount = 0;
  bool success = false;

  do {
    auto encodedRequest = pbEncode(LoginRequest_fields, &loginRequest);
    CSPOT_LOG(info, "Access token expired, fetching new one... %d",
              encodedRequest.size());

    // Perform a login5 request, containing the encoded protobuf data
    auto response = bell::HTTPClient::post(
        "https://login5.spotify.com/v3/login",
        {{"Content-Type", "application/x-protobuf"}}, encodedRequest);

    auto responseBytes = response->bytes();

    // Deserialize the response
    pbDecode(loginResponse, LoginResponse_fields, responseBytes);

    if (loginResponse.which_response == LoginResponse_ok_tag) {
      // Successfully received an auth token
      CSPOT_LOG(info, "Access token sucessfully fetched");
      success = true;

      accessKey = std::string(loginResponse.response.ok.access_token);

      // Expire in ~30 minutes
      int expiresIn = 3600 / 2;

      if (loginResponse.response.ok.has_access_token_expires_in) {
        int expiresIn = loginResponse.response.ok.access_token_expires_in / 2;
      }

      this->expiresAt =
          ctx->timeProvider->getSyncedTimestamp() + (expiresIn * 1000);
      hatchWaitMs = 0;  // HATCH PATCH
      hatchNextTryUs = 0;
      hatchRefusals = 0;
    } else {
      // HATCH PATCH: say why. Codes and lengths only, never the credential.
      const int hatchError =
          loginResponse.which_response == LoginResponse_error_tag
              ? (int)loginResponse.response.error
              : -1;
      if (hatchError == LoginError_INVALID_CREDENTIALS)
        hatchRefusals++;
      CSPOT_LOG(error,
                "Failed to fetch access token (answer %d, error %d, credential of %d B); next try in %d s",
                (int)loginResponse.which_response, hatchError,
                (int)ctx->config.authData.size(), (int)(hatchWaitMs / 1000));
    }

    // Free up allocated memory for response
    pb_release(LoginResponse_fields, &loginResponse);

    retryCount--;
  } while (retryCount >= 0 && !success);

  keyPending = false;
}
