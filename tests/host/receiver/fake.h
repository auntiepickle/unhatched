#pragma once
#include <atomic>
#include <map>
#include <set>
#include <string>
#include <vector>
extern std::map<std::string, std::vector<std::string>> fake_lists; extern std::set<std::string> fake_unavailable;
extern std::atomic<int> fake_open_ms, fake_cdn_ms, fake_meta_ms, fake_resolve_ms, fake_notifies, fake_send_block_ms;
void fake_app_load(const std::vector<std::string> &tracks, int changed_at_ms = -1);   // with a position (as the Hatch last reported it): the list that plays is changed
