"""从已提交的历史和标签生成发布计划。发布时原子推送 main 和标签。"""

import argparse
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.audit_public import audit

HISTORY = "CHANGELOG.md"
NOTES = "RELEASE_NOTES.md"
VERSION_FILE = "shared/version.py"
FILES = (HISTORY, VERSION_FILE, NOTES)
TEMPLATE = "<!-- 在此行下方写本次发布要点，不要写版本号、日期或任何凭据。 -->\n"
TAG = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})-R([1-9][0-9]*)")


class ReleaseError(Exception):
    pass


def check(ok: bool, message: str) -> None:
    if not ok:
        raise ReleaseError(message)


@dataclass(frozen=True)
class Version:
    day: date
    number: int

    @property
    def label(self) -> str:
        return f"{self.day.isoformat()}-R{self.number}"

    @property
    def python(self) -> str:
        return f"{self.day.year}.{self.day.month}.{self.day.day}.{self.number}"

    @property
    def module(self) -> str:
        return f'VERSION = "{self.label}"\n__version__ = "{self.python}"\n'


def history(text: str) -> list[Version]:
    versions = []
    for line in text.splitlines():
        if not line.startswith("## "):
            continue
        match = TAG.fullmatch(line[3:])
        if not match:
            raise ReleaseError("历史标题格式错误。")
        item = Version(date.fromisoformat(match[1]), int(match[2]))
        check(item.number == len(versions) + 1, "历史累计序号不连续。")
        check(not versions or versions[-1].day <= item.day, "历史日期倒序。")
        versions.append(item)
    return versions


def plan(previous: str, draft: str, today: date) -> tuple[Version, str]:
    entries = history(previous)
    check(not entries or today >= entries[-1].day, "日期早于上次发布，请核对系统时钟。")
    notes = draft.removeprefix(TEMPLATE.rstrip()).strip()
    check(
        bool(re.sub(r"<!--.*?-->", "", notes, flags=re.DOTALL).strip()),
        "请先填写 RELEASE_NOTES.md。",
    )
    check(
        not re.search(r"^#{1,2}\s", notes, re.MULTILINE), "要点不要包含一级或二级标题。"
    )
    release = Version(today, len(entries) + 1)
    return (
        release,
        previous + f"\n## {release.label}\n\n发布日期 {today.isoformat()}\n\n{notes}\n",
    )


def git(*args: str) -> str:
    return (
        subprocess.check_output(["git", *args], cwd=ROOT)
        .decode("utf8")
        .replace("\r\n", "\n")
    )


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf8")


def write(name: str, value: str) -> None:
    (ROOT / name).write_text(value, encoding="utf8", newline="\n")


def baseline() -> tuple[str, list[Version]]:
    check(git("branch", "--show-current").strip() == "main", "请在 main 分支发版。")
    check(
        git("rev-parse", "--is-shallow-repository").strip() == "false",
        "请先获取完整历史。",
    )
    old = git("show", "HEAD:" + HISTORY)
    entries = history(old)
    tags = {tag for tag in git("tag", "--list").splitlines() if TAG.fullmatch(tag)}
    check(tags == {v.label for v in entries}, "标签和历史不一致，请核对完整标签。")
    if entries:
        last = entries[-1]
        check(git("show", last.label + ":" + HISTORY) == old, "已发布档案被修改。")
        check(
            git("show", "HEAD:" + VERSION_FILE) == last.module, "版本模块与历史不一致。"
        )
    return old, entries


def verify_tree(allowed: tuple[str, ...]) -> None:
    check(not git("diff", "--cached", "--name-only"), "暂存区已有修改，请先处理。")
    names = set(git("diff", "--name-only").splitlines())
    check(
        names.issubset(allowed)
        and not git("ls-files", "--others", "--exclude-standard"),
        "请先提交其他改动。",
    )


def verify_origin(entries: list[Version]) -> None:
    """防止本地标签不全、远端已发同序号或上次推送尚未完成。"""
    refs = git("ls-remote", "--refs", "origin", "refs/tags/*")
    remote = {}
    for line in refs.splitlines():
        oid, ref = line.split()
        label = ref.removeprefix("refs/tags/")
        if TAG.fullmatch(label):
            remote[label] = oid
    expected = {
        v.label: git("rev-parse", "refs/tags/" + v.label).strip() for v in entries
    }
    check(
        remote == expected,
        "远端版本标签与本地不一致。请先同步，或用 retry 重试未完成的推送。",
    )


