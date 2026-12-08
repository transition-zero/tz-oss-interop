from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

FEATURE = Path(__file__).resolve().parents[1] / "features" / "dco_sign_off.feature"
scenarios(str(FEATURE))

REPOSITORY = Path(__file__).resolve().parents[2]
SIGN_OFF_HOOK = REPOSITORY / "scripts" / "sign_off_commit_message.sh"
DCO_CHECK = REPOSITORY / "scripts" / "check_dco.sh"

AUTHOR_NAME = "Jane Developer"
AUTHOR_EMAIL = "jane@example.com"
SIGN_OFF = f"Signed-off-by: {AUTHOR_NAME} <{AUTHOR_EMAIL}>"
COMMENTS = "# Please enter the commit message for your changes.\n#\n# On branch main\n"
COMMENT_MARK = "#"
DIVIDER = "---"
OTHER_BRANCH = "other"

# The git configuration of whoever runs this suite must not reach the repository under test: a
# trailer setting of theirs would move the trailer that the hook adds, and an author of theirs
# in the environment would beat the `user.email` of the repository.
ISOLATED_GIT = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
    "GIT_AUTHOR_NAME": AUTHOR_NAME,
    "GIT_AUTHOR_EMAIL": AUTHOR_EMAIL,
    "GIT_COMMITTER_NAME": AUTHOR_NAME,
    "GIT_COMMITTER_EMAIL": AUTHOR_EMAIL,
}

pytestmark = pytest.mark.skipif(
    sys.platform == "win32",
    reason="both scripts are bash, which this project runs on Linux and macOS",
)


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    """A git repository of one commit, whose author `git var` reads from its own config."""
    held = tmp_path / "repository"
    held.mkdir()
    _git(held, "init", "--quiet")
    _git(held, "config", "user.name", AUTHOR_NAME)
    _git(held, "config", "user.email", AUTHOR_EMAIL)
    _git(held, "commit", "--quiet", "--allow-empty", "-m", "the commit the branch starts at")
    return held


@pytest.fixture
def message_file(repository: Path) -> Path:
    """The file that git hands a `prepare-commit-msg` hook."""
    return repository / "COMMIT_EDITMSG"


@pytest.fixture
def commit_message_source() -> str:
    """What git tells the hook wrote this message, which is `merge` for a merge commit."""
    return "message"


@given(parsers.parse('a commit message of "{subject}" and no trailer'))
def given_message(message_file: Path, subject: str) -> None:
    message_file.write_text(f"{subject}\n", encoding="utf-8")


@given(parsers.parse('a commit message of "{subject}" that its author signed off'))
def given_signed_message(message_file: Path, subject: str) -> None:
    message_file.write_text(f"{subject}\n\n{SIGN_OFF}\n", encoding="utf-8")


@given(parsers.parse('a commit message of "{subject}" and the trailer "{trailer}"'))
def given_message_with_trailer(message_file: Path, subject: str, trailer: str) -> None:
    message_file.write_text(f"{subject}\n\n{trailer}\n", encoding="utf-8")


@given(parsers.parse('a commit message of "{subject}" and the comments that git adds'))
def given_message_with_comments(message_file: Path, subject: str) -> None:
    message_file.write_text(f"{subject}\n\n{COMMENTS}", encoding="utf-8")


@given(parsers.parse('the contributor sets "{setting}" to "{value}"'))
def given_git_setting(repository: Path, setting: str, value: str) -> None:
    _git(repository, "config", setting, value)


@given("git writes the message of a merge", target_fixture="commit_message_source")
def given_merge_message_source() -> str:
    return "merge"


@given(
    parsers.parse(
        'a commit message of "{subject}" that holds a divider above the sign-off of its author'
    )
)
def given_message_with_divider(message_file: Path, subject: str) -> None:
    message_file.write_text(
        f"{subject}\n\nsome body\n\n{DIVIDER}\n\n{SIGN_OFF}\n", encoding="utf-8"
    )


