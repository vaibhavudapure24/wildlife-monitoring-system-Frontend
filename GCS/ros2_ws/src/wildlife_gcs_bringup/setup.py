from setuptools import find_packages, setup

package_name = "wildlife_gcs_bringup"

setup(
    name=package_name,
    version="1.0.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{package_name}"]),
        (f"share/{package_name}", ["package.xml", "README.md"]),
        (f"share/{package_name}/launch", ["launch/gcs_sim.launch.py", "launch/gcs_hardware.launch.py"]),
        (f"share/{package_name}/config", ["config/gcs_params.yaml"]),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="Vaibhav",
    maintainer_email="vaibhav@example.com",
    description="Master launch package for ROS 2 Wildlife UAV GCS",
    license="MIT",
)
