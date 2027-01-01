"""Starts, controls and watches the worker processes. Runs in the main process.

TASKS_PER_WORKER: more tasks than workers, so nobody waits for the slowest one
PROGRESS_SECONDS: how often the progress is written to the journal
STOP_SECONDS: after this time a worker that ignores the stop signal is killed

Author: Oliver Pecka, school project, AI used for assistance
"""

import csv
import datetime
import multiprocessing
import os
import queue
import shutil
import threading
import time

from journal import RUNS_FOLDER, Journal
from solver import STATES, Shared, create_tasks, worker_main

TASKS_PER_WORKER = 20
PROGRESS_SECONDS = 10
STOP_SECONDS = 2


def read(value):
    """Read a shared number without its lock. A crashed worker could hold the lock forever."""
    return value.get_obj().value


class Run:
    """One search from its start to its end. The reason says why it ended."""

    def __init__(self, problem, config_path, on_finish):
        self.problem = problem
        self.on_finish = on_finish
        self.schedules, self.tasks, self.processes = [], [], []
        self.reason = None
        self.elapsed = 0
        self.folder = RUNS_FOLDER / f"{datetime.datetime.now():%Y-%m-%d_%H-%M-%S-%f}_pid{os.getpid()}"
        self.folder.mkdir(parents=True)
        shutil.copy(config_path, self.folder / "config.json")
        self.journal = Journal(self.folder, "main_thread")
        self.journal.write(f"RUN STARTED, {problem.title}, mode {problem.mode}, workers {problem.workers}")
        self.shared = Shared(problem.workers)
        self.contradiction = problem.find_contradiction()
        if not self.contradiction:
            self.start_workers()
        self.monitor = threading.Thread(target=self.watch, daemon=True)
        self.monitor.start()

    def start_workers(self):
        self.tasks, depth = create_tasks(self.problem, self.problem.workers * TASKS_PER_WORKER)
        for number in range(self.problem.workers):
            process = multiprocessing.Process(
                target=worker_main, daemon=True,
                args=(number, self.problem, self.tasks, depth, self.shared, self.folder))
            process.start()
            self.processes.append(process)

    def watch(self):
        """Monitor thread: collects results, measures time, notices crashes and the end.

        The variable alive must be read before the queue. Dead processes cannot add anything
        anymore, so an empty queue after that moment means its the end.
        The time of a pause is not counted.
        """
        journal = Journal(self.folder, "monitor_thread")
        last = time.monotonic()
        next_progress, kill_at = last + PROGRESS_SECONDS, None
        with open(self.folder / "schedules.csv", "w", newline="", encoding="utf-8-sig") as file:
            writer = csv.writer(file, delimiter=";")
            writer.writerow(["Schedule"] + [f"{slot.weekday} {slot.date} {slot.shift}" for slot in self.problem.slots])
            while True:
                alive = any(process.is_alive() for process in self.processes)
                if any(process.exitcode not in (None, 0) for process in self.processes):
                    self.stop("a worker crashed, the search is not complete")
                try:
                    schedule = self.shared.results.get(timeout=0.1)
                    self.schedules.append(schedule)
                    writer.writerow([len(self.schedules)] + [", ".join(team) for team in schedule])
                except queue.Empty:
                    file.flush()
                    if not alive:
                        break
                now = time.monotonic()
                if self.shared.go.is_set():
                    self.elapsed += now - last
                last = now
                if now >= next_progress:
                    journal.write(f"PROGRESS, found {read(self.shared.found)}")
                    next_progress = now + PROGRESS_SECONDS
                if self.problem.timeout and self.elapsed >= self.problem.timeout:
                    self.stop("time limit reached, the search is not complete")
                if self.shared.stop.is_set():
                    kill_at = kill_at or now + STOP_SECONDS
                    if now > kill_at:
                        self.kill()
        if self.reason is None:
            limit_reached = read(self.shared.found) == self.problem.limit
            self.reason = "limit reached, more may exist" if limit_reached else "everything was searched"
        journal.write(f"RUN FINISHED, {self.summary()}")
        self.on_finish(self)

    def pause(self):
        self.journal.write("PAUSE REQUESTED")
        self.shared.go.clear()

    def resume(self):
        self.journal.write("RESUME REQUESTED")
        self.shared.go.set()

    def stop(self, reason):
        """Send the stop signal and remember only the first reason.

        Paused workers have to wake up, otherwise they would never see the signal.
        """
        if not self.shared.stop.is_set():
            self.reason = reason
        self.shared.stop.set()
        self.shared.go.set()

    def kill(self):
        for process in self.processes:
            process.terminate()

    def stop_and_wait(self):
        """End the run without announcing it and return when no worker process exists any more."""
        self.on_finish = lambda run: None
        self.stop("stopped by the user")
        self.monitor.join(STOP_SECONDS + 1)
        self.kill()

    def state(self):
        if not self.monitor.is_alive():
            return "finished"
        return "running" if self.shared.go.is_set() else "paused"

    def status(self):
        """Text with the state of the whole run and of every worker."""
        shared = self.shared
        lines = [f"{self.problem.title}: {self.state()}, mode {self.problem.mode}, time {self.elapsed:.1f} s",
                 f"Schedules found: {read(shared.found)}, tasks: {len(self.tasks)}",
                 f"{'Worker':<8}{'PID':<8}{'State':<10}{'Task':<7}Steps"]
        for number, process in enumerate(self.processes):
            state = STATES[shared.states[number]] if process.exitcode in (None, 0) else "crashed"
            lines.append(f"{number + 1:<8}{process.pid:<8}{state:<10}{shared.tasks[number]:<7}{shared.steps[number]}")
        return "\n".join(lines)

    def summary(self):
        """Text shown after the end of the run."""
        found = read(self.shared.found)
        if self.contradiction:
            return f"NO VALID SCHEDULE EXISTS. {self.contradiction}"
        if found == 0 and self.reason == "everything was searched":
            return "NO VALID SCHEDULE EXISTS, everything was searched."
        return (f"Schedules found: {found} in {self.elapsed:.1f} s, {self.reason}. "
                f"First {len(self.schedules)} saved to {self.folder / 'schedules.csv'}")
