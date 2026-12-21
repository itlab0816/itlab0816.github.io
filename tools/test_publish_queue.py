import sys, subprocess, shutil, importlib.util
from pathlib import Path
from datetime import datetime
spec=importlib.util.spec_from_file_location("pq", sys.argv[1]); pq=importlib.util.module_from_spec(spec); spec.loader.exec_module(pq)
K=pq.KST; root=Path(sys.argv[2]); fails=[]
def ok(c,m):
    if not c: fails.append(m)
def sh(*a,cwd=None): return subprocess.run(a,cwd=cwd,capture_output=True,text=True,check=True).stdout
def setup():
    if root.exists(): shutil.rmtree(root)
    root.mkdir()
    for n in ("blog","til"):
        sh("git","init","-q","--bare","-b","main",str(root/f"{n}.git"))
        sh("git","clone","-q",str(root/f"{n}.git"),str(root/n))
        r=root/n; (r/"_posts").mkdir(); (r/"_posts/2026-12-09-hello.md").write_text("---\ntitle: h\n---\n")
        sh("git","add","-A",cwd=r); sh("git","-c","user.name=t","-c","user.email=t@t","commit","-qm","init",cwd=r); sh("git","push","-q","-u","origin","main",cwd=r)
    (root/"q/blog").mkdir(parents=True); (root/"q/til/mysql").mkdir(parents=True)
def remote_files(n): return sh("git","--git-dir",str(root/f"{n}.git"),"ls-tree","-r","--name-only","main").split()
def run(dt,logs=None):
    logs = logs if logs is not None else []
    pq.run(dt,root/"q",root/"blog",root/"til",logs.append); return logs
# blocked boundaries
B=lambda *a: pq.blocked(datetime(*a,tzinfo=K))
ok(not B(2026,12,10,7,59),"7:59 평일 허용"); ok(B(2026,12,10,8,0),"8:00 차단"); ok(B(2026,12,10,18,59),"18:59 차단")
ok(not B(2026,12,10,19,0),"19:00 허용"); ok(not B(2026,12,12,12,0),"토 낮 허용"); ok(not B(2026,12,13,12,0),"일 낮 허용")
# stamp
n=datetime(2026,12,10,21,0,tzinfo=K)
ok("date: 2026-12-10 21:00:00 +0900" in pq.stamp_front_matter("---\ntitle: a\ndate: 2020-01-01\n---\nbody",n),"date 교체")
ok("date: 2020" not in pq.stamp_front_matter("---\ntitle: a\ndate: 2020-01-01\n---\nbody",n),"옛 date 제거")
ok("date: 2026-12-10 21:00:00 +0900" in pq.stamp_front_matter("---\ntitle: a\n---\nbody",n),"date 삽입")
ok(pq.stamp_front_matter("---\ntitle: a\n---\nbody\ndate: keep",n).endswith("date: keep"),"본문 date 줄 보존")
try: pq.stamp_front_matter("no fm",n); ok(False,"fm 없으면 예외")
except ValueError: pass
# blocked → nothing happens
setup(); (root/"q/blog/gap-lock.md").write_text("---\ntitle: g\n---\nx"); (root/"q/til/mysql/a.md").write_text("# a")
run(datetime(2026,12,10,10,0,tzinfo=K))
ok((root/"q/blog/gap-lock.md").exists(),"차단 시 대기열 유지"); ok("_posts/2026-12-10-gap-lock.md" not in remote_files("blog"),"차단 시 미발행")
# allowed → published
run(n)
ok("_posts/2026-12-10-gap-lock.md" in remote_files("blog"),"블로그 발행"); ok("mysql/a.md" in remote_files("til"),"TIL 발행")
ok(not (root/"q/blog/gap-lock.md").exists() and not (root/"q/til/mysql").exists(),"대기열 정리")
ok("date: 2026-12-10 21:00:00 +0900" in (root/"blog/_posts/2026-12-10-gap-lock.md").read_text(),"발행 시각 기록")
au=sh("git","--git-dir",str(root/"blog.git"),"log","-1","--format=%an <%ae>"); ok(au.strip()=="itlab0816 <itlab0816@users.noreply.github.com>","작성자 noreply")
# duplicate slug skipped, not overwritten; suffix-similar slug allowed
(root/"q/blog/gap-lock.md").write_text("---\ntitle: g2\n---\ny"); (root/"q/blog/lock.md").write_text("---\ntitle: l\n---\nz")
logs=run(datetime(2026,12,11,21,0,tzinfo=K))
ok((root/"q/blog/gap-lock.md").exists(),"중복 slug 보류"); ok("_posts/2026-12-11-lock.md" in remote_files("blog"),"끝부분만 같은 slug는 발행")
ok("title: g\n" in (root/"blog/_posts/2026-12-10-gap-lock.md").read_text(),"기존 글 덮어쓰지 않음")
# push failure → local commit kept, retried
(root/"q/blog/gap-lock.md").unlink()
(root/"q/til/kafka").mkdir(); (root/"q/til/kafka/b.md").write_text("# b")
sh("git","remote","set-url","origin",str(root/"nope.git"),cwd=root/"til")
logs=run(datetime(2026,12,12,9,0,tzinfo=K))
ok(any("실패" in l for l in logs),"push/pull 실패 기록")
sh("git","remote","set-url","origin",str(root/"til.git"),cwd=root/"til")
run(datetime(2026,12,12,21,0,tzinfo=K)); ok("kafka/b.md" in remote_files("til"),"재시도로 발행")
# commit made but push failed: break remote after pull via hook
(root/"q/til/kafka").mkdir(parents=True,exist_ok=True); (root/"q/til/kafka/c.md").write_text("# c")
hook=root/"til.git/hooks/pre-receive"; hook.write_text("#!/bin/sh\nexit 1\n"); hook.chmod(0o755)
run(datetime(2026,12,13,21,0,tzinfo=K))
ok(not (root/"q/til/kafka/c.md").exists(),"커밋 후 대기열 삭제"); ok("kafka/c.md" not in remote_files("til"),"push 거부됨")
hook.unlink(); run(datetime(2026,12,14,21,0,tzinfo=K)); ok("kafka/c.md" in remote_files("til"),"다음 실행에서 push")
# staged changes → skip
(root/"til/x.txt").write_text("x"); sh("git","add","x.txt",cwd=root/"til"); (root/"q/til/kafka").mkdir(parents=True,exist_ok=True); (root/"q/til/kafka/d.md").write_text("# d")
logs=run(datetime(2026,12,14,22,0,tzinfo=K)); ok(any("staged" in l for l in logs) and (root/"q/til/kafka/d.md").exists(),"staged 있으면 건너뜀")
# til file at root skipped
sh("git","reset","-q",cwd=root/"til"); (root/"q/til/root.md").write_text("# r")
logs=run(datetime(2026,12,14,23,0,tzinfo=K)); ok((root/"q/til/root.md").exists(),"분야 폴더 밖 보류"); ok("kafka/d.md" in remote_files("til"),"나머지는 발행")
# TIL existing file not overwritten
(root/"q/til/mysql").mkdir(parents=True,exist_ok=True); (root/"q/til/mysql/a.md").write_text("# changed")
run(datetime(2026,12,15,21,0,tzinfo=K))
ok((root/"til/mysql/a.md").read_text()=="# a","TIL 기존 파일 보존"); ok((root/"q/til/mysql/a.md").exists(),"TIL 중복 보류")
# scheduled: 날짜 폴더
S=root/"q/scheduled"
for day,slug in (("2026-12-16","past"),("2026-12-17","today"),("2026-12-18","future")):
    (S/day/"blog").mkdir(parents=True,exist_ok=True); (S/day/"blog"/f"{slug}.md").write_text(f"---\ntitle: {slug}\n---\n")
