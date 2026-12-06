"""Recorded introductions and natural cloud speech through an ALSA device."""
import argparse
import http.client
import json
import os
import subprocess
from threading import Lock, Thread
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


TEST_PHRASE = "语音播报测试。"
TTS_API = "https://api.deepseek.com/v1/tools/tts"


def cloud_speech(phrase, voice, key_file=None):
    from .knowledge import DEFAULT_KEY, load_key
    key = load_key(key_file or DEFAULT_KEY)
    if not key:
        raise OSError("自然语音需要 DeepSeek API Key，请先运行 python3 -m dingdong.knowledge --set-key")
    if voice not in ("stella", "tide"):
        raise ValueError("DeepSeek voice must be stella or tide")
    request = Request(TTS_API, data=json.dumps({
        "text": phrase, "voice_id": voice, "format": "pcm", "filter_markdown": True,
    }, ensure_ascii=False).encode(), headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json",
    })
    try:
        with urlopen(request, timeout=25) as response:
            content_type = response.headers.get("Content-Type", "").split(";")[0]
            if content_type and not (content_type.startswith("audio/") or content_type == "application/octet-stream"):
                raise OSError("自然语音接口返回了非音频数据，请检查服务状态")
            audio = response.read(4 * 1024 * 1024 + 1)
    except HTTPError as exc:
        raise OSError(f"自然语音合成请求失败，HTTP {exc.code}，请检查 API 权限、余额或服务状态") from exc
    except (URLError, TimeoutError, http.client.HTTPException) as exc:
        raise OSError(f"自然语音合成连接异常：{type(exc).__name__}") from exc
    if not audio or len(audio) > 4 * 1024 * 1024 or len(audio) % 2:
        raise OSError("自然语音返回的音频为空、不完整或过长，请重试")
    return audio


def speak(phrase, device, recording=None, *, engine=None, voice=None, key_file=None):
    engine = engine or os.environ.get("DINGDONG_TTS_ENGINE", "deepseek")
    voice = voice or os.environ.get("DINGDONG_TTS_VOICE", "tide")
    if recording is not None and engine == "espeak":
        subprocess.run(
            ["aplay", "-q", "-D", device, str(recording)],
            stderr=subprocess.PIPE, check=True, timeout=20,
        )
        return
    if engine == "deepseek":
        audio = cloud_speech(phrase, voice, key_file)
        subprocess.run(
            ["aplay", "-q", "-D", device, "-t", "raw", "-f", "S16_LE", "-r", "24000", "-c", "1"],
            input=audio, stderr=subprocess.PIPE, check=True, timeout=90,
        )
        return
    if engine != "espeak":
        raise ValueError("TTS engine must be deepseek or espeak")
    wave = subprocess.run(
        ["espeak-ng", "-v", "cmn", "-s", "150", "--stdout", phrase],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=5,
    ).stdout
    subprocess.run(
        ["aplay", "-q", "-D", device], input=wave,
        stderr=subprocess.PIPE, check=True, timeout=90,
    )


class Commentary:
    def __init__(self, device, warn, *, engine=None, voice=None, key_file=None):
        self.device = device
        self.warn = warn
        self.busy = Lock()
        self.failed = False
        self.options = {key: value for key, value in
                        (("engine", engine), ("voice", voice), ("key_file", key_file)) if value is not None}

    def announce(self, phrase, recording=None):
        if not self.busy.acquire(blocking=False):
            return False
        self.failed = False
        try:
            Thread(target=self._play, args=(phrase, recording), daemon=True).start()
        except RuntimeError as exc:
            self.failed = True
            self.busy.release()
            self.warn(f"Voice commentary disabled: {exc}")
        return True

    def _play(self, phrase, recording):
        try:
            speak(phrase, self.device, recording, **self.options)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            self.failed = True
            self.warn(f"Voice commentary disabled: {describe_error(exc)}")
        finally:
            self.busy.release()


def describe_error(exc):
    if isinstance(exc, subprocess.CalledProcessError) and exc.stderr:
        return exc.stderr.decode(errors="replace").strip() or str(exc)
    return str(exc)


def main():
    parser = argparse.ArgumentParser(description="Test offline Mandarin playback.")
    parser.add_argument("--device", default=os.environ.get("DINGDONG_AUDIO_DEVICE", "default"))
    parser.add_argument("--engine", choices=("deepseek", "espeak"), default=os.environ.get("DINGDONG_TTS_ENGINE", "deepseek"))
    parser.add_argument("--voice", choices=("stella", "tide"), default=os.environ.get("DINGDONG_TTS_VOICE", "tide"))
    parser.add_argument("--text", default=TEST_PHRASE)
    args = parser.parse_args()
    try:
        speak(args.text, args.device, engine=args.engine, voice=args.voice)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Audio test failed: {describe_error(exc)}\n")


if __name__ == "__main__":
    main()
