"""The sounds of the beacon in the SRV: which one plays when, their note, and the choir."""
import io
import struct
import types
import unittest
import wave

from elite_access.beacon_ticks import Tick, TickVoices, _RECIPES, synth_tick_wavs
from elite_access.srv.steer_sound import CHOIR_RATIOS, ChoirVoices, DriveCue, SteerPlanner, choir_levels, loudness, semitones


def cue(azimuth, **more):
    return DriveCue(azimuth_deg=azimuth, slope_deg=0.0, moving=True, **more)


def gaps(planner, azimuth, seconds=6.0, **more):
    """The times between the ticks at one bearing."""
    times = [t for t in (i / 1000 for i in range(int(seconds * 1000))) if planner.plan(t, cue(azimuth, **more)) is not None]
    return [b - a for a, b in zip(times, times[1:])]


class SteerPlannerTests(unittest.TestCase):
    def test_zones_have_a_border_that_does_not_flicker(self):
        planner, seen = SteerPlanner(), []
        for i, azimuth in enumerate((9, 12, 14, 12, 91, 93, 89, 87)):
            planner.plan(float(i), cue(azimuth))
            seen.append(planner.zone)
        self.assertEqual(seen, ['tone', 'tone', 'ticks', 'ticks', 'ticks', 'behind', 'behind', 'ticks'])

    def test_both_sides_are_alike(self):
        for azimuth, zone in ((-5, 'tone'), (-40, 'ticks'), (-170, 'behind'), (180, 'behind')):
            planner = SteerPlanner()
            planner.plan(0.0, cue(azimuth))
            self.assertEqual(planner.zone, zone)

    def test_ticks_get_faster_towards_the_middle(self):
        far, near, close = (gaps(SteerPlanner(), azimuth)[0] for azimuth in (80, 40, 15))
        self.assertAlmostEqual(far, 1 / 1.2, delta=0.002)
        self.assertGreater(far, near)
        self.assertGreater(near, close)
        self.assertLess(close, 0.1)

    def test_the_tick_is_the_hollow_one_and_the_buzz_is_behind(self):
        self.assertEqual(SteerPlanner().plan(0.0, cue(40)).name, 'level')
        self.assertEqual(SteerPlanner().plan(0.0, cue(-120)).name, 'behind')
        for gap in gaps(SteerPlanner(), 150):
            self.assertAlmostEqual(gap, 0.9, delta=0.002)

    def test_side_only_keeps_its_pace(self):
        for azimuth in (55, -55, 12, 5):
            planner = SteerPlanner()
            for gap in gaps(planner, azimuth, side_only=True):
                self.assertAlmostEqual(gap, 1 / 1.2, delta=0.002)
            self.assertEqual(planner.zone, 'ticks')
        planner = SteerPlanner()
        planner.plan(0.0, cue(180, side_only=True))
        self.assertEqual(planner.zone, 'behind')

    def test_who_looks_at_the_floor_hears_the_rising_notes_of_the_ship_first(self):
        for above, name in ((60, 'above'), (21, 'above'), (-40, 'below')):
            for azimuth in (0, 70, -170):
                self.assertEqual(SteerPlanner().plan(0.0, cue(azimuth, above_deg=above)).name, name)

    def test_a_roughly_level_look_is_enough_and_does_not_flicker(self):
        planner, seen = SteerPlanner(), []
        for i, above in enumerate((19, 21, 15, 11, 15, -19, -21, -13, -11)):
            planner.plan(float(i), cue(0, above_deg=above))
            seen.append(planner.zone)
        self.assertEqual(seen, ['tone', 'above', 'above', 'tone', 'tone', 'tone', 'below', 'below', 'tone'])

    def test_they_get_faster_towards_the_level(self):
        far, near = (gaps(SteerPlanner(), 0, above_deg=above)[0] for above in (60, 25))
        self.assertAlmostEqual(far, 1 / 1.2, delta=0.002)
        self.assertLess(near, 0.3)

    def test_no_tick_in_the_tone_zone(self):
        self.assertEqual(gaps(SteerPlanner(), 5), [])

    def test_a_new_zone_is_heard_at_once(self):
        planner = SteerPlanner()
        self.assertIsNotNone(planner.plan(0.0, cue(150)))
        self.assertIsNone(planner.plan(0.1, cue(150)))
        self.assertIsNotNone(planner.plan(0.2, cue(60)))


class NoteTests(unittest.TestCase):
    def test_semitones(self):
        self.assertEqual([semitones(s) for s in (0, 2.9, -2.9, None)], [0, 0, 0, 0])
        self.assertAlmostEqual(semitones(30), 12)
        self.assertAlmostEqual(semitones(-30), -12)
        self.assertAlmostEqual(semitones(80), 16.8)
        self.assertAlmostEqual(semitones(-80), -16.8)

    def test_low_notes_are_louder(self):
        self.assertAlmostEqual(loudness(0), 1.0)
        self.assertAlmostEqual(loudness(-12), 2 ** 0.5)
        self.assertAlmostEqual(loudness(12), 2 ** -0.5)


class ChoirTests(unittest.TestCase):
    def test_the_choir_never_rests_and_never_holds_one_level(self):
        rows = [choir_levels(i / 50) for i in range(60 * 50)]
        self.assertTrue(all(len(row) == len(CHOIR_RATIOS) for row in rows))
        self.assertGreater(min(sum(row) for row in rows), 0.02)
        for voice in zip(*rows):
            self.assertGreaterEqual(min(voice), 0.0)
            self.assertGreater(max(voice) - min(voice), max(voice) / 2)

    def test_the_levels_are_those_of_the_page(self):
        """Worked out with the script of choir1 in beacon-playground.html, at two seconds."""
        for got, want in zip(choir_levels(2.0), (0.03297, 0.17564, 0.16410, 0.04834, 0.05241, 0.06277, 0.03036)):
            self.assertAlmostEqual(got, want, places=5)


