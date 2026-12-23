// Playlists: reading Spotify's answers. Plain C++, no ESP or cspot headers, so it is tested on a computer
// (tests/host/spotify_lists_test.cpp).
#pragma once
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <string>
#include <string_view>
#include <vector>

namespace hatch_lists {

// image: 40 hex digits of a cover on i.scdn.co, or empty. by_name: it shows because of its name, nobody picked it.
struct Playlist { std::string id, name, image; bool by_name = false; };

inline bool is_id(std::string_view s) {                    // 22 characters of base 62
  if (s.size() != 22) return false;
  for (char c : s) if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z'))) return false;
  return true;
}

// The tracks and episodes of a list, in order. Both answers in use (the list as a client resolves it, and its public page)
// write each one as "uri":"spotify:track:<id>"; other keys that hold a uri do not count.
inline std::vector<std::string> tracks_in(std::string_view text, size_t max) {
  std::vector<std::string> out;
  const std::string_view key = "\"uri\"";
  for (size_t at = text.find(key); at != std::string_view::npos && out.size() < max; at = text.find(key, at)) {
    at += key.size();
    size_t p = at;
    while (p < text.size() && (text[p] == ' ' || text[p] == ':')) p++;
    if (p >= text.size() || text[p] != '"') continue;
    const size_t from = ++p, to = text.find('"', from);
    if (to == std::string_view::npos) break;
    const std::string_view uri = text.substr(from, to - from);
    const bool track = uri.substr(0, 14) == "spotify:track:", episode = uri.substr(0, 16) == "spotify:episode:";
    if ((track && is_id(uri.substr(14))) || (episode && is_id(uri.substr(16)))) out.emplace_back(uri);
    at = to;
  }
  return out;
}

// The 16 bytes behind the 22 characters, which is how a client asks for a track. Always 16: the receiver library leaves out
// zeros at the front, and one track in 256 begins with one.
inline std::vector<uint8_t> id_bytes(std::string_view id) {
  std::vector<uint8_t> out(16, 0);
  for (char c : id) {
    uint32_t carry = c <= '9' ? c - '0' : c >= 'a' ? c - 'a' + 10 : c - 'A' + 36;
    for (int i = 15; i >= 0; i--) { carry += out[i] * 62u; out[i] = (uint8_t) carry; carry >>= 8; }
  }
  return out;
}

// Just enough protobuf to walk a message. Every length is checked against what is there.
class Proto {
 public:
  Proto(const uint8_t *d, size_t n) : p_(d), end_(d + n) {}
  bool next() {                                            // false at the end, or when the rest makes no sense
    uint64_t tag;
    if (p_ >= end_ || !varint(&tag)) return false;
    field = (uint32_t) (tag >> 3); data = nullptr; size = 0; value = 0;
    switch (tag & 7) {
      case 0: return varint(&value);
      case 1: return skip(8);
      case 5: return skip(4);
      case 2: {
        uint64_t n;
        if (!varint(&n) || n > (uint64_t) (end_ - p_)) return false;
        data = p_; size = (size_t) n; p_ += n;
        return true;
      }
      default: return false;
    }
  }
  std::string text() const { return data ? std::string((const char *) data, size) : std::string(); }
  uint32_t field = 0;
  const uint8_t *data = nullptr;
  size_t size = 0;
  uint64_t value = 0;

