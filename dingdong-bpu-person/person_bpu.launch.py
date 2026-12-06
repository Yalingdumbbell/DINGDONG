"""USB MJPEG -> hardware decode -> official BPU detector/MOT, without web UI."""
import os
import sys
from pathlib import Path

from ament_index_python.packages import get_package_prefix, get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

sys.path.insert(0, str(Path(__file__).resolve().parent))
from person_tools import find_model, TOPIC


def generate_launch_description():
    override = os.environ.get("DINGDONG_BPU_MODEL")
    model = Path(override).expanduser().resolve() if override else find_model(
        get_package_prefix("mono2d_body_detection"), get_package_share_directory("mono2d_body_detection"))
    usb = IncludeLaunchDescription(PythonLaunchDescriptionSource(os.path.join(
        get_package_share_directory("hobot_usb_cam"), "launch/hobot_usb_cam.launch.py")),
        launch_arguments={
            "usb_video_device": LaunchConfiguration("camera"),
            "usb_image_width": LaunchConfiguration("width"),
            "usb_image_height": LaunchConfiguration("height"),
            "usb_framerate": LaunchConfiguration("fps"),
            "usb_pixel_format": "mjpeg", "usb_zero_copy": "False",
        }.items())
    decoder = IncludeLaunchDescription(PythonLaunchDescriptionSource(os.path.join(
        get_package_share_directory("hobot_codec"), "launch/hobot_codec_decode.launch.py")),
        launch_arguments={
            "codec_in_mode": "ros", "codec_in_format": "jpeg", "codec_sub_topic": "/image",
            "codec_out_mode": "shared_mem", "codec_out_format": "nv12", "codec_pub_topic": "/hbmem_img",
        }.items())
    detector = Node(package="mono2d_body_detection", executable="mono2d_body_detection",
                    name="dingdong_person_bpu", output="screen", cwd=str(model.parent.parent),
                    parameters=[{"model_file_name": LaunchConfiguration("model_file")},
                                {"model_type": 0}, {"track_mode": 1}, {"is_shared_mem_sub": 1},
                                {"ai_msg_pub_topic_name": TOPIC}],
                    arguments=["--ros-args", "--log-level", "warn"])
    return LaunchDescription([
        DeclareLaunchArgument("camera", default_value="/dev/video0"),
        DeclareLaunchArgument("width", default_value="640"),
        DeclareLaunchArgument("height", default_value="480"),
        DeclareLaunchArgument("fps", default_value="30"),
        DeclareLaunchArgument("model_file", default_value=str(model)),
        usb, decoder, detector,
    ])
