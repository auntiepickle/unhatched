# Display art

Clock art animations for the 4-digit segment display, defined in [`display_art.h`](../components/hatch_rest/display_art.h)
(14 animations, 175 frames in all). Every animation loops forever. Animations marked
**on beat** advance one frame per detected music beat and fall back to their own frame timing when
no beats come in.

The previews below were rendered from the header itself by a small script, so they show exactly the
segments each frame lights. The colon (between the second and third digit) is drawn as `:`.
The decimal point is never used.

| Animation | On beat | Frames | Loop length |
|---|---|---|---|
| [Zzz](#zzz) | no | 8 | 4.2 s |
| [Twinkle](#twinkle) | no | 16 | 4.2 s |
| [Moon](#moon) | no | 8 | 6.9 s |
| [Sunrise](#sunrise) | no | 11 | 7.2 s |
| [Rain](#rain) | no | 16 | 2.2 s |
| [Waves](#waves) | no | 4 | 1.3 s |
| [Fish](#fish) | no | 16 | 5.8 s |
| [Heartbeat](#heartbeat) | no | 6 | 1.4 s |
| [Snake](#snake) | no | 20 | 2.2 s |
| [Peekaboo](#peekaboo) | no | 9 | 8.4 s |
| [Pac-Man](#pac-man) | no | 23 | 5.7 s |
| [Fireworks](#fireworks) | no | 18 | 4.7 s |
| [Dance](#dance) | yes | 8 | 2.6 s |
| [Equalizer](#equalizer) | yes | 12 | 2.9 s |

## Zzz

Sleepy Z's appear one by one, then float up and away (each Z sheds its lower half, then its middle).

On beat: **no**

```
#0 600 ms            #2 900 ms            #4 300 ms            #6 300 ms
     _                    _     _   _          _     _   _                    _
     _|                   _|    _|  _|               _|  _|
    |_                   |_    |_  |_                   |_
```

## Twinkle

A quiet night sky: single segments light up for a moment here and there like stars.

On beat: **no**

```
#0 260 ms            #5 260 ms            #10 260 ms
                                               _
  |            _             : |
                                     |    |
```

## Moon

The moon goes through its phases: crescent, half, gibbous, full (with colon craters) and wanes again; a star blinks now and then.

On beat: **no**

```
#1 700 ms            #2 700 ms            #4 1800 ms           #6 700 ms
                                _              _     _              _
            |          |         |            |   :   | |          |
            |                   _|            |_     _|            |_        |
```

## Sunrise

Over a flat horizon the sun peeks up, rises, shines with shimmering rays, then sets again.

On beat: **no**

```
#0 1000 ms           #1 700 ms            #3 450 ms            #4 450 ms
                                               _     _              _     _
                          _     _          _  |   :   |  _       | |   :   | |
 _   _     _   _      _  |_     _|  _      _  |_     _|  _      _  |_     _|  _
```

## Rain

Raindrops slide down the left, right or middle of a digit and splash on the bottom bar.

On beat: **no**

```
#2 140 ms            #7 140 ms            #12 140 ms
                                           _
           _  |          |
     _               |          _          _        |
```

## Waves

A single unbroken wave line (crest, slope, trough, slope) rolls in from the right.

On beat: **no**

```
#0 320 ms            #1 320 ms            #2 320 ms            #3 320 ms
 _                                  _                _              _
  |  _         _|     _         _|   |         _|     |  _      _|   |    _
      |    _|          |  _|               _|             |                |  _|
```

## Fish

A little fish (tail fin + round body) swims across, flicking its tail, blows a bubble, and swims back.

On beat: **no**

```
#1 300 ms            #2 300 ms            #5 350 ms            #10 300 ms
                                                         _
|    _                   |_     _                       |_|         _     _|
|   |_|                  |     |_|                                 |_|     |
```

## Heartbeat

A heart monitor trace scrolls right to left: flat line, a tall 'lub' spike, a small 'dub' spike. Colon flashes with the beat.

On beat: **no**

```
#0 180 ms            #1 180 ms            #2 180 ms
           _              _                _
        : | |  _         | | :  _         | |  _
 _   _    | | | |     _  | |   | |  _     | | | |    _   _
```

## Snake

A three-segment worm wriggles a figure-of-eight: along the top, back through the middle, along the bottom, back through the middle.

On beat: **no**

```
#2 110 ms            #5 110 ms            #8 110 ms            #12 110 ms
 _   _     _                        _
                                    _|     _   _     _
                                                                _   _     _
```

## Peekaboo

A wide face (eyes in the outer digits, colon nose, smile in the middle) plays peek-a-boo, then winks, blinks and grins.

On beat: **no**

```
#0 1400 ms           #1 700 ms            #3 400 ms            #7 900 ms
                      _             _      _                    _             _
| |     :     | |    |_|  _  :  _  |_|    |_|     :      _     | |     :     | |
| |  _     _  | |        |_     _|            |_     _|            |_     _|
```

## Pac-Man

Pac-Man chomps along a row of dots with a ghost behind him, then turns the tables and chases the ghost back.

On beat: **no**

```
#1 170 ms            #4 170 ms            #10 340 ms           #15 170 ms
 _                        _                              _          _         _
|    _     _   _         | |    _   _                   | |        | |       | |
|_                       |_|                            | |        | |       |_|
```

## Fireworks

A rocket climbs, pops at the colon, blooms into a ring across the whole display and rains sparks; then a smaller one on the right.

On beat: **no**

```
#2 160 ms            #4 160 ms            #5 240 ms            #13 240 ms
                          _     _          _   _     _   _                _   _
      |                  |_| : |_|        |       :       |              |     |
                                          |_   _     _   _|              |_   _|
```

## Dance

Two little dancers in the middle digits strike poses (jump, wave, squat) with disco lights flashing at the ends.

On beat: **yes**

```
#0 320 ms            #1 320 ms            #3 320 ms            #4 320 ms
 _                                  _                    _      _
    |_| : |_|            |_     _|             _|   |_              _  :  _
    | |   | |  _      _  | |   | |         _  | |   | |            | |   | |  _
```

## Equalizer

Stacked-bar level meters (one, two or three bars per digit) bounce like a graphic equaliser; colon lights on loud frames.

On beat: **yes**

```
#0 240 ms            #4 240 ms            #5 240 ms            #11 240 ms
           _                    _   _          _     _              _         _
     _     _   _          _     _   _      _   _  :  _   _          _         _
 _   _     _   _      _   _     _   _      _   _     _   _      _   _     _   _
```
