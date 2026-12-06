import subprocess
import json
import os
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from dingdong.speech import Commentary, cloud_speech, speak


class SpeechTests(unittest.TestCase):
    def test_default_tide_also_synthesizes_existing_introduction(self):
        with patch.dict(os.environ, {}, clear=True), \
                patch("dingdong.speech.cloud_speech", return_value=b"\0\0" * 100) as cloud, \
                patch("dingdong.speech.subprocess.run"):
            speak("你好，我是叮咚", "speaker", "/old-intro.wav", engine="deepseek")
        cloud.assert_called_once_with("你好，我是叮咚", "tide", None)
    def response(self, audio):
        response = Mock()
        response.headers = {"Content-Type": "application/octet-stream"}
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = audio
        return response

    def test_cloud_voice_uses_existing_key_and_documented_pcm_format(self):
        with patch("dingdong.knowledge.load_key", return_value="fake-key"), \
                patch("dingdong.speech.urlopen", return_value=self.response(b"\0\0" * 100)) as request:
            audio = cloud_speech("你好，我是叮咚", "stella")
        payload = json.loads(request.call_args.args[0].data)
        self.assertEqual(payload["voice_id"], "stella")
        self.assertEqual(payload["format"], "pcm")
        self.assertEqual(payload["text"], "你好，我是叮咚")
        self.assertEqual(len(audio), 200)

    def test_cloud_pcm_is_played_at_correct_rate_and_channels(self):
        with patch("dingdong.speech.cloud_speech", return_value=b"\0\0" * 100), \
                patch("dingdong.speech.subprocess.run") as playback:
            speak("你好", "speaker", engine="deepseek", voice="stella")
        args = playback.call_args.args[0]
        self.assertEqual(args[args.index("-r") + 1], "24000")
        self.assertEqual(args[args.index("-c") + 1], "1")
        self.assertEqual(playback.call_args.kwargs["input"], b"\0\0" * 100)

    def test_explicit_offline_mode_can_play_existing_recording(self):
        with patch("dingdong.speech.cloud_speech") as cloud, \
                patch("dingdong.speech.subprocess.run") as playback:
            speak("大熊猫", "speaker", "/model/audio/giant-panda.wav", engine="espeak")
        cloud.assert_not_called()
        self.assertIn("/model/audio/giant-panda.wav", playback.call_args.args[0])

    def test_stella_also_synthesizes_introductions_with_existing_recordings(self):
        with patch("dingdong.speech.cloud_speech", return_value=b"\0\0" * 100) as cloud, \
                patch("dingdong.speech.subprocess.run") as playback:
            speak("这是大熊猫", "speaker", "/model/audio/giant-panda.wav", engine="deepseek", voice="stella")
        cloud.assert_called_once_with("这是大熊猫", "stella", None)
        self.assertNotIn("/model/audio/giant-panda.wav", playback.call_args.args[0])

    def test_missing_key_or_truncated_audio_is_reported(self):
        with patch("dingdong.knowledge.load_key", return_value=""):
            with self.assertRaises(OSError):
                cloud_speech("你好", "stella")
        for audio in (b"", b"123"):
            with patch("dingdong.knowledge.load_key", return_value="fake"), \
                    patch("dingdong.speech.urlopen", return_value=self.response(audio)):
                with self.assertRaises(OSError):
                    cloud_speech("你好", "stella")

    def test_http_failure_does_not_expose_key(self):
        with patch("dingdong.knowledge.load_key", return_value="secret-value"), \
                patch("dingdong.speech.urlopen", side_effect=HTTPError("api", 401, "bad", {}, None)):
            with self.assertRaises(OSError) as error:
                cloud_speech("你好", "stella")
        self.assertNotIn("secret-value", str(error.exception))
        self.assertIn("401", str(error.exception))

    def test_transient_synthesis_failure_allows_next_utterance(self):
        commentary = Commentary("speaker", Mock(), engine="deepseek")
        def make_thread(target, args, daemon):
            return Mock(start=lambda: target(*args))
        with patch("dingdong.speech.Thread", side_effect=make_thread), \
                patch("dingdong.speech.speak", side_effect=[OSError("offline"), None]):
            self.assertTrue(commentary.announce("第一句"))
            self.assertTrue(commentary.failed)
            self.assertTrue(commentary.announce("第二句"))
            self.assertFalse(commentary.failed)
            self.assertFalse(commentary.busy.locked())

    def test_followup_playback_can_exceed_eight_seconds(self):
        with patch("dingdong.speech.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, stdout=b"wave data")
            speak("大熊猫主要生活在四川、陕西和甘肃的山地竹林里。", "test-device", engine="espeak")
        self.assertEqual(run.call_count, 2)
        playback = run.call_args_list[1]
        self.assertEqual(playback.kwargs["input"], b"wave data")
        self.assertEqual(playback.kwargs["timeout"], 90)
