"""Hospital shift planner: the console the user works with.

Worker processes import this file again when they start. The condition at the end of the
file stops them from opening another console.

Author: Oliver Pecka, school project, AI used for assistance
"""

from coordinator import Run
from journal import RUNS_FOLDER, read_run
from problem import load_problem
from rules import ConfigError, select_slots

HELP = """\
load FILE   choose and check a configuration file, e.g. load config/vo1.json
start       read the configuration file again and start the search
status      show the state of the search and of every worker
pause       pause all workers until resume
resume      continue a paused search
restart     end the current search and start it from the beginning with the current file
show N      show the found schedule number N as a table
substitute N DAY SHIFT DOCTOR
            who can replace the doctor in schedule N, e.g. substitute 1 3 night Adam
log         list all runs
log N       show what the threads and processes did in run N
quit        end the whole application with all its threads and processes
help        show this list"""


class Console:
    """Reads commands from the user and calls the matching method."""

    def __init__(self):
        self.config_path = None
        self.run = None

    def loop(self):
        """Wait for commands until quit, closed input or Ctrl+C.

        The search runs in other processes, so the console is never blocked.
        A mistake in a command prints an error and the application continues.
        """
        print("Hospital shift planner. Type help for the list of commands.")
        while True:
            try:
                command, _, argument = input("> ").strip().partition(" ")
                if command == "quit":
                    break
                self.execute(command, argument.strip())
            except (EOFError, KeyboardInterrupt):
                break
            except IndexError:
                print("Error: there is nothing with this number.")
            except (ConfigError, ValueError, OSError) as error:
                print(f"Error: {error}. Type help for the list of commands.")
        if self.run:
            self.run.stop_and_wait()

    def execute(self, command, argument):
        """Call the method that belongs to the command."""
        if command == "help":
            print(HELP)
        elif command == "load":
            self.load(argument)
        elif command == "start":
            self.start()
        elif command == "restart":
            self.restart()
        elif command == "status":
            print(self.run.status() if self.run else "Nothing has been started yet.")
        elif command == "pause":
            self.pause()
        elif command == "resume":
            self.resume()
        elif command == "show":
            self.show(argument)
        elif command == "substitute":
            self.substitute(argument)
        elif command == "log":
            self.log(argument)
        elif command != "":
            print(f"Unknown command: {command}. Type help.")

    def load(self, path):
        problem = load_problem(path)
        self.config_path = path
        print(f"Loaded {problem.title}: {problem.days} days, {len(problem.doctors)} doctors, "
              f"{len(problem.rules)} rules, mode {problem.mode}, {problem.workers} workers. Type start.")

    def start(self):
        if self.run and self.run.state() != "finished":
            print("The search is already running. Use restart to begin again.")
        else:
            self.restart()

    def restart(self):
        """End the current search and start again with the current content of the file.

        The file is read first, so a mistake in it does not end the search that is running.
        """
        if not self.config_path:
            raise ConfigError("no configuration, use load FILE first")
        problem = load_problem(self.config_path)
        if self.run:
            self.run.stop_and_wait()
        self.run = Run(problem, self.config_path, self.announce)
        print("Search started. Commands: status, pause, resume, restart, quit")

    def announce(self, run):
        """Called by the monitor thread when the search ends by itself."""
        print(f"\n{run.summary()}\n> ", end="", flush=True)

    def pause(self):
        if self.run and self.run.state() == "running":
            self.run.pause()
            print("Paused. Type resume to continue.")
        else:
            print("There is no running search.")

    def resume(self):
        if self.run and self.run.state() == "paused":
            self.run.resume()
            print("Resumed.")
        else:
            print("There is no paused search.")

    def get_schedule(self, number):
        """Return the saved schedule with the given number, counted from 1."""
        if not self.run or not 1 <= int(number) <= len(self.run.schedules):
            raise ValueError("there is no schedule with this number")
        return self.run.schedules[int(number) - 1]

    def show(self, number):
        """Print one line per day. The night shift always follows the day shift of the same day."""
        schedule = self.get_schedule(number)
        print(f"{'Day':<5}{'Date':<16}{'Day shift':<30}Night shift")
        for slot in self.run.problem.slots:
            if slot.shift == "day":
                day_team, night_team = schedule[slot.index], schedule[slot.index + 1]
                print(f"{slot.day:<5}{slot.weekday} {slot.date}  {', '.join(day_team):<30}{', '.join(night_team)}")

    def substitute(self, arguments):
        """Try to put every other doctor in the place of the absent one and check all rules."""
        number, day, shift, absent = arguments.split(maxsplit=3)
        schedule, problem = self.get_schedule(number), self.run.problem
        slot = select_slots(problem.slots, shifts=[shift], days=[int(day)])[0]
        if absent not in schedule[slot]:
            raise ValueError(f"{absent} does not work in this shift")
        for doctor in problem.doctors:
            if doctor not in schedule[slot]:
                changed = list(schedule)
                changed[slot] = [doctor if name == absent else name for name in schedule[slot]]
                broken = problem.broken_rules(changed)
                print(f"{doctor}: " + ("breaks " + ", ".join(broken) if broken else "CAN SUBSTITUTE"))

    def log(self, number):
        runs = sorted(RUNS_FOLDER.glob("*"))
        if number:
            print("\n".join(read_run(runs[int(number) - 1])))
            return
        for index, folder in enumerate(runs, start=1):
            finished = any("RUN FINISHED" in line for line in read_run(folder))
            print(f"{index}. {folder.name} {'finished' if finished else 'RUNNING OR INTERRUPTED'}")


if __name__ == "__main__":
    Console().loop()
