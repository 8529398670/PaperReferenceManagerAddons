"""`python -m app worker`: the optional process that runs the heavy stages.

    figures   doclayout-yolo over the PDF's pages, each figure cropped with
              its caption at 400 DPI, a montage per paper (app/worker/figures.py)
    ocr       RapidOCR over a scanned PDF that has no usable text layer
              (app/worker/ocr.py)

It needs torch and friends, which have no Alpine wheels, so it is not part of
the server or its image: `scripts/run.sh worker` makes its own venv
(.venv-worker, from requirements-pipeline.txt) and starts it; with Docker,
docker.worker true has docker/run.sh run it in a container of its own
(docker/Dockerfile.worker) beside the server's. The server never
waits for it. With no worker the two stages stay pending, the screens say
"not available", and everything else works the same.

It shares the server's queues, one per instance
(instances/<iid>/papers/content.db, SQLite in WAL mode; app/instance_files.py):
it takes tasks from each in turn, and writes each task's results into the
paper's folder of the instance the task came from, never another's. A task
is claimed with a lease, so two workers never take the same one, and one that
dies holding a task gives it back when the lease runs out. Results are plain
files in the paper's folder, which the server picks up by itself (it watches
the queue for heavy tasks that changed; ContentService.watch). An instance
made while it runs is picked up within RESCAN_SECONDS.

Only the standard library, PyYAML and the ML packages are imported here: the
worker's venv has none of the web stack.
"""
from __future__ import annotations

import argparse
import os
import shutil
import signal
import socket
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Any

from app import instance_files
from app.content import store as st

HEARTBEAT_SECONDS = 20.0
IDLE_SECONDS = 5.0
# How often the instances directory is looked at again for queues.
RESCAN_SECONDS = 60.0
# Hugging Face's copy of the DocStructBench weights doclayout-yolo was trained as.
MODEL_REPO = "juliozhao/DocLayout-YOLO-DocStructBench"
OCR_FILE = "ocr.txt"
FIGURES_FILE = "figures.json"
FIGURES_DIR = "figures"

USAGE = """python -m app worker [--stages figures,ocr] [--model PATH] [--once]

  --stages   which heavy stages to run (default: both)
  --model    the doclayout-yolo weights (default: <app dir>/models/, fetched
             from Hugging Face the first time if missing; one copy for every
             instance)
  --once     run what is due, then stop (default: keep going)
"""


