"""Run with the Jarvis Python environment. No live audio or network required."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "wake"))
import handsfree as voice
from spotify_search import match_result


class VoiceTests(unittest.TestCase):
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
