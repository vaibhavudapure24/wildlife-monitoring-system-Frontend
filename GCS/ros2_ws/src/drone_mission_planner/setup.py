from setuptools import find_packages, setup

package_name = "drone_mission_planner"

setup(
    name=package_name,
    version="1.0.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{package_name}"]),
        (f"share/{package_name}", ["package.xml", "README.md"]),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="Vaibhav",
    maintainer_email="vaibhav@example.com",
    description="ROS 2 autonomous UAV mission planner",
    license="MIT",
    entry_points={
        "console_scripts": [
            "mission_planner_node = drone_mission_planner.planner_node:main",
        ],
    },
)
