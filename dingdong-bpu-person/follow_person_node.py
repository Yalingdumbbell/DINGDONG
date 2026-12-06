"""Subscribe to BPU body targets and send low-speed acknowledged H60 controls."""
import argparse
from pathlib import Path
from shutil import copyfile
import time

from person_tools import body_boxes, TOPIC, source_age
from person_follow import Config, PersonFollower, H60Control, ControlFeedback


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="/dev/ttyACM0")
    default_config = Path(__file__).with_name("person_follow_config.json")
    parser.add_argument("--config", type=Path, default=default_config)
    parser.add_argument("--image-width", type=int, default=640)
    parser.add_argument("--image-height", type=int, default=480)
    parser.add_argument("--target-id", type=int)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.config == default_config and not args.config.exists():
        copyfile(Path(__file__).with_name("person_follow_config.example.json"), args.config)
    policy = PersonFollower(Config.load(args.config), args.image_width, args.image_height, args.target_id)
    import rclpy
    from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
    from ai_msgs.msg import PerceptionTargets
    rclpy.init()
    node = rclpy.create_node("dingdong_person_follow")
    control = None
    last_log = time.monotonic() - 1
    last_pose = None
    feedback = ControlFeedback()
    qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT, history=HistoryPolicy.KEEP_LAST)

    def observe(message):
        stamp = message.header.stamp
        age = source_age(message, node.get_clock().now().nanoseconds)
        key = (int(stamp.sec), int(stamp.nanosec), str(message.header.frame_id))
        policy.observe(body_boxes(message), time.monotonic(), key, age)

    def tick():
        nonlocal last_log, last_pose
        now = time.monotonic()
        pose = policy.command(now)
        if control is not None:
            feedback.record(pose, control.tick(pose), now)
        if now - last_log >= 1 or (last_pose is not None and (last_pose.left or last_pose.right) and not (pose.left or pose.right)):
            print(("模拟跟随：" if args.dry_run else "人体跟随：") + policy.status + feedback.describe(now), flush=True)
            last_log = now
        last_pose = pose

    try:
        node.create_subscription(PerceptionTargets, TOPIC, observe, qos)
        if not args.dry_run:
            from h60_link.transport import SerialLink
            control = H60Control(SerialLink(args.port))
            control.start()
            print("H60 已申请控制。唯一人体连续确认后低速跟随，Ctrl+C 停车。", flush=True)
        else:
            print("模拟模式：不打开 H60 串口，只输出计划轮速。", flush=True)
        node.create_timer(0.05, tick)
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if control is not None:
            control.close()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
