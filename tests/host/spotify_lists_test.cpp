// Host test for components/cspot_lib/bridge/hatch_spotify_lists.h. Run: tests/host/lists_run.sh [a saved playlist page]
#include "hatch_spotify_lists.h"
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iterator>
using namespace hatch_lists;
static int bad = 0;
static void ok(const char *what, bool good) { if (!good) bad++; printf("%s %s\n", good ? "ok  " : "FAIL", what); }
static std::string field(int n, const std::string &s) { std::string o; o += (char) (n << 3 | 2); size_t l = s.size(); while (l > 127) { o += (char) (l & 127 | 128); l >>= 7; } o += (char) l; return o + s; }

int main(int argc, char **argv) {
  const std::string a(22, 'a'), b = "37i9dQZF1DWZd79rJ6a7lp";
  ok("an id", is_id(b) && !is_id(b + "x") && !is_id("37i9dQZF1DWZd79rJ6a7l/"));
  auto t = tracks_in("{\"uri\":\"spotify:playlist:" + b + "\",\"x\":[{\"uri\": \"spotify:track:" + a + "\",\"uid\":\"1\"},{\"entity_uri\":\"spotify:track:" + b + "\"},{\"uri\":\"spotify:episode:" + b + "\"},{\"uri\":\"spotify:track:short\"}]}", 100);
  ok("tracks and episodes in order, nothing else", t.size() == 2 && t[0] == "spotify:track:" + a && t[1] == "spotify:episode:" + b);
  ok("a limit", tracks_in("\"uri\":\"spotify:track:" + a + "\",\"uri\":\"spotify:track:" + a + "\"", 1).size() == 1);
  ok("cut off in the middle", tracks_in("\"uri\":\"spotify:track:aaa", 9).empty() && tracks_in("\"uri\"", 9).empty() && tracks_in("", 9).empty());

  auto item = [&](const std::string &uri) { return field(3, field(1, uri)); };
  auto meta = [&](const std::string &name, const std::string &pic) { return field(4, field(1, "rev") + field(2, field(1, name) + (pic.empty() ? "" : field(3, pic)))); };
  const std::string body = std::string("\x08\x00\x10\x00", 4) + item("spotify:playlist:" + b) + item("spotify:start-group:0011:Kids") + item("spotify:playlist:" + a) + item("spotify:end-group:0011")
    + meta("Hatch: Bedtime Stories", std::string(20, '\xab')) + field(4, "") + meta("Q\"uote\n", "") + field(4, ""), msg = field(1, "r") + std::string("\x10\x04", 2) + field(5, body);
  auto l = playlists_in((const uint8_t *) msg.data(), msg.size(), 50);
  ok("playlists without the folders", l.size() == 2 && l[0].id == b && l[0].name == "Hatch: Bedtime Stories" && l[0].image.size() == 40 && l[0].image.substr(0, 4) == "abab" && l[1].id == a);
  ok("as JSON", [&] { std::string o; add_json(&o, l); return o; }().find("{\"id\":\"" + a + "\",\"name\":\"Q\\\"uote \",\"image\":\"\"}") != std::string::npos);
  bool calm = true; for (size_t n = 0; n < msg.size(); n++) calm &= playlists_in((const uint8_t *) msg.data(), n, 50).size() <= 2;      // run with the address sanitizer
  srand(1); for (int i = 0; i < 20000; i++) { std::string m = msg; for (int k = 0; k < 4; k++) m[rand() % m.size()] = (char) rand(); calm &= playlists_in((const uint8_t *) m.data(), m.size(), 50).size() <= 60; }
  ok("cut off or damaged answers do no harm", calm);

  { std::string h = hex(id_bytes("37i9dQZF1DWZd79rJ6a7lp").data(), 16), z = hex(id_bytes("00000000000000000000Zz").data(), 16); ok("an id as 16 bytes, zeros and all", h == "666f726d6174f102515726e241e45dfb" && z.size() == 32 && z.substr(0, 28) == std::string(28, '0')); }
  { Playlist p1{a, "Night\tsongs", "", false}, p2{b, "Hatch: Stories", std::string(40, 'a'), true}; auto back = from_lines(to_lines({p1, p2}));
    ok("lists survive the flash", back.size() == 2 && back[0].name == "Night songs" && !back[0].by_name && back[1].image == p2.image && back[1].by_name && from_lines("junk\n0\tx\n\n").empty());
    std::vector<Playlist> shelf = {p1, p2};
    const std::string c(22, 'c');
    bool ch = merge(&shelf, {{a, "Night songs 2", "", false}, {c, "Hatch Christmas", "", false}, {std::string(22, 'd'), "Work", "", false}}, 24);
    ok("the shelf follows the account", ch && shelf.size() == 2 && shelf[0].name == "Night songs 2" && !shelf[0].by_name && shelf[1].id == c && shelf[1].by_name);
    ok("and rests when nothing changed", !merge(&shelf, {{a, "Night songs 2", "", false}, {c, "Hatch Christmas", "", false}}, 24));
    ok("a picked list of somebody else's stays", !merge(&(shelf = {p1 = {a, "X", "", false}}), {}, 24) && shelf.size() == 1); }
  { bool found; playlists_in((const uint8_t *) "{\"error\":1}", 11, 9, &found); bool f1 = found; playlists_in(nullptr, 0, 9, &found); bool f2 = found; const std::string none = field(1, "r") + field(5, ""); auto e = playlists_in((const uint8_t *) none.data(), none.size(), 9, &found); ok("an error is not an account without playlists", !f1 && !f2 && found && e.empty()); }
  { auto n = news_for(a, {{a, "Mine", "", false}, {b, "Work", "", false}, {std::string(22, 'c'), "Hatch: X", "", false}, {std::string(22, 'd'), "Hatch: Y", "", false}}, 2); ok("only what the shelf needs", n.size() == 2 && n[0].id == a && n[1].name == "Hatch: X"); }
  ok("names that show by themselves", shows_by_itself("Hatch: Stories") && shows_by_itself("hatch christmas") && !shows_by_itself("Hatchet") && !shows_by_itself("Hatch") && !shows_by_itself("My Hatch: x"));
  ok("a name is cut between characters", cut("ab\xc3\xa9", 3) == "ab" && cut("abc", 3) == "abc");
  Login in; in.user = "someone"; in.kind = 1; in.secret.assign(300, 7); auto p = pack(in); Login out;
  ok("a login survives the flash", unpack(p.data(), p.size(), &out) && out.user == "someone" && out.kind == 1 && out.secret == in.secret);
  bool none = true; for (size_t n = 0; n < p.size(); n++) none &= !unpack(p.data(), n, &out); p.push_back(0); ok("half a login is none", none && !unpack(p.data(), p.size(), &out));
  if (argc > 1) { std::ifstream f(argv[1], std::ios::binary); std::string s((std::istreambuf_iterator<char>(f)), {}); printf("     %zu tracks in %s\n", tracks_in(s, 1000).size(), argv[1]); ok("a real page has tracks", !tracks_in(s, 1000).empty()); }
  return bad ? 1 : 0;
}
