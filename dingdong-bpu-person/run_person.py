"""Supervise BPU detection and read-only monitoring in one terminal."""
import argparse
import os
from pathlib import Path
import signal
import subprocess
import sys
import time


def stop_processes(processes):
    # Each child owns a new session. Signal its whole group, including the
    # ROS camera/decoder/detector children, even if its leader already exited.
    for sig, timeout in ((signal.SIGINT, 5), (signal.SIGTERM, 2), (signal.SIGKILL, 1)):
        for process in processes:
            try:
                os.killpg(process.pid, sig)
            except ProcessLookupError:
                pass
        deadline = time.monotonic() + timeout
        for process in processes:
            try:
                process.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                pass
        # After graceful SIGINT, use SIGTERM once as well, to clean up a group
        # whose leader has exited but left descendants behind.
        if sig != signal.SIGINT and all(process.poll() is not None for process in processes):
            break


def run(folder, arguments, *, follow=False, dry_run=False, port="/dev/ttyACM0", config=None,
        target_id=None, factory=subprocess.Popen, pause=time.sleep):
    processes = []
    try:
        print("同时启动 BPU 检测和结果监视，按一次 Ctrl+C 一起停止。", flush=True)
        print("启动初期可能短暂显示 0 帧，若持续为 0，请查看同一终端上方的启动报错。", flush=True)
        detector = factory(["bash", str(folder / "start_person.sh"), *arguments],
                           cwd=str(folder), start_new_session=True)
        processes.append(detector)
        monitor = factory(["bash", str(folder / "monitor.sh")], cwd=str(folder), start_new_session=True)
        processes.append(monitor)
        children = [("BPU 检测", detector), ("结果监视", monitor)]
        if follow:
            print("模拟人体跟随，不连接 H60。" if dry_run else "实车人体跟随模式：将申请 H60 控制，稳定锁定后会驱动车轮。", flush=True)
            dimensions = {"width": "640", "height": "480"}
            for argument in arguments:
                name, separator, value = argument.partition(":=")
                if separator and name in dimensions:
                    dimensions[name] = value
            command = ["bash", str(folder / "follow_person.sh"), "--port", port,
                       "--image-width", dimensions["width"], "--image-height", dimensions["height"]]
            if config:
                command += ["--config", str(config)]
            if target_id is not None:
                command += ["--target-id", str(target_id)]
            if dry_run:
                command.append("--dry-run")
            follower = factory(command, cwd=str(folder), start_new_session=True)
            processes.append(follower)
            children.append(("人体跟随", follower))
        while True:
            for label, process in children:
                code = process.poll()
                if code is not None:
                    print(f"{label}已退出，返回码 {code}，正在停止配套程序。", flush=True)
                    return code if code > 0 else 1
            pause(0.2)
    except KeyboardInterrupt:
        print("正在停止所有检测、监视及跟随程序。", flush=True)
        return 130
    finally:
        stop_processes(processes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--follow", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--port", default="/dev/ttyACM0")
    parser.add_argument("--follow-config", type=Path)
    parser.add_argument("--target-id", type=int)
    args, launch_arguments = parser.parse_known_args()
    def interrupted(_signum, _frame):
        raise KeyboardInterrupt
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, interrupted)
    try:
        return run(Path(__file__).resolve().parent, launch_arguments,
                   follow=args.follow or args.dry_run, dry_run=args.dry_run, port=args.port,
                   config=args.follow_config, target_id=args.target_id)
    except OSError as exc:
        print("启动失败：" + str(exc), file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
