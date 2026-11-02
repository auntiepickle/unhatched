#!/usr/bin/env python3
"""Unit tests for the light conductor. No network: transports are dry-run recorders, HA is a scripted fake.
Run: python3 scripts/conductor/test_conductor.py   (or python3 -m unittest discover scripts/conductor)"""
import asyncio, colorsys, copy, json, os, struct, sys, tempfile, time, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import conductor as C

CFG = C.load_config(C.DEFAULT_CONFIG)
DOC_SETCOLOR = ('3100001402000000d073d50013370000000000000000020100000000000000006600000000555'
                '5ffffffffac0d00000000')   # lan.developer.lifx.com "Encoding a packet": green, source 2, ack, seq 1


def synth_beatmap(bpm=120.0, dur=24.0, sections=None, mode='beat', phase=0):
    p = 60.0 / bpm
    beats = [round(0.5 + i * p, 4) for i in range(int((dur - 0.5) / p))]
    return dict(title='synthetic', file='synthetic.flac', effect='Beat', colour_rgb=[0.3, 1.0, 0.4], duration_s=dur,
                first_sound_s=0.0, tempo_bpm=bpm, confidence=0.9 if mode == 'beat' else 0.3,
                confidence_label='high' if mode == 'beat' else 'low', mode=mode, downbeat_phase=phase,
                beats=beats, downbeats=beats[phase::4], onsets=[],
                sections=sections or [dict(start=0.0, end=8.0, energy=0.2, label='quiet'),
                                      dict(start=8.0, end=16.0, energy=0.5, label='verse'),
                                      dict(start=16.0, end=dur, energy=0.9, label='chorus')])


def lifx_of(tl, name=None):
    return [c for c in tl if c.dtype == 'lifx' and (name is None or c.device == 'lifx:' + name)]


class TestHSBK(unittest.TestCase):
    def test_primaries(self):
        self.assertEqual(C.rgb_to_hsbk((0, 1, 0), 1.0), (21845, 65535, 65535, 3500))     # 120 deg = 0x5555
        self.assertEqual(C.rgb_to_hsbk((0, 0, 1), 0.5)[:3], (43690, 65535, 32768))
        self.assertEqual(C.rgb_to_hsbk((1, 1, 1), 0.2)[:2], (0, 0))                    # white: no saturation
        self.assertEqual(C.hsbk(359.999, 1, 1)[0], 65535)
        self.assertEqual(C.hsbk(360, 1, 1)[0], 0)

    def test_clamps(self):
        self.assertEqual(C.hsbk(10, 2.0, -1, kelvin=20000), (1820, 65535, 0, 9000))


class TestPackets(unittest.TestCase):
    def test_setcolor_matches_documented_example(self):
        pkt = C.set_color_packet(C.hsbk(120, 1, 1, 3500), 0, source=2, target='d0:73:d5:00:13:37', ack=True, seq=1)
        self.assertEqual(pkt.hex(), DOC_SETCOLOR)
        self.assertEqual(len(pkt), 49)

    def test_broadcast_header_is_tagged(self):
        pkt = C.set_color_packet(C.hsbk(120, 1, 1), 1024, source=0)
        size, proto, src = struct.unpack('<HHI', pkt[:8])
        self.assertEqual((size, proto & 0xFFF, (proto >> 12) & 1, (proto >> 13) & 1, proto >> 14), (49, 1024, 1, 1, 0))
        self.assertEqual(pkt[8:16], bytes(8))
        self.assertEqual(struct.unpack('<I', pkt[45:49])[0], 1024)

    def test_waveform_optional_layout(self):
        c = C.hsbk(200, 0.5, 0.6)
        pkt = C.set_waveform_optional_packet(c, 300, cycles=1.0, skew_ratio=0.5, waveform='TRIANGLE',
                                             source=7, target='d0:73:d5:00:00:09', seq=3)
        self.assertEqual(len(pkt), 36 + 25)
        self.assertEqual(struct.unpack('<H', pkt[32:34])[0], 119)
        self.assertEqual(pkt[8:16], bytes.fromhex('d073d50000090000'))
        f = struct.unpack('<BBHHHHIfhBBBBB', pkt[36:])
        self.assertEqual(f, (0, 1, *c, 300, 1.0, 0, 3, 1, 1, 1, 0))


# Tests marked needs_content read the song beatmaps and colour manifest built locally under extracted/ (audio-derived,
# never committed). They skip in a clean checkout and in CI.
HAVE_CONTENT = os.path.isdir(C.BEATMAPS) and os.path.isfile(C.MANIFEST)
needs_content = unittest.skipUnless(HAVE_CONTENT, 'needs the local beatmaps and colour manifest (extracted/)')


