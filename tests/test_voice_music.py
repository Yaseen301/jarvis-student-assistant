"""Run with the Jarvis Python environment. No live audio or network required."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "wake"))
import handsfree as voice
from spotify_search import match_result


class VoiceTests(unittest.TestCase):
    @patch("handsfree.spotify_control", return_value="Done")
    def test_shortcuts(self, control):
        app = voice.HandsFree.__new__(voice.HandsFree)
        app.speak = app.status = Mock()
        app.stop = app.paused = Mock()
        app.stop.is_set.return_value = False
        cases = {
            "pause": ("pause", None), "play": ("resume", None),
            "skip": ("next", None), "back": ("previous", None),
            "mute": ("mute", None), "unmute": ("unmute", None),
            "volume": ("level", None), "volume 40": ("set", 40),
            "louder": ("adjust", 10), "quieter": ("adjust", -10),
            "lower the volume by twenty": ("adjust", -20),
            "volume 101": ("invalid", None),
        }
        for phrase, expected in cases.items():
            with self.subTest(phrase=phrase):
                control.reset_mock()
                app.run_voice_commands(voice.inline_command("Hey Jarvis, " + phrase + "."))
                control.assert_called_once_with(expected, voice.start_apps)
        self.assertEqual(voice.split_voice_commands("skip and quieter"), ["skip", "quieter"])
        for phrase in ("stop", "pause rain sounds", "play One Dance", "stop meditation"):
            self.assertIsNone(voice.control_request(phrase))

    def test_mixer_limits(self):
        from spotify_controls import adjust_mixer
        mixer = Mock()
        mixer.GetMasterVolume.return_value = .35
        mixer.GetMute.return_value = False
        for amount, expected in [(-40, 0), (80, 1), (15, .5)]:
            adjust_mixer("adjust", amount, mixer)
            mixer.SetMasterVolume.assert_called_with(expected, None)

    def test_music(self):
        for phrase, expected in [
            ("play One Dance by Drake", ("one dance", "drake")),
            ("open Spotify and play Blinding Lights", ("blinding lights", "")),
            ("play something for Drake", ("", "drake")),
            ("I'm in the mood for Billie Eilish", ("billie eilish", "")),
            ("play rain sounds", None),
            ("play background video", None),
            ("open Spotify and play a song", None),
        ]:
            with self.subTest(phrase=phrase):
                self.assertEqual(voice.music_query(phrase), expected)
        self.assertTrue(voice.spotify_request("open Spotify and play a song"))
        self.assertEqual(voice.split_voice_commands("open my workspace and play One Dance by Drake"),
                         ["open my workspace", "play One Dance by Drake"])
        self.assertEqual(voice.split_voice_commands("open Spotify and play One Dance"),
                         ["open Spotify and play One Dance"])

    def test_title_and_artist(self):
        links = [("One Dance", "/track/1"), ("Drake", "/artist/2")]
        self.assertEqual(match_result("one danc", "drake", links), ("One Dance", "Drake"))
        self.assertIsNone(match_result("one dance", "adele", links))

    @patch("handsfree.search_play", side_effect=[None, "Playing One Dance by Drake."])
    def test_retry(self, play):
        app = voice.HandsFree.__new__(voice.HandsFree)
        app.speak = Mock()
        app.followup_reply = Mock(return_value="by Drake")
        app.play_music(("one dance", ""))
        play.assert_called_with("one dance", "drake")

    def test_confirm(self):
        app = voice.HandsFree.__new__(voice.HandsFree)
        app.followup_reply = Mock(side_effect=["no", "yes"])
        app.execute_voice_command = Mock()
        app.clarify_command("Give me twenty minutes of deep work")
        app.execute_voice_command.assert_not_called()
        app.clarify_command("Give me twenty minutes of deep work")
        app.execute_voice_command.assert_called_once_with("start a focus timer for 20 minutes",
                                                        allow_confirmation=False)


if __name__ == "__main__":
    unittest.main()