def parse(arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m app worker", description="Run the heavy content stages (figures, OCR).")
    parser.add_argument("--stages", default=",".join(st.HEAVY), help="comma-separated: figures, ocr")
    parser.add_argument("--model", default="", help="path to the doclayout-yolo weights (.pt)")
    parser.add_argument("--once", action="store_true", help="stop when nothing is due")
    args = parser.parse_args(arguments)
    stages = tuple(s.strip() for s in args.stages.split(",") if s.strip())
    bad = [s for s in stages if s not in st.HEAVY]
    if bad or not stages:
        parser.error(f"--stages takes {', '.join(st.HEAVY)}")
    args.stages = stages
    return args


def find_model(given: str, app_dir: Path) -> Path | None:
    """The weights: --model, else <app dir>/models/<file>, fetched there from
    Hugging Face the first time. None when there are none to be had."""
    from app.worker import figures

    if given:
        path = Path(given).expanduser()
        return path if path.is_file() else None
    path = app_dir / "models" / figures.MODEL_FILENAME
    if path.is_file():
        return path
    try:
        from huggingface_hub import hf_hub_download
    except ImportError:
        return None
    try:
        print(f"[worker] fetching {figures.MODEL_FILENAME} from {MODEL_REPO}", flush=True)
        fetched = Path(hf_hub_download(repo_id=MODEL_REPO, filename=figures.MODEL_FILENAME))
    except Exception as error:  # noqa: BLE001 -- offline, renamed upstream: say so and run without figures
        print(f"[worker] could not fetch the model: {error}", flush=True)
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(fetched, path)
    return path


class Queue:
    """One instance's queue: its content store, and how to fetch a PDF its
    remote library listed. name is the instance's directory name."""

    def __init__(self, name: str, files: st.ContentStore, fetch: Any = None) -> None:
        self.name = name
        self.files = files
        self.fetch = fetch


class Worker:
    def __init__(self, queues: Any, stages: tuple[str, ...], model: Path | None) -> None:
        # () -> {name: Queue}: every instance's queue, looked up again every
        # RESCAN_SECONDS so an instance made meanwhile is served too.
        self.find_queues = queues
        self.queues: dict[str, Queue] = {}
        self._scanned = 0.0
        self._turn = 0
        self.stages = stages
        self.model = model
        self.id = f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:6]}"
        self.started = time.time()
        self.doing: dict[str, str] | None = None
        # The queue the task in hand came from: its results go there only.
        self.doing_in: Queue | None = None
        self.note = ""
        self.stop = threading.Event()
        self._lock = threading.Lock()
        self._beat = threading.Thread(target=self._heartbeat, name="worker-heartbeat", daemon=True)

    # -- the queues ------------------------------------------------------------

    def rescan(self, force: bool = False) -> None:
        if not force and time.monotonic() - self._scanned < RESCAN_SECONDS:
            return
        self._scanned = time.monotonic()
        found = self.find_queues()
        with self._lock:
            for name in [name for name in self.queues if name not in found]:
                queue = self.queues.pop(name)
                if queue is not self.doing_in:
                    queue.files.close()
            for name, queue in found.items():
                if name in self.queues:
                    queue.files.close()
                else:
                    self.queues[name] = queue

    def held(self) -> list[Queue]:
        with self._lock:
            return list(self.queues.values())

    # -- checking in -----------------------------------------------------------

    def beat(self) -> None:
        doing = f"{self.doing['stage']} {self.doing['key']}" if self.doing else ""
        # Every instance's Status screen shows this worker; only the one whose
        # task it holds names the task.
        for queue in self.held():
            queue.files.beat({
                "id": self.id, "host": socket.gethostname(), "pid": os.getpid(), "started": self.started,
                "doing": doing if queue is self.doing_in else "", "stages": self.stages, "note": self.note,
            })
        if self.doing and self.doing_in is not None:
            self.doing_in.files.renew(self.doing["key"], self.doing["stage"], self.id)

    def _heartbeat(self) -> None:
        while not self.stop.wait(HEARTBEAT_SECONDS):
            try:
                self.beat()
            except Exception as error:  # noqa: BLE001 -- a busy database: try again next beat
                print(f"[worker] heartbeat: {error!r}", flush=True)

    # -- the loop --------------------------------------------------------------

    def claim(self) -> tuple[Queue, dict[str, Any]] | None:
        """The next task, taking the instances in turn so a long queue in one
        never starves another."""
        queues = sorted(self.held(), key=lambda queue: queue.name)
        for offset in range(len(queues)):
            queue = queues[(self._turn + offset) % len(queues)]
            try:
                task = queue.files.claim(self.stages, self.id)
            except Exception as error:  # noqa: BLE001 -- one instance's database must not stop the rest
                print(f"[worker] {queue.name}: {error!r}", flush=True)
                continue
            if task is not None:
                self._turn = (self._turn + offset + 1) % len(queues)
                return queue, task
        return None

    def run(self, once: bool = False) -> int:
        self.rescan(force=True)
        self.beat()
        self._beat.start()
        done = 0
        try:
            while not self.stop.is_set():
                self.rescan()
                found = self.claim()
                if found is None:
                    if once:
                        break
                    self.stop.wait(IDLE_SECONDS)
                    continue
                queue, task = found
                self.doing, self.doing_in = task, queue
                self.beat()
                try:
                    self.run_task(queue, task)
                finally:
                    self.doing, self.doing_in = None, None
                done += 1
        finally:
            self.stop.set()
            for queue in self.held():
                try:
                    queue.files.release(self.id)
                    queue.files.gone(self.id)
                except Exception as error:  # noqa: BLE001 -- the lease runs out by itself
                    print(f"[worker] {queue.name}: {error!r}", flush=True)
        return done

    def close(self) -> None:
        with self._lock:
            queues, self.queues = list(self.queues.values()), {}
        for queue in queues:
            queue.files.close()

    def run_task(self, queue: Queue, task: dict[str, Any]) -> None:
        files = queue.files
        key, stage, sig = task["key"], task["stage"], task["sig"]
        pdf = Path(str((task.get("input") or {}).get("pdf") or ""))
        started = time.monotonic()
        try:
            if pdf.name and not pdf.is_file() and queue.fetch is not None:
                pdf = queue.fetch(pdf) or pdf
            if not pdf.name or not pdf.is_file():
                raise FileNotFoundError(f"the PDF is not there: {pdf}")
            summary = self.figures(files, key, pdf) if stage == st.FIGURES else self.ocr(files, key, pdf)
        except Exception as error:  # noqa: BLE001 -- a bad PDF fails its own stage, nothing else
            print(f"[worker] {queue.name} {stage} {key}: {type(error).__name__}: {error}", flush=True)
            if os.environ.get("PRMA_WORKER_DEBUG"):
                traceback.print_exc()
            files.finish(key, stage, sig, st.FAILED, error=f"{type(error).__name__}: {error}")
            return
        summary["seconds"] = round(time.monotonic() - started, 1)
        files.finish(key, stage, sig, st.DONE, summary)
        print(f"[worker] {queue.name} {stage} {key}: done in {summary['seconds']}s", flush=True)

    def figures(self, files: st.ContentStore, key: str, pdf: Path) -> dict[str, Any]:
        from app.worker import figures

        if self.model is None:
            raise RuntimeError("no doclayout-yolo model (see --model)")
        folder = files.dir(key)
        manifest = figures.extract(pdf, folder / FIGURES_DIR, self.model)
        files.write(key, FIGURES_FILE, manifest)
        shown = [f for f in manifest.get("figures") or [] if not f.get("dup")]
        return {"n": len(shown), "boxes": len(manifest.get("figures") or []), "pages": manifest.get("pages", 0)}

    def ocr(self, files: st.ContentStore, key: str, pdf: Path) -> dict[str, Any]:
        from app.worker import ocr

        # A PDF with a good text layer needs no OCR: a remote library has no
        # Zotero text, so every paper from one comes here first.
        text, pages = ocr.text_layer(pdf)
        source = "text_layer"
        if ocr.needs_ocr(text, pages):
            text = ocr.ocr_pdf(pdf)
            source = "ocr"
        folder = files.dir(key)
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = folder / (OCR_FILE + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, folder / OCR_FILE)
        return {"chars": len(text), "source": source}


