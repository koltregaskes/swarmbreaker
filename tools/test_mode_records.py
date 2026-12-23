"""Local mode records: reset, and no cross-mode score copy into Classic (KOL-7017).

Runs headless: python -m unittest tools.test_mode_records   (from the repo root)
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.pop("SWARMBREAKER_HEADLESS_SMOKE_TEST", None)
os.environ.pop("BUGBLASTER_HEADLESS_SMOKE_TEST", None)

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import main  # noqa: E402


class ModeRecordTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="swarmbreaker-records-test-")
        self.addCleanup(folder.cleanup)
        patcher = mock.patch.multiple(
            main,
            DATA_DIR=folder.name,
            HIGH_SCORE_PATH=os.path.join(folder.name, "highscore.json"),
            SETTINGS_PATH=os.path.join(folder.name, "settings.json"),
            PROFILE_PATH=os.path.join(folder.name, "profile.json"),
            LEGACY_HIGH_SCORE_PATH=os.path.join(folder.name, "legacy-highscore.json"),
            LEGACY_SETTINGS_PATH=os.path.join(folder.name, "legacy-settings.json"),
            LEGACY_PROFILE_PATH=os.path.join(folder.name, "legacy-profile.json"),
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def finished_run(self, mode_id, score):
        game = main.Game()
        game.sound_enabled = False
        game.start_run(mode_id, skip_briefing=True)
        game.add_points(score)
        game.play_frames = 3600
        game.enter_game_over("abandoned")
        return game

    def select(self, game, mode_id):
        game.game_phase = "mode_select"
        game.mode_select_index = game.mode_ids.index(mode_id)

    def test_time_attack_score_does_not_appear_under_classic(self):
        self.finished_run("time_attack", 6933)
        reloaded = main.Game()
        self.assertEqual(reloaded.mode_record("time_attack")["best_score"], 6933)
        self.assertEqual(reloaded.mode_record("classic")["best_score"], 0)
        self.assertEqual(reloaded.high_score, 6933)

    def test_closing_mid_run_keeps_score_under_its_mode(self):
        game = main.Game()
        game.sound_enabled = False
        game.start_run("time_attack", skip_briefing=True)
        game.add_points(6933)
        game.play_frames = 3600
        game.running = False
        game.run()
        reloaded = main.Game()
        self.assertEqual(reloaded.mode_record("time_attack")["best_score"], 6933)
        self.assertEqual(reloaded.mode_record("classic")["best_score"], 0)

    def test_failed_profile_write_never_files_score_under_classic(self):
        real_replace = os.replace
        for failures, kept in ((1, 6933), (99, 0)):
            with self.subTest(failures=failures):
                for name in (main.PROFILE_PATH, main.HIGH_SCORE_PATH):
                    Path(name).unlink(missing_ok=True)
                left = [failures]

                def refuse(source, target):
                    if target == main.PROFILE_PATH and left[0]:
                        left[0] -= 1
                        raise OSError("disk refused")
                    real_replace(source, target)

                with mock.patch.object(main.os, "replace", refuse):
                    game = self.finished_run("time_attack", 6933)
                    game.shutdown()
                reloaded = main.Game()
                self.assertEqual(reloaded.mode_record("classic")["best_score"], 0)
                self.assertEqual(reloaded.mode_record("time_attack")["best_score"], kept)
                self.assertFalse(list(Path(main.DATA_DIR).glob("*.tmp")))

    def test_old_high_score_only_save_still_seeds_classic(self):
        Path(main.HIGH_SCORE_PATH).write_text('{"high_score": 500}', encoding="utf-8")
        self.assertEqual(main.Game().mode_record("classic")["best_score"], 500)

    def test_reset_needs_two_presses_and_survives_reload(self):
        self.finished_run("classic", 1200)
        game = self.finished_run("time_attack", 6933)
        self.select(game, "time_attack")
        game.handle_keydown(main.pygame.K_DELETE)
        game.draw_mode_select_screen()
        self.assertEqual(game.mode_record("time_attack")["best_score"], 6933)
        game.handle_keydown(main.pygame.K_DELETE)

        for current in (game, main.Game()):
            self.assertEqual(current.mode_record("time_attack"), current.default_mode_record())
            self.assertEqual(current.mode_record("classic")["best_score"], 1200)
            self.assertEqual(current.high_score, 1200)
            self.assertEqual({e["mode_id"] for e in current.profile["recent_runs"]}, {"classic"})

    def test_reset_of_only_played_mode_does_not_resurrect_score(self):
        game = self.finished_run("time_attack", 6933)
        self.select(game, "time_attack")
        game.handle_keydown(main.pygame.K_BACKSPACE)
        game.handle_keydown(main.pygame.K_BACKSPACE)
        reloaded = main.Game()
        self.assertEqual(reloaded.high_score, 0)
        self.assertEqual(reloaded.mode_record("classic")["best_score"], 0)

    def test_any_other_key_cancels_a_pending_reset(self):
        game = self.finished_run("classic", 1200)
        self.select(game, "classic")
        for cancel in ((main.pygame.K_DOWN, main.pygame.K_UP), (main.pygame.K_m,)):
            game.handle_keydown(main.pygame.K_DELETE)
            self.assertEqual(game.reset_pending_mode_id, "classic")
            for key in (*cancel, main.pygame.K_DELETE):
                game.handle_keydown(key)
            self.assertEqual(game.mode_record("classic")["best_score"], 1200)
            game.handle_keydown(main.pygame.K_UP)
            game.handle_keydown(main.pygame.K_DOWN)

    def test_reset_that_cannot_save_changes_nothing(self):
        self.finished_run("classic", 1200)
        real_replace = os.replace
        for blocked in (main.HIGH_SCORE_PATH, main.PROFILE_PATH):
            with self.subTest(blocked=os.path.basename(blocked)):
                game = self.finished_run("time_attack", 6933)

                def refuse(source, target):
                    if target == blocked:
                        raise OSError("disk refused")
                    real_replace(source, target)

                self.select(game, "time_attack")
                with mock.patch.object(main.os, "replace", refuse):
                    game.handle_keydown(main.pygame.K_DELETE)
                    game.handle_keydown(main.pygame.K_DELETE)
                game.draw_mode_select_screen()
                self.assertTrue(game.reset_failed)
                for current in (game, main.Game()):
                    self.assertEqual(current.mode_record("time_attack")["best_score"], 6933)
                    self.assertEqual(current.mode_record("classic")["best_score"], 1200)
                    self.assertEqual(current.high_score, 6933)


if __name__ == "__main__":
    unittest.main()
