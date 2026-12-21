"""발행 대기열의 글을 업무 시간 밖에만 공개 저장소로 커밋·push 한다.

대기열 구조 (QUEUE_ROOT, 기본 ~/dev/workspace/publish-queue)
  blog/<slug>.md          -> 블로그 _posts/<발행일>-<slug>.md, front matter date 를 발행 시각으로
  blog/assets/...         -> 블로그 assets/... 그대로 (글에 쓰는 이미지)
  til/<분야>/<이름>.md     -> TIL 저장소 같은 경로
  scheduled/<YYYY-MM-DD>/{blog,til}/...
                          -> 그 날짜(KST)가 되면(또는 지나면) 위 blog/, til/ 로 옮긴 뒤 같은 실행에서 발행

규칙
- 막는 시간: 평일 08:00~19:00(KST). 이 시간에는 아무것도 하지 않는다(대기열 유지).
- 저장소에 이미 같은 경로 파일이 있으면 덮어쓰지 않고 그 파일만 남겨 둔다.
- 저장소 인덱스에 다른 변경이 staged 돼 있으면 그 저장소는 건너뛴다(섞어 커밋하지 않음).
- 예약 폴더는 날짜가 «오늘 이전·오늘» 일 때만 꺼낸다. 이름이 날짜가 아니면 건드리지 않는다.
  꺼낼 자리에 같은 파일이 이미 대기 중이면 덮어쓰지 않고 예약 폴더에 남긴다.
- 대기열 파일은 로컬 커밋이 된 뒤에 지운다. push 실패 시 로컬 커밋은 다음 실행에서 다시 push.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
WORK_START, WORK_END = 8, 19

AUTHOR = ["-c", "user.name=itlab0816", "-c", "user.email=itlab0816@users.noreply.github.com"]
TRAILER = (
    "\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>\n"
    "Claude-Session: https://claude.ai/code/session_017zsjwFHo3EGDq9NkTQ5aNZ"
)


def blocked(now: datetime) -> bool:
    """업무 시간이면 True. 판단은 «막는 쪽»으로만 한다."""
    now = now.astimezone(KST)
    return now.weekday() < 5 and WORK_START <= now.hour < WORK_END


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=check)


DATE_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2}-")
FRONT_DATE = re.compile(r"^date:.*$", re.M)


def stamp_front_matter(text: str, now: datetime) -> str:
    """front matter 의 date 를 발행 시각으로 바꾼다. 없으면 넣는다."""
    stamp = "date: " + now.astimezone(KST).strftime("%Y-%m-%d %H:%M:%S +0900")
    if not text.startswith("---\n"):
        raise ValueError("front matter 가 없습니다")
    end = text.find("\n---", 4)
    if end < 0:
        raise ValueError("front matter 가 닫히지 않았습니다")
    head, body = text[:end], text[end:]
    head = FRONT_DATE.sub(stamp, head, count=1) if FRONT_DATE.search(head) else head + "\n" + stamp
    return head + body


@dataclass
class Plan:
    copies: list[tuple[Path, Path, str | None]]  # (원본, 대상, 바꿔 쓸 내용 또는 None)
    skipped: list[str]


def plan_blog(queue: Path, repo: Path, now: datetime) -> Plan:
    copies, skipped = [], []
    day = now.astimezone(KST).strftime("%Y-%m-%d")
    for src in sorted(queue.glob("*.md")):
        slug = DATE_PREFIX.sub("", src.stem)
        dst = repo / "_posts" / f"{day}-{slug}.md"
        if any(DATE_PREFIX.sub("", p.stem) == slug for p in (repo / "_posts").glob("*.md")):
            skipped.append(f"{src.name}: 같은 slug 글이 이미 있음")
            continue
        try:
            copies.append((src, dst, stamp_front_matter(src.read_text(encoding="utf-8"), now)))
        except ValueError as e:
            skipped.append(f"{src.name}: {e}")
    assets = queue / "assets"
    if assets.is_dir():
        for src in sorted(p for p in assets.rglob("*") if p.is_file()):
            dst = repo / "assets" / src.relative_to(assets)
            if dst.exists():
                skipped.append(f"assets/{src.relative_to(assets)}: 이미 있음")
            else:
                copies.append((src, dst, None))
    return Plan(copies, skipped)


def plan_til(queue: Path, repo: Path, now: datetime) -> Plan:
    copies, skipped = [], []
    for src in sorted(p for p in queue.rglob("*") if p.is_file() and not p.name.startswith(".")):
        rel = src.relative_to(queue)
        if len(rel.parts) < 2:
            skipped.append(f"{rel}: 분야 폴더 안에 있어야 함")
            continue
        dst = repo / rel
        if dst.exists():
            skipped.append(f"{rel}: 이미 있음")
        else:
            copies.append((src, dst, None))
    return Plan(copies, skipped)


def release_scheduled(queue_root: Path, now: datetime, log) -> None:
    """scheduled/<날짜>/ 아래 파일 중 날짜가 오늘(KST) 이하인 것을 대기열로 옮긴다."""
    sched = queue_root / "scheduled"
    if not sched.is_dir():
        return
    today = now.astimezone(KST).date()
    for d in sorted(p for p in sched.iterdir() if p.is_dir()):
        try:
            day = datetime.strptime(d.name, "%Y-%m-%d").date()
        except ValueError:
            log(f"[scheduled] 보류: {d.name} 는 날짜 폴더가 아님")
            continue
        if day > today:
            continue
        for src in sorted(p for p in d.rglob("*") if p.is_file() and not p.name.startswith(".")):
            dst = queue_root / src.relative_to(d)
            if dst.exists():
                log(f"[scheduled] 보류: {src.relative_to(sched)} 자리에 대기 중인 파일이 있음")
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            log(f"[scheduled] 꺼냄: {src.relative_to(sched)}")
        for sub in sorted((p for p in d.rglob("*") if p.is_dir()), reverse=True) + [d]:
            if not any(sub.iterdir()):
                sub.rmdir()


def ahead_of_origin(repo: Path) -> bool:
    r = git(repo, "rev-list", "--count", "@{u}..HEAD", check=False)
    return r.returncode == 0 and r.stdout.strip() not in ("", "0")


def publish_repo(name: str, queue: Path, repo: Path, planner, now: datetime, log) -> None:
    if git(repo, "diff", "--cached", "--quiet", check=False).returncode != 0:
        log(f"[{name}] staged 변경이 있어 건너뜀")
        return
    git(repo, "pull", "--rebase", "--autostash", "-q")
    plan = planner(queue, repo, now) if queue.is_dir() else Plan([], [])
    for s in plan.skipped:
        log(f"[{name}] 보류: {s}")
    if plan.copies:
        for src, dst, content in plan.copies:
            dst.parent.mkdir(parents=True, exist_ok=True)
            if content is None:
                shutil.copy2(src, dst)
            else:
                dst.write_text(content, encoding="utf-8")
        paths = [str(dst.relative_to(repo)) for _, dst, _ in plan.copies]
        git(repo, "add", "--", *paths)
        titles = ", ".join(Path(p).stem for p in paths if p.endswith(".md")) or "assets"
        git(repo, *AUTHOR, "commit", "-q", "-m", f"Publish: {titles}{TRAILER}")
        log(f"[{name}] 커밋: {', '.join(paths)}")
        # 커밋으로 로컬에 남았으니 대기열에서 지운다. push 는 실패해도 다음 실행이 다시 한다.
        for src, _, _ in plan.copies:
            src.unlink()
    if ahead_of_origin(repo):
        r = git(repo, "push", "-q", check=False)
        if r.returncode != 0:
            log(f"[{name}] push 실패, 다음 실행에서 다시 시도: {r.stderr.strip()}")
        else:
            log(f"[{name}] push 완료")
    for d in sorted((p for p in queue.rglob("*") if p.is_dir()), reverse=True) if queue.is_dir() else []:
        if not any(d.iterdir()):
            d.rmdir()


def run(now: datetime, queue_root: Path, blog: Path, til: Path, log=print) -> int:
    if blocked(now):
        log(f"{now.astimezone(KST):%Y-%m-%d %H:%M} 업무 시간이라 발행하지 않음")
        return 0
    release_scheduled(queue_root, now, log)
    for name, sub, repo, planner in (("blog", "blog", blog, plan_blog), ("til", "til", til, plan_til)):
        try:
            publish_repo(name, queue_root / sub, repo, planner, now, log)
        except subprocess.CalledProcessError as e:
            log(f"[{name}] 실패: {' '.join(e.cmd[3:])}: {e.stderr.strip()}")
    return 0


if __name__ == "__main__":
    ws = Path(os.environ.get("WORKSPACE", Path.home() / "dev/workspace"))
    stamp = lambda m: print(f"{datetime.now(KST):%Y-%m-%d %H:%M:%S} {m}", flush=True)
    sys.exit(run(datetime.now(KST), ws / "publish-queue", ws / "devblog", ws / "til", stamp))
