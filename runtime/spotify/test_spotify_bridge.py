#!/usr/bin/env python3
"""Unit tests for the bridge's session and position logic and the event hook (stdlib only, no network beyond loopback).
Run: python3 -m unittest runtime/spotify/test_spotify_bridge.py"""
import importlib.util, math, os, subprocess, sys, tempfile, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault('SPOTIFY_STATE', tempfile.mkdtemp())
spec = importlib.util.spec_from_file_location('spotify_bridge', os.path.join(HERE, 'spotify_bridge.py'))
bridge = importlib.util.module_from_spec(spec); spec.loader.exec_module(bridge)


def line(level, module, msg):
    return f'[2026-11-19T15:35:01Z {level:<5} {module}] {msg}\n'


class Classify(unittest.TestCase):
    """The log lines librespot 0.8.0 writes (core/src/session.rs, src/main.rs, connect/src/spirc.rs)."""
    def test_session_lines(self):
        c = bridge.classify
        self.assertEqual(c(line('ERROR', 'librespot_core::session', 'Connection to server closed.')), 'dead')
        self.assertEqual(c(line('WARN', 'librespot_core::session', 'Connection to server closed.')), 'dead')
        self.assertEqual(c(line('DEBUG', 'librespot_core::session', 'Shutdown: Invalidating session')), 'dead')
        self.assertEqual(c(line('INFO', 'librespot_core::session', "Authenticated as 'someone' !")), 'up')
        self.assertEqual(c(line('DEBUG', 'librespot_core::session', 'Session strong=1 weak=2')), 'keepalive')

    def test_spirc_faults(self):
        c = bridge.classify
        self.assertEqual(c(line('WARN', 'librespot', 'Spirc shut down unexpectedly')), 'spirc_fault')
        self.assertEqual(c(line('WARN', 'librespot_connect::spirc', 'spirc: unexpected shutdown')), 'spirc_fault')

    def test_track_names_cannot_fake_a_state(self):
        c = bridge.classify
        self.assertIsNone(c(line('INFO', 'librespot_playback::player', "Loading <Authenticated as Me> with Spotify URI <x>")))
        self.assertIsNone(c(line('INFO', 'librespot_playback::player', 'Loading <Connection to server closed> with Spotify URI <x>')))
        self.assertIsNone(c(line('INFO', 'librespot_playback::player', 'Loading <Spirc shut down unexpectedly> with Spotify URI <x>')))
        self.assertIsNone(c('Authenticated as someone, not a log line\n'))
        self.assertIsNone(c(''))


class Position(unittest.TestCase):
    def setUp(self):
        bridge.position.update(state=None, track_id=None, position_ms=None, ts=None)

    def test_nothing_yet(self):
        self.assertIsNone(bridge.position_now())

    def test_counts_while_playing_and_freezes_on_exit(self):
        t = time.time() - 10
        bridge.note_position({'event': 'playing', 'ts': t, 'position_ms': '60000', 'track_id': 'abc'})
        now = bridge.position_now()
        self.assertEqual(now['state'], 'playing'); self.assertEqual(now['track_id'], 'abc')
        self.assertAlmostEqual(now['position_ms'], 70000, delta=500)
        bridge.note_position({'event': 'librespot_exited', 'ts': t + 4})
        frozen = bridge.position_now()
        self.assertEqual(frozen['state'], 'librespot_exited')
        self.assertAlmostEqual(frozen['position_ms'], 64000, delta=10)
        time.sleep(0.2)
        self.assertEqual(bridge.position_now()['position_ms'], frozen['position_ms'])

    def test_pause_and_seek(self):
        t = time.time()
        bridge.note_position({'event': 'playing', 'ts': t - 5, 'position_ms': 1000, 'track_id': 'abc'})
        bridge.note_position({'event': 'paused', 'ts': t - 3, 'position_ms': 3000})
        bridge.note_position({'event': 'seeked', 'ts': t - 2, 'position_ms': 90000})
        now = bridge.position_now()
        self.assertEqual(now['state'], 'paused'); self.assertEqual(now['position_ms'], 90000); self.assertEqual(now['track_id'], 'abc')

    def test_non_finite_ts_is_ignored(self):
        for bad in (float('nan'), float('inf'), float('-inf'), 'NaN', 1e308, -1e308):   # 1e308: review of #61
            bridge.note_position({'event': 'playing', 'ts': bad, 'position_ms': 5000, 'track_id': 't'})
            now = bridge.position_now()
            self.assertTrue(math.isfinite(now['event_age_s'])); self.assertGreaterEqual(now['position_ms'], 5000)

    def test_huge_ts_then_librespot_exit(self):
        # a far-off ts used to overflow on the next freeze, inside the pump thread (review of #61)
        bridge.note_position({'event': 'playing', 'ts': 1e308, 'position_ms': 5000, 'track_id': 't'})
        bridge.note_position({'event': 'librespot_exited', 'ts': time.time()})
        self.assertEqual(bridge.position_now()['state'], 'librespot_exited')

    def test_bad_position_is_ignored(self):
        bridge.note_position({'event': 'playing', 'ts': time.time(), 'position_ms': 'soon', 'track_id': 't'})
        self.assertIsNone(bridge.position_now())


class Hook(unittest.TestCase):
    """spotify_event.py never writes to stdout: librespot gives it its own stdout, the audio pipe (#58, #61)."""
    def run_hook(self, close_stderr=False):
        env = dict(os.environ, PLAYER_EVENT='playing', TRACK_ID='t', POSITION_MS='1', SPOTIFY_STATE=tempfile.mkdtemp(),
                   HATCH_SPOTIFY_WEBHOOK='x', HATCH_HA_URL='http://127.0.0.1:9', HATCH_STREAM_PORT='9')
        return subprocess.run([sys.executable, '-I', os.path.join(HERE, 'spotify_event.py')], env=env, capture_output=not close_stderr,
                              stdout=subprocess.PIPE if close_stderr else None,
                              preexec_fn=(lambda: os.close(2)) if close_stderr else None, timeout=20)

    def test_failed_webhook_writes_nothing_to_stdout(self):
        r = self.run_hook()
        self.assertEqual(r.returncode, 0); self.assertEqual(r.stdout, b''); self.assertIn(b'webhook:', r.stderr)

    def test_works_with_stderr_closed(self):
        r = self.run_hook(close_stderr=True)
        self.assertEqual(r.returncode, 0); self.assertEqual(r.stdout, b'')


if __name__ == '__main__':
    unittest.main()
