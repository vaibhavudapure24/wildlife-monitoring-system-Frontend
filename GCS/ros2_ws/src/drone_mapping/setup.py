from setuptools import find_packages, setup

package_name = "drone_mapping"

setup(
    name=package_name,
    version="1.0.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{package_name}"]),
        (f"share/{package_name}", ["package.xml", "README.md"]),
        (f"share/{package_name}/urdf", ["urdf/wildlife_uav.urdf"]),
        (f"share/{package_name}/rviz", ["rviz/drone_gcs.rviz"]),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="Vaibhav",
    maintainer_email="vaibhav@example.com",
    description="UAV visualization, URDF, and RViz2 config",
    license="MIT",
    entry_points={
        "console_scripts": [
            "mapping_node = drone_mapping.mapping_node:main",
        ],
    },
)