def remote_fetcher(cfg: Any, instance_dir: Path) -> Any:
    """With library.source remote, a function that downloads a PDF the
    server listed but nobody has opened yet, into one instance's cache;
    else None."""
    library = cfg.library
    if library.source != "remote":
        return None
    from app.library import remote as rl

    client = rl.Remote(library.remote_url, library.remote_key, library.remote_library)
    files_dir = instance_files.cache_dir(instance_dir) / rl.REMOTE_FILES_DIR

    def fetch(pdf: Path) -> Path | None:
        attach_key = rl.attachment_of(pdf)
        if attach_key is None or files_dir not in pdf.parents:
            return None
        try:
            return rl.fetch_file(client, attach_key, pdf)
        except (rl.RemoteError, OSError) as error:
            print(f"[worker] could not fetch {attach_key}: {error}", flush=True)
            return None

    return fetch


def queues_of(cfg: Any) -> Any:
    """() -> {name: Queue} for every instance with a queue (app/instance_files.py)."""

    def find() -> dict[str, Queue]:
        found = {}
        for papers in instance_files.content_dirs(cfg.app_dir):
            instance_dir = papers.parent
            found[instance_dir.name] = Queue(instance_dir.name, st.ContentStore(papers), remote_fetcher(cfg, instance_dir))
        return found

    return find


def main(arguments: list[str]) -> None:
    from app.core import config

    args = parse(arguments)
    cfg = config.load()
    stages = args.stages
    model = None
    if st.FIGURES in stages:
        model = find_model(args.model, cfg.app_dir)
        if model is None:
            print("[worker] no doclayout-yolo model: running OCR only (see --model)", flush=True)
            stages = tuple(s for s in stages if s != st.FIGURES)
    if not stages:
        raise SystemExit("nothing to run")
    worker = Worker(queues_of(cfg), stages, model)
    if model is None and st.FIGURES in args.stages:
        worker.note = "no model: figures off"

    def stop(signum: int, frame: Any) -> None:
        if worker.stop.is_set():
            # Asked twice: drop the task in hand (it is released, due again).
            raise KeyboardInterrupt
        print("[worker] stopping after the task in hand (again to stop now)", flush=True)
        worker.stop.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    print(f"[worker] {worker.id}: {', '.join(stages)} from every instance's queue in {cfg.app_dir / instance_files.INSTANCES_DIR}", flush=True)
    try:
        done = worker.run(once=args.once)
    finally:
        worker.close()
    print(f"[worker] stopped after {done} task(s)", flush=True)
