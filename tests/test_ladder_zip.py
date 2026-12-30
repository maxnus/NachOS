"""The ladder zip: what it leaves out for the ladder's image, what it warns of, and what it holds, with no network and
no uv: the requirements are written as `uv export` writes them."""

import json
import sys
import zipfile
from pathlib import Path

import pytest
from packaging.markers import default_environment

from sc2nachos.aiarena import LadderImage, LadderZip, LadderZipError, VersionDifference, build_ladder_zip
from sc2nachos.aiarena.__main__ import main
from sc2nachos.aiarena._github_actions import github_annotation
from sc2nachos.aiarena._zip._ladder_zip_builder import LadderZipBuilder
from sc2nachos.aiarena._zip._locked_requirements import LockedRequirement, LockedRequirements
from sc2nachos.run._zipped_bot import ZippedBot

PROJECT = Path("/home/bot/my_bot")

MY_BOT = ZippedBot("MyBot", "1.0.0", ("my_bot",))

# What `uv export --no-editable --no-emit-project --no-header --no-annotate` writes, shortened to a hash a requirement.
EXPORT = """\
colorama==0.4.6 ; sys_platform == 'win32' \\
    --hash=sha256:08695f5cb7ed6e0531a20572697297273c47b8cae5a63ffc6d6ed5c201be6e44
loguru==0.7.3 \\
    --hash=sha256:19480589e77d47b8d85b2c827ad95d49bf31b0dcde16593892eb51dd18706eb6
numpy==2.5.2 \\
    --hash=sha256:0090ccdd57ec2703e9b49d0bf554767370581c1dd0a6b2bb2b2d9def317d042a \\
    --hash=sha256:078f9b027b478c9379b9677babbf0f8b8f1ecfada27636d7b9a93990c638739f
protobuf==7.36.0 \\
    --hash=sha256:4f1d9991f5acc0ca119f9d443620b77f9d6b33703e51011c16baf57afb285fc6
Semita==0.2.1 \\
    --hash=sha256:31a33c10c8e1e10422bfd431aeb5d351c7cf7fa671e3c4df004162264b28220c
tzdata==2026.1 ; sys_platform == 'win32' \\
    --hash=sha256:0a4035ae1129ff8777f08bfbd44f1e5d8e9c049ce0c2dd78fc0d92c13e7251c0
websocket_client==1.9.2 \\
    --hash=sha256:0aadf13b60048d501e05fa699efaf7734e2494f3498a4c2a5521d822640324f3
../NachOS
my-helpers @ git+https://github.com/example/my-helpers@0123abcd
"""


def made_up_image() -> LadderImage:
    """An image of Python 3.12 that carries loguru, numpy, protobuf and tzdata."""
    packages = {"loguru": "0.7.3", "numpy": "2.4.4", "protobuf": "7.36.0", "tzdata": "2025.3"}
    return LadderImage(
        "example/bot-base:v1", "example/bot-base@sha256:00ff", "3.12.13", "x86_64-manylinux_2_36", packages
    )


def requirements_on_linux() -> LockedRequirements:
    return LockedRequirements.from_export(EXPORT, project=PROJECT).installed_on(made_up_image())


def names_of(requirements: LockedRequirements) -> list[str | None]:
    return [requirement.name for requirement in requirements.requirements]


def builder_with_installed(
    tmp_path: Path, installed: list[str], run_script: Path, included: list[Path]
) -> LadderZipBuilder:
    """A builder whose zip folder holds the `installed` files, each holding its own path."""
    builder = LadderZipBuilder(tmp_path, made_up_image(), tmp_path / "work", run_script, tuple(included))
    for file in installed:
        (builder.zip_folder / file).parent.mkdir(parents=True, exist_ok=True)
        (builder.zip_folder / file).write_text(file, encoding="utf-8")
    return builder


class TestTheShippedImage:
    def test_it_runs_python_3_12_on_bookworm(self) -> None:
        image = LadderImage.shipped()
        assert image.python_version.startswith("3.12.")
        assert image.python_platform == "x86_64-manylinux_2_36"

    def test_it_carries_what_nachos_needs_but_semita_and_websocket_client(self) -> None:
        """The zip of a NachOS bot has to hold these two, and may leave out the rest of what NachOS needs."""
        image = LadderImage.shipped()
        for carried in ("numpy", "scipy", "loguru", "pys2clientprotocol", "protobuf"):
            assert image.carries(carried)
        assert not image.carries("semita")
        assert not image.carries("websocket-client")

    def test_its_markers_read_nothing_of_the_machine_building_the_zip(self) -> None:
        assert sorted(LadderImage.shipped().marker_environment) == sorted(default_environment())
        assert LadderImage.shipped().marker_environment["platform_machine"] == "x86_64"

    def test_every_package_it_carries_has_a_version(self) -> None:
        assert all(isinstance(version, str) for version in LadderImage.shipped().packages.values())

    def test_it_was_read_in_the_image_whose_name_it_has(self) -> None:
        image = LadderImage.shipped()
        assert image.source.startswith(f"{image.name.split(':')[0]}@sha256:")


