from setuptools import find_packages, setup

package_name = "battery_monitor"

setup(
    name=package_name,
    version="1.0.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{package_name}"]),
        (f"share/{package_name}", ["package.xml", "README.md"]),
        (f"share/{package_name}/config", ["config/bms_4s2p.yaml"]),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="Vaibhav",
    maintainer_email="vaibhav@example.com",
    description="4S2P Li-ion BMS ROS 2 package",
    license="MIT",
    entry_points={
        "console_scripts": [
            "battery_monitor_node = battery_monitor.battery_node:main",
        ],
    },
)
