// Host test for the card player's producer (components/hatch_rest/hatch_sd_producer.h): MP3 / 44.1 kHz WAV in,
// 48 kHz mono 16-bit out, exactly as the device's main loop would drain it. Writes the output as a WAV.
//   producer_test <in.mp3|in.wav> <out.wav> [offset_s] [loop_seconds]
// loop_seconds > 0 plays the file as a loop and stops after that much output (checks the seamless rewind).
// out.wav "-" only counts the output (for decoding the whole card without writing it).
#include "hatch_sd_producer.h"
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>

using namespace hatch_sd;

static bool wav_header(FILE *f, long &data_start, long &data_len, uint32_t &rate, uint16_t &ch) {
  uint8_t h[12];
  if (fread(h, 1, 12, f) != 12 || memcmp(h, "RIFF", 4) || memcmp(h + 8, "WAVE", 4)) return false;
  bool fmt = false;
  for (;;) {
    uint8_t c[8];
    if (fread(c, 1, 8, f) != 8) return false;
    uint32_t n = c[4] | (c[5] << 8) | (c[6] << 16) | ((uint32_t) c[7] << 24);
    if (!memcmp(c, "fmt ", 4)) {
      uint8_t b[16]; if (fread(b, 1, 16, f) != 16) return false;
      ch = b[2] | (b[3] << 8); rate = b[4] | (b[5] << 8) | (b[6] << 16) | ((uint32_t) b[7] << 24); fmt = true;
      fseek(f, (long) (n - 16) + (n & 1), SEEK_CUR);
    } else if (!memcmp(c, "data", 4)) {
      data_start = ftell(f); data_len = n; return fmt;
    } else {
      fseek(f, (long) n + (n & 1), SEEK_CUR);
    }
  }
}

static void put32(FILE *f, uint32_t v) { fwrite(&v, 4, 1, f); }
static void put16(FILE *f, uint16_t v) { fwrite(&v, 2, 1, f); }

int main(int argc, char **argv) {
  if (argc < 3) { fprintf(stderr, "usage: %s in out.wav [offset_s] [loop_seconds]\n", argv[0]); return 2; }
  std::string in = argv[1];
  float offset = argc > 3 ? (float) atof(argv[3]) : 0.0f;
  float loop_s = argc > 4 ? (float) atof(argv[4]) : 0.0f;
  FILE *f = fopen(in.c_str(), "rb");
  if (!f) { perror("open"); return 1; }
  bool ok;
  if (ends_with_ci(in, ".mp3")) {
    Mp3Info mi;
    if (!mp3_probe(f, mi)) { fprintf(stderr, "probe failed\n"); return 1; }
    fseek(f, 0, SEEK_END); long len = ftell(f) - mi.audio_start;
    long skip = offset > 0 ? (long) (offset * mi.kbps * 125.0f) : 0;
    if (skip > len) skip = len;
    fprintf(stderr, "mp3: start %ld, %u Hz, %u ch, %u kbps\n", mi.audio_start, (unsigned) mi.rate, mi.ch, (unsigned) mi.kbps);
    ok = producer.begin(f, true, mi.audio_start, len, skip, mi.rate, mi.ch, loop_s > 0);
  } else {
    long ds, dl; uint32_t rate; uint16_t ch;
    if (!wav_header(f, ds, dl, rate, ch)) { fprintf(stderr, "bad wav\n"); return 1; }
    long skip = offset > 0 ? (long) (offset * rate) * ch * 2 : 0;
    fprintf(stderr, "wav: %u Hz, %u ch, %ld bytes\n", (unsigned) rate, ch, dl);
    ok = producer.begin(f, false, ds, dl, skip, rate, ch, loop_s > 0);
  }
  if (!ok) { fprintf(stderr, "begin failed: %s\n", producer.err ? producer.err : "?"); return 1; }

  std::vector<uint8_t> out;
  uint8_t buf[4096];
  bool count_only = std::string(argv[2]) == "-"; size_t total = 0;
  size_t limit = loop_s > 0 ? (size_t) (loop_s * OUT_RATE) * 2 : (size_t) -1;
  for (;;) {
    size_t n = producer.ring.read(buf, sizeof buf);
    if (n) {
      if (count_only) total += n; else out.insert(out.end(), buf, buf + n);
      if ((count_only ? total : out.size()) >= limit) break;
      continue;
    }
    int st = producer.state.load();
    if (st == Producer::END && producer.ring.used() == 0) break;
    if (st == Producer::FAIL) { fprintf(stderr, "producer failed: %s\n", producer.err ? producer.err : "?"); return 1; }
    vTaskDelay(1);
  }
  producer.halt();
  if (count_only) {
    fprintf(stderr, "out: %.3f s, %u frames skipped\n", total / 2.0 / OUT_RATE, (unsigned) producer.decode_errors);
    return total % 2 ? 1 : 0;
  }
  if (out.size() % 2) { fprintf(stderr, "odd byte count %zu\n", out.size()); return 1; }

  FILE *o = fopen(argv[2], "wb");
  uint32_t n = (uint32_t) out.size();
  fwrite("RIFF", 1, 4, o); put32(o, 36 + n); fwrite("WAVEfmt ", 1, 8, o); put32(o, 16); put16(o, 1); put16(o, 1);
  put32(o, OUT_RATE); put32(o, OUT_RATE * 2); put16(o, 2); put16(o, 16); fwrite("data", 1, 4, o); put32(o, n);
  fwrite(out.data(), 1, n, o); fclose(o);
  fprintf(stderr, "out: %.3f s, %u frames skipped\n", n / 2.0 / OUT_RATE, (unsigned) producer.decode_errors);
  return 0;
}