class TestReadingTheExport:
    def test_a_requirement_is_one_line_with_its_marker_and_hashes(self) -> None:
        requirements = LockedRequirements.from_export(EXPORT, project=PROJECT).requirements
        assert requirements[0] == LockedRequirement(
            "colorama==0.4.6 ; sys_platform == 'win32' "
            "--hash=sha256:08695f5cb7ed6e0531a20572697297273c47b8cae5a63ffc6d6ed5c201be6e44",
            "colorama",
            "0.4.6",
            "sys_platform == 'win32'",
        )
        assert requirements[2].text.count("--hash=") == 2
        assert requirements[2].marker is None

    def test_a_name_is_normalized(self) -> None:
        names = names_of(LockedRequirements.from_export(EXPORT, project=PROJECT))
        assert "semita" in names
        assert "websocket-client" in names

    def test_a_local_path_is_absolute_and_names_nothing(self) -> None:
        local = LockedRequirements.from_export(EXPORT, project=PROJECT).requirements[-2]
        assert local == LockedRequirement(str(Path("/home/bot/NachOS").resolve()), None, None, None)

    def test_a_local_path_keeps_its_marker_apart(self) -> None:
        export = "../NachOS ; sys_platform == 'linux'\nfile:///home/bot/My%20NachOS ; sys_platform == 'win32'\n"
        relative, absolute = LockedRequirements.from_export(export, project=PROJECT).requirements
        assert relative == LockedRequirement(
            str(Path("/home/bot/NachOS").resolve()), None, None, "sys_platform == 'linux'"
        )
        assert absolute.text == str(Path("/home/bot/My NachOS").resolve())
        assert absolute.marker == "sys_platform == 'win32'"

    def test_an_absolute_local_path_is_read_from_its_file_url(self) -> None:
        """`uv export` writes a source given as an absolute path so."""
        (local,) = LockedRequirements.from_export("file:///home/bot/My%20NachOS\n", project=PROJECT).requirements
        assert local == LockedRequirement(str(Path("/home/bot/My NachOS").resolve()), None, None, None)

    def test_a_url_names_its_distribution_and_pins_no_version(self) -> None:
        url = LockedRequirements.from_export(EXPORT, project=PROJECT).requirements[-1]
        assert (url.name, url.version) == ("my-helpers", None)

    def test_an_option_is_refused(self) -> None:
        with pytest.raises(LadderZipError, match="--index-url"):
            LockedRequirements.from_export("--index-url https://example.test/simple\nnumpy==2.5.2\n", project=PROJECT)


