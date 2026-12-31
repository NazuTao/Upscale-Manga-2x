import sys
import tempfile
import time
import unittest
from pathlib import Path

from PIL import Image

from app import config, engines, imaging, presets
from app.worker import Worker

SETTINGS = dict(config.DEFAULTS)


def page(path, size=(64, 96), mode="L"):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new(mode, size, "white").save(path)
    return path


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name).resolve()

    def run_worker(self, pairs, **settings):
        events = []
        worker = Worker(pairs, dict(SETTINGS, **settings), lambda *e: events.append(e))
        worker.run()
        return events[-1][1], events


class Paths(Base):
    def test_natural_order_and_output_excluded(self):
        for name in ("10.png", "2.png", "1.png", "_upscaled_2x/1.png"):
            page(self.dir / name)
        items = imaging.collect([self.dir], recursive=True)
        self.assertEqual([s.name for s, _ in items], ["1.png", "2.png", "10.png"])

    def test_same_stem_does_not_collide(self):
        page(self.dir / "1.png")
        page(self.dir / "1.jpg")
        pairs = imaging.plan_outputs(imaging.collect([self.dir]), "", "png")
        self.assertEqual(len({t for _, t in pairs}), 2)

    def test_output_in_source_folder_never_hits_original(self):
        source = page(self.dir / "1.png")
        (_, target), = imaging.plan_outputs(imaging.collect([source]), str(self.dir), "png")
        self.assertNotEqual(target, source)

    def test_foreign_file_is_respected(self):
        source = page(self.dir / "1.png")
        other = page(self.dir / "out" / "1.png", (10, 10))
        self.assertNotEqual(imaging.safe_target(other, source), other)


class Engine(Base):
    """Usa los motores reales y la GPU."""

    def test_engines_complete(self):
        self.assertEqual(engines.verify(), [])

    def test_every_model_and_denoise(self):
        source = page(self.dir / "1.png")
        for number, (model, info) in enumerate(engines.MODELS.items()):
            for denoise in info.denoise:
                target = self.dir / "out" / f"{number}_{denoise}.png"
                counts, events = self.run_worker([(source, target)], model=model, denoise=denoise)
                self.assertEqual(counts["ok"], 1, events)
                with Image.open(target) as image:
                    self.assertEqual((image.size, image.mode), ((128, 192), "L"))
        self.assertEqual(list(self.dir.rglob("*.tmp*")), [])

    def test_presets_are_valid_and_detected(self):
        self.assertTrue(all(presets.is_valid(p) for p in presets.BUILTIN.values()))
        settings = dict(SETTINGS, presets={"mio": dict(presets.BUILTIN["Mejor calidad"],
                                                       format="webp"), "roto": {"model": 1}})
        self.assertNotIn("roto", presets.all_presets(settings))
        settings.update(presets.BUILTIN["Reescalado básico"])
        self.assertEqual(presets.active(settings), "Reescalado básico")
        settings.update(settings["presets"]["mio"])
        self.assertEqual(presets.active(settings), "mio")

    def test_batch_webp_skip_and_bad_page(self):
        for name in ("1.png", "2.png", "10.png"):
            page(self.dir / name, mode="RGB")
        (self.dir / "3.png").write_bytes(b"roto")
        pairs = imaging.plan_outputs(imaging.collect([self.dir]), "", "webp")
        counts, _ = self.run_worker(pairs, format="webp")
        self.assertEqual((counts["ok"], counts["failed"]), (3, 1))
        self.assertEqual(sorted(p.name for p in (self.dir / "_upscaled_2x").iterdir()),
                         ["1.webp", "10.webp", "2.webp"])
        counts, _ = self.run_worker(pairs, format="webp")
        self.assertEqual((counts["skipped"], counts["ok"]), (3, 0))

    def test_cancel_kills_process_and_leaves_no_temp(self):
        source = page(self.dir / "1.png")
        marker = self.dir / "alive.txt"
        script = (f"import time,pathlib,sys\npathlib.Path(sys.argv[1]).write_bytes(b'x')\n"
                  f"time.sleep(3)\npathlib.Path(r'{marker}').write_text('x')")

        def slow(model, denoise, src, raw, **_):
            return [sys.executable, "-c", script, str(raw)]

        events = []
        worker = Worker([(source, self.dir / "out" / "1.png")], dict(SETTINGS),
                        lambda *e: events.append(e), command=slow)
        worker.start()
        time.sleep(1)
        worker.cancel()
        worker.join(5)
        time.sleep(3)
        self.assertTrue(events[-1][1]["cancelled"])
        self.assertFalse(marker.exists())
        self.assertEqual(list(self.dir.rglob("*.tmp*")), [])


if __name__ == "__main__":
    unittest.main()