class TestNeverRed(unittest.TestCase):
    def test_swaps(self):
        for red in [(1, 0, 0), (1, 0.5, 0), (0.9, 0.1, 0.15), (1, 0.6, 0.62), (0.8, 0.2, 0.3)]:
            self.assertEqual(C.never_red(red), C.PINK, red)
        for ok in [(1, 0.9, 0.9), C.PINK, (1.0, 0.3, 0.55), (1, 0, 1), (0, 0, 1), (0.3, 1, 0.4), (1, 1, 1), (0, 0, 0)]:
            self.assertEqual(C.never_red(ok), tuple(float(v) for v in ok), ok)

    @needs_content
    def test_pair_and_manifest_colours(self):
        m = json.load(open(os.path.join(C.ROOT, 'extracted/sounds/themes/manifest.json')))
        for it in m['items']:
            p = C.colour_pair(it['colour_rgb'])
            self.assertFalse(C.is_red(p['A']) or C.is_red(p['B']), it['title'])
            hs = C.lifx_hs(p)
            self.assertTrue(C.lifx_fade_is_red_free(C.hsbk(*hs['A'], 0.3), C.hsbk(*hs['B'], 0.6)), it['title'])
        self.assertEqual(C.colour_pair((1, 0, 0))['B'], C.PINK)

    def test_a_is_toward_blue(self):
        p = C.colour_pair((0.3, 1.0, 0.4))
        self.assertAlmostEqual(p['A'][2], 0.65 * 0.4 + 0.35, places=6)
        self.assertEqual(p['A_strength'], 0.45)

    def test_galaxy_and_transports_refuse_red(self):
        self.assertRaises(ValueError, C.check_obk, C.obk_frame((20.0, 2.0, 2.0)))
        tx = C.LifxTransport(CFG, dry=True, source=1)
        bad = C.Cmd(0, 1, 'lifx:flood_1', 'setcolor', dict(hsbk=C.hsbk(0, 1, 0.5), duration_ms=0), 'base')
        self.assertRaises(ValueError, tx.packet, bad)
        dim = C.galaxy_pct(C.PINK, 1.2, CFG['galaxy'])                  # floors would distort a dim pink to red
        self.assertFalse(C.is_red(tuple(v / max(dim) for v in dim)))

    @needs_content
    def test_every_real_timeline_is_safe(self):
        for fn in sorted(os.listdir(C.BEATMAPS)):
            bm = json.load(open(os.path.join(C.BEATMAPS, fn)))
            for bulbs in (None, ('flood_1', 'flood_2')):
                tl = C.build_timeline(bm, None, CFG, bulbs=bulbs)
                self.assertEqual(C.validate_timeline(tl, CFG), [], fn)


class TestOBK(unittest.TestCase):
    def test_whitelist(self):
        self.assertTrue(C.check_obk('stopAllScripts'))
        self.assertTrue(C.check_obk(C.obk_frame((0.0, 12.5, 30.0))))
        for bad in ['setChannel 5 50', 'setChannel 4 10', 'backlog SetChannelFloat 1 5.00; setChannel 8 0', 'POWER OFF',
                    'lfs_upload x', C.obk_frame((0, 0, 41.0)), C.obk_frame((0, 0, 30)) + '; setChannel 7 0',
                    'backlog SetChannelFloat 1 1.00; SetChannelFloat 2 1.00; SetChannelFloat 3 1.00; '
                    'setChannel 10 99; setChannel 11 10; setChannel 12 10']:
            self.assertRaises(ValueError, C.check_obk, bad)

    def test_url(self):
        self.assertEqual(C.obk_url('192.0.2.35', 'stopAllScripts'), 'http://192.0.2.35/cm?cmnd=stopAllScripts')
        self.assertIn('backlog%20SetChannelFloat%201%201.00%3B%20', C.obk_url('h', C.obk_frame((1, 1, 1))))

    def test_floors_and_cap(self):
        g = CFG['galaxy']
        self.assertEqual(C.galaxy_pct((0, 0.08, 1), 5.0, g), (0.0, 0.0, 5.0))    # G 0.4 < floor/2 -> off
        self.assertEqual(C.galaxy_pct((0, 0.15, 1), 5.0, g), (0.0, 1.0, 5.0))    # G 0.75 -> lifted to floor 1.0
        self.assertEqual(max(C.galaxy_pct((0, 0, 1), 99, g)), 40.0)