class TestWhatTheZipLeavesOut:
    def test_what_the_image_installs_is_kept(self) -> None:
        """colorama and tzdata are for Windows alone."""
        assert names_of(requirements_on_linux()) == [
            "loguru",
            "numpy",
            "protobuf",
            "semita",
            "websocket-client",
            None,
            "my-helpers",
        ]

    def test_what_the_image_carries_is_left_out(self) -> None:
        requirements = requirements_on_linux()
        assert names_of(requirements.carried_by(made_up_image())) == ["loguru", "numpy", "protobuf"]
        assert names_of(requirements.not_carried_by(made_up_image())) == [
            "semita",
            "websocket-client",
            None,
            "my-helpers",
        ]

    def test_a_marker_is_read_for_the_image_python_and_platform(self) -> None:
        export = (
            "numpy==2.2.6 ; python_full_version < '3.11'\n"
            "numpy==2.4.4 ; python_full_version >= '3.11'\n"
            "../windows_helpers ; sys_platform == 'win32'\n"
            "uvloop @ git+https://github.com/example/uvloop ; platform_machine == 'x86_64'\n"
        )
        requirements = LockedRequirements.from_export(export, project=PROJECT).installed_on(made_up_image())
        assert [(requirement.name, requirement.version) for requirement in requirements.requirements] == [
            ("numpy", "2.4.4"),
            ("uvloop", None),
        ]

    def test_a_url_is_kept_though_the_image_carries_its_distribution(self) -> None:
        """A URL may be a fork, which the ladder imports only from the zip."""
        export = "numpy @ git+https://github.com/example/numpy@fix\n"
        requirements = LockedRequirements.from_export(export, project=PROJECT)
        assert names_of(requirements.not_carried_by(made_up_image())) == ["numpy"]
        assert requirements.version_differences_from(made_up_image()) == ()

    def test_a_version_the_image_differs_in_is_told(self) -> None:
        """loguru's and protobuf's versions on the image are the bot's; tzdata, though the image carries it at another
        version, is not installed on Linux."""
        assert requirements_on_linux().version_differences_from(made_up_image()) == (
            VersionDifference("numpy", ("2.5.2",), "2.4.4"),
        )

    def test_a_marker_reads_the_whole_python_version(self) -> None:
        export = "foo==1.0 ; python_full_version >= '3.12.4'\nbar==1.0 ; python_full_version >= '3.12.14'\n"
        requirements = LockedRequirements.from_export(export, project=PROJECT).installed_on(made_up_image())
        assert names_of(requirements) == ["foo"]

    def test_a_version_the_bot_locks_for_some_platform_is_no_difference(self) -> None:
        export = "numpy==2.2.6 ; python_full_version < '3.11'\nnumpy==2.4.4 ; python_full_version >= '3.11'\n"
        requirements = LockedRequirements.from_export(export, project=PROJECT)
        assert requirements.version_differences_from(made_up_image()) == ()

    def test_a_difference_says_which_version_the_ladder_imports(self) -> None:
        assert str(VersionDifference("numpy", ("2.5.2",), "2.4.4")) == (
            "numpy: the bot locks 2.5.2, and the ladder imports the image's 2.4.4"
        )


class TestWhatTheZipHolds:
    def test_the_game_script_is_its_run_py_beside_the_packages_and_what_was_included(self, tmp_path: Path) -> None:
        (tmp_path / "scripts").mkdir()
        (tmp_path / "scripts" / "play.py").write_text("play", encoding="utf-8")
        (tmp_path / "data" / "openings").mkdir(parents=True)
        (tmp_path / "data" / "openings" / "default.json").write_text("{}", encoding="utf-8")
        installed = ["my_bot/__init__.py", "my_bot-1.0.0.dist-info/METADATA", "semita/_search.abi3.so"]
        builder = builder_with_installed(tmp_path, installed, tmp_path / "scripts" / "play.py", [tmp_path / "data"])

        zip_path = tmp_path / "MyBot_1.0.0.zip"
        builder.write_zip(zip_path, MY_BOT)

        with zipfile.ZipFile(zip_path) as ladder_zip:
            assert sorted(ladder_zip.namelist()) == [
                "data/openings/default.json",
                "ladder_zip.json",
                "my_bot-1.0.0.dist-info/METADATA",
                "my_bot/__init__.py",
                "run.py",
                "semita/_search.abi3.so",
            ]
            assert ladder_zip.read("run.py") == b"play"
            assert json.loads(ladder_zip.read("ladder_zip.json")) == {
                "name": "MyBot",
                "version": "1.0.0",
                "packages": ["my_bot"],
            }

    def test_what_uv_leaves_beside_the_packages_stays_out(self, tmp_path: Path) -> None:
        (tmp_path / "run.py").write_text("run", encoding="utf-8")
        installed = ["bin/wsdump", ".lock", "my_bot/__pycache__/__init__.cpython-312.pyc", "my_bot/__init__.py"]
        builder = builder_with_installed(tmp_path, installed, tmp_path / "run.py", [])

        zip_path = tmp_path / "MyBot_1.0.0.zip"
        builder.write_zip(zip_path, MY_BOT)

        with zipfile.ZipFile(zip_path) as ladder_zip:
            assert sorted(ladder_zip.namelist()) == ["ladder_zip.json", "my_bot/__init__.py", "run.py"]

    def test_two_files_of_one_name_are_refused_and_nothing_written(self, tmp_path: Path) -> None:
        (tmp_path / "run.py").write_text("run", encoding="utf-8")
        builder = builder_with_installed(tmp_path, ["my_bot/__init__.py"], tmp_path / "run.py", [tmp_path / "run.py"])

        with pytest.raises(ValueError, match="would both be run.py in the zip"):
            builder.write_zip(tmp_path / "MyBot_1.0.0.zip", MY_BOT)
        assert not (tmp_path / "MyBot_1.0.0.zip").exists()

    def test_an_included_file_named_as_the_bot_s_record_is_refused(self, tmp_path: Path) -> None:
        (tmp_path / "run.py").write_text("run", encoding="utf-8")
        (tmp_path / "ladder_zip.json").write_text("{}", encoding="utf-8")
        included = [tmp_path / "ladder_zip.json"]
        builder = builder_with_installed(tmp_path, ["my_bot/__init__.py"], tmp_path / "run.py", included)

        with pytest.raises(ValueError, match="would both be ladder_zip.json in the zip"):
            builder.write_zip(tmp_path / "MyBot_1.0.0.zip", MY_BOT)


