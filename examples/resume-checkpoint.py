"""Show a resumable checkpoint without installing dependencies or using a network."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pacing.checkpoint import Checkpoint, CheckpointStore


def main() -> None:
    with TemporaryDirectory() as work:
        store = CheckpointStore(work)
        store.save(Checkpoint(job_id="demo", total_chunks=3))
        stopped = store.advance("demo")
        print(f"stopped after chunk {stopped.chunks_done} of {stopped.total_chunks}")

        reopened = CheckpointStore(work)
        resume = reopened.load("demo")
        if resume is None or resume.next_chunk != 1 or resume.total_chunks != 3:
            raise RuntimeError("unexpected checkpoint")
        print(f"resume at index {resume.next_chunk}")
        for _ in range(resume.next_chunk, resume.total_chunks):
            reopened.advance("demo")

        final = reopened.load("demo")
        if final is None or not final.is_complete or final.chunks_done != 3:
            raise RuntimeError("not complete")
        print(f"complete: {final.chunks_done} of {final.total_chunks} chunks recorded")


if __name__ == "__main__":
    main()
