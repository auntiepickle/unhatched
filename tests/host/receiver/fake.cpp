// A pretend Spotify for receiver_test.cpp: definitions for the headers of the real library, everything answered in this process.
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <deque>
#include <fstream>
#include <map>
#include <set>
#include <sstream>
#include "AccessKeyFetcher.h"
#include "CDNAudioFile.h"
#include "CSpotContext.h"
#include "HTTPClient.h"
#include "AuthChallenges.h"
#include "PlainConnection.h"
#include "Shannon.h"
#include "ShannonConnection.h"
#include "Utils.h"
#include "TrackReference.h"
#include "NanoPBHelper.h"
#include "protobuf/spirc.pb.h"
#include "fake.h"
#include "esp_timer.h"
int64_t fake_t0 = 0;
std::map<std::string, std::vector<std::string>> fake_lists;
std::set<std::string> fake_unavailable;      // gid hex
std::atomic<int> fake_open_ms{1200}, fake_cdn_ms{700}, fake_meta_ms{150}, fake_resolve_ms{1500}, fake_notifies{0}, fake_send_block_ms{0};
using namespace cspot;
static std::mutex qm; static std::condition_variable qc;
static std::multimap<int64_t, std::pair<uint64_t, std::function<void()>>> q;
static uint64_t seq = 1;
static void later(uint64_t id, int ms, std::function<void()> f) { std::lock_guard<std::mutex> l(qm); q.insert({esp_timer_get_time() + ms * 1000, {id, f}}); qc.notify_all(); }
static void drop(uint64_t id) { std::lock_guard<std::mutex> l(qm); for (auto i = q.begin(); i != q.end();) if (i->second.first == id) i = q.erase(i); else ++i; }
AuthChallenges::~AuthChallenges() {}
AuthChallenges::AuthChallenges() {}
PlainConnection::~PlainConnection() {}
ShannonConnection::~ShannonConnection() {}
CryptoMbedTLS::~CryptoMbedTLS() {}
Session::Session() {} Session::~Session() {}
void Session::connectWithRandomAp() { usleep(300000); }
std::vector<uint8_t> Session::authenticate(std::shared_ptr<LoginBlob>) { usleep(200000); return {1, 2, 3}; }
MercurySession::MercurySession(std::shared_ptr<TimeProvider> t) : bell::Task("m", 1, 1, 0) { timeProvider = t; }
MercurySession::~MercurySession() {}
void MercurySession::runTask() { isRunning = true; while (isRunning) usleep(10000); }
void MercurySession::reconnect() {} void MercurySession::failAllPending() {}
void MercurySession::setConnectedHandler(ConnectionEstabilishedCallback c) { connectionReadyCallback = c; }
bool MercurySession::triggerTimeout() { return false; }
void MercurySession::unregister(uint64_t id) { drop(id); }
void MercurySession::unregisterAudioKey(uint32_t id) { drop(id + 1000000000ull); }
void MercurySession::disconnect() { isRunning = false; usleep(50000); }
std::string MercurySession::getCountryCode() { return "US"; }
void MercurySession::handlePacket() {
  std::function<void()> f;
  { std::unique_lock<std::mutex> l(qm);
    const int64_t end = esp_timer_get_time() + 200000;
    while (true) { int64_t now = esp_timer_get_time(); if (!q.empty() && q.begin()->first <= now) { f = q.begin()->second.second; q.erase(q.begin()); break; } if (now >= end) break;
      int64_t w = end - now; if (!q.empty() && q.begin()->first - now < w) w = q.begin()->first - now; qc.wait_for(l, std::chrono::microseconds(w)); } }
  if (f) f();
}
static void bytes(std::vector<uint8_t> *o, int field, const std::string &s) { o->push_back(field << 3 | 2); size_t n = s.size(); while (n > 127) { o->push_back(n & 127 | 128); n >>= 7; } o->push_back(n); o->insert(o->end(), s.begin(), s.end()); }
static MercurySession::ResponseCallback app;
void fake_app_load(const std::vector<std::string> &tracks, int changed_at_ms) {
  std::vector<TrackReference> refs(tracks.size()); for (size_t i = 0; i < tracks.size(); i++) refs[i].uri = "spotify:track:" + tracks[i];
  Frame f = Frame_init_zero; f.has_typ = true; f.typ = MessageType_kMessageTypeLoad; f.has_position = true; f.has_state = true; f.state.context_uri = (char *) "spotify:album:x"; f.state.has_playing_track_index = true; f.state.has_position_ms = true; f.state.has_status = true; f.state.status = PlayStatus_kPlayStatusPlay;
  if (changed_at_ms >= 0) { f.typ = MessageType_kMessageTypeReplace; f.state.position_ms = changed_at_ms; }
  f.state.track.funcs.encode = &TrackReference::pbEncodeTrackList; f.state.track.arg = &refs; auto b = pbEncode(Frame_fields, &f);
  later(seq++, 0, [b] { MercurySession::Response r = {}; r.parts = {b}; app(r); });
}
uint64_t MercurySession::executeSubscription(RequestType m, const std::string &uri, ResponseCallback cb, ResponseCallback sub, DataParts &) {
  const uint64_t id = seq++;
  if (m == RequestType::SUB) app = sub;
  if (m == RequestType::SEND) { fake_notifies++; if (int ms = fake_send_block_ms) usleep(ms * 1000); }
  if (m == RequestType::GET) {
    const std::string hex = uri.substr(uri.rfind('/') + 1);
    later(id, fake_meta_ms, [cb, hex] {
      auto g = stringHexToBytes(hex); std::vector<uint8_t> t, file;
      bytes(&t, 1, std::string(g.begin(), g.end())); bytes(&t, 2, "Track " + hex.substr(28));
      if (!fake_unavailable.count(hex)) { bytes(&file, 1, std::string(20, (char) g[15])); file.push_back(2 << 3); file.push_back(1); bytes(&t, 12, std::string(file.begin(), file.end())); }
      Response r = {}; r.fail = false; r.parts = {t}; cb(r); });
  }
  return id;
}
uint32_t MercurySession::requestAudioKey(const std::vector<uint8_t> &, const std::vector<uint8_t> &, AudioKeyCallback cb) {
  const uint32_t id = seq++; later(id + 1000000000ull, fake_meta_ms, [cb] { cb(true, std::vector<uint8_t>(20, 1)); }); return id; }