 private:
  bool skip(size_t n) { if ((size_t) (end_ - p_) < n) return false; p_ += n; return true; }
  bool varint(uint64_t *out) {
    uint64_t v = 0;
    for (int shift = 0; shift < 64; shift += 7) {
      if (p_ >= end_) return false;
      const uint8_t b = *p_++;
      v |= (uint64_t) (b & 0x7F) << shift;
      if (!(b & 0x80)) { *out = v; return true; }
    }
    return false;
  }
  const uint8_t *p_, *end_;
};

inline std::string hex(const uint8_t *d, size_t n) {
  static const char *const H = "0123456789abcdef";
  std::string s;
  for (size_t i = 0; i < n; i++) { s += H[d[i] >> 4]; s += H[d[i] & 15]; }
  return s;
}

// The playlists of an account (SelectedListContent: contents = 5; in it items = 3 with uri = 1, and beside them, in the same
// order, meta_items = 4 with attributes = 2: name = 1, picture = 3). Folders are items, too, and are left out.
// *found: the answer is one of this kind at all; an account without playlists has an empty field 5.
inline std::vector<Playlist> playlists_in(const uint8_t *d, size_t n, size_t max, bool *found = nullptr) {
  std::vector<Playlist> all, out;
  if (found) *found = false;
  size_t metas = 0;
  for (Proto list(d, n); list.next();) {
    if (list.field != 5 || !list.data) continue;
    if (found) *found = true;
    for (Proto c(list.data, list.size); c.next();) {
      if (!c.data) continue;
      if (c.field == 3) {
        Playlist one;
        for (Proto i(c.data, c.size); i.next();)
          if (i.field == 1 && i.size == 17 + 22 && memcmp(i.data, "spotify:playlist:", 17) == 0) one.id = i.text().substr(17);
        all.push_back(std::move(one));
      } else if (c.field == 4) {
        if (metas >= all.size()) all.resize(metas + 1);     // the two lists stand side by side, whichever comes first
        for (Proto m(c.data, c.size); m.next();) {
          if (m.field != 2 || !m.data) continue;
          for (Proto a(m.data, m.size); a.next();) {
            if (a.field == 1) all[metas].name = a.text();
            else if (a.field == 3 && a.size == 20) all[metas].image = hex(a.data, a.size);
          }
        }
        metas++;
      }
    }
  }
  for (auto &one : all) if (is_id(one.id) && !one.name.empty() && out.size() < max) out.push_back(std::move(one));
  return out;
}

// "Hatch: Bedtime Stories", "hatch Christmas - Songs": lists named like this show up by themselves.
inline bool shows_by_itself(std::string_view name) {
  const char *const want = "hatch";
  if (name.size() < 6) return false;
  for (int i = 0; i < 5; i++) if ((name[i] | 0x20) != want[i]) return false;
  const char c = name[5];
  return c == ' ' || c == ':' || c == '-';
}

inline std::string json_text(std::string_view s) {             // a JSON string
  std::string out = "\"";
  for (char c : s) {
    if (c == '"' || c == '\\') { out += '\\'; out += c; }
    else if ((unsigned char) c < 0x20) out += ' ';
    else out += c;
  }
  return out + "\"";
}
// At most n bytes, and never half a UTF-8 character.
inline std::string cut(std::string s, size_t n) {
  if (s.size() <= n) return s;
  while (n > 0 && ((unsigned char) s[n] & 0xC0) == 0x80) n--;
  s.resize(n);
  return s;
}
// Lists as text, one a line: "1<tab>id<tab>image<tab>name" (1: shows by its name). Between the two halves of the firmware, and in flash.
inline std::string clean(std::string_view s, size_t max) {
  std::string out;
  for (char c : s) out += (unsigned char) c < 0x20 ? ' ' : c;
  return cut(std::move(out), max);
}
inline bool is_image(std::string_view s) {
  if (s.size() != 40) return false;
  for (char c : s) if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return false;
  return true;
}
inline std::string to_lines(const std::vector<Playlist> &lists) {
  std::string out;
  for (auto &l : lists) out += (l.by_name ? "1\t" : "0\t") + l.id + "\t" + l.image + "\t" + clean(l.name, 80) + "\n";
  return out;
}
inline std::vector<Playlist> from_lines(std::string_view s) {
  std::vector<Playlist> out;
  while (!s.empty()) {
    const size_t end = s.find('\n');
    std::string_view line = s.substr(0, end);
    s = end == std::string_view::npos ? std::string_view() : s.substr(end + 1);
    if (line.size() < 2 + 22 + 1 + 1 || !is_id(line.substr(2, 22)) || line[24] != '\t') continue;
    Playlist l;
    l.by_name = line[0] == '1'; l.id = line.substr(2, 22);
    line = line.substr(25);
    const size_t tab = line.find('\t');
    if (tab == std::string_view::npos) continue;
    if (is_image(line.substr(0, tab))) l.image = line.substr(0, tab);
    l.name = line.substr(tab + 1);
    if (!l.name.empty()) out.push_back(std::move(l));
  }
  return out;
}

// The shelf after a look at the account: what was picked stays (with the name and cover it has now), lists named for the Hatch come
// and go by themselves. True if anything changed.
inline bool merge(std::vector<Playlist> *shelf, const std::vector<Playlist> &account, size_t max) {
  std::vector<Playlist> next;
  auto in = [](const std::vector<Playlist> &all, const std::string &id) { for (auto &l : all) if (l.id == id) return &l; return (const Playlist *) nullptr; };
  for (auto &l : *shelf) {
    const Playlist *now = in(account, l.id);
    if (l.by_name && (!now || !shows_by_itself(now->name))) continue;
    Playlist one = l;
    if (now) { one.name = clean(now->name, 80); if (!now->image.empty()) one.image = now->image; }
    next.push_back(std::move(one));
  }
  for (auto &l : account)
    if (shows_by_itself(l.name) && !in(next, l.id) && next.size() < max) { next.push_back(l); next.back().by_name = true; next.back().name = clean(l.name, 80); }
  auto same = [](const Playlist &a, const Playlist &b) { return a.by_name == b.by_name && a.id == b.id && a.name == b.name && a.image == b.image; };
  const bool changed = next.size() != shelf->size() || !std::equal(next.begin(), next.end(), shelf->begin(), same);
  *shelf = std::move(next);
  return changed;
}

// Appends to a string that has been given its room before: internal memory is short.
inline void add_json(std::string *out, const std::vector<Playlist> &lists) {
  *out += '[';
  bool first = true;
  for (auto &l : lists) {
    if (!first) *out += ',';
    first = false;
    *out += "{\"id\":\""; *out += l.id;
    *out += "\",\"name\":"; *out += json_text(cut(l.name, 80));
    *out += ",\"image\":\""; *out += l.image;
    *out += l.by_name ? "\",\"auto\":true}" : "\"}";
  }
  *out += ']';
}
inline size_t json_room(const std::vector<Playlist> &lists) { return 2 + lists.size() * 230; }

// What the shelf needs to know of the account: the lists named for the Hatch, and those whose ids are in `ids` (one after the
// other). An account can have hundreds; the part of the firmware that keeps the shelf has no room for them.
inline std::vector<Playlist> news_for(std::string_view ids, const std::vector<Playlist> &account, size_t max) {
  std::vector<Playlist> out;
  for (auto &l : account) {
    bool here = false;
    for (size_t i = 0; i + 22 <= ids.size() && !here; i += 22) here = ids.substr(i, 22) == l.id;
    if (here || (shows_by_itself(l.name) && out.size() < max)) out.push_back(l);
  }
  return out;
}

// A login as it is kept in flash: 1, kind, length of the name, name, length of the secret (2 bytes), secret.
struct Login { std::string user; int kind = 0; std::vector<uint8_t> secret; };
inline std::vector<uint8_t> pack(const Login &l) {
  std::vector<uint8_t> out = {1, (uint8_t) l.kind, (uint8_t) l.user.size()};
  out.insert(out.end(), l.user.begin(), l.user.end());
  out.push_back((uint8_t) (l.secret.size() & 255)); out.push_back((uint8_t) (l.secret.size() >> 8));
  out.insert(out.end(), l.secret.begin(), l.secret.end());
  return out;
}
inline bool unpack(const uint8_t *d, size_t n, Login *l) {
  if (n < 5 || d[0] != 1) return false;
  const size_t user = d[2];
  if (user == 0 || user > 29 || n < 5 + user) return false;
  const size_t secret = d[3 + user] | d[4 + user] << 8;
  if (secret == 0 || secret > 512 || n != 5 + user + secret) return false;
  l->kind = d[1]; l->user.assign((const char *) d + 3, user); l->secret.assign(d + 5 + user, d + n);
  return true;
}

}  // namespace hatch_lists
