"""The search itself: splitting it into tasks and the code of one worker process.

Author: Oliver Pecka, school project, AI used for assistance
"""

import multiprocessing
import signal
import time
import traceback
from collections import Counter

from journal import Journal

CHECK_SECONDS = 0.1
STATES = ["starting", "working", "paused", "finished"]


class Stopped(Exception):
    """Raised inside a worker to leave the search from any depth."""


class Shared:
    """Everything the processes use together. Every run gets a new instance.

    next_task: number of the next free task, its lock stops two workers from taking the same one
    found: number of found schedules, its lock stops two workers from increasing it at once
    go: when it is cleared, the workers are paused
    stop: when it is set, the workers end
    results: found schedules on their way to the main process, the limited size protects the memory
    states, tasks, steps: what every worker does, without a lock because each writes only to its own position
    """

    def __init__(self, workers):
        self.next_task = multiprocessing.Value("q", 0)
        self.found = multiprocessing.Value("q", 0)
        self.go = multiprocessing.Event()
        self.go.set()
        self.stop = multiprocessing.Event()
        self.results = multiprocessing.Queue(maxsize=1000)
        self.states = multiprocessing.Array("q", workers, lock=False)
        self.tasks = multiprocessing.Array("q", workers, lock=False)
        self.steps = multiprocessing.Array("q", workers, lock=False)


def allowed_teams(problem, schedule, slot):
    """Return all teams that can be written into the slot without breaking a rule.

    Every team is written into the schedule only for the check and the slot is emptied at the end.
    Teams with met preferences go first, then teams of doctors who have less work so far.
    """
    load = Counter()
    for team in schedule:
        if team is not None:
            load.update(team)

    def cost(team):
        """Lower is better: number of unmet preferences, then the work the doctors already have."""
        return sum(rule.unmet(slot, team) for rule in problem.preferences), sum(load[doctor] for doctor in team)

    allowed = []
    for team in sorted(problem.candidates[slot], key=cost):
        schedule[slot] = team
        if all(rule.allows(schedule, slot) for rule in problem.history_rules):
            allowed.append(team)
    schedule[slot] = None
    return allowed


def create_tasks(problem, wanted):
    """Fill the first slots in all allowed ways until there are enough tasks.

    Every task is a different beginning of a schedule, so no two workers can ever
    find the same schedule. The schedule has to be copied, otherwise all tasks would
    change the same list. Returns the tasks and the number of filled slots.
    """
    tasks = [[None] * len(problem.slots)]
    depth = 0
    while depth < len(problem.order) and len(tasks) < wanted:
        slot = problem.order[depth]
        longer_tasks = []
        for schedule in tasks:
            for team in allowed_teams(problem, schedule, slot):
                longer = list(schedule)
                longer[slot] = team
                longer_tasks.append(longer)
        tasks = longer_tasks
        depth += 1
    return tasks, depth


class Worker:
    """Runs inside one worker process."""

    def __init__(self, number, problem, tasks, depth, shared, folder):
        self.number = number
        self.problem = problem
        self.tasks = tasks
        self.depth = depth
        self.shared = shared
        self.journal = Journal(folder, f"worker_{number + 1}")
        self.steps = 0
        self.next_check = 0

    def run(self):
        self.set_state("working")
        try:
            while True:
                self.obey_signals()
                index = self.take_task()
                if index >= len(self.tasks):
                    break
                self.shared.tasks[self.number] = index + 1
                self.journal.write(f"TASK {index + 1} STARTED, {self.steps} steps so far")
                self.schedule = self.tasks[index]
                self.search(self.depth)
        except Stopped:
            self.journal.write("STOPPED")
        except Exception:
            self.journal.write("ERROR " + traceback.format_exc().replace("\n", " / "))
            raise
        self.set_state("finished")

    def take_task(self):
        """Reading and increasing must be one operation, otherwise two workers could get the same task."""
        with self.shared.next_task.get_lock():
            index = self.shared.next_task.value
            self.shared.next_task.value += 1
        return index

    def search(self, depth):
        """Depth-first search with backtracking: fills one slot, goes deeper, comes back, tries another team.

        The slot is emptied before returning, otherwise the rules would count a team that is not there.
        """
        self.steps += 1
        if time.monotonic() >= self.next_check:
            self.obey_signals()
        if depth == len(self.problem.order):
            self.report()
            return
        slot = self.problem.order[depth]
        for team in allowed_teams(self.problem, self.schedule, slot):
            self.schedule[slot] = team
            self.search(depth + 1)
        self.schedule[slot] = None

    def report(self):
        """Count the schedule and send it to the main process. Never exceeds LIMIT N."""
        with self.shared.found.get_lock():
            if self.shared.found.value == self.problem.limit:
                raise Stopped
            self.shared.found.value += 1
            number = self.shared.found.value
        if number <= self.problem.max_saved:
            self.shared.results.put(list(self.schedule))
        if number == self.problem.limit:
            self.shared.stop.set()

    def obey_signals(self):
        """Publish the progress, wait during a pause and leave the search after the stop signal.

        The worker also checks that the main process is alive. Otherwise it would
        run forever after a crash of the main process.
        """
        self.shared.steps[self.number] = self.steps
        self.next_check = time.monotonic() + CHECK_SECONDS
        parent = multiprocessing.parent_process()
        if not self.shared.go.is_set():
            self.set_state("paused")
            while not self.shared.go.wait(timeout=1) and parent.is_alive():
                pass
            self.set_state("working")
        if self.shared.stop.is_set() or not parent.is_alive():
            raise Stopped

    def set_state(self, state):
        self.shared.steps[self.number] = self.steps
        self.shared.states[self.number] = STATES.index(state)
        self.journal.write(f"{state.upper()}, {self.steps} steps so far")


def worker_main(*arguments):
    """The first function executed in a new process. Ctrl+C is handled by the main process only."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    Worker(*arguments).run()
