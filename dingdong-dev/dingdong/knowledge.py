"""Direct language-model followups with the current visual subject and history."""
import json
import os
from pathlib import Path
import re
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


API = "https://api.deepseek.com/chat/completions"
DEFAULT_KEY = Path.home() / ".config" / "dingdong" / "deepseek.key"
NO_ANSWER = "这次没有收到完整回答，请再问我一次。"
UNAVAILABLE = "在线问答暂时连不上，等一下再试吧。"
NOT_CONFIGURED = "大模型问答还没有配置好，请先设置 DeepSeek 的 API 密钥。"
QUESTION_TERMS = {
    "多高": ("高度", "高", "米"),
    "几米": ("高度", "高", "米"),
    "在哪": ("位于", "坐落"),
    "哪里": ("位于", "坐落"),
    "吃什么": ("食物", "食谱", "吃", "以"),
    "寿命": ("寿命", "活", "岁"),
}


def load_key(path):
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if key or not path.is_file():
        return key
    if os.name == "posix" and path.stat().st_mode & 0o077:
        raise ValueError("DeepSeek key file must be readable only by its owner (chmod 600)")
    return path.read_text(encoding="utf-8").strip()


def retrieve(root, subject, question):
    # The subject is a classifier label, never a user-supplied filename.
    slug = subject.replace(" ", "-")
    if not re.fullmatch(r"[a-z]+(?:-[a-z]+)*", slug):
        return []
    directory = root / slug
    query = re.findall(r"[\u4e00-\u9fff]+|[a-z0-9]+", question.lower())
    terms = {part[i:i + 2] for part in query for i in range(len(part) - 1)}
    normalized = "".join(query)
    terms.update(word for pattern, words in QUESTION_TERMS.items() if pattern in normalized for word in words)
    candidates = []
    for path in sorted(directory.iterdir())[:30] if directory.is_dir() else ():
        if path.is_symlink() or not path.is_file() or path.suffix.lower() not in {".md", ".txt"}:
            continue
        with path.open(encoding="utf-8-sig") as document:
            for line in document.read(32_000).splitlines():
                text = re.sub(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)", "", line).strip()
                if not 5 <= len(text) <= 220 or text.startswith(("#", "http", "```")):
                    continue
                score = sum(term in text.lower() for term in terms)
                candidates.append((score, path.name, text))
    candidates.sort(key=lambda item: -item[0])
    return [(source, text) for _, source, text in candidates[:8]]


def spoken_answer(content):
    """Accept ordinary final text and common JSON envelopes, excluding analysis."""
    if not isinstance(content, str):
        return ""
    text = re.sub(r"<think(?:ing)?>.*?</think(?:ing)?>", "", content, flags=re.S | re.I).strip()
    if re.search(r"<think(?:ing)?>", text, flags=re.I):
        return ""
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.S | re.I)
    if fenced:
        text = fenced.group(1).strip()
    try:
        result = json.loads(text)
    except ValueError:
        return "" if text.startswith(("{", "[")) else text
    if isinstance(result, str):
        return result.strip()
    if isinstance(result, dict):
        for field in ("answer", "final_answer", "reply", "response", "text", "content"):
            value = result.get(field)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return ""


