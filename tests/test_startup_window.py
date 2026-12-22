"""Replay window changes without launching Steam, HLAE or CS2."""
import sys
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import capture
import startup_window as window


GAME = Path("game/bin/win64/cs2.exe")
WORK, CS2, OTHER = 101, 202, 303


class FakeDesktop:
    def __init__(self):
        self.active = WORK
        self.windows = {h: (h, h+1, h+2) for h in (WORK, CS2, OTHER)}
        self.actions = []
        self.allowed = True

    def front(self):
        return self.active

    def identity(self, hwnd):
        return self.windows.get(hwnd)

    def is_game(self, identity, path):
        return identity == (CS2, CS2+1, CS2+2) and path.name == GAME.name

    def activate(self, hwnd):
        self.actions.append(("activate", hwnd))
        if self.allowed:
            self.active = hwnd
        return self.allowed

    def lower(self, hwnd):
        self.actions.append(("lower", hwnd))
        return True


class StartupTest(unittest.TestCase):
    def setUp(self):
        self.desktop = FakeDesktop()
        factory = patch.object(window, "Desktop", return_value=self.desktop)
        self.desktop_type = factory.start()
        self.addCleanup(factory.stop)
        self.handoff = window.StartupWindow(GAME)

    def test_handoff_once_then_leave_user_in_control(self):
        self.desktop.active = CS2
        self.handoff.poll(7.109)
        self.handoff.poll(7.95)
        self.assertFalse(self.desktop.actions)
        self.handoff.poll(8.016)
        self.handoff.poll(8.062)
        self.desktop.active = CS2
        self.handoff.poll(10)
        self.assertEqual(self.desktop.actions, [("activate", WORK), ("lower", CS2)])
        self.assertEqual(self.handoff.summary(), dict(status="returned", attempts=1, lower_requested=True))

    def test_no_intervention_if_user_switched_or_either_window_changed(self):
        for case in ("other_before", "other_after", "work_closed", "work_reused", "game_reused", "game_hidden"):
            with self.subTest(case=case):
                d = self.desktop_type.return_value = FakeDesktop()
                h = window.StartupWindow(GAME)
                d.active = OTHER if case == "other_before" else CS2
                h.poll(1)
                d.active = OTHER if case == "other_after" else CS2
                if case == "work_closed":
                    del d.windows[WORK]
                if case == "work_reused":
                    d.windows[WORK] = (WORK, 54, 3)
                if case == "game_reused":
                    d.windows[CS2] = (CS2, 95, 4)
                if case == "game_hidden":
                    del d.windows[CS2]
                h.poll(2)
                self.assertFalse(d.actions)

    def test_denied_focus_is_bounded_and_never_buries_the_active_window(self):
        self.desktop.active = CS2
        self.desktop.allowed = False
        for i in range(220):
            self.handoff.poll(i/10)
        self.assertEqual(self.desktop.actions, [("activate", WORK)]*10)
        self.assertEqual(self.handoff.summary()["status"], "unconfirmed")

    def test_no_late_handoff(self):
        self.handoff.poll(20)
        self.desktop.active = CS2
        self.handoff.poll(24)
        self.assertFalse(self.desktop.actions)
        self.assertEqual(self.handoff.status, "not_observed")

    def test_no_desktop_or_api_failure(self):
        self.desktop_type.side_effect = OSError("No desktop")
        self.assertEqual(window.StartupWindow(GAME).status, "unavailable")
        self.desktop.active = CS2
        self.desktop.activate = Mock(side_effect=OSError("focus denied"))
        self.handoff.poll(1)
        self.handoff.poll(2)
        self.assertEqual(self.handoff.status, "unavailable")
        self.assertFalse(self.desktop.actions)

    def test_launch_keeps_one_process_and_waits_for_exit(self):
        self.desktop_type.reset_mock()
        def start(*args, **kwargs):
            self.assertEqual(self.desktop_type.call_count, 1)
            self.desktop.active = CS2
            return loader
        loader = Mock()
        paths = dict(hlae=Path("tools"), cs2=Path("cs2"))
        session = dict(launch_args=["-windowed", "-w", "1920", "-h", "1080"])
        with (patch.object(capture.guard, "game_closed") as closed,
              patch.object(capture.guard, "game_running", side_effect=[True, True, True, True, False]),
              patch.object(capture, "game_path", side_effect=lambda p: p.as_posix()),
              patch.object(capture.subprocess, "Popen", side_effect=start) as popen,
              patch.object(capture.time, "monotonic", side_effect=[0, 7.109, 8.016, 8.062]),
              patch.object(capture.time, "sleep")):
            report = capture.launch(paths, Path("take"), session)
        self.assertEqual(report["status"], "returned")
        self.assertEqual(self.desktop.actions, [("activate", WORK), ("lower", CS2)])
        self.assertEqual(closed.call_count, 2)
        self.assertEqual(popen.call_count, 1)
        command = popen.call_args.args[0][-1]
        self.assertIn("-insecure", command)
        self.assertIn("-sw -w 1920 -h 1080", command)
        self.assertIn("+playdemo take/match.dem", command)
        loader.wait.assert_called_once_with(timeout=20)


if __name__ == "__main__":
    unittest.main()
