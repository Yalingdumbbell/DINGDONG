"""Cache fixed tour phrases in the selected DeepSeek voice for fast playback."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import tempfile
from threading import Lock, Thread

from .speech import Commentary, cloud_speech, describe_error
from .tour import GREETING, DEPARTURE, THINKING, THANKS, DANCE_INTRO, FAREWELL

PHRASES = (GREETING, DEPARTURE, THINKING, THANKS, DANCE_INTRO, FAREWELL)


def cached_audio(phrase, voice, cache, key_file=None):
    cache = Path(cache)
    cache.mkdir(parents=True, exist_ok=True)
    name = sha256(("deepseek-24000-s16le-v1\n" + voice + "\n" + phrase).encode()).hexdigest() + ".pcm"
    path = cache / name
    if path.is_file():
        data = path.read_bytes()
        if data and len(data) % 2 == 0 and len(data) <= 4 * 1024 * 1024:
            return data
    data = cloud_speech(phrase, voice, key_file)
    fd, temporary = tempfile.mkstemp(prefix=".tour-", dir=cache)
    try:
        with os.fdopen(fd, "wb") as output:
            output.write(data)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return data


class TourCommentary(Commentary):
    def __init__(self, *args, cache_dir, **kwargs):
        super().__init__(*args, **kwargs)
        self.cache_dir = Path(cache_dir)
        self.state_lock = Lock()
        self.generation = 0
        self.player = None

    def announce(self, phrase, recording=None):
        with self.state_lock:
            busy = self.busy
            if not busy.acquire(blocking=False):
                return False
            self.generation += 1
            generation = self.generation
            self.failed = False
        try:
            Thread(target=self._play_job, args=(phrase, recording, generation, busy), daemon=True).start()
        except RuntimeError as exc:
            busy.release()
            self.failed = True
            self.warn(f"旅行台词线程未启动：{exc}")
            return False
        return True

    def interrupt(self):
        with self.state_lock:
            self.generation += 1
            player, self.player = self.player, None
            # Retired workers release their captured locks, never this new one.
            self.busy = Lock()
            self.failed = False
        if player is not None:
            try:
                player.terminate()
                try:
                    player.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    player.kill()
                    player.wait(timeout=0.5)
            except (OSError, subprocess.TimeoutExpired):
                pass

    def _play(self, phrase, recording):
        return self._play_job(phrase, recording, self.generation, self.busy)

    def _play_job(self, phrase, recording, generation, busy):
        engine = self.options.get("engine") or os.environ.get("DINGDONG_TTS_ENGINE", "deepseek")
        player = None
        try:
            with self.state_lock:
                if generation != self.generation:
                    return
            voice = self.options.get("voice") or os.environ.get("DINGDONG_TTS_VOICE", "tide")
            command = ["aplay", "-q", "-D", self.device]
            data = None
            if engine == "deepseek":
                data = (cached_audio(phrase, voice, self.cache_dir, self.options.get("key_file"))
                        if phrase in PHRASES else cloud_speech(phrase, voice, self.options.get("key_file")))
                command += ["-t", "raw", "-f", "S16_LE", "-r", "24000", "-c", "1"]
            elif engine == "espeak" and recording is not None:
                command += [str(recording)]
            elif engine == "espeak":
                data = subprocess.run(["espeak-ng", "-v", "cmn", "-s", "150", "--stdout", phrase],
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=5).stdout
            else:
                raise ValueError("TTS engine must be deepseek or espeak")
            with self.state_lock:
                if generation != self.generation:
                    return
                player = subprocess.Popen(command, stdin=subprocess.PIPE if data is not None else None,
                                          stderr=subprocess.PIPE)
                self.player = player
            _, error = player.communicate(input=data, timeout=90)
            if player.returncode:
                raise subprocess.CalledProcessError(player.returncode, command, stderr=error)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            if player is not None and isinstance(exc, subprocess.TimeoutExpired):
                player.kill()
                player.communicate()
            with self.state_lock:
                current = generation == self.generation
                if current:
                    self.failed = True
            if current:
                self.warn(f"旅行台词播放失败：{describe_error(exc)}")
        finally:
            with self.state_lock:
                if self.player is player:
                    self.player = None
            busy.release()
