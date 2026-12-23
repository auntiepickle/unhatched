// Host test for components/cspot_lib/bell_patched/HTTPClient.cpp: answers with a length, in chunks, and cut off.
// Run: tests/host/http_run.sh (starts a small server on this computer)
#include "BellLogger.h"
#include "HTTPClient.h"
#include <cstdio>
#include <cstdlib>
bell::AbstractLogger *bell::bellGlobalLogger = nullptr;
int main(int, char **argv) {
  const std::string base = std::string("http://127.0.0.1:") + argv[1];
  int bad = 0;
  auto check = [&](const char *path, size_t want) {
    size_t got = 0;
    bool same = true;
    try {
      auto r = bell::HTTPClient::get(base + path);
      std::string b(r->body());
      got = b.size();
      for (size_t i = 0; i < b.size(); i++) same &= (unsigned char) b[i] == i % 251;
    } catch (const std::exception &e) { printf("     %s\n", e.what()); }
    const bool ok = got == want && same;
    if (!ok) bad++;
    printf("%s %s: %zu B\n", ok ? "ok  " : "FAIL", path, got);
  };
  check("/plain", 150001);
  check("/chunks", 150001);
  check("/cut", 0);          // half an answer is none
  check("/headers", 150001); // 4 KB of them
  check("/short", 0);
  { auto r = bell::HTTPClient::get(base + "/busy"), g = bell::HTTPClient::get(base + "/plain"); const bool ok = r->header(":status") == "503" && g->header(":status") == "200"; if (!ok) bad++; printf("%s the status is told\n", ok ? "ok  " : "FAIL"); }
  check("/huge", 0);         // more than the Hatch has room for
  return bad;
}
