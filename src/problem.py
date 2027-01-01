"""Reads the configuration file and turns it into a problem ready for the search.

Slot is one shift that has to be staffed. Its index is the position in the schedule.

Author: Oliver Pecka, school project, AI used for assistance
"""

import datetime
import json
from collections import namedtuple
from itertools import combinations

from rules import (RULE_TYPES, SHIFTS, WEEKDAYS, ConfigError, Preference, Qualification,
                   ShiftCount, check_number, group_slots, select_slots)

Slot = namedtuple("Slot", "index day shift weekday week date")


class Problem:
    """One hospital, one period, one set of rules.

    A schedule is a list with one team per slot. A team is a tuple of names,
    or None when the slot has not been decided yet.

    doctors: name -> list of qualifications
    team_sizes: allowed numbers of doctors for every slot, later entries of staffing override earlier ones
    max_saved: LIMIT N asks for N schedules, so at least N of them are always saved
    order: slots with the fewest possible teams go first, so dead ends are found early
    """

    def __init__(self, title, start_date, days, workers, mode, max_saved, doctors, staffing, rules):
        self.title = title
        self.days = check_number("days", days, 1, 366)
        self.workers = check_number("workers", workers, 1, 64)
        self.mode = mode
        self.limit, self.timeout = read_mode(mode)
        self.max_saved = max(check_number("max_saved", max_saved, 1), self.limit or 1)
        self.doctors = dict(doctors)
        self.slots = self.build_slots(datetime.date.fromisoformat(start_date))
        self.team_sizes = [[0]] * len(self.slots)
        for entry in staffing:
            filters = dict(entry)
            count = filters.pop("count", None)
            sizes = count if isinstance(count, list) and count else [count]
            for size in sizes:
                check_number("count", size, 0)
            for slot in select_slots(self.slots, **filters):
                self.team_sizes[slot] = sorted(set(sizes))
        self.rules = [self.build_rule(rule) for rule in rules]
        self.preferences = [rule for rule in self.rules if isinstance(rule, Preference)]
        self.history_rules = [rule for rule in self.rules if not rule.team_only]
        self.candidates = [self.build_candidates(slot.index) for slot in self.slots]
        self.order = sorted(range(len(self.slots)), key=lambda slot: len(self.candidates[slot]))

    def build_slots(self, start):
        """Create a day and a night slot for every day. Weeks run from Monday to Sunday."""
        slots = []
        for day in range(1, self.days + 1):
            date = start + datetime.timedelta(days=day - 1)
            week = (start.weekday() + day - 1) // 7 + 1
            for shift in SHIFTS:
                slots.append(Slot(len(slots), day, shift, WEEKDAYS[date.weekday()], week, date))
        return slots

    def build_rule(self, data):
        """Create the object for one rule and remember its text for messages."""
        parameters = dict(data)
        try:
            rule = RULE_TYPES[parameters.pop("type")](self, **parameters)
        except (KeyError, ConfigError, TypeError) as error:
            raise ConfigError(f"wrong rule {json.dumps(data, ensure_ascii=False)}: {error}")
        rule.text = "rule"
        for name, value in data.items():
            rule.text += f", {name}: {value}"
        return rule

    def build_candidates(self, slot):
        """All teams that satisfy the rules about one single shift."""
        return [team for size in self.team_sizes[slot] for team in combinations(self.doctors, size)
                if all(rule.allows({slot: team}, slot) for rule in self.rules if rule.team_only)]

    def broken_rules(self, schedule):
        """Check a complete schedule from scratch and return the texts of all broken rules."""
        return [rule.text for rule in self.rules
                if not all(rule.allows(schedule, slot.index) for slot in self.slots)]

    def max_shifts(self, doctor, slots, per):
        """The most shifts out of `slots` (one day, week or period) the doctor can work.

        A period is the sum of its weeks and a week is the sum of its days. The method calls
        itself for the smaller parts and then applies the limits for the whole.
        """
        if per == "day":
            most = sum(any(doctor in team for team in self.candidates[slot]) for slot in slots)
        else:
            smaller = {"period": "week", "week": "day"}[per]
            most = sum(self.max_shifts(doctor, part, smaller)
                       for part in group_slots([self.slots[slot] for slot in slots], smaller))
        limits = [rule.max for rule in self.rules if isinstance(rule, ShiftCount)
                  and rule.per == per and doctor in rule.doctors and rule.slots.issuperset(slots)]
        return min([most] + limits)

    def find_contradiction(self):
        """Compare needs with capacity. Return the reason why no schedule can exist, or None."""
        for rule in self.rules:
            if isinstance(rule, ShiftCount):
                for group in rule.groups:
                    if rule.min * len(rule.doctors) > sum(max(self.team_sizes[slot]) for slot in group):
                        return f"{self.group_name(group)}: there are not enough shifts for {rule.text}"
                    for doctor in rule.doctors:
                        if self.max_shifts(doctor, group, rule.per) < rule.min:
                            return f"{self.group_name(group)}: {doctor} cannot reach the minimum of {rule.text}"
        demands = [("doctors", self.doctors, [min(sizes) for sizes in self.team_sizes])]
        for rule in self.rules:
            if isinstance(rule, Qualification):
                needed = [rule.min if slot.index in rule.slots else 0 for slot in self.slots]
                demands.append((f"doctors for {rule.text}", rule.doctors, needed))
        for per in ["day", "week", "period"]:
            for group in group_slots(self.slots, per):
                for what, doctors, needed in demands:
                    need = sum(needed[slot] for slot in group)
                    capacity = sum(self.max_shifts(doctor, group, per) for doctor in doctors)
                    if capacity < need:
                        return (f"{self.group_name(group)}: not enough {what}, "
                                f"{need} places to fill but at most {capacity} can be covered")
        return None

    def group_name(self, group):
        return f"{self.slots[group[0]].date} to {self.slots[group[-1]].date}"


def read_mode(text):
    """'UNLIMITED', 'LIMIT 10' or 'TIMEOUT 30' -> (limit, timeout in seconds)."""
    name, _, number = str(text).partition(" ")
    if text == "UNLIMITED":
        return None, None
    if name in ("LIMIT", "TIMEOUT") and number.isdigit() and int(number) > 0:
        return (int(number), None) if name == "LIMIT" else (None, int(number))
    raise ConfigError(f"mode must be 'UNLIMITED', 'LIMIT N' or 'TIMEOUT X' (seconds), got {text!r}")


def load_problem(path):
    """Read the JSON file. Every mistake in it ends as a ConfigError with a readable text."""
    try:
        with open(path, encoding="utf-8-sig") as file:
            return Problem(**json.load(file))
    except (OSError, TypeError, ValueError, AttributeError) as error:
        raise ConfigError(f"cannot use {path}: {error}")