class TestTheZippedBot:
    def test_its_packages_are_the_wheel_s_top_level_names_but_its_metadata(self, tmp_path: Path) -> None:
        wheel = tmp_path / "my_bot-1.2.0-py3-none-any.whl"
        with zipfile.ZipFile(wheel, "w") as wheel_zip:
            for name in ("my_bot/__init__.py", "my_bot/army.py", "helpers.py", "my_bot-1.2.0.dist-info/RECORD"):
                wheel_zip.writestr(name, "")
            wheel_zip.writestr("my_bot-1.2.0.data/scripts/play", "")

        assert ZippedBot.from_wheel("MyBot", wheel) == ZippedBot("MyBot", "1.2.0", ("helpers", "my_bot"))

    def test_it_reads_back_as_it_was_written_and_as_it_was_logged(self) -> None:
        assert ZippedBot.from_json(MY_BOT.to_json()) == MY_BOT
        message = MY_BOT.log_message("0.13.0")
        assert message == 'Ladder zip: {"name": "MyBot", "version": "1.0.0", "packages": ["my_bot"]}, sc2nachos 0.13.0'
        assert ZippedBot.from_log_message(f"2026-12-31 05:12:03.114 | INFO     | x:y:1 - {message}") == MY_BOT
        assert ZippedBot.from_log_message("Ladder zip: {broken}, sc2nachos 0.13.0") is None
        assert ZippedBot.from_log_message("Expanding") is None

    @pytest.mark.parametrize("text", ["{}", "[]", "not json", '{"name": "MyBot", "version": "1.0.0", "packages": 3}'])
    def test_text_that_records_no_bot_is_refused(self, text: str) -> None:
        with pytest.raises(ValueError, match="records no bot"):
            ZippedBot.from_json(text)


class TestInstallingWhatIsBuiltHere:
    def test_a_url_and_a_local_path_are_installed_from_a_requirements_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """uv refuses a URL's hash as part of an argument, and takes it as an option of a line in a file."""
        url = "my-helpers @ https://example.test/my_helpers-1.0-py3-none-any.whl --hash=sha256:00ff"
        requirements = LockedRequirements.from_export(f"{url}\n../NachOS\n", project=tmp_path / "bot")
        (tmp_path / "run.py").write_text("run", encoding="utf-8")
        builder = LadderZipBuilder(tmp_path, made_up_image(), tmp_path, tmp_path / "run.py", ())
        commands: list[list[str]] = []

        def record_command(arguments: list[str], *, cwd: Path) -> str:
            commands.append(arguments)
            return ""

        monkeypatch.setattr(LadderZipBuilder, "_uv_output", staticmethod(record_command))

        builder.install_built_here(tmp_path / "my_bot-1.0.0-py3-none-any.whl", requirements)

        (command,) = commands
        assert command[-3:] == [str(tmp_path / "my_bot-1.0.0-py3-none-any.whl"), "-r", str(tmp_path / "built_here.txt")]
        assert (tmp_path / "built_here.txt").read_text(
            encoding="utf-8"
        ) == f"{url}\n{(tmp_path / 'NachOS').resolve()}\n"


