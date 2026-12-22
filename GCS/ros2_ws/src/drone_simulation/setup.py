from setuptools import find_packages, setup

package_name = "drone_simulation"

setup(
    name=package_name,
    version="1.0.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{package_name}"]),
        (f"share/{package_name}", ["package.xml", "README.md"]),
        (f"share/{package_name}/worlds", ["worlds/wildlife_reserve.sdf"]),
        (f"share/{package_name}/launch", ["launch/gazebo_sim.launch.py"]),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="Vaibhav",
    maintainer_email="vaibhav@example.com",
    description="Gazebo Harmonic simulation world and UAV SITL launch",
    license="MIT",
)
