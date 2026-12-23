import unittest
from unittest.mock import patch
import assistant
from launch_intent import is_launch, maybe_launch

class LaunchTest(unittest.TestCase):
    def test_launch(self):
        for text in ("Jarvis trading open","open Jarvis trading","जार्विस ट्रेडिंग खोलो","Trading Jarvis open","Trading Jarvis, open.","Open trading Jarvis","open dashboard",
                     "ट्रेडिंग जारविस ओपन","ट्रेडिंग जार्विस खोलो","Trading Jarvis kholo","Jarvis open"):
            with self.subTest(text=text),patch.object(assistant,"start") as run,patch.object(assistant.online,"play") as music:
                assistant.route(text)
                run.assert_called_once()
                music.assert_not_called()
    def test_protected(self):
        for text in ("open trades","don't open trading Jarvis","what is trading Jarvis",
                     "open a position","close trading Jarvis","open YouTube","buy EURUSD"):
            self.assertFalse(is_launch(text))
    def test_commands_do_not_fall_back_to_chat(self):
        with patch.object(assistant,"record_route"),patch.object(assistant,"start") as launch,patch.object(assistant.online,"play") as music:
            for command in ("open","start the other application","Jarvis","Trading Jarvis","डैशबोर्ड","please launch the app"):
                assistant.route(command)
            music.assert_not_called()
            launch.assert_not_called()
            assistant.route("tell me a joke")
            music.assert_not_called()

    def test_music_needs_explicit_title(self):
        for text in ("play trading jarvis","play song Jarvis trading","play","play music","play song","play anything","open music","chala do","trading chala do","I like music","गाना चला दो"):
            self.assertIsNone(assistant.online.parse(text),text)
        for text in ("play song Without Me","play Without Me on YouTube Music","Without Me gaana bajao"):
            self.assertEqual(assistant.online.parse(text),("music","without me"))
        self.assertEqual(assistant.online.parse("stop music"),("stop",""))

    def test_search(self):
        self.assertEqual(assistant.online.parse("Google search Bitcoin"),("google","bitcoin"))
        self.assertIsNone(assistant.online.parse("tell me a joke"))

    def test_read_only(self):
        with patch.object(assistant,"record_route"),patch.object(assistant,"report") as report,patch.object(assistant.online,"play") as play:
            for text in ("open positions","profit and loss","ready setups","trading status"):
                assistant.route(text)
            self.assertEqual(report.call_count,4)
            play.assert_not_called()

    def test_retry(self):
        self.assertTrue(maybe_launch("प्रेटिन जार विस वोपन"))
        self.assertFalse(maybe_launch("open trades"))

if __name__=="__main__":unittest.main()