class Knowledge:
    def __init__(self, root, key, model):
        self.key = key
        self.model = model
        self.lock = Lock()
        self.subject = None
        self.history = []
        self.generation = 0

    def reset(self, subject=None):
        with self.lock:
            self.subject = subject
            self.history = []
            self.generation += 1

    def answer(self, subject, question, *, diagnostic=None):
        question = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", question)
        if ((subject is not None and (not isinstance(subject, str) or
                not re.fullmatch(r"[a-z]+(?:[ -][a-z]+)*", subject))) or not question.strip()):
            return NO_ANSWER, ""
        if not self.key:
            if diagnostic:
                diagnostic("未配置 DeepSeek API 密钥。")
            return NOT_CONFIGURED, ""
        with self.lock:
            if subject != self.subject:
                self.subject, self.history = subject, []
                self.generation += 1
            generation = self.generation
            history = list(self.history)
        visual_context = (f"摄像头最近识别的对象类别为：{subject}。用户指代这个对象时可结合该信息。"
                          if subject else "当前还没有视觉识别结果，可以直接回答独立问题。")
        system = (
            "你是可爱的机器人叮咚，支持开放式多轮语音聊天。" + visual_context +
            "你运行在有摄像头的实体机器人上，用户在镜头前展示实体照片或手机屏幕。"
            "图像识别由本地程序完成，你只收到已确认的类别和问题文字，没有收到当前图像像素。"
            "没有识别结果时不要猜测图片内容；用户要求看图时，请让他把图片对准镜头并说‘看看这个’。"
            "不要要求用户上传、发送或在聊天窗口附加图片。"
            "用户可以任意换话题，请优先回答当前问题，并理解最近几轮对话。"
            "用准确事实直接回答，语气亲切、轻快、可爱，可以用一句恰当有趣的表达，不能编造事实。"
            "用户要求用上海话、沪语或上海口吻回答时，用上海话常用词汇和句式写出自然、易懂的汉字文本。"
            "结合前文遵循用户最近一次明确指定的表达风格，用户要求普通话时切回普通话。"
            "方言表达仍须准确简洁，不使用拼音、音标、生僻拟音字或括号中的发音说明。"
            "通常回答两句话，尽量少于100个汉字，适合扬声器朗读。"
            "用户文字来自语音识别，常有同音字、代词错误、漏词和错断句。"
            "语音开头的‘京东’或‘丁冬’通常是唤醒词叮咚，不要因此纠正用户或讨论名字误读。"
            "请结合当前识别对象及最近几轮对话，主动还原最可能的完整问题并直接回答。"
            "例如代词所指不完整时，优先联系当前讨论对象。词序有误或少量错字时也继续理解。"
            "只播报最终答案，不复述你的还原过程，不列出猜测或备选理解。"
            "只有完全无法合理推断意思时，才问一句简短的澄清问题。推断问题含义时仍须依据事实回答。"
            "不要主动补充未被问到的个体身份、保护区、相机能力或其他限制。"
            "只有用户明确询问无法判断的具体个体信息时，才简短说明缺少信息。"
            "不确定的事实要如实说明，不要声称已经搜索网页，不要编造资料来源。"
            "请直接输出适合播报的普通中文最终回答，不包含分析、JSON、Markdown、网址或旁白。"
        )
        user = {"role": "user", "content": question}
        try:
            payload = {
                "model": self.model,
                "thinking": {"type": "disabled"},
                "temperature": 0.2,
                "max_tokens": 320,
                "messages": [{"role": "system", "content": system}, *history, user],
            }
            if diagnostic:
                diagnostic(f"正在请求大模型 {self.model}，当前对象 {subject or '自由问答'}，已有 {len(history)//2} 轮对话。")
            text = ""
            for attempt in range(2):
                request = Request(API, data=json.dumps(payload).encode(), headers={
                    "Authorization": f"Bearer {self.key}",
                    "Content-Type": "application/json",
                })
                with urlopen(request, timeout=15) as response:
                    data = json.loads(response.read(48_000))
                choice = data["choices"][0]
                if choice.get("finish_reason") not in (None, "stop"):
                    if diagnostic:
                        diagnostic(f"大模型回答未正常结束：{choice.get('finish_reason')}。")
                    return UNAVAILABLE, ""
                content = choice["message"].get("content")
                text = spoken_answer(content)
                if text:
                    break
                if diagnostic:
                    length = len(content) if isinstance(content, str) else 0
                    diagnostic(f"大模型可播报内容为空或格式未识别，content长度={length}，尝试={attempt + 1}/2。")
                payload["messages"][0]["content"] += "请务必直接输出一段普通中文最终答案。"
            if not text:
                return NO_ANSWER, ""
            with self.lock:
                if generation != self.generation:
                    return "图片已经切换了，请围绕新图片再问我一次。", ""
                self.history = (self.history + [user, {"role": "assistant", "content": text}])[-8:]
            return text, f"DeepSeek 大模型生成（{self.model}）"
        except HTTPError as exc:
            if diagnostic:
                note = {
                    400: "request or model parameters rejected",
                    401: "API key rejected",
                    402: "API account has insufficient balance",
                    403: "API access forbidden",
                    404: "API endpoint or model unavailable",
                    429: "API rate limit reached",
                }.get(exc.code, "API request failed")
                diagnostic(f"DeepSeek HTTP {exc.code}: {note}.")
            return UNAVAILABLE, ""
        except (URLError, OSError) as exc:
            if diagnostic:
                diagnostic(f"DeepSeek connection failed ({type(exc).__name__}); check hotspot and system time.")
            return UNAVAILABLE, ""
        except (ValueError, TypeError, KeyError, IndexError):
            if diagnostic:
                diagnostic("DeepSeek returned an invalid answer format.")
            return UNAVAILABLE, ""


def main():
    import argparse
    import getpass
    import tempfile

    parser = argparse.ArgumentParser(description="Configure and test direct LLM followups")
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument("--set-key", action="store_true")
    command.add_argument("--check", action="store_true")
    parser.add_argument("--key-file", type=Path, default=DEFAULT_KEY)
    parser.add_argument("--model", default=os.environ.get("DEEPSEEK_MODEL", "deepseek-flash"))
    args = parser.parse_args()
    try:
        if args.set_key:
            key = getpass.getpass("请输入你的 DeepSeek API Key（输入隐藏）：").strip()
            if not key:
                parser.error("密钥不能为空")
            args.key_file.parent.mkdir(parents=True, exist_ok=True)
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False,
                                                 dir=args.key_file.parent) as output:
                    temporary = Path(output.name)
                    output.write(key + "\n")
                temporary.chmod(0o600)
                temporary.replace(args.key_file)
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
            print("API 密钥已保存。")
            return
        knowledge = Knowledge(Path("knowledge"), load_key(args.key_file), args.model)
        text, source = knowledge.answer("giant panda", "它主要生活在哪里？", diagnostic=print)
        print(text)
        if not source:
            parser.exit(1, "大模型连接测试未通过，请按诊断提示处理。\n")
        print(source)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"配置失败：{exc}\n")


if __name__ == "__main__":
    main()
