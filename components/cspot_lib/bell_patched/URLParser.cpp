#include "URLParser.h"

#include <string_view>

// HATCH PATCH: upstream takes an address apart with std::regex, which needs about 160 bytes of stack for every character:
// 27 KB for an address of 170 characters, more than the receiver's whole stack. Its other way (BELL_DISABLE_REGEX, which the
// firmware builds with) copies into a fixed buffer without looking. This one does what the expression says:
//   ^(?:([^:/?#]+):)?(?://([^/?#]*))?([^?#]*)(\?(?:[^#]*))?(#(?:.*))?
namespace bell {
void URLParser::parse(const char* url, std::vector<std::string>& match) {
  std::string_view rest(url);
  match.assign(6, "");
  match[0] = url;
  auto take = [&](const char* until) {
    const size_t end = rest.find_first_of(until);
    std::string part(rest.substr(0, end));
    rest = end == std::string_view::npos ? std::string_view() : rest.substr(end);
    return part;
  };
  const size_t colon = rest.find_first_of(":/?#");
  if (colon != std::string_view::npos && colon > 0 && rest[colon] == ':') {
    match[1] = std::string(rest.substr(0, colon));
    rest = rest.substr(colon + 1);
  }
  if (rest.substr(0, 2) == "//") {
    rest = rest.substr(2);
    match[2] = take("/?#");
  }
  match[3] = take("?#");
  if (!rest.empty() && rest[0] == '?')
    match[4] = take("#");
  match[5] = std::string(rest);
}
}  // namespace bell
