"""Deterministic spoken tour cues. Motor execution stays outside this module."""
import re

GREETING = "你好呀，我是叮咚，有什么可以帮助你的吗？"
DEPARTURE = "好呀！我们第一站去动物园！"
THINKING = "我思考一下"
THANKS = "不用谢"
DANCE_INTRO = "我展示一下"
FAREWELL = "我们今天的旅行就到这里啦，希望你开心"


def fixed_command(text):
    text = re.sub(r"[\s，。？！、,.!?]", "", text).lower()
    wake = r"(?:叮咚|丁冬|京东|今冬|dingdong|dindong)?"
    for command, body in (
        ("greeting", r"(?:你|您)好(?:呀|啊|哦)?" + wake + r"(?:呀|啊|哦)?"),
        ("tour_start", r"(?:我们)?(?:今天)?(?:去)?(?:逛逛|逛一逛|游览|游玩)(?:一下)?上海(?:吧|好不好)?"),
        ("tour_next", r"(?:好的?|嗯|那就)?(?:谢谢|多谢|感谢)(?:你|您|你啦|你了)?"
                      r"(?:呀|啊|啦|了|哦|喔){0,2}"
                      r"(?:叮咚|丁冬|京东|今冬|能)?(?:呀|啊|啦|了|哦|喔|吧){0,3}"
                      r"(?:(?:我们)?(?:去|走|到)(?:下一个(?:地方|景点|站点)?|下一站|下个地方)(?:吧)?)?"),
    ):
        if re.fullmatch(wake + body, text):
            return command
    # A bounded truncation seen in the field, never a lone syllable like 上.
    if re.fullmatch(wake + r"(?:说)?我们今天(?:去)?(?:逛逛|逛|逛一逛)上海?(?:吧)?", text):
        return "tour_start"
    return None


def station_question(text):
    text = re.sub(r"[\s，。？！、,.!?]", "", text)
    text = re.sub(r"^(?:叮咚|丁冬|京东|dingdong|dindong)", "", text, flags=re.I)
    if len(text) < 4 or "[unk]" in text:
        return False
    return re.search(r"什么|为什么|为啥|怎么|怎样|如何|哪里|哪儿|多高|多大|多久|多重|多少|几|吗|呢|介绍|告诉|讲讲|说说", text) is not None


class TourFlow:
    def __init__(self):
        self.phase = "waiting"
        self.enabled = False
        self.pending = None
        self.station = 0
        self.watch_dance = False
        self.dance_light_epoch = None

    def cue(self, command):
        if command == "greeting":
            self.pending = "greet"
            return GREETING
        if command == "tour_start":
            self.pending = "begin"
            return DEPARTURE
        if command == "tour_next":
            self.pending = "next"
            self.phase = "advancing"
            return THANKS
        if command == "animal":
            self.pending = "recognize"
            return THINKING
        if command == "dance":
            self.pending = "dance"
            self.phase = "dance_intro"
            return DANCE_INTRO
        return None

    def speech_finished(self, failed=False):
        action, self.pending = self.pending, None
        if failed:
            if action == "dance":
                self.phase = "dialogue" if self.enabled else "waiting"
            return None
        if action in ("begin", "next"):
            self.enabled = True
            self.station = 1 if action == "begin" else self.station + 1
            self.phase = "travelling"
        elif action == "greet":
            self.enabled = False
            self.phase = "ready"
        elif action == "recognize":
            self.enabled = True
            self.phase = "recognizing"
        elif action == "dance":
            self.watch_dance = True
            self.phase = "dancing"
            self.dance_light_epoch = None
        return action

    def recognized(self, success=True):
        self.phase = "dialogue" if success else "travelling"

    def route(self, command, text, subject=None):
        if command == "stop":
            return command
        if command == "tour_next" and self.can_thank():
            return command
        if not command or self.pending is not None:
            return None
        allowed = {
            "waiting": {"greeting"},
            "ready": {"greeting", "tour_start"},
            "travelling": {"animal", "dance"},
            "recognizing": set(),
            "dialogue": {"animal", "tour_next", "dance"},
            "dance_intro": set(), "dancing": set(),
            "finished": {"greeting"},
        }
        if command == "knowledge":
            return command if self.phase == "dialogue" and subject and station_question(text) else None
        return command if command in allowed.get(self.phase, set()) else None

    def can_thank(self):
        return self.enabled and self.pending != "next" and self.phase not in ("dance_intro", "dancing", "finished")

    def stage_hint(self):
        return {"waiting": "等待叮咚你好", "ready": "等待我们今天逛逛上海吧",
                "travelling": "行进中，等待识图口令", "recognizing": "正在识图",
                "dialogue": "本站问答，说谢谢你叮咚开始下一轮", "advancing": "正在结束本站，准备下一轮识别", "dance_intro": "准备跳舞",
                "dancing": "跳舞中", "finished": "旅行已结束"}.get(self.phase, self.phase)

    def grammar(self):
        if self.phase == "dialogue":
            return None
        greetings = ["你好", "您好", "叮咚 你 好", "你好 呀", "你好 啊", "您好 呀"]
        for name in ("叮咚", "丁冬", "京东", "今冬"):
            for hello in ("你好", "您好"):
                greetings.extend((f"{name} {hello}", f"{hello} {name}",
                                  f"{hello} 呀 {name}", f"{name} {hello} 呀"))
        departure = ["我们 今天 逛逛 上海 吧", "我们 今天 逛 上海 吧", "我们 今天 逛 上",
                     "说 我们 今天 逛 上", "叮咚 我们 今天 逛逛 上海 吧"]
        images = ["叮咚 这 是 什么 动物 呀", "这 是 什么 动物", "叮咚 就是 是 什么 动物 呀",
                  "看看 这个", "看 这 张 照片", "这 是 什么 塔", "这 是 什么 建筑", "我们 到 了",
                  "叮咚 这 是 哪里 呀", "这 是 哪里", "今冬 就是 哪里", "这里 是 什么 地方"]
        dance = ["叮咚 跳 个 舞 吧", "跳 个 舞", "开始 跳舞"]
        stops = ["叮咚 停 一下", "停 一下", "停止 跳舞"]
        thanks = self.control_grammar()[:-1] if self.can_thank() else []
        choices = (greetings if self.phase in ("waiting", "finished") else
                   greetings + departure if self.phase == "ready" else
                   images + dance if self.phase == "travelling" else [])
        return choices + stops + thanks + ["[unk]"]

    def control_grammar(self):
        return ["谢谢 你 叮咚", "谢谢 叮咚", "叮咚 谢谢 你", "谢谢 你", "好的 谢谢",
                "好的 谢谢 能", "多谢 你 叮咚", "感谢 你 叮咚", "谢谢 你 啊 叮咚",
                "停 一下", "停止 跳舞", "[unk]"]

    def dance_finished(self, outcome):
        if not self.watch_dance or outcome in ("pending", "running", None):
            return None
        self.watch_dance = False
        if outcome == "completed":
            self.enabled = False
            self.phase = "finished"
            return FAREWELL
        self.phase = "dialogue" if self.enabled else "waiting"
        return None

    def cancel(self):
        self.pending = None
        self.watch_dance = False
        self.phase = "dialogue" if self.enabled else "waiting"

    def light_state(self, now, correct_until):
        if self.phase == "dancing":
            if self.dance_light_epoch is None:
                self.dance_light_epoch = now
            return ("idle", "correct", "tracking")[int(max(0, now - self.dance_light_epoch) / 0.5) % 3]
        if now < correct_until:
            return "correct"
        return "tracking" if self.phase == "travelling" else "idle"
