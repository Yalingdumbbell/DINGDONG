import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

from dingdong.knowledge import Knowledge, NOT_CONFIGURED, UNAVAILABLE, spoken_answer


class KnowledgeTests(unittest.TestCase):
    def test_camera_context_directs_users_to_local_recognition(self):
        knowledge = Knowledge(Path(), "fake-key", "test")
        with patch("dingdong.knowledge.urlopen", return_value=self.response()) as online:
            knowledge.answer(None, "看图")
        system = json.loads(online.call_args.args[0].data)["messages"][0]["content"]
        self.assertIn("图像识别由本地程序完成", system)
        self.assertIn("没有收到当前图像像素", system)
        self.assertIn("不要要求用户上传", system)
        self.assertIn("看看这个", system)

    def test_shanghai_text_request_and_history_are_sent_to_model(self):
        knowledge = Knowledge(Path(), "fake-key", "test")
        with patch("dingdong.knowledge.urlopen", return_value=self.response("这是上海话文字回答。")) as online:
            knowledge.answer(None, "接下来用上海话回答")
            knowledge.answer(None, "介绍一下上海")
        messages = json.loads(online.call_args.args[0].data)["messages"]
        self.assertIn("上海话常用词汇和句式", messages[0]["content"])
        self.assertEqual(messages[1]["content"], "接下来用上海话回答")
        self.assertEqual(messages[-1]["content"], "介绍一下上海")

    def test_free_chat_calls_model_before_any_image_is_identified(self):
        knowledge = Knowledge(Path(), "fake-key", "test")
        with patch("dingdong.knowledge.urlopen", return_value=self.response("当然可以，我来讲一个小故事。")) as online:
            text, source = knowledge.answer(None, "给我讲个小故事")
            knowledge.answer(None, "换一个关于上海的故事")
        self.assertTrue(source)
        messages = json.loads(online.call_args.args[0].data)["messages"]
        self.assertIn("没有视觉识别结果", messages[0]["content"])
        self.assertEqual(messages[-1]["content"], "换一个关于上海的故事")
        self.assertEqual(len(messages), 4)

    def response(self, text="它主要生活在中国四川、陕西和甘肃。", finish="stop"):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = json.dumps({"choices": [
            {"finish_reason": finish, "message": {"content": text}}
        ]}).encode()
        return response

    def test_followup_calls_model_even_with_no_local_documents(self):
        knowledge = Knowledge(Path("nonexistent"), "fake-key", "deepseek-flash")
        with patch("dingdong.knowledge.urlopen", return_value=self.response()) as online:
            text, source = knowledge.answer("giant panda", "他 是 哪 里 的 特 产 动 物")
        self.assertIn("四川", text)
        self.assertIn("大模型生成", source)
        payload = json.loads(online.call_args.args[0].data)
        self.assertEqual(payload["model"], "deepseek-flash")
        self.assertIn("giant panda", payload["messages"][0]["content"])
        self.assertEqual(payload["messages"][-1]["content"], "他是哪里的特产动物")
        self.assertNotIn("passages", payload)
        self.assertNotIn("response_format", payload)

    def test_conversation_history_is_sent_and_bounded(self):
        knowledge = Knowledge(Path(), "fake-key", "test")
        with patch("dingdong.knowledge.urlopen", return_value=self.response()) as online:
            for i in range(7):
                knowledge.answer("giant panda", f"问题{i}是什么")
        messages = json.loads(online.call_args.args[0].data)["messages"]
        self.assertEqual(len(messages), 10)
        self.assertEqual(messages[-1]["content"], "问题6是什么")
        self.assertEqual(len(knowledge.history), 8)

    def test_new_picture_resets_context_even_for_same_animal(self):
        knowledge = Knowledge(Path(), "fake-key", "test")
        with patch("dingdong.knowledge.urlopen", return_value=self.response()) as online:
            knowledge.answer("giant panda", "它来自哪里")
            knowledge.reset("giant panda")
            knowledge.answer("giant panda", "它吃什么")
            self.assertEqual(len(json.loads(online.call_args.args[0].data)["messages"]), 2)
            knowledge.answer("cat", "它吃什么")
            self.assertEqual(len(json.loads(online.call_args.args[0].data)["messages"]), 2)

    def test_missing_key_does_not_use_faq_or_call_model(self):
        knowledge = Knowledge(Path(), "", "test")
        with patch("dingdong.knowledge.urlopen") as online:
            self.assertEqual(knowledge.answer("giant panda", "它来自哪里"), (NOT_CONFIGURED, ""))
        online.assert_not_called()

    def test_invalid_and_partial_responses_do_not_enter_history(self):
        for response in (self.response(""), self.response("一半回答", "length")):
            knowledge = Knowledge(Path(), "fake-key", "test")
            with patch("dingdong.knowledge.urlopen", return_value=response):
                _, source = knowledge.answer("giant panda", "它多高")
            self.assertFalse(source)
            self.assertEqual(knowledge.history, [])

    def test_network_and_auth_errors_are_reported_without_exposing_key(self):
        for failure in (URLError("offline"), HTTPError("api", 401, "unauthorized", {}, None)):
            knowledge = Knowledge(Path(), "fake-key", "test")
            diagnostic = Mock()
            with patch("dingdong.knowledge.urlopen", side_effect=failure):
                self.assertEqual(knowledge.answer("giant panda", "它有多高", diagnostic=diagnostic),
                                 (UNAVAILABLE, ""))
            self.assertNotIn("fake-key", str(diagnostic.call_args_list))

    def test_old_inflight_answer_is_discarded_after_picture_change(self):
        knowledge = Knowledge(Path(), "fake-key", "test")
        def change_subject(*args, **kwargs):
            knowledge.reset("cat")
            return self.response()
        with patch("dingdong.knowledge.urlopen", side_effect=change_subject):
            text, source = knowledge.answer("giant panda", "它来自哪里")
        self.assertIn("图片已经切换", text)
        self.assertEqual(knowledge.history, [])
        self.assertFalse(source)

    def test_only_final_answer_is_returned_and_stored(self):
        knowledge = Knowledge(Path(), "fake-key", "test")
        response = self.response()
        response.read.return_value = json.dumps({"choices": [{
            "finish_reason": "stop", "message": {"content": json.dumps({
                "analysis": "这里是模型的分析和猜测", "answer": "它主要生活在中国的山地竹林里。"
            }, ensure_ascii=False)}
        }]}).encode()
        with patch("dingdong.knowledge.urlopen", return_value=response):
            answer, source = knowledge.answer("giant panda", "它来自哪里")
        self.assertEqual(answer, "它主要生活在中国的山地竹林里。")
        self.assertNotIn("猜测", str(knowledge.history))
        self.assertTrue(source)

    def test_missing_final_answer_is_reported_instead_of_reading_other_fields(self):
        knowledge = Knowledge(Path(), "fake-key", "test")
        response = self.response()
        response.read.return_value = json.dumps({"choices": [{
            "message": {"content": '{"analysis":"some reasoning"}'}, "finish_reason": "stop"
        }]}).encode()
        with patch("dingdong.knowledge.urlopen", return_value=response):
            _, source = knowledge.answer("giant panda", "它来自哪里")
        self.assertFalse(source)
        self.assertEqual(knowledge.history, [])

    def test_plain_text_and_json_aliases_are_accepted(self):
        text = "小熊猫体型较小，毛色红褐，和大熊猫属于不同的科。"
        for content in (text, json.dumps({"answer": text}), json.dumps({"reply": text}),
                        json.dumps({"final_answer": text}), '```json\n' + json.dumps({"text": text}) + '\n```'):
            self.assertEqual(spoken_answer(content), text)
        self.assertEqual(spoken_answer("<think>分析用户语音</think>" + text), text)
        self.assertEqual(spoken_answer("<think>没有完成的分析"), "")

    def test_empty_content_retries_once_and_keeps_one_conversation_turn(self):
        knowledge = Knowledge(Path(), "fake-key", "test")
        with patch("dingdong.knowledge.urlopen", side_effect=[self.response(""), self.response("小熊猫和大熊猫不是同一种动物。")]) as online:
            text, source = knowledge.answer("red panda", "他着大熊猫的区别是什么")
        self.assertTrue(source)
        self.assertIn("小熊猫", text)
        self.assertEqual(online.call_count, 2)
        self.assertEqual(len(knowledge.history), 2)
        payload = json.loads(online.call_args_list[0].args[0].data)
        self.assertIn("同音字", payload["messages"][0]["content"])
        self.assertIn("red panda", payload["messages"][0]["content"])
        self.assertEqual(payload["messages"][-1]["content"], "他着大熊猫的区别是什么")

    def test_unusable_content_has_diagnostic_without_exposing_analysis(self):
        knowledge = Knowledge(Path(), "fake-key", "test")
        diagnostic = Mock()
        with patch("dingdong.knowledge.urlopen", return_value=self.response('{"analysis":"private reasoning"}')) as online:
            _, source = knowledge.answer("red panda", "它和大熊猫的区别是什么", diagnostic=diagnostic)
        self.assertFalse(source)
        self.assertEqual(online.call_count, 2)
        self.assertNotIn("private reasoning", str(diagnostic.call_args_list))
