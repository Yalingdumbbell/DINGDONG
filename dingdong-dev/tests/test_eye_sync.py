"""Two-board orchestration, clock math and failure recovery without motors."""
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Lock, Thread
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs

from dingdong.eye_sync import Coordinator, Peer, clock_sample, common_slots, next_boundary, rpc
from apply_eye_sync import configure


class Network:
    def __init__(self):
        self.time = 100000
        self.lock = Lock()
        self.events = []
        self.eyes = {url: dict(boot=1, session=None, active=None, durations=[2000, 500], frames=[20, 5],
                              commits=0, heartbeats=0, fail_prepare=False, lose_ack=False, fail_commit=False)
                     for url in ("http://left", "http://right")}
        self.eyes["http://right"]["durations"] = [2400, 900]

    def now(self):
        return self.time

    def status(self, eye):
        schedule = eye["active"]
        result = dict(ok=True, protocol=2, boot_id=eye["boot"], clock_ready=True, clock_error_ms=2,
                      role="eye", id="", emotion="calm", playing=False, synchronized=False)
        if schedule:
            epoch, activate, slots = schedule["epoch"], schedule["activate"], schedule["slots"]
            result.update(id=schedule["id"], emotion=schedule["emotion"], start_at_ms=epoch,
                          activate_at_ms=activate, period_ms=sum(slots), synchronized=True,
                          scheduled=self.time < activate, playing=self.time >= activate,
                          phase_ms=max(0, self.time - epoch) % sum(slots), frame=1)
        return result

    def __call__(self, url, route, fields=None):
        with self.lock:
            eye = self.eyes[url]
            self.time += 2
            self.events.append((url, route, deepcopy(fields)))
            if route == "/api/clock":
                if fields is None:
                    return dict(ok=True, protocol=2, boot_id=eye["boot"], recv_ms=self.time - 40000,
                                send_ms=self.time - 40000)
                if fields["boot_id"] != eye["boot"]:
                    raise ValueError("boot changed")
                if fields["session"] != eye["session"]:
                    eye["active"] = None
                    eye["session"] = fields["session"]
                return self.status(eye)
            if route == "/api/prepare":
                if eye["fail_prepare"]:
                    raise OSError("eye offline")
                eye["pending"] = deepcopy(fields)
                return dict(ok=True, protocol=2, id=fields["id"], emotion=fields["emotion"],
                            durations_ms=eye["durations"], frames=eye["frames"])
            if route == "/api/commit":
                if eye["fail_commit"]:
                    eye["fail_commit"] = False
                    raise OSError("commit packet lost")
                if not eye["active"] or eye["active"]["id"] != fields["id"]:
                    eye["commits"] += 1
                    eye["active"] = dict(id=fields["id"], emotion=eye["pending"]["emotion"],
                        epoch=fields["start_at_ms"], activate=fields["activate_at_ms"],
                        slots=tuple(map(int, fields["slots_ms"].split(","))))
                if eye["lose_ack"]:
                    eye["lose_ack"] = False
                    raise OSError("reply lost after commit applied")
                return self.status(eye)
            if route == "/api/heartbeat":
                eye["heartbeats"] += 1
                if not eye["active"] or eye["active"]["id"] != fields["id"]:
                    raise ValueError("needs recovery")
                return self.status(eye)
            raise AssertionError(route)