(S/"2026-12-17/til/jpa").mkdir(parents=True); (S/"2026-12-17/til/jpa/t.md").write_text("# t")
(S/"2026-12-17/blog/assets/img").mkdir(parents=True); (S/"2026-12-17/blog/assets/img/f.svg").write_text("<svg/>")
(S/"notadate/blog").mkdir(parents=True); (S/"notadate/blog/x.md").write_text("---\ntitle: x\n---\n")
# 차단 시간엔 꺼내지도 않는다
run(datetime(2026,12,17,10,0,tzinfo=K))
ok((S/"2026-12-17/blog/today.md").exists() and not (root/"q/blog/today.md").exists(),"차단 시 예약 유지")
logs=run(datetime(2026,12,17,21,0,tzinfo=K))
rb=remote_files("blog")
ok("_posts/2026-12-17-today.md" in rb,"오늘 예약 발행"); ok("_posts/2026-12-17-past.md" in rb,"지난 예약 발행")
ok("_posts/2026-12-17-future.md" not in rb and (S/"2026-12-18/blog/future.md").exists(),"내일 예약은 유지")
ok("jpa/t.md" in remote_files("til"),"예약 TIL 발행"); ok("assets/img/f.svg" in rb,"예약 그림 발행")
ok(not (S/"2026-12-17").exists() and not (S/"2026-12-16").exists(),"꺼낸 날짜 폴더 정리")
ok((S/"notadate/blog/x.md").exists() and not (root/"q/blog/x.md").exists(),"날짜 아닌 폴더 유지")
ok(any("notadate" in l for l in logs),"날짜 아닌 폴더 기록")
# 같은 자리 대기 중이면 덮어쓰지 않음
(root/"q/blog/future.md").write_text("---\ntitle: waiting\n---\n")
logs=run(datetime(2026,12,19,12,0,tzinfo=K))
ok("title: waiting" in (root/"blog/_posts/2026-12-19-future.md").read_text(),"대기 중 파일 우선")
ok((S/"2026-12-18/blog/future.md").exists(),"충돌한 예약 파일 유지"); ok(any("대기 중인 파일" in l for l in logs),"충돌 기록")
# 날짜 판단은 KST 기준: UTC 12-19 16:00 = KST 12-20 01:00
from datetime import timezone as _tz
(S/"2026-12-20/blog").mkdir(parents=True); (S/"2026-12-20/blog/utc.md").write_text("---\ntitle: u\n---\n")
run(datetime(2026,12,19,16,0,tzinfo=_tz.utc))
ok("_posts/2026-12-20-utc.md" in remote_files("blog"),"KST 날짜로 예약 판단")
print("FAILS:",fails) if fails else print("ALL OK")
