from setuptools import find_packages, setup

package_name = "drone_navigation"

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
    description="GeographicLib coordinate converter and TF2 broadcaster",
    license="MIT",
    entry_points={
        "console_scripts": [
            "navigation_node = drone_navigation.nav_node:main",
        ],
    },
)