class EyeSyncTests(unittest.TestCase):
    def test_config_upgrade_uses_requested_ips_and_retains_scene_overrides(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "eye_config.json"
            path.write_text(json.dumps(dict(devices=["http://old"], events=dict(dance="alert"))), encoding="utf-8")
            configure(folder)
            data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["devices"], ["http://10.47.81.173", "http://10.47.81.52"])
        self.assertEqual(data["events"], dict(dance="alert"))
    def coordinator(self, network, session="test"):
        value = Coordinator(list(network.eyes), session, log=lambda _: None, transport=network, now=network.now)
        self.addCleanup(value.close)
        return value

    def test_midpoint_clock_offset_uses_both_server_timestamps(self):
        offset, error, delay = clock_sample(10000, 2002, 2004, 10008)
        self.assertEqual(offset, 8001)
        self.assertEqual(delay, 6)
        self.assertEqual(error, 4)
        with self.assertRaises(ValueError): clock_sample(10, 5, 4, 20)
        with self.assertRaises(ValueError): clock_sample(10, 4, 5, 500)

    def test_slot_matching_and_duration_normalization(self):
        slots = common_slots([dict(durations_ms=[1000, 800], frames=[10, 8]),
                              dict(durations_ms=[1200, 700], frames=[12, 7])])
        self.assertEqual(slots, (1200, 800))
        with self.assertRaises(ValueError):
            common_slots([dict(durations_ms=[10], frames=[1]), dict(durations_ms=[10, 10], frames=[1, 1])])
        with self.assertRaises(ValueError): common_slots([dict(durations_ms=[0], frames=[1])])

    def test_pair_prepares_before_committing_identical_future_schedule(self):
        network = Network(); coordinator = self.coordinator(network)
        health = coordinator.tick("joy")
        schedule = coordinator.schedule
        self.assertEqual(schedule.slots, (2400, 900))
        self.assertGreater(schedule.epoch, network.time)
        self.assertTrue(all(state["scheduled"] for state in health.values()))
        prepared = [i for i, e in enumerate(network.events) if e[1] == "/api/prepare"]
        committed = [i for i, e in enumerate(network.events) if e[1] == "/api/commit"]
        self.assertLess(max(prepared), min(committed))
        for eye in network.eyes.values():
            self.assertEqual(eye["active"]["epoch"], schedule.epoch)
            self.assertEqual(eye["active"]["slots"], schedule.slots)

    def test_ordinary_heartbeats_keep_start_and_do_not_recommit(self):
        network = Network(); coordinator = self.coordinator(network)
        coordinator.tick("calm"); schedule = coordinator.schedule
        for _ in range(50):
            network.time += 1000
            coordinator.tick("calm")
        self.assertIs(coordinator.schedule, schedule)
        for eye in network.eyes.values():
            self.assertEqual(eye["commits"], 1)
            self.assertEqual(eye["active"]["epoch"], schedule.epoch)
            self.assertEqual(eye["heartbeats"], 50)

    def test_prepare_failure_never_starts_only_one_new_eye(self):
        network = Network(); network.eyes["http://right"]["fail_prepare"] = True
        coordinator = self.coordinator(network)
        coordinator.tick("joy")
        self.assertIsNone(coordinator.schedule)
        self.assertTrue(all(eye["commits"] == 0 for eye in network.eyes.values()))
        network.eyes["http://right"]["fail_prepare"] = False
        coordinator.tick("joy")
        self.assertEqual(coordinator.schedule.generation, 1)

    def test_mismatched_assets_do_not_replace_previous_schedule(self):
        network = Network(); coordinator = self.coordinator(network)
        coordinator.tick("calm"); old = coordinator.schedule
        network.eyes["http://right"]["durations"] = [1000]
        network.eyes["http://right"]["frames"] = [10]
        with self.assertRaises(ValueError): coordinator.tick("joy")
        self.assertIs(coordinator.schedule, old)
        self.assertTrue(all(eye["commits"] == 1 for eye in network.eyes.values()))
        self.assertTrue(all(eye["heartbeats"] == 1 for eye in network.eyes.values()))

    def test_rebooted_eye_joins_next_boundary_other_eye_does_not_restart(self):
        network = Network(); coordinator = self.coordinator(network)
        coordinator.tick("calm"); original = coordinator.schedule
        network.time += 10000
        right = network.eyes["http://right"]
        right["boot"] += 1; right["active"] = None; right["session"] = None
        coordinator.tick("calm")
        self.assertEqual(network.eyes["http://left"]["commits"], 1)
        self.assertEqual(right["commits"], 2)
        self.assertEqual(right["active"]["epoch"], original.epoch)
        self.assertEqual((right["active"]["activate"] - original.epoch) % original.period, 0)
        self.assertGreater(right["active"]["activate"], network.time)

    def test_lost_commit_ack_is_recovered_by_heartbeat_without_restart(self):
        network = Network(); coordinator = self.coordinator(network)
        network.eyes["http://right"]["lose_ack"] = True
        coordinator.tick("joy"); coordinator.tick("joy")
        self.assertTrue(all(eye["commits"] == 1 for eye in network.eyes.values()))

    def test_lost_commit_is_retried_at_same_epoch_and_next_boundary(self):
        network = Network(); coordinator = self.coordinator(network)
        network.eyes["http://right"]["fail_commit"] = True
        coordinator.tick("joy"); original = coordinator.schedule
        network.time += 2000; health = coordinator.tick("joy")
        self.assertTrue(all(state["online"] for state in health.values()))
        self.assertTrue(all(eye["commits"] == 1 for eye in network.eyes.values()))
        self.assertEqual(network.eyes["http://right"]["active"]["epoch"], original.epoch)

    def test_obsolete_scene_is_not_committed_after_slow_preparation(self):
        network = Network(); coordinator = self.coordinator(network)
        self.assertEqual(coordinator.tick("joy", still_current=lambda: False), {})
        self.assertIsNone(coordinator.schedule)
        self.assertTrue(all(eye["commits"] == 0 for eye in network.eyes.values()))

    def test_new_host_session_recalibrates_both_eyes(self):
        network = Network(); first = self.coordinator(network)
        first.tick("joy")
        second = self.coordinator(network, "newhost")
        second.tick("joy")
        self.assertEqual(second.schedule.id, "newhost-1")
        self.assertTrue(all(eye["session"] == "newhost" for eye in network.eyes.values()))

    def test_next_boundary_handles_future_epoch_and_exact_boundary(self):
        self.assertEqual(next_boundary(1000, 3000, 500), 1000)
        self.assertEqual(next_boundary(1000, 3000, 4000), 4000)
        self.assertEqual(next_boundary(1000, 3000, 4001), 7000)

    def test_real_http_protocol_version_and_form_encoding(self):
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                data = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
                self.server.received = self.path, data
                body = json.dumps(dict(ok=True, protocol=2, scheduled=True)).encode()
                self.send_response(200); self.send_header("Content-Length", str(len(body)))
                self.end_headers(); self.wfile.write(body)
            def log_message(self, *_): pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            result = rpc(f"http://127.0.0.1:{server.server_port}", "/api/commit",
                         dict(id="test-1", start_at_ms=5000, activate_at_ms=5000, slots_ms="1000,2000"))
            self.assertTrue(result["scheduled"])
            self.assertEqual(server.received[1]["slots_ms"], ["1000,2000"])
        finally:
            server.shutdown(); server.server_close(); thread.join()


if __name__ == "__main__": unittest.main()
