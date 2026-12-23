cmake_minimum_required(VERSION 3.16)

# ESP-IDF component wrapper for cspot (Spotify Connect library) + bell (utility layer).
# Pre-generated protobuf files are in gen/protobuf/ (nanopb 0.4.9).
# Only Vorbis codec is enabled — Spotify streams OGG Vorbis to ESP32.

set(CSPOT_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../hatch_rest/cspot/cspot")
set(BELL_ROOT "${CSPOT_ROOT}/bell")

# --- cspot core sources ---
file(GLOB CSPOT_SRCS "${CSPOT_ROOT}/src/*.cpp")
# Some upstream files are replaced by patched copies (cspot_patched/README.md says which and why).
list(FILTER CSPOT_SRCS EXCLUDE REGEX "/(AccessKeyFetcher|CDNAudioFile|LoginBlob|MercurySession|SpircHandler|TrackPlayer|TrackQueue)\\.cpp$")
file(GLOB CSPOT_PATCHED_SRCS "${CMAKE_CURRENT_SOURCE_DIR}/cspot_patched/*.cpp")
list(APPEND CSPOT_SRCS ${CSPOT_PATCHED_SRCS})
# nanopb output, kept in this repository (gen/README.md).
file(GLOB PROTO_SRCS "${CMAKE_CURRENT_SOURCE_DIR}/gen/protobuf/*.pb.c")

# --- bell: utilities, IO, platform ---
file(GLOB BELL_UTIL_SRCS "${BELL_ROOT}/main/utilities/*.cpp" "${BELL_ROOT}/main/utilities/*.c")
file(GLOB BELL_IO_SRCS "${BELL_ROOT}/main/io/*.cpp" "${BELL_ROOT}/main/io/*.c")
# Two of bell's files likewise (same README).
list(FILTER BELL_IO_SRCS EXCLUDE REGEX "/main/io/(HTTPClient|TLSSocket|URLParser)\\.cpp$")
file(GLOB BELL_PATCHED_SRCS "${CMAKE_CURRENT_SOURCE_DIR}/bell_patched/*.cpp")
list(APPEND BELL_IO_SRCS ${BELL_PATCHED_SRCS})
file(GLOB BELL_ESP_SRCS "${BELL_ROOT}/main/platform/esp/*.cpp")

# --- bell: audio codec (Vorbis only — what Spotify uses) ---
set(BELL_CODEC_SRCS
    "${BELL_ROOT}/main/audio-codec/AudioCodecs.cpp"
    "${BELL_ROOT}/main/audio-codec/BaseCodec.cpp"
    "${BELL_ROOT}/main/audio-codec/DecoderGlobals.cpp"
    "${BELL_ROOT}/main/audio-codec/VorbisDecoder.cpp"
)

# --- bell: audio containers + DSP ---
file(GLOB BELL_CONTAINER_SRCS "${BELL_ROOT}/main/audio-containers/*.cpp")
file(GLOB BELL_DSP_SRCS "${BELL_ROOT}/main/audio-dsp/*.cpp")

# --- bell: external deps ---
set(NANOPB_SRCS
    "${BELL_ROOT}/external/nanopb/pb_common.c"
    "${BELL_ROOT}/external/nanopb/pb_decode.c"
    "${BELL_ROOT}/external/nanopb/pb_encode.c"
)
file(GLOB TREMOR_SRCS "${BELL_ROOT}/external/tremor/*.c")
list(REMOVE_ITEM TREMOR_SRCS "${BELL_ROOT}/external/tremor/ivorbisfile_example.c")

set(CIVETWEB_SRCS
    "${BELL_ROOT}/external/civetweb/civetweb.c"
    "${BELL_ROOT}/external/civetweb/CivetServer.cpp"
)
set(CJSON_SRCS "${BELL_ROOT}/external/cJSON/cJSON.c")

# --- Hatch integration (compiled here to keep -fexceptions contained) ---
set(HATCH_SRCS
    "${CMAKE_CURRENT_SOURCE_DIR}/hatch_spotify_cspot.cc"
    "${CMAKE_CURRENT_SOURCE_DIR}/hatch_psram_alloc.c"
)

# --- Combine all sources ---
set(ALL_SRCS
    ${CSPOT_SRCS}
    ${PROTO_SRCS}
    ${BELL_UTIL_SRCS}
    ${BELL_IO_SRCS}
    ${BELL_ESP_SRCS}
    ${BELL_CODEC_SRCS}
    ${BELL_CONTAINER_SRCS}
    ${BELL_DSP_SRCS}
    ${NANOPB_SRCS}
    ${TREMOR_SRCS}
    ${CIVETWEB_SRCS}
    ${CJSON_SRCS}
    ${HATCH_SRCS}
)

# Remove MQTT client (not needed)
list(FILTER ALL_SRCS EXCLUDE REGEX "BellMQTTClient")

# --- Include directories ---
set(ALL_INCLUDES
    "${CMAKE_CURRENT_SOURCE_DIR}/gen"
    "${CSPOT_ROOT}/include"
    "${CSPOT_ROOT}"
    "${BELL_ROOT}/main/utilities/include"
    "${BELL_ROOT}/main/io/include"
    "${BELL_ROOT}/main/platform"
    "${BELL_ROOT}/main/audio-codec/include"
    "${BELL_ROOT}/main/audio-containers/include"
    "${BELL_ROOT}/main/audio-dsp/include"
    "${BELL_ROOT}/main/audio-sinks/include"
    "${BELL_ROOT}/external/nanopb"
    "${BELL_ROOT}/external/tremor"
    "${BELL_ROOT}/external/civetweb/include"
    "${BELL_ROOT}/external/cJSON"
    "${BELL_ROOT}/external/fmt/include"
    "${BELL_ROOT}/external/nlohmann_json/include"
    "${BELL_ROOT}/external/libhelix-mp3"
    "${CMAKE_CURRENT_SOURCE_DIR}/bridge"
)

idf_component_register(
    SRCS ${ALL_SRCS}
    INCLUDE_DIRS ${ALL_INCLUDES}
    REQUIRES mbedtls pthread esp_http_server lwip espressif__mdns heap esp_hw_support
)

# Spotify tasks (stacks in PSRAM) allocate from PSRAM first: hatch_psram_alloc.c.
target_link_libraries(${COMPONENT_LIB} INTERFACE
    "-Wl,--wrap=malloc" "-Wl,--wrap=calloc" "-Wl,--wrap=realloc"
    "-u __wrap_malloc" "-u __wrap_calloc" "-u __wrap_realloc"
)

target_compile_definitions(${COMPONENT_LIB} PUBLIC
    PB_ENABLE_MALLOC
    FMT_HEADER_ONLY
    BELL_CODEC_VORBIS
    BELL_DISABLE_REGEX
    USE_DEFAULT_STDLIB=1
    TARGET_OS_IPHONE=0
    ESP_PLATFORM
)

# The firmware is built for size (-Os). The Vorbis decoder is the one hot loop here: built that way, with its
# tables in PSRAM, it decoded only about 1.1 times faster than the music plays (measured 2026-12-21), which left
# no reserve at a track change. Speed for the decoder and the resampler; size for everything else.
set_source_files_properties(${TREMOR_SRCS} "${CMAKE_CURRENT_SOURCE_DIR}/hatch_spotify_cspot.cc"
    PROPERTIES COMPILE_OPTIONS "-O2")

target_compile_options(${COMPONENT_LIB} PRIVATE
    -fexceptions
    -Wno-unused-const-variable
    -Wno-char-subscripts
    -Wno-format
    -Wno-stringop-overflow
    -Wno-stringop-overread
    -Wno-maybe-uninitialized
    -Wno-misleading-indentation
    -Wno-unused-variable
    -Wno-sign-compare
    -Wno-missing-field-initializers
)