def push(version: Version) -> None:
    verify_tree(())
    label = version.label
    check(
        git("rev-parse", label + "^{commit}") == git("rev-parse", "HEAD"),
        "标签未指向当前提交。",
    )
    subprocess.run(
        ["git", "push", "--atomic", "origin", "refs/heads/main", f"refs/tags/{label}"],
        cwd=ROOT,
        check=True,
    )
    refs = dict(
        line.split()[::-1]
        for line in git(
            "ls-remote", "origin", "refs/heads/main", f"refs/tags/{label}"
        ).splitlines()
    )
    for ref in ("refs/heads/main", "refs/tags/" + label):
        check(
            refs.get(ref) == git("rev-parse", ref).strip(),
            "远端校验失败，请核对后执行 retry。",
        )
    print("已验证远端 main 和标签", label)


def gates(version: Version) -> None:
    total, hits = audit(terms=tuple(os.getenv("GC_AUDIT_TERMS", "").split(",")))
    check(not hits, "脱敏门禁失败，请运行 scripts/audit_public.py 核查。")
    print(f"已扫描 {total} 项，无命中。", flush=True)

    def run(*args: str) -> None:
        subprocess.run([sys.executable, "-B", *args], cwd=ROOT, check=True)

    run("-W", "error", "-m", "pytest", "-q")
    subprocess.run(
        ["node", "--test", "services/team-provisioner/worker.test.mjs"],
        cwd=ROOT,
        check=True,
    )
    run("-m", "pyright", "--warnings", "--pythonpath", sys.executable)
    run("-m", "ruff", "check", "--no-cache", ".")
    run("-m", "ruff", "format", "--check", "--no-cache", ".")
    with tempfile.TemporaryDirectory() as tmp:
        env = os.environ.copy()
        env.pop("PYTHONDONTWRITEBYTECODE", None)
        env["PYTHONWARNINGS"] = "error"
        built = subprocess.run(
            [sys.executable, "-m", "build", "--no-isolation", "--outdir", tmp],
            cwd=ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
            encoding="utf8",
            errors="replace",
        )
        if built.returncode or re.search(
            r"(?im)^\s*(?:warning:|.*warning: )", built.stdout
        ):
            print(built.stdout)
            raise ReleaseError("构建存在错误或警告。")
        print("源码包与 wheel 构建通过。")
        wheels = list(Path(tmp).glob("*.whl"))
        check(
            len(wheels) == 1 and len(list(Path(tmp).glob("*.tar.gz"))) == 1,
            "缺少构建产物。",
        )
        with zipfile.ZipFile(wheels[0]) as wheel:
            metadata = next(
                n for n in wheel.namelist() if n.endswith(".dist-info/METADATA")
            )
            check(
                f"Version: {version.python}"
                in wheel.read(metadata).decode().splitlines(),
                "wheel 版本错误。",
            )
            check(
                wheel.read(VERSION_FILE).decode().replace("\r\n", "\n")
                == version.module,
                "展示版本与 wheel 不一致。",
            )
            check(
                not any(n.startswith("scripts/admin/") for n in wheel.namelist()),
                "管理员工具不得进入 wheel。",
            )


def release(action: str) -> None:
    old, entries = baseline()
    if action == "retry":
        check(bool(entries), "没有可重推的发布。")
        push(entries[-1])
        return
    draft = read(NOTES)
    version, updated = plan(old, draft, date.today())
    check(
        read(HISTORY) in (old, updated)
        and read(VERSION_FILE) in (git("show", "HEAD:" + VERSION_FILE), version.module),
        "历史或版本文件有手工改动。",
    )
    print(f"{version.label}  (Python {version.python})", flush=True)
    if action == "preview":
        print(updated[len(old) :])
        return
    verify_tree(FILES)
    if action == "publish":
        verify_origin(entries)
    write(HISTORY, updated)
    write(VERSION_FILE, version.module)
    if action == "prepare":
        return
    head = git("rev-parse", "HEAD")
    gates(version)
    check(
        git("rev-parse", "HEAD") == head and date.today() == version.day,
        "分支或日期发生变化，停止发布。",
    )
    verify_tree(FILES)
    verify_origin(entries)
    check(
        read(HISTORY) == updated
        and read(VERSION_FILE) == version.module
        and read(NOTES) == draft,
        "门禁期间发布文件发生变化。",
    )
    write(NOTES, TEMPLATE)
    try:
        git("add", "--", *FILES)
        git("diff", "--cached", "--check")
        git("commit", "--only", "-m", f"release: {version.label}", "--", *FILES)
    except subprocess.CalledProcessError:
        if git("rev-parse", "HEAD") == head:
            write(NOTES, draft)
        raise
    git("tag", "-a", version.label, "-m", version.label)
    push(version)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=("preview", "prepare", "publish", "retry"),
        nargs="?",
        default="preview",
    )
    try:
        release(parser.parse_args().action)
    except (ReleaseError, ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f"停止发布：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
