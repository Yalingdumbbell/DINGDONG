import importlib
import json
from queue import SimpleQueue
import sys
from threading import Event
import unittest
from unittest.mock import Mock, patch

with patch.dict(sys.modules, {"cv2": Mock()}):
    dialogue = importlib.import_module("dingdong.animal_dialogue")

from dingdong.tour import TourFlow, fixed_command, station_question


class TourScriptTests(unittest.TestCase):
    def test_greeting_accepts_name_before_or_after_and_polite_form(self):
        for text in ("你好 叮咚", "您好叮咚", "叮咚您好", "你好呀，叮咚", "您好呀叮咚",
                     "叮咚你好呀", "你好京东", "丁冬您好", "您好今冬", "你好", "您好"):
            with self.subTest(text=text):
                command = dialogue.voice_command(text, tour=True)
                self.assertEqual(command, "greeting")
                flow = TourFlow()
                self.assertEqual(flow.route(command, text), "greeting")
        for text in ("你好叮咚是什么意思", "为什么要说您好叮咚", "你说你好叮咚了吗"):
            self.assertEqual(dialogue.voice_command(text, tour=True), "knowledge")

    def test_opening_grammar_contains_reverse_and_polite_greetings(self):
        grammar = TourFlow().grammar()
        for phrase in ("你好 叮咚", "您好 叮咚", "叮咚 您好", "你好 呀 叮咚"):
            self.assertIn(phrase, grammar)

    def test_greeting_must_finish_before_departure_is_allowed(self):
        flow = TourFlow()
        self.assertIsNone(flow.route("tour_start", "我们今天逛逛上海吧"))
        self.assertEqual(flow.route("greeting", "叮咚你好"), "greeting")
        flow.cue("greeting")
        self.assertIsNone(flow.route("tour_start", "我们今天逛逛上海吧"))
        flow.speech_finished()
        self.assertEqual(flow.phase, "ready")
        self.assertEqual(flow.route("tour_start", "我们今天逛逛上海吧"), "tour_start")

    def test_recorded_fragments_and_side_conversation_are_not_station_questions(self):
        for text in ("呢", "上", "他 怎么", "叮咚 他 怎么", "京东 上", "为了 不 让 你 乱 说话", "你好呀", "[unk]", "什么"):
            self.assertFalse(station_question(text), text)
        for text in ("它 吃 什么", "叮咚 它 吃 什么", "它有多高", "它生活在哪里", "介绍一下这种动物"):
            self.assertTrue(station_question(text), text)

    def test_question_requires_both_dialogue_stage_and_confirmed_subject(self):
        flow = TourFlow()
        for phase in ("waiting", "ready", "travelling", "recognizing", "dance_intro", "dancing", "finished"):
            flow.phase = phase
            self.assertIsNone(flow.route("knowledge", "它吃什么", "cat"), phase)
        flow.phase = "dialogue"
        self.assertIsNone(flow.route("knowledge", "它吃什么", None))
        self.assertEqual(flow.route("knowledge", "它吃什么", "cat"), "knowledge")
        flow.cue("tour_next")
        self.assertIsNone(flow.route("knowledge", "它吃什么", "cat"))
        flow.speech_finished()
        self.assertIsNone(flow.route("knowledge", "它吃什么", "cat"))

    def test_failed_recognition_does_not_open_station_qa(self):
        flow = TourFlow()
        flow.enabled = True
        flow.recognized(success=False)
        self.assertEqual(flow.phase, "travelling")
        self.assertIsNone(flow.route("knowledge", "它吃什么", None))
        self.assertEqual(flow.route("animal", "看看这个"), "animal")

    def test_only_station_qa_uses_the_open_vosk_recognizer(self):
        flow = TourFlow()
        for phase in ("waiting", "ready", "travelling", "recognizing", "dance_intro", "dancing", "finished"):
            flow.phase = phase
            self.assertIn("[unk]", flow.grammar())
        flow.phase = "dialogue"
        self.assertIsNone(flow.grammar())

    def test_bounded_observed_departure_truncation_is_not_a_single_word_trigger(self):
        self.assertEqual(fixed_command("说 我们 今天 逛 上"), "tour_start")
        for text in ("上", "上海", "我们今天", "今天上海天气怎么样"):
            self.assertIsNone(fixed_command(text))

    def test_location_image_requests_enter_thinking_and_recognition(self):
        flow = TourFlow()
        flow.phase, flow.enabled = "dialogue", True
        for text in ("叮咚 这 是 哪里 那样", "今冬 就是 哪里", "这是哪里呀", "是哪里",
                     "这里是什么地方", "这是什么景点", "那是哪儿"):
            with self.subTest(text=text):
                command = dialogue.voice_command(text, tour=True)
                self.assertEqual(command, "animal")
                self.assertEqual(flow.route(command, text, "giant panda"), "animal")
        for text in ("东方明珠在哪里", "它在哪里", "它有多高", "上海动物园在哪里"):
            self.assertEqual(dialogue.voice_command(text, tour=True), "knowledge")

    def test_observed_thanks_alias_closes_station_qa(self):
        for text in ("好的 谢谢 能", "好 谢谢", "谢谢你", "谢谢叮咚"):
            flow = TourFlow()
            flow.phase, flow.enabled = "dialogue", True
            self.assertEqual(dialogue.voice_command(text, tour=True), "tour_next")
            self.assertEqual(flow.route("tour_next", text, "giant panda"), "tour_next")
            flow.cue("tour_next")
            flow.speech_finished()
            self.assertEqual(flow.phase, "travelling")
            self.assertIsNone(flow.route("knowledge", "它吃什么", "giant panda"))

    def test_audio_listener_filters_noise_and_switches_recognizers_by_stage(self):
        flow = TourFlow()
        controls, open_rec, scripted, recorder = SimpleQueue(), Mock(), Mock(), Mock()
        stopped, paused = Event(), Event()
        state = {"text": ""}
        samples = iter((
            ("waiting", "呢"), ("waiting", "叮咚你好"), ("ready", "说 我们 今天 逛 上"),
            ("travelling", "它吃什么"), ("dialogue", "它吃什么"),
            ("dialogue", "为了不让你乱说话"), ("finished", "上")))
        def read(_):
            try:
                flow.phase, state["text"] = next(samples)
                return b"\0\0" * 1600
            except StopIteration:
                return b""
        recorder.stdout.read.side_effect = read
        for recognizer in (open_rec, scripted):
            recognizer.AcceptWaveform.return_value = True
            recognizer.Result.side_effect = lambda: json.dumps({"text": state["text"]})
        with patch("builtins.print"):
            dialogue.listen(recorder, open_rec, controls, stopped, paused,
                            tour=True, flow=flow, script_recognizer=scripted)
        queued = []
        while not controls.empty():
            queued.append(controls.get()[0])
        self.assertEqual(queued, ["greeting", "tour_start", "knowledge"])
        self.assertEqual(open_rec.AcceptWaveform.call_count, 2)
        self.assertEqual(scripted.AcceptWaveform.call_count, 5)
        self.assertGreaterEqual(scripted.SetGrammar.call_count, 3)