LoginBlob::LoginBlob(std::string n) { name = n; }
void LoginBlob::loadZeroconfQuery(std::map<std::string, std::string> &) {}
std::string LoginBlob::buildZeroconfInfo() { return "{}"; }
std::string LoginBlob::getDeviceId() { return "142137fd329622137a14901634264e6f332e2411"; }
std::string LoginBlob::getDeviceName() { return name; } std::string LoginBlob::getUserName() { return username; }
AccessKeyFetcher::AccessKeyFetcher(std::shared_ptr<Context> c) : ctx(c) {}
std::string AccessKeyFetcher::getAccessKey() { return "key"; }
void hatch_cspot_token_reset() {} bool hatch_cspot_token_refused() { return false; }
extern "C" void hatch_psram_alloc_take_slowest(uint32_t *a, uint32_t *b) { *a = *b = 0; }
// web
static std::map<bell::HTTPClient::Response *, std::string> answers; static std::mutex am;
void bell::HTTPClient::Response::connect(const std::string &url) {
  std::string a;
  if (url.find("storage-resolve") != std::string::npos) { usleep(fake_cdn_ms * 1000); a = "{\"cdnurl\":[\"https://x/y\"]}"; }
  else { usleep(fake_resolve_ms * 1000); const std::string id = url.substr(url.size() - 22); for (auto &t : fake_lists[id]) a += "{\"uri\":\"spotify:track:" + t + "\"},"; }
  std::lock_guard<std::mutex> l(am); answers[this] = a; }
void bell::HTTPClient::Response::get(const std::string &, Headers) {}
size_t bell::HTTPClient::Response::contentLength() { return 1; }
std::string_view bell::HTTPClient::Response::header(const std::string &) { return "200"; }
std::string_view bell::HTTPClient::Response::body() { std::lock_guard<std::mutex> l(am); return answers[this]; }
bell::HTTPClient::Response::~Response() {}
int bell::SocketBuffer::open(const std::string &, int, bool) { return 0; } int bell::SocketBuffer::close() { return 0; } int bell::SocketBuffer::sync() { return 0; }
bell::SocketBuffer::int_type bell::SocketBuffer::underflow() { return traits_type::eof(); } bell::SocketBuffer::int_type bell::SocketBuffer::overflow(int_type) { return traits_type::eof(); }
std::streamsize bell::SocketBuffer::xsgetn(char *, std::streamsize) { return 0; } std::streamsize bell::SocketBuffer::xsputn(const char *, std::streamsize) { return 0; }
void bell::URLParser::parse(const char *, std::vector<std::string> &) {}
// audio
static const std::string &tone() { static std::string s = [] { std::ifstream f(getenv("TONE"), std::ios::binary); std::stringstream b; b << f.rdbuf(); return b.str(); }(); return s; }
CDNAudioFile::CDNAudioFile(const std::string &u, const std::vector<uint8_t> &) { cdnUrl = u; }
void CDNAudioFile::openStream() { usleep(fake_open_ms * 1000); totalFileSize = tone().size(); position = 0; }
size_t CDNAudioFile::readBytes(uint8_t *d, size_t n) { if (n > totalFileSize - position) n = totalFileSize - position; memcpy(d, tone().data() + position, n); position += n; return n; }
size_t CDNAudioFile::getPosition() { return position; } size_t CDNAudioFile::getSize() { return totalFileSize; } void CDNAudioFile::seek(size_t p) { position = p > totalFileSize ? totalFileSize : p; }
