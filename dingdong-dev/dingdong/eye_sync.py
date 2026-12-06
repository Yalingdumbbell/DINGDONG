"""Clock calibration and two-phase animation scheduling over local HTTP."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json
import math
import time
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener


def monotonic_ms():
    return time.monotonic_ns() // 1_000_000


def rpc(url, route, fields=None):
    data = None if fields is None else urlencode(fields).encode("ascii")
    request = Request(url + route, data=data, headers={"Content-Type": "application/x-www-form-urlencoded"})
    with build_opener(ProxyHandler({})).open(request, timeout=0.8) as response:
        result = json.loads(response.read(16384))
    if not isinstance(result, dict) or result.get("ok") is not True or result.get("protocol") != 2:
        raise ValueError("ESP32 sync protocol v2 required; update both eye boards")
    return result


def clock_sample(t1, received, sent, t4):
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (t1, received, sent, t4)):
        raise ValueError("invalid clock timestamp")
    if t4 < t1 or sent < received:
        raise ValueError("clock moved backwards")
    delay = (t4 - t1) - (sent - received)
    if delay < -2 or delay > 160:
        raise ValueError("clock sample RTT exceeds 160 ms")
    return round((t1 + t4 - received - sent) / 2), max(1, math.ceil(max(0, delay) / 2) + 1), delay


def common_slots(manifests):
    if not manifests:
        raise ValueError("no prepared eye manifests")
    lengths = {len(m.get("durations_ms", [])) for m in manifests}
    if len(lengths) != 1 or not 1 <= next(iter(lengths)) <= 32:
        raise ValueError("左右眼 GIF 数量不同，请先使用对应顺序的配对素材")
    count = next(iter(lengths))
    for manifest in manifests:
        durations, frames = manifest.get("durations_ms"), manifest.get("frames")
        if not isinstance(durations, list) or not isinstance(frames, list) or len(frames) != count:
            raise ValueError("invalid GIF timing manifest")
        if any(type(d) is not int or type(f) is not int or not 1 <= f <= 2048 or
               not f * 10 <= d <= 60000 for d, f in zip(durations, frames)):
            raise ValueError("invalid GIF frame count or duration")
    slots = tuple(max(m["durations_ms"][i] for m in manifests) for i in range(count))
    if sum(slots) > 120000:
        raise ValueError("eye animation cycle exceeds 120 seconds")
    return slots


def next_boundary(epoch, period, earliest):
    if period <= 0:
        raise ValueError("period must be positive")
    return epoch + max(0, (earliest - epoch + period - 1) // period) * period


@dataclass(frozen=True)
class Schedule:
    id: str
    emotion: str
    generation: int
    epoch: int
    slots: tuple

    @property
    def period(self):
        return sum(self.slots)


class Peer:
    def __init__(self, url, session, transport=rpc, now=monotonic_ms):
        self.url, self.session, self.transport, self.now = url, session, transport, now
        self.boot = None
        self.clock_due = 0
        self.uncertainty = 0

    def calibrate(self):
        if self.now() < self.clock_due:
            return
        samples = []
        boot = None
        for _ in range(3):
            t1 = self.now()
            result = self.transport(self.url, "/api/clock")
            t4 = self.now()
            if result["boot_id"] != boot:
                samples = []
                boot = result["boot_id"]
            try:
                samples.append(clock_sample(t1, result["recv_ms"], result["send_ms"], t4))
            except ValueError:
                continue
        if not samples:
            raise ValueError("eye clock samples are too noisy; check Wi-Fi")
        offset, uncertainty, _ = min(samples, key=lambda sample: sample[2])
        result = self.transport(self.url, "/api/clock", dict(
            session=self.session, boot_id=boot, offset_ms=offset, uncertainty_ms=uncertainty))
        if result.get("boot_id") != boot or not result.get("clock_ready") or result.get("clock_error_ms", 999) > 100:
            self.clock_due = 0
            raise ValueError("eye clock has not converged")
        self.boot, self.uncertainty = boot, uncertainty
        self.clock_due = self.now() + 10000

    def prepare(self, emotion, command_id, generation):
        try:
            self.calibrate()
            result = self.transport(self.url, "/api/prepare", dict(
                emotion=emotion, id=command_id, generation=generation))
        except Exception:
            self.clock_due = 0
            raise
        if result.get("id") != command_id or result.get("emotion") != emotion:
            raise ValueError("prepared eye ID mismatch")
        return result

    def commit(self, schedule, activate):
        result = self.transport(self.url, "/api/commit", dict(id=schedule.id,
            start_at_ms=schedule.epoch, activate_at_ms=activate,
            slots_ms=",".join(map(str, schedule.slots))))
        return self.validate(result, schedule)

    def validate(self, result, schedule):
        if (result.get("id") != schedule.id or result.get("emotion") != schedule.emotion or
                result.get("start_at_ms") != schedule.epoch or result.get("period_ms") != schedule.period or
                not result.get("synchronized") or not result.get("clock_ready") or
                result.get("clock_error_ms", 999) > 100 or
                not (result.get("scheduled") or result.get("playing"))):
            raise ValueError("eye did not confirm the shared schedule")
        return dict(online=True, emotion=schedule.emotion, role=result.get("role", ""),
                    playing=result.get("playing", False), scheduled=result.get("scheduled", False),
                    synchronized=True, start_at_ms=schedule.epoch, period_ms=schedule.period,
                    phase_ms=result.get("phase_ms", 0), frame=result.get("frame", 0),
                    frame_late_ms=result.get("frame_late_ms", 0), clock_error_ms=result["clock_error_ms"])

    def maintain(self, schedule, lead):
        try:
            self.calibrate()
            result = self.transport(self.url, "/api/heartbeat", dict(id=schedule.id))
            return self.validate(result, schedule)
        except Exception:
            # Reboot, expired lease, lost commit, or manual override. Rejoin one
            # eye at a future common boundary; the other eye keeps its epoch.
            self.clock_due = 0
            manifest = self.prepare(schedule.emotion, schedule.id, schedule.generation)
            durations = manifest.get("durations_ms", [])
            frames = manifest.get("frames", [])
            if (len(durations) != len(schedule.slots) or len(frames) != len(schedule.slots) or
                    any(type(f) is not int or f < 1 or f * 10 > slot or
                        type(duration) is not int or duration < f * 10 or duration > slot
                        for f, duration, slot in zip(frames, durations, schedule.slots))):
                raise ValueError("rejoining eye has incompatible GIF timing")
            activate = next_boundary(schedule.epoch, schedule.period, self.now() + lead)
            return self.commit(schedule, activate)


class Coordinator:
    """Runs only on the existing eye worker, never on camera or motor threads."""
    def __init__(self, urls, session, log=print, transport=rpc, now=monotonic_ms):
        self.peers = [Peer(url, session, transport, now) for url in urls]
        self.session, self.log, self.now = session, log, now
        self.workers = ThreadPoolExecutor(max_workers=max(1, len(urls)))
        self.schedule = None
        self.generation = 0
        self.lead = 1000
        self.candidate = None

    def parallel(self, function):
        futures = [(peer, self.workers.submit(function, peer)) for peer in self.peers]
        results, failures = {}, {}
        for peer, future in futures:
            try:
                results[peer.url] = future.result()
            except Exception as exc:
                failures[peer.url] = dict(online=False, synchronized=False,
                    error=f"HTTP {exc.code}" if hasattr(exc, "code") else str(exc)[:180])
        return results, failures

    def tick(self, emotion, still_current=lambda: True):
        if self.schedule is None or self.schedule.emotion != emotion:
            if self.candidate is None or self.candidate[0] != emotion:
                self.generation += 1
                self.candidate = emotion, f"{self.session}-{self.generation}", self.generation
            _, command_id, generation = self.candidate
            prepared, failures = self.parallel(lambda p: p.prepare(emotion, command_id, generation))
            if failures:
                # Keep the previous schedule leased while the new pair prepares.
                if self.schedule:
                    self.parallel(lambda p: p.maintain(self.schedule, self.lead))
                return {p.url: failures.get(p.url, dict(online=True, synchronized=False,
                    emotion=emotion, scheduled=False, playing=False, error="等待另一只眼准备完成")) for p in self.peers}
            try:
                slots = common_slots(list(prepared.values()))
            except ValueError:
                if self.schedule:
                    self.parallel(lambda p: p.maintain(self.schedule, self.lead))
                raise
            if not still_current():
                return {}
            self.schedule = Schedule(command_id, emotion, generation, self.now() + self.lead, slots)
            self.candidate = None
            self.log(f"双眼定时启动 {emotion}，共同起点 {self.schedule.epoch}ms，周期 {self.schedule.period}ms")
            results, failures = self.parallel(lambda p: p.commit(self.schedule, self.schedule.epoch))
        else:
            results, failures = self.parallel(lambda p: p.maintain(self.schedule, self.lead))
        results.update(failures)
        return results

    def close(self):
        self.workers.shutdown(wait=True)


def main():
    import argparse
    from pathlib import Path
    from uuid import uuid4
    from .expressions import load_config
    parser = argparse.ArgumentParser(description="Test paired eyes without opening H60, camera or audio")
    parser.add_argument("--config", type=Path, default=Path("eye_config.json"))
    parser.add_argument("--emotion", choices=("calm", "joy", "curiosity", "sadness", "sleepy", "alert"), default="calm")
    parser.add_argument("--seconds", type=int, default=20)
    args = parser.parse_args()
    if not 1 <= args.seconds <= 300:
        parser.error("--seconds must be 1..300")
    config = load_config(args.config)
    if not config["devices"]:
        parser.error("No ESP32 addresses in configuration")
    controller = Coordinator(config["devices"], uuid4().hex[:12])
    deadline = time.monotonic() + args.seconds
    try:
        while time.monotonic() < deadline:
            try:
                print(json.dumps(controller.tick(args.emotion), ensure_ascii=False), flush=True)
            except Exception as exc:
                print(f"同步诊断 {type(exc).__name__}: {exc}", flush=True)
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        controller.close()


if __name__ == "__main__":
    main()