class TestRateLimits(unittest.TestCase):
    def check(self, tl):
        self.assertEqual(C.validate_timeline(tl, CFG), [])
        for b in CFG['lifx']['bulbs']:
            ts = [c.t for c in lifx_of(tl, b['name']) if c.tag == 'flash']
            self.assertTrue(all(b2 - a >= 0.25 - 1e-9 for a, b2 in zip(ts, ts[1:])), b['name'])

    def test_fast_tempos_never_strobe(self):
        for bpm in (180, 200, 240, 300):
            bm = synth_beatmap(bpm, 20, [dict(start=0, end=20, energy=1.0, label='chorus')])
            self.check(C.build_timeline(bm, None, CFG))
            self.check(C.build_timeline(bm, None, CFG, bulbs=('flood_1',)))

    def test_lamp_spacing(self):
        secs = [dict(start=float(i * 2), end=float(i * 2 + 2), energy=(i % 3) / 2, label=['quiet', 'verse', 'chorus'][i % 3])
                for i in range(15)]
        tl = C.build_timeline(synth_beatmap(120, 30, secs), None, CFG)
        lamp = [c.t for c in tl if c.dtype == 'lamp']
        self.assertGreater(len(lamp), 2)
        self.assertTrue(all(b - a >= 5.0 for a, b in zip(lamp, lamp[1:])), lamp)

    def test_galaxy_rate(self):
        tl = C.build_timeline(synth_beatmap(200, 30), None, CFG)
        g = [c.t for c in tl if c.dtype == 'galaxy' and c.tag != 'session']
        self.assertTrue(all(b - a >= 0.2 - 1e-9 for a, b in zip(g, g[1:])))

    def test_transport_rate_guard(self):
        tx = C.LifxTransport(CFG, dry=True, source=1)
        c = C.Cmd(0, 1, 'lifx:flood_1', 'setcolor', dict(hsbk=C.hsbk(200, 1, 0.5), duration_ms=0), 'base')
        sent = sum(tx.send(c, 100.0 + i * 0.01) for i in range(40))
        self.assertEqual(sent, CFG['lifx']['max_msgs_per_s'])


class TestTimeline(unittest.TestCase):
    def setUp(self):
        self.bm = synth_beatmap(120, 24)          # beats every 0.5 s from 0.5; quiet 0-8, verse 8-16, chorus 16-24
        self.tl = C.build_timeline(self.bm, None, CFG, bulbs=('flood_1', 'flood_2'))
        self.atk = CFG['lifx']['attack_s']

    def flashes(self, name, t0, t1):
        return [c for c in lifx_of(self.tl, name) if c.tag == 'flash' and t0 <= c.t + self.atk < t1]

    def test_quiet_drifts_without_flashes(self):
        for n in ('flood_1', 'flood_2'):
            self.assertEqual(self.flashes(n, 0, 8), [])
            drift = [c for c in lifx_of(self.tl, n) if c.tag == 'drift' and c.t < 8]
            self.assertGreaterEqual(len(drift), 2)
            self.assertTrue(all(c.args['duration_ms'] >= 3000 for c in drift))
        a = [c.args['hsbk'][0] for c in lifx_of(self.tl, 'flood_1') if c.tag == 'drift']
        b = [c.args['hsbk'][0] for c in lifx_of(self.tl, 'flood_2') if c.tag == 'drift']
        self.assertNotEqual(a[0], b[0])                                    # the floods drift in opposite phase

    def test_flashes_land_on_beats_and_downbeats_hit_both(self):
        beats = set(self.bm['beats']); downs = set(self.bm['downbeats'])
        for n in ('flood_1', 'flood_2'):
            for c in self.flashes(n, 8, 24):
                self.assertIn(round(c.t + self.atk, 4), beats)
            got = {round(c.t + self.atk, 4) for c in self.flashes(n, 8, 24)}
            self.assertTrue({d for d in downs if 8 <= d < 24} <= got, n)

    def test_chorus_alternates_and_is_brighter(self):
        chorus_beats = [b for b in self.bm['beats'] if 16 <= b < 24]
        f1 = {round(c.t + self.atk, 4) for c in self.flashes('flood_1', 16, 24)}
        f2 = {round(c.t + self.atk, 4) for c in self.flashes('flood_2', 16, 24)}
        self.assertEqual(f1 | f2, set(chorus_beats))                      # every chorus beat flashes somewhere
        non_down = [b for b in chorus_beats if b not in self.bm['downbeats']]
        self.assertTrue(all((b in f1) != (b in f2) for b in non_down))    # off-downbeats: exactly one flood
        verse_beats = [b for b in self.bm['beats'] if 8 <= b < 16]
        self.assertLess(len({round(c.t + self.atk, 4) for c in self.flashes('flood_1', 8, 16)}), len(verse_beats) / 2)
        pk = lambda t0, t1: max(c.args['hsbk'][2] for c in self.flashes('flood_1', t0, t1))
        self.assertGreater(pk(16, 24), pk(8, 16))
        self.assertTrue(all(c.args['hsbk'][2] <= 0.8 * 65535 + 1 for c in lifx_of(self.tl)))

    def test_flash_shape(self):
        c = self.flashes('flood_1', 8, 9)[0]
        decay = next(d for d in lifx_of(self.tl, 'flood_1') if d.tag == 'decay' and d.args['fid'] == c.args['fid'])
        self.assertAlmostEqual(decay.t - c.t, self.atk)
        self.assertEqual(c.args['duration_ms'], int(self.atk * 1000))
        self.assertEqual(decay.args['duration_ms'], 250)                   # half a beat at 120 BPM
        self.assertGreater(c.args['hsbk'][2], decay.args['hsbk'][2])

    def test_galaxy_pulses_only_on_downbeats(self):
        pulses = [c.t for c in self.tl if c.dtype == 'galaxy' and c.tag == 'pulse']
        self.assertTrue(pulses)
        self.assertTrue(set(round(p, 4) for p in pulses) <= set(self.bm['downbeats']))
        self.assertFalse([p for p in pulses if p < 8])                     # none in the quiet section
        self.assertEqual([c for c in self.tl if c.dtype == 'galaxy' and c.tag == 'session'][0].args['cmd'], 'stopAllScripts')

    def test_lamp_follows_sections(self):
        lamp = [c for c in self.tl if c.dtype == 'lamp']
        self.assertEqual([c.t for c in lamp], [0.0, 8.0, 16.0])
        self.assertLess(lamp[0].args['brightness'], lamp[2].args['brightness'])

    def test_ballad_is_smooth(self):
        tl = C.build_timeline(synth_beatmap(90, 30, [dict(start=0, end=30, energy=0.6, label='chorus')], mode='ballad'), None, CFG)
        self.assertFalse([c for c in tl if c.tag in ('flash', 'pulse')])
        self.assertTrue(all(c.args['duration_ms'] >= 3000 for c in lifx_of(tl) if c.t < 24 and c.tag == 'drift'))
        self.assertTrue(all(c.args['duration_ms'] >= 1000 for c in lifx_of(tl) if c.tag == 'leg'))
        self.assertEqual({c.tag for c in lifx_of(tl)} - {'drift', 'leg', 'jump'}, set())

    def test_trim_for_offset(self):
        tl = C.trim_for_offset(self.tl, 10.0, CFG)
        self.assertTrue(all(c.t >= 9.7 for c in tl))
        self.assertTrue(any(c.device == 'lamp' and c.t == 10.0 for c in tl))   # current lamp state re-sent on join
        tl = C.trim_for_offset(self.tl, 12.0, CFG)                               # next lamp (16 s) is < 5 s away: no re-send
        self.assertFalse(any(c.device == 'lamp' and c.t == 12.0 for c in tl))
        self.assertTrue(all(any(c.device == d and c.tag == 'jump' and c.t <= 12.0 for c in tl) for d in ('lifx:flood_1', 'lifx:flood_2')))


