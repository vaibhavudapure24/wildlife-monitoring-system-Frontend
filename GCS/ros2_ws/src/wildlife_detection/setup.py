from setuptools import find_packages, setup

package_name = "wildlife_detection"

setup(
    name=package_name,
    version="1.0.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{package_name}"]),
        (f"share/{package_name}", ["package.xml", "README.md"]),
        (f"share/{package_name}/config", ["config/wildlife.yaml"]),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="Vaibhav",
    maintainer_email="vaibhav@example.com",
    description="ROS 2 wildlife YOLO bridge (no duplicate model)",
    license="MIT",
    entry_points={
        "console_scripts": [
            "wildlife_detector_node = wildlife_detection.wildlife_node:main",
        ],
    },
)
