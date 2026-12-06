"""Read-only ROS monitor: actual arrival rates and current body track IDs."""
import argparse
import time

from person_tools import Metrics, TOPIC, source_age


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=0, help="0 means run until Ctrl+C")
    args = parser.parse_args()
    import rclpy
    from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
    from ai_msgs.msg import PerceptionTargets
    from sensor_msgs.msg import CompressedImage
    rclpy.init()
    node = rclpy.create_node("dingdong_person_monitor")
    qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT,
                     history=HistoryPolicy.KEEP_LAST)
    started = last_report = time.monotonic()
    metrics = Metrics(started)
    node.create_subscription(CompressedImage, "/image",
                             lambda message: metrics.image(source_age(message, node.get_clock().now().nanoseconds)), qos)
    node.create_subscription(PerceptionTargets, TOPIC,
                             lambda message: metrics.detection(message, time.monotonic(),
                                 source_age(message, node.get_clock().now().nanoseconds)), qos)
    print("开始读取 BPU 人体跟踪结果。此程序不发布运动指令。", flush=True)
    try:
        while rclpy.ok():
            rclpy.spin_once(node, timeout_sec=0.05)
            now = time.monotonic()
            if now - last_report >= 1:
                print(metrics.report(now), flush=True)
                last_report = now
            if args.seconds > 0 and now - started >= args.seconds:
                break
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
