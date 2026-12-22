from setuptools import find_packages, setup

package_name = "drone_control"

setup(
    name=package_name,
    version="1.0.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{package_name}"]),
        (f"share/{package_name}", ["package.xml", "README.md"]),
        (f"share/{package_name}/config", ["config/control.yaml"]),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="Vaibhav",
    maintainer_email="vaibhav@example.com",
    description="Safety-interlocked ROS 2 MAVROS flight command controller",
    license="MIT",
    entry_points={
        "console_scripts": [
            "control_node = drone_control.control_node:main",
        ],
    },
)
