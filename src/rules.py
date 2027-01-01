"""Planning rules. Every rule answers one question: is this schedule still allowed?

RULE_TYPES connects the name used in the configuration file with the class.
A new kind of rule needs a new class and one new line there.

Author: Oliver Pecka, school project, AI used for assistance
"""

SHIFTS = ["day", "night"]
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


class ConfigError(Exception):
    """The configuration file contains something that cannot be used."""


def check_values(values, allowed):
    """Return the list unchanged, or raises an error naming the first unknown value."""
    for value in values:
        if value not in allowed:
            raise ConfigError(f"unknown value {value!r}, allowed: {', '.join(allowed)}")
    return values


def check_number(name, value, minimum, maximum=10**9):
    """Return the whole number unchanged, or raise an error."""
    if type(value) is not int or not minimum <= value <= maximum:
        raise ConfigError(f"{name} must be a whole number from {minimum} to {maximum}, got {value!r}")
    return value


def select_slots(slots, shifts=SHIFTS, weekdays=WEEKDAYS, weeks=None, days=None):
    """Return indexes of the slots matching all filters. A missing filter matches everything."""
    check_values(shifts, SHIFTS)
    check_values(weekdays, WEEKDAYS)
    return [slot.index for slot in slots
            if slot.shift in shifts and slot.weekday in weekdays
            and (weeks is None or slot.week in weeks) and (days is None or slot.day in days)]


def group_slots(slots, per):
    """Split slots into lists of indexes: one list per day, per week, or one for the whole period."""
    groups = {}
    for slot in slots:
        key = {"day": slot.day, "week": slot.week, "period": 0}[per]
        groups.setdefault(key, []).append(slot.index)
    return list(groups.values())


class Rule:
    """Common parent. Remembers which doctors and which slots the rule is about.

    team_only is True when the rule looks only at the doctors inside one shift,
    and False when it compares more shifts with each other.
    """

    team_only = True

    def __init__(self, problem, doctors=None, **filters):
        self.all_slots = problem.slots
        self.doctors = set(problem.doctors if doctors is None else check_values(doctors, problem.doctors))
        self.slots = set(select_slots(problem.slots, **filters))

    def allows(self, schedule, slot):
        """Is the schedule still allowed after a team was written into the slot?"""
        return slot not in self.slots or self.allows_team(schedule[slot])

    def count_in(self, team):
        """How many doctors of this rule are in the team."""
        return sum(doctor in self.doctors for doctor in team)


class Unavailable(Rule):
    """The doctors cannot work in the selected slots."""

    def allows_team(self, team):
        return self.count_in(team) == 0


class NotTogether(Rule):
    """At most one of the doctors may be in the same shift."""

    def allows_team(self, team):
        return self.count_in(team) <= 1


class Qualification(Rule):
    """Every selected shift needs at least `min` doctors with the qualification."""

    def __init__(self, problem, qualification, min=1, **filters):
        qualified = [name for name, owned in problem.doctors.items() if qualification in owned]
        super().__init__(problem, qualified, **filters)
        self.min = check_number("min", min, 1)

    def allows_team(self, team):
        return self.count_in(team) >= self.min


class OnlyWith(Rule):
    """The doctors may work only if at least one of the partners is in the same shift."""

    def __init__(self, problem, partners, **filters):
        super().__init__(problem, **filters)
        self.partners = check_values(partners, problem.doctors)

    def allows_team(self, team):
        return self.count_in(team) == 0 or any(partner in team for partner in self.partners)


class Preference(Rule):
    """The doctors would like to work in the selected slots. Never forbids anything."""

    def allows_team(self, team):
        return True

    def unmet(self, slot, team):
        """How many doctors in the team did not get the shift they prefer."""
        return 0 if slot in self.slots else self.count_in(team)


class ShiftCount(Rule):
    """Each of the doctors must have between `min` and `max` shifts per day, week or period."""

    team_only = False

    def __init__(self, problem, per, min=0, max=10**9, **filters):
        super().__init__(problem, **filters)
        self.per = check_values([per], ["day", "week", "period"])[0]
        self.min = check_number("min", min, 0)
        self.max = check_number("max", max, 0)
        self.groups = group_slots([slot for slot in problem.slots if slot.index in self.slots], per)
        self.group_of = {slot: group for group in self.groups for slot in group}

    def allows(self, schedule, slot):
        """Count the shifts of every doctor in the day, week or period that contains the slot.

        A new team can break the maximum only for its own members, but the minimum for anybody.
        The minimum is checked early: when even all empty shifts would not reach it,
        the search does not have to continue.
        """
        if slot not in self.slots:
            return True
        teams = [schedule[index] for index in self.group_of[slot]]
        empty = teams.count(None)
        for doctor in self.doctors if self.min else self.doctors.intersection(schedule[slot]):
            count = sum(doctor in team for team in teams if team)
            if count > self.max or count + empty < self.min:
                return False
        return True


class ForbiddenSequence(Rule):
    """No doctor may have the given shifts on consecutive days, e.g. night and then day."""

    team_only = False

    def __init__(self, problem, sequence, **filters):
        super().__init__(problem, **filters)
        self.sequence = check_values(sequence, SHIFTS + ["work", "any"])

    def worked(self, schedule, doctor, day, kind):
        """Did the doctor work this kind of shift on this day? 'work' means day or night."""
        return kind == "any" or any(
            doctor in (schedule[slot.index] or ()) for slot in self.all_slots[2 * day - 2:2 * day]
            if slot.index in self.slots and kind in (slot.shift, "work"))

    def allows(self, schedule, slot):
        """Try every group of consecutive days that contains the changed day and fits into the period."""
        day, length = self.all_slots[slot].day, len(self.sequence)
        for first in range(day - length + 1, day + 1):
            if first < 1 or first + length - 1 > self.all_slots[-1].day:
                continue
            for doctor in self.doctors.intersection(schedule[slot]):
                if all(self.worked(schedule, doctor, first + i, kind) for i, kind in enumerate(self.sequence)):
                    return False
        return True


RULE_TYPES = {
    "unavailable": Unavailable,
    "not_together": NotTogether,
    "qualification": Qualification,
    "only_with": OnlyWith,
    "preference": Preference,
    "shift_count": ShiftCount,
    "forbidden_sequence": ForbiddenSequence,
}
