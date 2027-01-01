"""Automatic tests. Run from the project folder: python -m unittest discover -s test -v

Author: Oliver Pecka, school project, AI used for assistance
"""

import json
import sys
import tempfile
import time
import unittest
from itertools import combinations, product
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from coordinator import Run, read
from journal import read_run
from problem import load_problem
from rules import ConfigError


class PlannerTest(unittest.TestCase):

    def config(self, name, **changes):
        """Copy a sample configuration with some values changed. Returns the path of the copy."""
        data = json.loads((ROOT / "config" / f"{name}.json").read_text(encoding="utf-8"))
        data.update(changes)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "config.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def start(self, name, **changes):
        path = self.config(name, **changes)
        run = Run(load_problem(path), path, lambda finished: None)
        self.addCleanup(run.stop_and_wait)
        return run

    def finish(self, run, seconds=60):
        run.monitor.join(seconds)
        self.assertEqual(run.state(), "finished")
        return read(run.shared.found)


class CorrectnessTest(PlannerTest):
    """The results are compared with trying every combination, without the rules from src."""

    def test_vo1_finds_exactly_four_schedules(self):
        run = self.start("vo1")
        self.assertEqual(self.finish(run), 4)
        a, b = ("Adam",), ("Barbora",)
        self.assertCountEqual([tuple(s) for s in run.schedules],
                              [(a, b, a, b), (a, b, b, a), (b, a, a, b), (b, a, b, a)])

    def test_vt2_four_days_equal_brute_force(self):
        expected = set()
        for s in product(["Adam", "Barbora", "Cyril", "David", "Eva"], repeat=8):
            days, nights = s[::2], s[1::2]
            if (all(day != night for day, night in zip(days, nights))
                    and "Adam" not in (days[0], nights[0], days[2], nights[2])
                    and "Cyril" not in days and s.count("David") >= 2 and s.count("Eva") <= 3
                    and all(night != day for night, day in zip(nights, days[1:]))):
                expected.add(s)
        run = self.start("vt2", days=4)
        self.assertEqual(self.finish(run), len(expected))
        self.assertEqual({tuple(team[0] for team in s) for s in run.schedules}, expected)

    def test_vu3_two_days_equal_brute_force(self):
        surgeons = {"Adam", "Barbora", "Cyril", "Gabriela"}

        def team_ok(team, tuesday, night):
            return (surgeons & team and not {"Barbora", "Cyril"} <= team
                    and not ("David" in team and not {"Adam", "Gabriela"} & team)
                    and not (tuesday and "Eva" in team) and not (night and "Hana" in team))

        doctors = ["Adam", "Barbora", "Cyril", "David", "Eva", "Filip", "Gabriela", "Hana"]
        teams = [set(team) for team in combinations(doctors, 2)]
        expected = sum(
            1 for d1, n1, d2, n2 in product(teams, repeat=4)
            if not d1 & n1 and not d2 & n2 and not ("Gabriela" in n1 and "Gabriela" in n2)
            and team_ok(d1, False, False) and team_ok(n1, False, True)
            and team_ok(d2, True, False) and team_ok(n2, True, True))
        self.assertEqual(self.finish(self.start("vu3", days=2, mode="UNLIMITED")), expected)

    def test_o4v_finds_a_valid_schedule(self):
        run = self.start("o4v")
        self.assertEqual(self.finish(run), 1)
        self.assertEqual(run.problem.broken_rules(run.schedules[0]), [])

    def test_r5x_has_no_schedule_because_of_friday(self):
        run = self.start("r5x")
        self.assertEqual(self.finish(run), 0)
        self.assertIn("2027-02-05", run.summary())

    def test_too_few_shifts_per_week_are_noticed_before_the_search(self):
        doctors = {name: [] for name in "ABCDEFGH"}
        rules = [{"type": "shift_count", "per": "week", "max": 3}]
        run = self.start("r5x", doctors=doctors, rules=rules)
        self.assertEqual(self.finish(run), 0)
        self.assertIn("at most 24", run.summary())


class ControlTest(PlannerTest):

    def test_limit_returns_exactly_n_different_schedules(self):
        run = self.start("vu3", mode="LIMIT 10")
        self.assertEqual(self.finish(run), 10)
        self.assertEqual(len({tuple(s) for s in run.schedules}), 10)

    def test_limit_saves_all_requested_schedules_even_over_max_saved(self):
        run = self.start("vu3", mode="LIMIT 50", max_saved=5)
        self.assertEqual(self.finish(run), 50)
        self.assertEqual(len(run.schedules), 50)

    def test_timeout_ends_the_search(self):
        run = self.start("vu3", mode="TIMEOUT 1")
        self.finish(run, 10)
        self.assertIn("time limit", run.summary())

    def test_paused_workers_do_nothing_and_resume_continues(self):
        run = self.start("vu3", mode="UNLIMITED")
        time.sleep(1)
        run.pause()
        time.sleep(1)
        before = list(run.shared.steps)
        time.sleep(1)
        self.assertEqual(before, list(run.shared.steps))
        self.assertEqual(run.state(), "paused")
        run.resume()
        time.sleep(1)
        self.assertGreater(sum(run.shared.steps), sum(before))

    def test_stop_ends_all_processes_even_when_paused(self):
        run = self.start("vu3", mode="UNLIMITED")
        run.pause()
        time.sleep(1)
        run.stop_and_wait()
        self.assertFalse(any(process.is_alive() for process in run.processes))

    def test_crashed_worker_is_reported(self):
        for workers in (1, 3):
            with self.subTest(workers=workers):
                run = self.start("vu3", mode="UNLIMITED", workers=workers)
                time.sleep(1)
                run.processes[0].kill()
                self.finish(run, 10)
                self.assertIn("crashed", run.summary())

    def test_journal_contains_all_threads_and_processes(self):
        run = self.start("vo1", workers=2)
        self.finish(run)
        text = "\n".join(read_run(run.folder))
        for name in ("main_thread", "monitor_thread", "worker_1", "worker_2"):
            self.assertIn(name, text)
        self.assertIn("RUN FINISHED", text)


class ConfigTest(PlannerTest):

    def test_wrong_values_are_refused(self):
        wrong = [
            {"mode": "FAST"}, {"mode": "LIMIT 0"}, {"workers": 0}, {"days": "7"}, {"start_date": "tomorrow"},
            {"doctors": ["Adam"]}, {"unknown": 1}, {"staffing": [{"count": -1}]},
            {"rules": [{"type": "nonsense"}]}, {"rules": [{"type": "unavailable", "doctors": ["Nobody"]}]},
            {"rules": [{"type": "unavailable", "weekdays": ["monday"]}]},
            {"rules": [{"type": "shift_count", "per": "week", "maximum": 3}]},
        ]
        for changes in wrong:
            with self.subTest(changes), self.assertRaises(ConfigError):
                load_problem(self.config("vo1", **changes))

    def test_missing_file_and_broken_json_are_refused(self):
        broken = self.config("vo1")
        broken.write_text("{", encoding="utf-8")
        for path in (broken, broken.parent / "missing.json"):
            with self.subTest(path), self.assertRaises(ConfigError):
                load_problem(path)


if __name__ == "__main__":
    unittest.main()
