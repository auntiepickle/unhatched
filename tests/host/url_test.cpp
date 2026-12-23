// The firmware's address parser (components/cspot_lib/bell_patched/URLParser.cpp) against the regular expression it replaces.
// Run: tests/host/url_run.sh
#include "URLParser.h"
#include <cstdio>
#include <cstdlib>
int main() {
  const std::regex want("^(?:([^:/?#]+):)?(?://([^/?#]*))?([^?#]*)(\\?(?:[^#]*))?(#(?:.*))?");
  int bad = 0, n = 0;
  auto same = [&](const std::string &url) {
    std::cmatch m; std::regex_match(url.c_str(), m, want);
    std::vector<std::string> got(6); bell::URLParser p; p.parse(url.c_str(), got);
    n++;
    for (int i = 0; i < 6; i++) if (got[i] != m[i].str()) { if (bad++ < 5) printf("FAIL %s: part %d is '%s', not '%s'\n", url.c_str(), i, got[i].c_str(), m[i].str().c_str()); break; }
  };
  for (const char *u : {"https://api.spotify.com/v1/storage-resolve/files/audio/interactive/ab?alt=json&product=9", "http://apresolve.spotify.com/", "https://audio-fa.scdn.co/audio/ab?exp=1~hmac=x:y/z", "https://x.y", "http://1.2.3.4:81/a#b?c", "", "a:b", "//h/p", "/p?q", "?q#h", "#h"}) same(u);
  srand(1); const char set[] = "ab:/?#.:/%&=";
  for (int i = 0; i < 30000; i++) { std::string u; for (int k = rand() % 16; k > 0; k--) u += set[rand() % (sizeof set - 1)]; same(u); }
  auto p = bell::URLParser::parse("https://spclient.wg.spotify.com/playlist/v2?a=b:c"); if (p.host != "spclient.wg.spotify.com" || p.port != 443 || p.path != "/playlist/v2?a=b:c") { bad++; puts("FAIL parse"); }
  printf("%s %d addresses\n", bad ? "FAIL" : "ok  ", n);
  return bad ? 1 : 0;
}