class _Value:
    def __init__(self):
        self.value = None


class _Thing:
    """Stands in for a source or a generator of Synthizer."""

    def __init__(self, *_args):
        self.gain, self.position, self.buffer, self.pitch_bend, self.looping = (_Value() for _ in range(5))
        self.generators, self.freed = [], False

    def add_generator(self, one):
        self.generators.append(one)

    def remove_generator(self, one):
        self.generators.remove(one)

    def dec_ref(self):
        self.freed = True


def synth(made):
    def make(*args):
        made.append(_Thing(*args))
        return made[-1]

    def load(data):
        made.append(_Thing())
        made[-1].data = data
        return made[-1]
    return types.SimpleNamespace(Source3D=make, BufferGenerator=make, PannerStrategy=types.SimpleNamespace(HRTF=1),
                                 Buffer=types.SimpleNamespace(from_encoded_data=load))


def waves_in(data):
    """How many waves a sound of one second holds."""
    with wave.open(io.BytesIO(data), 'rb') as raw:
        assert raw.getnframes() == raw.getframerate()
        numbers = struct.unpack(f'<{raw.getnframes()}h', raw.readframes(raw.getnframes()))
    return sum(1 for a, b in zip(numbers, (*numbers[1:], numbers[0])) if a <= 0 < b)


def sources_and_voices(made):
    """The sources, and what is heard. Of several sounds on one source Synthizer 0.12.6 plays only the last (measured on 27 December 2026)."""
    sources = [m for m in made if m.generators]
    return sources, [source.generators[-1] for source in sources]


class VoicesTests(unittest.TestCase):
    def test_a_voice_for_each_ratio_follows_note_and_place(self):
        made = []
        voices = ChoirVoices(synth(made), object())
        levels = tuple(0.1 * (i + 1) for i in range(len(CHOIR_RATIOS)))
        voices.update((1.0, 2.0, 0.0), levels, 2.0, 0.5)
        sources, sung = sources_and_voices(made)
        self.assertEqual({source.position.value for source in sources}, {(1.0, 2.0, 0.0)})
        self.assertEqual(len(sung), len(CHOIR_RATIOS))
        for voice, ratio in zip(sung, CHOIR_RATIOS):
            self.assertAlmostEqual(voice.pitch_bend.value * waves_in(voice.buffer.value.data), 311.1 * 2.0 * ratio, places=6)
        self.assertAlmostEqual(sung[3].gain.value / sung[0].gain.value, 4.0)
        self.assertTrue(all(g.looping.value for g in sung))
        voices.update((1.0, 2.0, 0.0), levels, 2.0, 0.0)
        self.assertTrue(all(g.gain.value == 0.0 for g in sung))
        voices.close()
        self.assertTrue(all(m.freed for m in made))

    def test_no_note_is_too_high_for_the_output(self):
        """The output of the mod takes a pitch of 2 at most, and says no to anything above."""
        made = []
        ChoirVoices(synth(made), object()).update((0, 1, 0), choir_levels(0), 2 ** (16.8 / 12), 1.0)
        self.assertLessEqual(max(g.pitch_bend.value for g in sources_and_voices(made)[1]), 2.0)
        ticks = TickVoices(synth(made), object(), {name: tuple(name.encode() for _ in range(8)) for name in synth_tick_wavs()})
        for semis in (16.8, 12.0, 0.0, -16.8):
            ticks.play(Tick('level', 0.3), pitch=2 ** (semis / 12))
            self.assertLessEqual(made[-1].pitch_bend.value or 1.0, 2.0)

    def test_the_high_copy_of_the_tick_is_an_octave_up(self):
        rates = {}
        for name in ('level', 'level_high'):
            with wave.open(io.BytesIO(synth_tick_wavs()[name][-1]), 'rb') as raw:
                rates[name] = raw.getframerate()
        self.assertEqual(rates['level_high'], 2 * rates['level'])

    def test_nothing_is_made_before_it_sounds(self):
        made = []
        ChoirVoices(synth(made), object()).update((0, 1, 0), choir_levels(0), 1.0, 0.0)
        self.assertEqual(made, [])

    def test_a_tick_takes_the_note(self):
        made = []
        ticks = TickVoices(synth(made), object(), {name: tuple(b'%d' % i for i in range(8)) for name in _RECIPES})
        ticks.play(Tick('level', 0.3), 0.5, pitch=2.0)
        self.assertEqual(made[-1].pitch_bend.value, 2.0)
        ticks.play(Tick('level', 0.3))
        self.assertIn(made[-1].pitch_bend.value, (None, 1.0))

    def test_a_low_tick_fades_in_time_for_the_next(self):
        """Played an octave lower, a sound takes twice as long."""
        made = []
        ticks = TickVoices(synth(made), object(), {name: tuple(b'%d' % i for i in range(8)) for name in _RECIPES})
        ticks.play(Tick('level', 0.1), pitch=1.0)
        ticks.play(Tick('level', 0.2), pitch=0.5)
        self.assertIs(made[-1].buffer.value, made[-2].buffer.value)


if __name__ == '__main__':
    unittest.main()
