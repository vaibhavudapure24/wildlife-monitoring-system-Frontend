#include <chrono>
#include <filesystem>
#include <memory>
#include <mutex>
#include <string>

#include <cv_bridge/cv_bridge.hpp>
#include <image_transport/image_transport.hpp>
#include <opencv2/opencv.hpp>
#include <rclcpp/rclcpp.hpp>
#include <sensor_msgs/msg/image.hpp>
#include <std_srvs/srv/trigger.hpp>

using namespace std::chrono_literals;

class DroneCameraNode : public rclcpp::Node {
public:
  DroneCameraNode() : Node("drone_camera_node") {
    this->declare_parameter<std::string>("source_type", "simulation");
    this->declare_parameter<std::string>("source_uri", "0");
    this->declare_parameter<double>("fps", 15.0);
    this->declare_parameter<int>("width", 640);
    this->declare_parameter<int>("height", 480);
    this->declare_parameter<std::string>("snapshot_dir", "/tmp/gcs_snapshots");

    source_type_ = this->get_parameter("source_type").as_string();
    source_uri_ = this->get_parameter("source_uri").as_string();
    double fps = std::max(1.0, this->get_parameter("fps").as_double());
    width_ = this->get_parameter("width").as_int();
    height_ = this->get_parameter("height").as_int();
    snapshot_dir_ = this->get_parameter("snapshot_dir").as_string();
    std::filesystem::create_directories(snapshot_dir_);

    open_capture();

    snapshot_srv_ = this->create_service<std_srvs::srv::Trigger>(
      "/camera/capture_snapshot",
      std::bind(&DroneCameraNode::handle_snapshot, this, std::placeholders::_1, std::placeholders::_2));

    auto period = std::chrono::duration<double>(1.0 / fps);
    timer_ = this->create_wall_timer(
      std::chrono::duration_cast<std::chrono::milliseconds>(period),
      std::bind(&DroneCameraNode::tick, this));
  }

  void init_transport() {
    it_ = std::make_shared<image_transport::ImageTransport>(shared_from_this());
    pub_ = it_->advertise("/camera/image_raw", 1);
  }

private:
  void open_capture() {
    if (source_type_ == "simulation") {
      RCLCPP_INFO(this->get_logger(), "Camera running in SIMULATION test-pattern mode.");
      return;
    }
    if (source_type_ == "usb") {
      int idx = 0;
      try { idx = std::stoi(source_uri_); } catch (...) { idx = 0; }
      cap_.open(idx, cv::CAP_V4L2);
    } else if (source_type_ == "csi") {
      std::string pipe =
        "nvarguscamerasrc ! video/x-raw(memory:NVMM),width=" + std::to_string(width_) +
        ",height=" + std::to_string(height_) + ",framerate=30/1 ! nvvidconv ! video/x-raw,format=BGRx ! videoconvert ! appsink";
      cap_.open(pipe, cv::CAP_GSTREAMER);
    } else {
      cap_.open(source_uri_, cv::CAP_FFMPEG);
    }
    if (cap_.isOpened()) {
      cap_.set(cv::CAP_PROP_FRAME_WIDTH, width_);
      cap_.set(cv::CAP_PROP_FRAME_HEIGHT, height_);
      RCLCPP_INFO(this->get_logger(), "Opened camera source (%s: %s)", source_type_.c_str(), source_uri_.c_str());
    } else {
      RCLCPP_WARN(this->get_logger(), "Camera source unavailable (%s); falling back cleanly.", source_uri_.c_str());
    }
  }

  void tick() {
    if (!it_) return;
    cv::Mat frame;
    if (cap_.isOpened() && cap_.read(frame) && !frame.empty()) {
      // Captured live frame
    } else if (source_type_ == "simulation") {
      frame = cv::Mat(height_, width_, CV_8UC3, cv::Scalar(18, 30, 26));
      cv::putText(frame, "ROS2 UAV CAMERA (SIMULATION)", cv::Point(28, 52), cv::FONT_HERSHEY_SIMPLEX, 0.75, cv::Scalar(110, 240, 180), 2);
      int cx = (width_ / 2) + static_cast<int>(120 * std::sin(tick_count_ * 0.08));
      cv::circle(frame, cv::Point(cx, height_ / 2), 26, cv::Scalar(60, 180, 250), 2);
    } else {
      return;
    }
    ++tick_count_;
    {
      std::lock_guard<std::mutex> lock(frame_mtx_);
      last_frame_ = frame.clone();
    }
    auto msg = cv_bridge::CvImage(std_msgs::msg::Header(), "bgr8", frame).toImageMsg();
    msg->header.stamp = this->now();
    msg->header.frame_id = "camera_optical_frame";
    pub_.publish(msg);
  }

  void handle_snapshot(
    const std::shared_ptr<std_srvs::srv::Trigger::Request>,
    std::shared_ptr<std_srvs::srv::Trigger::Response> res) {
    std::lock_guard<std::mutex> lock(frame_mtx_);
    if (last_frame_.empty()) {
      res->success = false;
      res->message = "No active frame available for snapshot.";
      return;
    }
    auto path = snapshot_dir_ + "/snap_" + std::to_string(std::chrono::system_clock::now().time_since_epoch().count()) + ".jpg";
    cv::imwrite(path, last_frame_);
    res->success = true;
    res->message = path;
  }

  std::string source_type_;
  std::string source_uri_;
  std::string snapshot_dir_;
  int width_{640};
  int height_{480};
  long tick_count_{0};
  cv::VideoCapture cap_;
  cv::Mat last_frame_;
  std::mutex frame_mtx_;
  std::shared_ptr<image_transport::ImageTransport> it_;
  image_transport::Publisher pub_;
  rclcpp::TimerBase::SharedPtr timer_;
  rclcpp::Service<std_srvs::srv::Trigger>::SharedPtr snapshot_srv_;
};

int main(int argc, char **argv) {
  rclcpp::init(argc, argv);
  auto node = std::make_shared<DroneCameraNode>();
  node->init_transport();
  rclcpp::spin(node);
  rclcpp::shutdown();
  return 0;
}