@given("the repository holds a merge that nothing has finished")
def given_pending_merge(repository: Path) -> None:
    """A merge that git stopped before the commit, which leaves `MERGE_HEAD` behind."""
    _git(repository, "checkout", "--quiet", "-b", OTHER_BRANCH)
    (repository / "other_file.txt").write_text("the other side\n", encoding="utf-8")
    _git(repository, "add", "other_file.txt")
    _git(repository, "commit", "--quiet", "-m", "the commit of the other branch")
    _git(repository, "checkout", "--quiet", "-")
    _git(repository, "merge", "--quiet", "--no-commit", "--no-ff", OTHER_BRANCH)


@when("the sign-off hook runs")
def when_hook_runs(repository: Path, message_file: Path, commit_message_source: str) -> None:
    _run(
        ["bash", str(SIGN_OFF_HOOK), str(message_file)],
        repository,
        {"PRE_COMMIT_COMMIT_MSG_SOURCE": commit_message_source},
    )


@when("the repository commits the message")
def when_repository_commits(repository: Path, message_file: Path) -> None:
    (repository / "a_file.txt").write_text("a change\n", encoding="utf-8")
    _git(repository, "add", "a_file.txt")
    _git(repository, "commit", "--quiet", "--file", str(message_file))


@then("the message ends with the sign-off of its author")
def then_message_ends_with_sign_off(message_file: Path) -> None:
    lines = _read_lines(message_file)
    assert lines[-1] == SIGN_OFF, f"expected the sign-off on the last line, got {lines!r}"


@then("the message holds the sign-off of its author one time")
def then_message_holds_one_sign_off(message_file: Path) -> None:
    lines = _read_lines(message_file)
    assert lines.count(SIGN_OFF) == 1, f"expected one sign-off, got {lines!r}"


@then(parsers.parse('the message holds the trailer "{trailer}"'))
def then_message_holds_trailer(message_file: Path, trailer: str) -> None:
    lines = _read_lines(message_file)
    assert trailer in lines, f"expected the trailer {trailer!r}, got {lines!r}"


@then("the message holds no sign-off")
def then_message_holds_no_sign_off(message_file: Path) -> None:
    text = message_file.read_text(encoding="utf-8")
    assert "Signed-off-by" not in text, f"expected no sign-off, got {text!r}"


@then("the message ends with the comments that git adds")
def then_message_ends_with_comments(message_file: Path) -> None:
    text = message_file.read_text(encoding="utf-8")
    assert text.endswith(COMMENTS), f"expected the comments last, got {text!r}"


@then("the message holds the sign-off of its author above those comments")
def then_sign_off_sits_above_comments(message_file: Path) -> None:
    lines = _read_lines(message_file)
    first_comment = next(index for index, line in enumerate(lines) if line.startswith(COMMENT_MARK))
    assert lines.index(SIGN_OFF) < first_comment, f"expected the sign-off first, got {lines!r}"


@then("the DCO check passes")
def then_dco_check_passes(repository: Path) -> None:
    finished = _read_dco_result(repository)
    assert finished.returncode == 0, f"expected a pass, got {finished.stderr!r}"


@then("the DCO check fails")
def then_dco_check_fails(repository: Path) -> None:
    finished = _read_dco_result(repository)
    assert finished.returncode == 1, f"expected a failure, got {finished.stdout!r}"
    assert "is not signed off by its author" in finished.stderr


def _read_lines(message_file: Path) -> list[str]:
    return message_file.read_text(encoding="utf-8").splitlines()


def _git(repository: Path, *arguments: str) -> None:
    _run(["git", "-C", str(repository), *arguments], repository, {})


def _read_dco_result(repository: Path) -> subprocess.CompletedProcess[str]:
    """The checker over the one commit that the branch adds, which never raises."""
    return subprocess.run(
        ["bash", str(DCO_CHECK), "HEAD~", "HEAD"],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
        cwd=repository,
        env={**os.environ, **ISOLATED_GIT},
    )


def _run(
    command: list[str], repository: Path, environment: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
        cwd=repository,
        env={**os.environ, **ISOLATED_GIT, **environment},
    )
