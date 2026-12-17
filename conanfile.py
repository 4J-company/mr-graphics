from conan import ConanFile
from conan.tools.cmake import CMakeToolchain, CMake, cmake_layout, CMakeDeps
from conan.tools.build import check_min_cppstd

class MrGraphicsRecipe(ConanFile):
    name = "mr-graphics"
    version = "1.0.0"
    package_type = "library"

    license = "MIT"
    author = "Michael Tsukanov mt6@4j-company.ru"
    url = "https://github.com/4j-company/mr-graphics"
    description = "Render hardware interface for quick prototyping"
    topics = ("3D", "Computer Graphics", "RHI")

    settings = "os", "compiler", "build_type", "arch"

    options = {"shared": [True, False]}
    default_options = {"shared": False}

    exports_sources = "CMakeLists.txt", "src/*", "cmake/*", "include/*", "examples/*", "editor/*"

    def requirements(self):
        self.requires("fmt/10.2.1")
        self.requires("spdlog/1.14.1", override=True)
        self.requires("libdwarf/0.9.1", override=True)
        self.requires("zstd/1.5.7", override=True)

        self.requires("boost/1.88.0")

        self.requires("glfw/3.4")

        # ImGui FreeType font rasterizer (mr-editor IBM Plex).
        self.requires("freetype/2.13.3")

        self.requires("mr-math/1.1.7")
        self.requires("mr-utils/1.1.2")
        self.requires("mr-importer/3.4.0")

        self.requires("stb/cci.20240531")

        self.requires("onetbb/2022.2.0")

        self.requires("tracy/0.13.1")

    def build_requirements(self):
        self.tool_requires("cmake/[>3.26]")
        self.tool_requires("ninja/[~1.12]")

        if self.settings.os == "Linux":
            self.tool_requires("mold/[>=2.40]")

        self.test_requires("gtest/1.14.0")

    def validate(self):
        check_min_cppstd(self, "23")

    def configure(self):
        if self.settings.os == "Linux":
            self.conf_info.append("tools.build:exelinkflags", "-fuse-ld=mold")
            self.conf_info.append("tools.build:sharedlinkflags", "-fuse-ld=mold")

        # mr-editor only needs FreeType for TTF atlas builds — skip unused codecs.
        self.options["freetype"].with_png = False
        self.options["freetype"].with_bzip2 = False
        self.options["freetype"].with_brotli = False

    def layout(self):
        cmake_layout(self)

    def generate(self):
        tc = CMakeToolchain(self)
        tc.generator = "Ninja"
        tc.generate()

        deps = CMakeDeps(self)
        deps.generate()
        tc = CMakeToolchain(self)
        tc.generator = "Ninja"
        tc.generate()

    def build(self):
        cmake = CMake(self)
        cmake.configure()
        cmake.build()

    def package(self):
        cmake = CMake(self)
        cmake.install()