class TestRefusals:
    def test_a_missing_game_script_is_refused_before_uv_runs(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError, match="game script"):
            build_ladder_zip("MyBot", project=tmp_path)

    def test_an_include_outside_the_project_is_refused(self, tmp_path: Path) -> None:
        project = tmp_path / "project"
        project.mkdir()
        (project / "run.py").write_text("run", encoding="utf-8")
        with pytest.raises(ValueError, match="not in the bot's project"):
            build_ladder_zip("MyBot", project=project, include=[tmp_path])

    def test_the_game_script_and_an_include_are_read_against_the_project(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Both are found, from another folder, and the build goes on to uv, which stops it here."""
        project = tmp_path / "project"
        (project / "scripts").mkdir(parents=True)
        (project / "scripts" / "play.py").write_text("play", encoding="utf-8")
        (project / "data").mkdir()
        monkeypatch.chdir(tmp_path)

        def stop_at_uv(arguments: list[str], *, cwd: Path) -> str:
            raise LadderZipError("uv was reached")

        monkeypatch.setattr(LadderZipBuilder, "_uv_output", staticmethod(stop_at_uv))
        with pytest.raises(LadderZipError, match="uv was reached"):
            build_ladder_zip("MyBot", project="project", run_script="scripts/play.py", include=["data"])

    def test_the_command_line_says_why_and_fails(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["zip", "--name", "MyBot", "--project", str(tmp_path)]) == 1
        assert "the bot's game script, is not a file" in capsys.readouterr().err


def zip_of_size(tmp_path: Path, size: int) -> LadderZip:
    """A zip of MyBot 1.4.5 of `size` bytes, which left out loguru and numpy and locks numpy at another version."""
    path = tmp_path / "MyBot_1.4.5.zip"
    with path.open("wb") as zip_file:
        zip_file.truncate(size)
    difference = VersionDifference("numpy", ("2.5.2",), "2.4.4")
    return LadderZip(path, "1.4.5", made_up_image(), ("loguru", "numpy"), (difference,))


def ship_image_of_python(monkeypatch: pytest.MonkeyPatch, python_version: str) -> None:
    """Make `LadderImage.shipped` an image of `python_version`."""
    image = LadderImage(
        "example/bot-base:v1", "example/bot-base@sha256:00ff", python_version, "x86_64-manylinux_2_36", {}
    )

    def shipped(cls: type[LadderImage]) -> LadderImage:
        return image

    monkeypatch.setattr(LadderImage, "shipped", classmethod(shipped))


class TestReportingToGitHub:
    def test_each_warning_is_an_annotation_and_a_line_of_the_summary(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        summary, output = tmp_path / "summary.md", tmp_path / "output.txt"
        zip_of_size(tmp_path, 2**20).report_to_github(summary=summary, output=output)
        warning = "numpy: the bot locks 2.5.2, and the ladder imports the image's 2.4.4"
        assert capsys.readouterr().out == f"::warning::{warning}\n"
        lines = summary.read_text(encoding="utf-8").splitlines()
        assert lines[0] == "### MyBot_1.4.5.zip"
        assert lines[2].startswith("1.0 MiB, built by sc2nachos ")
        assert lines[2].endswith(
            "for example/bot-base:v1 on Python 3.12.13, leaving out the 2 packages of the bot's lock the image carries."
        )
        assert lines[3:] == ["", f"- {warning}"]
        assert output.read_text(encoding="utf-8") == "zip=MyBot_1.4.5.zip\n"

    def test_a_zip_larger_than_ai_arena_takes_is_warned_of(self, tmp_path: Path) -> None:
        assert zip_of_size(tmp_path, 51 * 2**20).warnings[1] == (
            "MyBot_1.4.5.zip is 51.0 MiB, more than the 50 MiB AI Arena takes from a free account"
        )

    def test_an_annotation_keeps_its_lines(self) -> None:
        assert github_annotation("error", "uv failed:\r\n50% done") == "::error::uv failed:%0D%0A50%25 done"

    def test_the_command_line_says_why_as_an_annotation(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
        monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output.txt"))
        ship_image_of_python(monkeypatch, f"{sys.version_info.major}.{sys.version_info.minor}.0")
        assert main(["zip", "--name", "MyBot", "--project", str(tmp_path), "--github"]) == 1
        out = capsys.readouterr().out
        assert out.startswith("::error::") and "the bot's game script, is not a file" in out

    def test_the_command_line_refuses_another_python_than_the_ladders(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
        monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output.txt"))
        ship_image_of_python(monkeypatch, "2.7.18")
        assert main(["zip", "--name", "MyBot", "--project", str(tmp_path), "--github"]) == 1
        assert capsys.readouterr().out.startswith("::error::the ladder runs Python 2.7.18, but the bot is tested")

    def test_the_command_line_needs_the_files_github_names(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
        monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
        assert main(["zip", "--name", "MyBot", "--project", str(tmp_path), "--github"]) == 1
        assert "GITHUB_STEP_SUMMARY" in capsys.readouterr().out