NASTY = [(1.0, 0.3, 0.55), (1.0, 0.9, 0.3), (0.3, 1.0, 0.4), (0.2, 0.3, 1.0)]   # pink, yellow, green, blue


def sampled_red(tl, skip_flashes, step=0.01):
    """Independent check: sample what each flood shows every 10 ms; return the first red moment."""
    for dev in {c.device for c in lifx_of(tl)}:
        cmds = [c for c in lifx_of(tl) if c.device == dev and not (skip_flashes and c.tag == 'flash')]
        sim, i, t = C.LifxSim(), 0, cmds[0].t
        while i < len(cmds) or t < cmds[-1].t + 2:
            while i < len(cmds) and cmds[i].t <= t:
                sim.set(cmds[i].t, cmds[i].args['hsbk'], cmds[i].args['duration_ms'] / 1000); i += 1
            st = sim.at(t)
            if st is not None and C.hsbk_is_red(st): return dev, round(t, 3), st
            t += step
    return None


class TestPalettes(unittest.TestCase):
    @needs_content
    def test_make_palette(self):
        self.assertEqual(C.make_palette([[1, 0, 0], [0, 1, 0]]), [C.PINK, (0.0, 1.0, 0.0)])      # red -> pink
        self.assertEqual(len(C.make_palette((0.3, 1.0, 0.4))), 2)                                # single colour: B + toward-blue
        self.assertEqual(C.make_palette(None, NASTY), NASTY)
        m = json.load(open(C.MANIFEST))['items']
        self.assertEqual(sum(1 for i in m if i.get('palette')), 23)
        for it in m:
            self.assertFalse(any(C.is_red(c) for c in C.make_palette(None, it['palette'])), it['title'])

    def test_leads_rotate_and_chorus_is_vivid(self):
        secs = [dict(label=l) for l in ('quiet', 'verse', 'chorus', 'verse', 'chorus')]
        lead = C.section_leads(secs, NASTY)
        best = max(range(4), key=lambda i: C.vividness(NASTY[i]))
        self.assertEqual(lead, [0, 1, best, 3, best])

    def chorus_tl(self, bulbs=None):
        bm = synth_beatmap(120, 24)
        return bm, C.build_timeline(bm, None, CFG, bulbs=bulbs, palette=NASTY)

    def states_at(self, tl, t):
        out = {}
        for dev in ('lifx:flood_1', 'lifx:flood_2', 'lifx:bathroom_flood'):
            sim = C.LifxSim()
            for c in lifx_of(tl):
                if c.device == dev and c.t <= t: sim.set(c.t, c.args['hsbk'], c.args['duration_ms'] / 1000)
            out[dev] = sim.at(t)
        return out

    def test_floods_show_different_colours(self):
        bm, tl = self.chorus_tl()
        for t in (17.3, 19.3, 21.3, 10.3, 4.0):               # chorus, verse, quiet
            st = self.states_at(tl, t)
            self.assertEqual(len({s[0] // 200 for s in st.values()}), 3, (t, st))

    def test_colours_rotate_one_flood_per_downbeat(self):
        bm, tl = self.chorus_tl()
        decay = lambda dev, tb: next(c.args['hsbk'][:2] for c in lifx_of(tl) if c.device == dev and c.tag == 'decay'
                                     and abs(c.t - tb - (0.06 if 'bathroom' in dev else 0)) < 1e-6)
        downs = [d for d in bm['downbeats'] if 16.5 <= d < 23]
        for d0, d1 in zip(downs, downs[1:]):
            self.assertEqual(decay('lifx:flood_1', d1), decay('lifx:flood_2', d0))
            self.assertEqual(decay('lifx:flood_2', d1), decay('lifx:bathroom_flood', d0))

    def test_flash_peak_is_own_colour_brighter_and_paler(self):
        bm, tl = self.chorus_tl()
        for c in [c for c in lifx_of(tl) if c.tag == 'flash'][:20]:
            dc = next(d for d in lifx_of(tl) if d.tag == 'decay' and d.args['fid'] == c.args['fid'])
            self.assertEqual(c.args['hsbk'][0], dc.args['hsbk'][0])
            self.assertLess(c.args['hsbk'][1], dc.args['hsbk'][1] + 1)
            self.assertGreater(c.args['hsbk'][2], dc.args['hsbk'][2])

    def test_never_red_on_any_fade_path(self):
        cases = [synth_beatmap(120, 24), synth_beatmap(150, 30, mode='ballad'),
                 synth_beatmap(200, 20, [dict(start=0, end=20, energy=1.0, label='chorus')])]
        for bm in cases:
            for pal in (NASTY, NASTY[::-1], [NASTY[0], NASTY[1]], [NASTY[1], NASTY[3]]):
                for bulbs in (None, ('flood_1',)):
                    tl = C.build_timeline(bm, None, CFG, bulbs=bulbs, palette=pal)
                    self.assertEqual(C.validate_timeline(tl, CFG), [], (bm['mode'], pal))
                    self.assertIsNone(sampled_red(tl, False)); self.assertIsNone(sampled_red(tl, True))
        tl = C.build_timeline(cases[0], None, CFG, palette=NASTY)
        self.assertTrue(any(c.tag in ('leg', 'jump') and c.t > 1 for c in tl))       # the fixer actually had work
        tl = C.build_timeline(cases[1], None, CFG, palette=NASTY)
        self.assertTrue(any(c.tag == 'leg' for c in tl))                               # ballads detour smoothly

    @needs_content
    def test_real_songs_never_red_sampled(self):
        for stem in ('hop_little_bunnies', 'little_mermaid', 'peter_pan', 'beauty_beast'):
            tl = C.build_timeline(C.load_beatmap(stem), None, CFG)
            self.assertIsNone(sampled_red(tl, False), stem); self.assertIsNone(sampled_red(tl, True), stem)

    def test_trimmed_join_is_safe(self):
        bm, tl = self.chorus_tl()
        for now in (5.0, 12.37, 18.9):
            t2 = C.trim_for_offset(tl, now, CFG)
            self.assertEqual(C.validate_timeline(t2, CFG), [], now)
            self.assertIsNone(sampled_red(t2, False))

    def test_single_colour_still_works(self):
        tl = C.build_timeline(synth_beatmap(120, 24), (0.3, 1.0, 0.4), CFG)
        self.assertEqual(C.validate_timeline(tl, CFG), [])
        self.assertEqual(len({c.args['hsbk'][0] for c in lifx_of(tl) if c.tag == 'decay'}), 2)

    def test_lamp_and_hatch_follow_the_lead(self):
        bm, tl = self.chorus_tl()
        lead = C.section_leads(bm['sections'], NASTY)
        hatch = [c for c in tl if c.dtype == 'hatch']; lamp = [c for c in tl if c.dtype == 'lamp']
        self.assertEqual([c.t for c in hatch], [0.0, 8.0, 16.0])
        self.assertEqual([tuple(c.args['rgb']) for c in hatch], [tuple(round(v, 3) for v in NASTY[i]) for i in lead])
        self.assertEqual([c.args['rgb'] for c in lamp], [[int(round(v * 255)) for v in NASTY[i]] for i in lead])
        secs = [dict(start=float(i), end=float(i + 1), energy=0.5, label='verse') for i in range(20)]
        tl = C.build_timeline(synth_beatmap(120, 20, secs), None, CFG, palette=NASTY)
        h = [c.t for c in tl if c.dtype == 'hatch']
        self.assertTrue(all(b - a >= 4.0 for a, b in zip(h, h[1:])) and len(h) >= 3)
        self.assertEqual(C.validate_timeline(tl, CFG), [])
        # a pink -> yellow move fades red on the way: lamp cuts (transition 0), the Hatch is told fade_ok=False
        tl = C.build_timeline(synth_beatmap(120, 20, [dict(start=0, end=10, energy=0.5, label='verse'),
                                                      dict(start=10, end=20, energy=0.5, label='verse')]),
                              None, CFG, palette=[NASTY[0], NASTY[1]])
        self.assertEqual([c.args['transition'] for c in tl if c.dtype == 'lamp'], [CFG['lamp']['transition_s'], 0.0])
        self.assertEqual([c.args['fade_ok'] for c in tl if c.dtype == 'hatch'], [True, False])

    def test_galaxy_drifts_toward_next_colour(self):
        bm, tl = self.chorus_tl()
        fr = [c for c in tl if c.dtype == 'galaxy' and c.tag == 'drift' and 8 <= c.t < 16]
        pct = lambda c: [float(v) for v in C.OBK_FRAME.match(c.args['cmd']).groups()[:3]]
        self.assertNotEqual(pct(fr[0]), pct(fr[-1]))


class TestBathroomFlood(unittest.TestCase):
    def test_third_flood_in_rotation_softer_and_later(self):
        bm = synth_beatmap(120, 24)
        tl = C.build_timeline(bm, None, CFG)
        atk, d = CFG['lifx']['attack_s'], 0.06
        bath = [c for c in lifx_of(tl, 'bathroom_flood') if c.tag == 'flash']
        f1 = [c for c in lifx_of(tl, 'flood_1') if c.tag == 'flash']
        self.assertTrue(bath)
        self.assertTrue(all(round(c.t + atk - d, 4) in set(bm['beats']) for c in bath))      # ~60 ms spill delay
        down = bm['downbeats'][-1]
        pk = lambda fl: next(c.args['hsbk'][2] for c in fl if abs(c.t + atk - down) < 0.1)
        self.assertLess(pk(bath), pk(f1))                                                      # softer
        d0 = min(x for x in bm['downbeats'] if x >= 16)
        chorus = [b for b in bm['beats'] if d0 < b < 24 and b not in bm['downbeats']]   # beats 2, 3, 4
        who = {}
        for c in lifx_of(tl):
            if c.tag == 'flash': who.setdefault(round(c.t + atk - (d if 'bathroom' in c.device else 0), 4), set()).add(c.device)
        self.assertEqual([sorted(who[b])[0].split(':')[1] for b in chorus[:3]], ['flood_1', 'flood_2', 'bathroom_flood'])
        self.assertTrue(any(c.args['hsbk'][2] < 0.4 * 65535 for c in lifx_of(tl, 'bathroom_flood')))  # no floor any more


# ---------------------------------------------------------------- Conductor + HA (async, no network)
TEST_CFG = copy.deepcopy(CFG)
TEST_CFG['ha'].update(poll_s=0.05, heartbeat_s=0.2, start_timeout_s=0.5, stop_grace_s=0.3, fail_closed_after=3)
TEST_CFG['latency_s'] = {'lifx': 0.0, 'galaxy': 0.0, 'lamp': 0.0}


class Harness:
    def __init__(self, state=None, bm=None):
        self.dir = tempfile.mkdtemp()
        json.dump(bm or synth_beatmap(240, 30, [dict(start=0, end=30, energy=0.9, label='chorus')]),
                  open(os.path.join(self.dir, 'synthetic.json'), 'w'))
        self.ha = C.DryRunHA(state=state)
        self.lifx = C.LifxTransport(TEST_CFG, dry=True, source=1)
        self.gal = C.GalaxyTransport(TEST_CFG, dry=True)
        self.cond = C.Conductor(cfg=TEST_CFG, ha=self.ha, transports={'lifx': self.lifx, 'galaxy': self.gal},
                                out=lambda *a: None, beatmap_dir=self.dir)
    def sends(self, device=None):
        out = [(t, c) for t, c, _ in self.lifx.sent + self.gal.sent]
        return sorted((t, c) for t, c in out if device is None or c.device == device)
    def actions(self): return [p['action'] for _, p in self.ha.posts]


def arun(coro): return asyncio.run(coro)


class TestConductorHA(unittest.TestCase):
    def test_hatch_callback_and_palette_start(self):
        async def go():
            calls, acalls = [], []
            h = Harness()
            h.cond.on_hatch_colour = lambda rgb: calls.append(rgb)
            self.assertTrue(await h.cond.start_song('synthetic', time.time(), palette=NASTY))
            await asyncio.sleep(0.3)
            best = max(NASTY, key=C.vividness)                                # the one section is a chorus
            self.assertEqual(calls[0], list(round(v, 3) for v in best))
            hues = {round(colorsys.rgb_to_hsv(*c)[0] * 65535) for c in NASTY}
            sent = {p[1].args['hsbk'][0] for p in h.lifx.sent}
            self.assertTrue(sent <= {x % 65536 for x in hues} | {(x + 1) % 65536 for x in hues} | {(x - 1) % 65536 for x in hues})
            await h.cond.stop_song(ramp=False)
            async def acb(rgb, fade_ok): acalls.append((rgb, fade_ok))
            h.cond.on_hatch_colour = acb
            await h.cond.start_song('synthetic', time.time(), (0.3, 1.0, 0.4)); await asyncio.sleep(0.3)
            self.assertEqual(acalls[0][1], True)
            h.ha.state['go'] = False; await asyncio.sleep(0.3); n = len(acalls)
            await asyncio.sleep(0.3); self.assertEqual(len(acalls), n)
            await h.cond.close()
        arun(go())

    def test_go_false_cuts_everything_at_once(self):
        async def go():
            h = Harness()
            self.assertTrue(await h.cond.start_song('synthetic', time.time(), None))
            await asyncio.sleep(0.6)
            n_before = len(h.sends())
            h.ha.state['go'] = False; t_cut = time.time()
            await asyncio.sleep(0.6)
            late = [t for t, c in h.sends() if t > t_cut + TEST_CFG['ha']['poll_s'] + 0.05]
            self.assertGreater(n_before, 5)
            self.assertEqual(late, [])                          # silent within one poll
            self.assertFalse(h.cond.session)
            self.assertNotIn('neutral', [c.tag for _, c in h.sends()])       # no ramp: HA restores
            await h.cond.stop_song(); await h.cond.close()
            self.assertEqual(h.sends()[-1][0] <= t_cut + TEST_CFG['ha']['poll_s'] + 0.05, True)
        arun(go())

    def test_state_unreadable_fails_closed(self):
        async def go():
            h = Harness()
            await h.cond.start_song('synthetic', time.time(), None)
            await asyncio.sleep(0.3)
            h.ha.fail = True; t_fail = time.time()
            await asyncio.sleep(0.6)
            self.assertFalse(h.cond.session)
            self.assertEqual([t for t, _ in h.sends() if t > t_fail + 4 * TEST_CFG['ha']['poll_s'] + 0.05], [])
            await h.cond.close()
        arun(go())

    def test_noop_when_room_theme_off_or_sleep(self):
        async def go():
            for st in (dict(room_theme=False), dict(allowed=False), dict(sleep_mode=True)):
                h = Harness(state=st)
                self.assertFalse(await h.cond.start_song('synthetic', time.time(), None))
                await asyncio.sleep(0.2)
                self.assertEqual(h.sends(), []); self.assertNotIn('start', h.actions())
                await h.cond.close()
            h = Harness(); h.ha.go_on_start = False                       # HA never gives go
            self.assertFalse(await h.cond.start_song('synthetic', time.time(), None))
            self.assertEqual(h.sends(), []); self.assertEqual(h.actions(), ['start', 'stop'])
        arun(go())

    def test_session_start_heartbeat_stop(self):
        async def go():
            h = Harness()
            await h.cond.start_song('synthetic', time.time(), None)
            await asyncio.sleep(0.5)
            await h.cond.stop_song()
            self.assertIn('neutral', [c.tag for _, c in h.sends()])          # normal stop: fade to neutral
            await asyncio.sleep(0.5)                                           # grace (0.3 s) expires
            a = h.actions()
            self.assertEqual(a[0], 'start'); self.assertIn('heartbeat', a); self.assertEqual(a[-1], 'stop')
            self.assertEqual(sum(1 for c in h.sends() if c[1].args.get('cmd') == 'stopAllScripts'), 1)
            await h.cond.close()
        arun(go())

    def test_next_song_within_grace_keeps_session(self):
        async def go():
            h = Harness()
            await h.cond.start_song('synthetic', time.time(), None); await asyncio.sleep(0.2)
            await h.cond.stop_song(); await asyncio.sleep(0.1)
            await h.cond.start_song('synthetic', time.time(), None); await asyncio.sleep(0.4)
            self.assertEqual(h.actions().count('start'), 1); self.assertNotIn('stop', h.actions())
            await h.cond.close()
            self.assertEqual(h.actions()[-1], 'stop')
        arun(go())

    def test_bathroom_only_while_flag_and_go(self):
        async def go():
            h = Harness(state=dict(bathroom_flood_on=False))
            await h.cond.start_song('synthetic', time.time(), None)
            await asyncio.sleep(0.5)
            self.assertEqual(h.sends('lifx:bathroom_flood'), [])
            self.assertTrue(h.sends('lifx:flood_1'))
            h.ha.state['bathroom_flood_on'] = True                           # HA turns it on mid-song: joins rotation
            await asyncio.sleep(0.6)
            self.assertTrue(h.sends('lifx:bathroom_flood'))
            h.ha.state['bathroom_flood_on'] = False; t_off = time.time()
            await asyncio.sleep(0.5)
            self.assertEqual([t for t, _ in h.sends('lifx:bathroom_flood') if t > t_off + 0.1], [])
            self.assertTrue([t for t, _ in h.sends('lifx:flood_1') if t > t_off + 0.1])   # the others carry on
            await h.cond.close()
            pk_types = {struct.unpack('<H', p[32:34])[0] for _, _, p in h.lifx.sent}
            self.assertTrue(pk_types <= {102, 119})                          # never a power command
        arun(go())

    def test_galaxy_respects_power_flag(self):
        async def go():
            h = Harness(state=dict(galaxy_power=False))
            await h.cond.start_song('synthetic', time.time(), None); await asyncio.sleep(0.4)
            self.assertEqual(h.gal.sent, []); self.assertTrue(h.lifx.sent)
            await h.cond.close()
        arun(go())


class TestScheduler(unittest.TestCase):
    def test_wall_clock_and_latency(self):
        async def go():
            tl = [C.Cmd(0.1 * i, i, 'lifx:flood_1' if i % 2 else 'lamp', 'x', {}, 'base') for i in range(1, 8)]
            sent = []
            async def send(c, now): sent.append((c, now))
            start = time.time() + 0.4
            s = C.Scheduler(tl, start, send, {'lifx': 0.0, 'lamp': 0.3})
            await s.run()
            for c, now in sent:
                due = start + c.t - (0.3 if c.device == 'lamp' else 0)
                self.assertLess(abs(now - due), 0.03, (c.t, now - due))
        arun(go())

    def test_stale_flashes_skipped_state_kept(self):
        async def go():
            tl = [C.Cmd(-1.0, 1, 'lifx:flood_1', 'x', {}, 'flash'), C.Cmd(-1.0, 2, 'lifx:flood_1', 'x', {}, 'decay')]
            sent = []
            async def send(c, now): sent.append(c.tag)
            s = C.Scheduler(tl, time.time(), send, {})
            await s.run()
            self.assertEqual(sent, ['decay']); self.assertEqual(s.skipped, 1)
        arun(go())


class TestLiveRefusal(unittest.TestCase):
    def test_refuses_without_explicit_config(self):
        with self.assertRaises(SystemExit): C.main(['synthetic', '--live'])
        with self.assertRaises(SystemExit): C.Conductor(live=True)

    def test_refuses_without_secret_and_hides_it(self):
        d = tempfile.mkdtemp()
        cfg = copy.deepcopy(CFG); cfg.pop('_path'); cfg['ha']['secrets_file'] = 'secrets.yaml'
        p = os.path.join(d, 'config.json'); json.dump(cfg, open(p, 'w'))
        with self.assertRaises(SystemExit): C.main(['synthetic', '--live', '--config', p])      # no secrets file
        open(os.path.join(d, 'secrets.yaml'), 'w').write('other: 1\n')
        with self.assertRaises(SystemExit): C.main(['synthetic', '--live', '--config', p])      # key missing
        open(os.path.join(d, 'secrets.yaml'), 'w').write('ha_conductor_webhook_id: "s3cr3t-id"\n')
        self.assertEqual(C.require_live(C.load_config(p), p), 's3cr3t-id')
        cfg['lifx']['bulbs'][0]['serial'] = ''; json.dump(cfg, open(p, 'w'))
        with self.assertRaises(SystemExit): C.require_live(C.load_config(p), p)                 # serial missing
        self.assertNotIn('s3cr3t', repr(C.HAClient('http://x', '/s.json', 's3cr3t-id')))


if __name__ == '__main__':
    unittest.main(verbosity=1)
