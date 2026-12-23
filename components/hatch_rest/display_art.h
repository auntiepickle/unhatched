#pragma once
// Clock art for the Hatch Rest's 4-digit 7-segment display (TM1652).
//
// Segment bits per digit: a=0x01 top, b=0x02 top-right, c=0x04 bottom-right, d=0x08 bottom,
// e=0x10 bottom-left, f=0x20 top-left, g=0x40 middle. 0x80 (decimal point) is never used.
// d[0]..d[3] are the digits left to right; colon (between d[1] and d[2]) is 1 = on, 0 = off.
// Every animation loops forever. A preview of each one is in docs/display-art.md.
#include <cstdint>

namespace display_art {

struct Frame { uint8_t d[4]; uint8_t colon; uint16_t ms; };   // ms = how long this frame shows
struct Anim { const char *name; const Frame *frames; uint16_t n; bool on_beat; };
// on_beat = true: when music beats are detected the player advances ONE frame per beat (ms is then
// ignored); with no beats it falls back to the ms timing.

// Zzz: Sleepy Z's appear one by one, then float up and away (each Z sheds its lower half, then its middle).
static const Frame ZZZ[] = {
    {{0x00, 0x5B, 0x00, 0x00}, 0,  600},  // Z
    {{0x00, 0x5B, 0x5B, 0x00}, 0,  600},  // Z Z
    {{0x00, 0x5B, 0x5B, 0x5B}, 0,  900},  // Z Z Z
    {{0x00, 0x43, 0x5B, 0x5B}, 0,  300},  // first Z drifts up
    {{0x00, 0x01, 0x43, 0x5B}, 0,  300},  // d1:a d2:abg d3:abdeg
    {{0x00, 0x00, 0x01, 0x43}, 0,  300},  // d2:a d3:abg
    {{0x00, 0x00, 0x00, 0x01}, 0,  300},  // last wisp
    {{0x00, 0x00, 0x00, 0x00}, 0,  900},  // quiet
};

// Twinkle: A quiet night sky: single segments light up for a moment here and there like stars.
static const Frame TWINKLE[] = {
    {{0x02, 0x00, 0x00, 0x40}, 0,  260},  // d0:b d3:g
    {{0x02, 0x04, 0x00, 0x00}, 0,  260},  // d0:b d1:c
    {{0x00, 0x04, 0x20, 0x00}, 0,  260},  // d1:c d2:f
    {{0x02, 0x00, 0x20, 0x00}, 0,  260},  // d0:b d2:f
    {{0x02, 0x00, 0x00, 0x04}, 0,  260},  // d0:b d3:c
    {{0x00, 0x00, 0x20, 0x04}, 1,  260},  // d2:f d3:c colon
    {{0x00, 0x01, 0x20, 0x00}, 1,  260},  // d1:a d2:f colon
    {{0x00, 0x01, 0x00, 0x04}, 0,  260},  // d1:a d3:c
    {{0x00, 0x00, 0x08, 0x04}, 0,  260},  // d2:d d3:c
    {{0x00, 0x01, 0x08, 0x00}, 0,  260},  // d1:a d2:d
    {{0x10, 0x01, 0x00, 0x00}, 0,  260},  // d0:e d1:a
    {{0x10, 0x00, 0x08, 0x00}, 0,  260},  // d0:e d2:d
    {{0x00, 0x00, 0x08, 0x40}, 1,  260},  // d2:d d3:g colon
    {{0x10, 0x00, 0x00, 0x40}, 0,  260},  // d0:e d3:g
    {{0x10, 0x04, 0x00, 0x00}, 0,  260},  // d0:e d1:c
    {{0x00, 0x04, 0x00, 0x40}, 0,  260},  // d1:c d3:g
};

// Moon: The moon goes through its phases: crescent, half, gibbous, full (with colon craters) and wanes again; a star blinks now and then.
static const Frame MOON[] = {
    {{0x00, 0x00, 0x00, 0x00}, 0,  900},  // new moon
    {{0x00, 0x00, 0x06, 0x00}, 0,  700},  // waxing crescent
    {{0x02, 0x00, 0x0F, 0x00}, 0,  700},  // first quarter (star)
    {{0x00, 0x09, 0x0F, 0x00}, 0,  700},  // waxing gibbous
    {{0x00, 0x39, 0x0F, 0x20}, 1, 1800},  // full moon, colon = craters
    {{0x00, 0x39, 0x09, 0x00}, 0,  700},  // waning gibbous
    {{0x00, 0x39, 0x00, 0x10}, 0,  700},  // last quarter (star)
    {{0x00, 0x30, 0x00, 0x00}, 0,  700},  // waning crescent
};

// Sunrise: Over a flat horizon the sun peeks up, rises, shines with shimmering rays, then sets again.
static const Frame SUNRISE[] = {
    {{0x08, 0x08, 0x08, 0x08}, 0, 1000},  // night horizon
    {{0x08, 0x58, 0x4C, 0x08}, 0,  700},  // sun peeks over the horizon
    {{0x08, 0x39, 0x0F, 0x08}, 0,  700},  // sun up
    {{0x48, 0x39, 0x0F, 0x48}, 1,  450},  // rays
    {{0x0A, 0x39, 0x0F, 0x28}, 1,  450},  // rays shimmer
    {{0x48, 0x39, 0x0F, 0x48}, 1,  450},  // d0:dg d1:adef d2:abcd d3:dg colon
    {{0x0A, 0x39, 0x0F, 0x28}, 1,  450},  // d0:bd d1:adef d2:abcd d3:df colon
    {{0x48, 0x39, 0x0F, 0x48}, 1,  450},  // d0:dg d1:adef d2:abcd d3:dg colon
    {{0x08, 0x39, 0x0F, 0x08}, 0,  900},  // sunset
    {{0x08, 0x58, 0x4C, 0x08}, 0,  700},  // d0:d d1:deg d2:cdg d3:d
    {{0x08, 0x08, 0x08, 0x08}, 0, 1000},  // night again
};

// Rain: Raindrops slide down the left, right or middle of a digit and splash on the bottom bar.
static const Frame RAIN[] = {
    {{0x00, 0x0A, 0x00, 0x00}, 0,  140},  // d1:bd
    {{0x00, 0x04, 0x01, 0x00}, 0,  140},  // d1:c d2:a
    {{0x00, 0x08, 0x40, 0x20}, 0,  140},  // d1:d d2:g d3:f
    {{0x01, 0x00, 0x08, 0x10}, 0,  140},  // d0:a d2:d d3:e
    {{0x40, 0x00, 0x00, 0x08}, 0,  140},  // d0:g d3:d
    {{0x08, 0x00, 0x02, 0x00}, 0,  140},  // d0:d d2:b
    {{0x20, 0x00, 0x04, 0x00}, 0,  140},  // d0:f d2:c
    {{0x10, 0x20, 0x08, 0x00}, 0,  140},  // d0:e d1:f d2:d
    {{0x08, 0x10, 0x00, 0x02}, 0,  140},  // d0:d d1:e d3:b
    {{0x00, 0x08, 0x02, 0x04}, 0,  140},  // d1:d d2:b d3:c
    {{0x02, 0x00, 0x04, 0x08}, 0,  140},  // d0:b d2:c d3:d
    {{0x04, 0x00, 0x28, 0x00}, 0,  140},  // d0:c d2:df
    {{0x09, 0x00, 0x10, 0x00}, 0,  140},  // d0:ad d2:e
    {{0x40, 0x00, 0x08, 0x01}, 0,  140},  // d0:g d2:d d3:a
    {{0x08, 0x02, 0x00, 0x40}, 0,  140},  // d0:d d1:b d3:g
    {{0x00, 0x04, 0x00, 0x08}, 0,  140},  // d1:c d3:d
};

// Waves: A single unbroken wave line (crest, slope, trough, slope) rolls in from the right.
static const Frame WAVES[] = {
    {{0x03, 0x44, 0x0C, 0x42}, 0,  320},  // d0:ab d1:cg d2:cd d3:bg
    {{0x44, 0x0C, 0x42, 0x03}, 0,  320},  // d0:cg d1:cd d2:bg d3:ab
    {{0x0C, 0x42, 0x03, 0x44}, 0,  320},  // d0:cd d1:bg d2:ab d3:cg
    {{0x42, 0x03, 0x44, 0x0C}, 0,  320},  // d0:bg d1:ab d2:cg d3:cd
};

// Fish: A little fish (tail fin + round body) swims across, flicking its tail, blows a bubble, and swims back.
static const Frame FISH[] = {
    {{0x5C, 0x00, 0x00, 0x00}, 0,  300},  // swim right
    {{0x30, 0x5C, 0x00, 0x00}, 0,  300},  // swim right
    {{0x00, 0x70, 0x5C, 0x00}, 0,  300},  // swim right
    {{0x00, 0x00, 0x30, 0x5C}, 0,  300},  // swim right
    {{0x00, 0x00, 0x00, 0x70}, 0,  300},  // swim right
    {{0x00, 0x00, 0x00, 0x63}, 0,  350},  // bubble
    {{0x00, 0x00, 0x00, 0x01}, 0,  350},  // bubble rises
    {{0x00, 0x00, 0x00, 0x00}, 0,  700},  // blank
    {{0x00, 0x00, 0x00, 0x5C}, 0,  300},  // swim left
    {{0x00, 0x00, 0x5C, 0x06}, 0,  300},  // swim left
    {{0x00, 0x5C, 0x46, 0x00}, 0,  300},  // swim left
    {{0x5C, 0x06, 0x00, 0x00}, 0,  300},  // swim left
    {{0x46, 0x00, 0x00, 0x00}, 0,  300},  // swim left
    {{0x63, 0x00, 0x00, 0x00}, 0,  350},  // bubble
    {{0x01, 0x00, 0x00, 0x00}, 0,  350},  // bubble rises
    {{0x00, 0x00, 0x00, 0x00}, 0,  700},  // blank
};

// Heartbeat: A heart monitor trace scrolls right to left: flat line, a tall 'lub' spike, a small 'dub' spike. Colon flashes with the beat.
static const Frame HEARTBEAT[] = {
    {{0x08, 0x08, 0x37, 0x54}, 1,  180},  // lub
    {{0x08, 0x37, 0x54, 0x08}, 1,  180},  // lub
    {{0x37, 0x54, 0x08, 0x08}, 0,  180},  // dub
    {{0x54, 0x08, 0x08, 0x08}, 0,  180},  // d0:ceg d1:d d2:d d3:d
    {{0x08, 0x08, 0x08, 0x08}, 0,  540},  // d0:d d1:d d2:d d3:d
    {{0x08, 0x08, 0x08, 0x37}, 0,  180},  // d0:d d1:d d2:d d3:abcef
};

// Snake: A three-segment worm wriggles a figure-of-eight: along the top, back through the middle, along the bottom, back through the middle.
static const Frame SNAKE[] = {
    {{0x61, 0x00, 0x00, 0x00}, 0,  110},  // d0:afg
    {{0x21, 0x01, 0x00, 0x00}, 0,  110},  // d0:af d1:a
    {{0x01, 0x01, 0x01, 0x00}, 0,  110},  // d0:a d1:a d2:a
    {{0x00, 0x01, 0x01, 0x01}, 0,  110},  // d1:a d2:a d3:a
    {{0x00, 0x00, 0x01, 0x03}, 0,  110},  // d2:a d3:ab
    {{0x00, 0x00, 0x00, 0x43}, 0,  110},  // d3:abg
    {{0x00, 0x00, 0x40, 0x42}, 0,  110},  // d2:g d3:bg
    {{0x00, 0x40, 0x40, 0x40}, 0,  110},  // d1:g d2:g d3:g
    {{0x40, 0x40, 0x40, 0x00}, 0,  110},  // d0:g d1:g d2:g
    {{0x50, 0x40, 0x00, 0x00}, 0,  110},  // d0:eg d1:g
    {{0x58, 0x00, 0x00, 0x00}, 0,  110},  // d0:deg
    {{0x18, 0x08, 0x00, 0x00}, 0,  110},  // d0:de d1:d
    {{0x08, 0x08, 0x08, 0x00}, 0,  110},  // d0:d d1:d d2:d
    {{0x00, 0x08, 0x08, 0x08}, 0,  110},  // d1:d d2:d d3:d
    {{0x00, 0x00, 0x08, 0x0C}, 0,  110},  // d2:d d3:cd
    {{0x00, 0x00, 0x00, 0x4C}, 0,  110},  // d3:cdg
    {{0x00, 0x00, 0x40, 0x44}, 0,  110},  // d2:g d3:cg
    {{0x00, 0x40, 0x40, 0x40}, 0,  110},  // d1:g d2:g d3:g
    {{0x40, 0x40, 0x40, 0x00}, 0,  110},  // d0:g d1:g d2:g
    {{0x60, 0x40, 0x00, 0x00}, 0,  110},  // d0:fg d1:g
};

// Peekaboo: A wide face (eyes in the outer digits, colon nose, smile in the middle) plays peek-a-boo, then winks, blinks and grins.
static const Frame PEEKABOO[] = {
    {{0x36, 0x08, 0x08, 0x36}, 1, 1400},  // hands over the eyes
    {{0x63, 0x58, 0x4C, 0x63}, 1,  700},  // peek-a-BOO! (colon is the nose)
    {{0x63, 0x18, 0x0C, 0x63}, 1, 1600},  // smile
    {{0x63, 0x18, 0x0C, 0x40}, 1,  400},  // wink
    {{0x63, 0x18, 0x0C, 0x63}, 1, 1200},  // smile
    {{0x40, 0x18, 0x0C, 0x40}, 1,  160},  // blink
    {{0x63, 0x18, 0x0C, 0x63}, 1, 1200},  // smile
    {{0x23, 0x18, 0x0C, 0x23}, 1,  900},  // happy eyes ^ ^
    {{0x63, 0x18, 0x0C, 0x63}, 1,  800},  // smile
};

// Pac-Man: Pac-Man chomps along a row of dots with a ghost behind him, then turns the tables and chases the ghost back.
static const Frame PACMAN[] = {
    {{0x40, 0x40, 0x40, 0x40}, 0,  500},  // dots waiting
    {{0x39, 0x40, 0x40, 0x40}, 0,  170},  // d0:adef d1:g d2:g d3:g
    {{0x3F, 0x40, 0x40, 0x40}, 0,  170},  // chomp
    {{0x00, 0x39, 0x40, 0x40}, 0,  170},  // d1:adef d2:g d3:g
    {{0x00, 0x3F, 0x40, 0x40}, 0,  170},  // chomp
    {{0x37, 0x00, 0x39, 0x40}, 0,  170},  // d0:abcef d2:adef d3:g
    {{0x37, 0x00, 0x3F, 0x40}, 0,  170},  // chomp
    {{0x00, 0x37, 0x00, 0x39}, 0,  170},  // d1:abcef d3:adef
    {{0x00, 0x37, 0x00, 0x3F}, 0,  170},  // chomp
    {{0x00, 0x00, 0x37, 0x00}, 0,  340},  // ghost gives chase
    {{0x00, 0x00, 0x00, 0x37}, 0,  340},  // ghost gives chase
    {{0x00, 0x00, 0x00, 0x00}, 0,  500},  // blank
    {{0x00, 0x00, 0x00, 0x37}, 0,  340},  // ghost flees, pac chases
    {{0x00, 0x00, 0x37, 0x00}, 0,  340},  // d2:abcef
    {{0x00, 0x37, 0x00, 0x0F}, 0,  170},  // d1:abcef d3:abcd
    {{0x00, 0x37, 0x00, 0x3F}, 0,  170},  // d1:abcef d3:abcdef
    {{0x37, 0x00, 0x0F, 0x00}, 0,  170},  // d0:abcef d2:abcd
    {{0x37, 0x00, 0x3F, 0x00}, 0,  170},  // d0:abcef d2:abcdef
    {{0x00, 0x0F, 0x00, 0x00}, 0,  170},  // d1:abcd
    {{0x00, 0x3F, 0x00, 0x00}, 0,  170},  // d1:abcdef
    {{0x0F, 0x00, 0x00, 0x00}, 0,  170},  // d0:abcd
    {{0x3F, 0x00, 0x00, 0x00}, 0,  170},  // d0:abcdef
    {{0x00, 0x00, 0x00, 0x00}, 0,  600},  // blank
};

// Fireworks: A rocket climbs, pops at the colon, blooms into a ring across the whole display and rains sparks; then a smaller one on the right.
static const Frame FIREWORKS[] = {
    {{0x00, 0x00, 0x00, 0x00}, 0,  600},  // dark sky
    {{0x00, 0x04, 0x00, 0x00}, 0,  160},  // rocket rises up the right of d1
    {{0x00, 0x02, 0x00, 0x00}, 0,  160},  // d1:b
    {{0x00, 0x00, 0x00, 0x00}, 1,  120},  // pop! (colon)
    {{0x00, 0x63, 0x63, 0x00}, 1,  160},  // small ring
    {{0x39, 0x09, 0x09, 0x0F}, 1,  240},  // big ring across all four digits
    {{0x20, 0x01, 0x01, 0x02}, 0,  200},  // sparks fall: upper
    {{0x10, 0x40, 0x40, 0x04}, 0,  200},  // middle
    {{0x00, 0x08, 0x08, 0x00}, 0,  200},  // lower
    {{0x00, 0x00, 0x00, 0x00}, 0,  500},  // blank
    {{0x00, 0x00, 0x04, 0x00}, 0,  160},  // second rocket, up the right of d2
    {{0x00, 0x00, 0x02, 0x00}, 0,  160},  // d2:b
    {{0x00, 0x00, 0x02, 0x20}, 0,  140},  // pop
    {{0x00, 0x00, 0x39, 0x0F}, 0,  240},  // ring over d2+d3
    {{0x00, 0x00, 0x20, 0x02}, 0,  200},  // sparks fall
    {{0x00, 0x00, 0x10, 0x04}, 0,  200},  // d2:e d3:c
    {{0x00, 0x00, 0x08, 0x08}, 0,  200},  // d2:d d3:d
    {{0x00, 0x00, 0x00, 0x00}, 0,  900},  // blank
};

// Dance: Two little dancers in the middle digits strike poses (jump, wave, squat) with disco lights flashing at the ends.
static const Frame DANCE[] = {
    {{0x01, 0x76, 0x76, 0x08}, 1,  320},  // jump!
    {{0x08, 0x74, 0x56, 0x01}, 0,  320},  // outer arms up
    {{0x01, 0x76, 0x76, 0x08}, 1,  320},  // jump!
    {{0x08, 0x56, 0x74, 0x01}, 0,  320},  // inner arms up
    {{0x01, 0x54, 0x54, 0x08}, 1,  320},  // squat
    {{0x08, 0x76, 0x76, 0x01}, 0,  320},  // jump!
    {{0x01, 0x74, 0x74, 0x08}, 1,  320},  // both wave left
    {{0x08, 0x56, 0x56, 0x01}, 0,  320},  // both wave right
};

// Equalizer: Stacked-bar level meters (one, two or three bars per digit) bounce like a graphic equaliser; colon lights on loud frames.
static const Frame EQUALIZER[] = {
    {{0x08, 0x48, 0x49, 0x48}, 0,  240},  // 1 2 3 2
    {{0x48, 0x49, 0x48, 0x08}, 0,  240},  // 2 3 2 1
    {{0x49, 0x48, 0x08, 0x48}, 0,  240},  // 3 2 1 2
    {{0x48, 0x08, 0x48, 0x49}, 0,  240},  // 2 1 2 3
    {{0x08, 0x48, 0x49, 0x49}, 0,  240},  // 1 2 3 3
    {{0x48, 0x49, 0x49, 0x48}, 1,  240},  // 2 3 3 2
    {{0x49, 0x49, 0x48, 0x08}, 0,  240},  // 3 3 2 1
    {{0x48, 0x48, 0x08, 0x08}, 0,  240},  // 2 2 1 1
    {{0x08, 0x08, 0x48, 0x48}, 0,  240},  // 1 1 2 2
    {{0x48, 0x08, 0x08, 0x49}, 0,  240},  // 2 1 1 3
    {{0x49, 0x48, 0x48, 0x48}, 0,  240},  // 3 2 2 2
    {{0x08, 0x49, 0x08, 0x49}, 0,  240},  // 1 3 1 3
};

static const Anim ANIMS[] = {
    {"Zzz", ZZZ, sizeof(ZZZ) / sizeof(ZZZ[0]), false},
    {"Twinkle", TWINKLE, sizeof(TWINKLE) / sizeof(TWINKLE[0]), false},
    {"Moon", MOON, sizeof(MOON) / sizeof(MOON[0]), false},
    {"Sunrise", SUNRISE, sizeof(SUNRISE) / sizeof(SUNRISE[0]), false},
    {"Rain", RAIN, sizeof(RAIN) / sizeof(RAIN[0]), false},
    {"Waves", WAVES, sizeof(WAVES) / sizeof(WAVES[0]), false},
    {"Fish", FISH, sizeof(FISH) / sizeof(FISH[0]), false},
    {"Heartbeat", HEARTBEAT, sizeof(HEARTBEAT) / sizeof(HEARTBEAT[0]), false},
    {"Snake", SNAKE, sizeof(SNAKE) / sizeof(SNAKE[0]), false},
    {"Peekaboo", PEEKABOO, sizeof(PEEKABOO) / sizeof(PEEKABOO[0]), false},
    {"Pac-Man", PACMAN, sizeof(PACMAN) / sizeof(PACMAN[0]), false},
    {"Fireworks", FIREWORKS, sizeof(FIREWORKS) / sizeof(FIREWORKS[0]), false},
    {"Dance", DANCE, sizeof(DANCE) / sizeof(DANCE[0]), true},
    {"Equalizer", EQUALIZER, sizeof(EQUALIZER) / sizeof(EQUALIZER[0]), true},
};
static const uint16_t N_ANIMS = sizeof(ANIMS) / sizeof(ANIMS[0]);

}  // namespace display_art
