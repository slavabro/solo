"""The images a start carries (engine/attachments.py), unit tier: what is accepted (by the bytes' signature), how a
value and the CLI's files are read, the names they are kept under, what the run's record says of them, how they are
staged at accept and moved into the run's folder (references in the start, never the bytes), and the engine's own
limits: `image_bytes` in all, and as many references as Temporal's error size takes."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from factory_runtime.temporal.converter import data_converter

from engine import attachments
from engine.factory import outputs
from engine.models import FlowInput, FlowRef, Image

# the smallest heads each accepted type is told by, and a body after them
PNG = b"\x89PNG\r\n\x1a\n" + b"p" * 40
JPEG = b"\xff\xd8\xff\xe0" + b"j" * 40
GIF = b"GIF89a" + b"g" * 40
WEBP = b"RIFF" + (44).to_bytes(4, "little") + b"WEBPVP8 " + b"w" * 32
WAV = b"RIFF" + (44).to_bytes(4, "little") + b"WAVEfmt " + b"a" * 32  # a RIFF that is not an image


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def value(*items: tuple[str, bytes]) -> str:
    return json.dumps([{"name": n, "data": b64(raw)} for n, raw in items])


def image(name: str, raw: bytes = PNG) -> Image:
    return Image(name=name, type=attachments.kind_of(raw), size=len(raw), file="")


def decoded(name: str, raw: bytes = PNG) -> attachments.Decoded:
    return attachments.Decoded(image(name, raw), raw)


def start(**over: object) -> FlowInput:
    base: dict[str, object] = dict(ref=FlowRef(repo="/r", project_id="o/r", process="task-intake"), target="project",
                                   trigger="manual", data={"action": "task.capture", "ask": "match this screen"})
    return FlowInput(**{**base, **over})  # type: ignore[arg-type]


class Accepted(unittest.TestCase):
    def test_each_type_is_told_by_its_bytes_and_anything_else_is_refused(self):
        for raw, kind in ((PNG, "image/png"), (JPEG, "image/jpeg"), (GIF, "image/gif"), (WEBP, "image/webp")):
            self.assertEqual(attachments.kind_of(raw), kind)
            [got] = attachments.parse(value(("x", raw)))
            self.assertEqual(got.image.type, kind)
        for raw in (WAV, b"plain words", b""):
            self.assertEqual(attachments.kind_of(raw), "")
        with self.assertRaises(ValueError) as caught:
            attachments.parse(value(("sound.webp", WAV)))
        self.assertIn("sound.webp: only PNG, JPEG, GIF and WebP", str(caught.exception))

    def test_the_bytes_say_the_type_not_the_name(self):
        [got] = attachments.parse(value(("shot.jpg", PNG)))
        self.assertEqual((got.image.name, got.image.type, got.image.size, got.raw),
                         ("shot.jpg", "image/png", len(PNG), PNG))

    def test_a_bad_value_is_refused_in_words(self):
        for bad, said in (("not json", "not a list"), ('{"name": "a"}', "not a list"),
                          ('[{"name": "a"}]', "needs a name and its data"), ("[3]", "needs a name and its data"),
                          (json.dumps([{"name": "a.png", "data": "***"}]), "a.png: its data is not base64")):
            with self.assertRaises(ValueError) as caught:
                attachments.parse(bad)
            self.assertIn(said, str(caught.exception), bad)
        self.assertEqual(attachments.parse("  "), [])

    def test_one_bad_image_refuses_the_whole_value_naming_it(self):
        with self.assertRaises(ValueError) as caught:
            attachments.parse(value(("good.png", PNG), ("notes.txt", b"plain words")))
        self.assertIn("notes.txt", str(caught.exception))
        self.assertNotIn("good.png", str(caught.exception))

    def test_a_name_is_kept_without_its_folders(self):
        [got] = attachments.parse(value(("../../etc/shot.png", PNG)))
        self.assertEqual(got.image.name, "shot.png")

    def test_a_name_that_would_be_hidden_empty_or_hold_control_characters_is_made_safe(self):
        for given, kept in ((".png", "image.png"), ("", "image"), ("  ", "image"), ("a\x00b\nc.png", "abc.png"),
                            ("C:\\shots\\win.png", "win.png")):
            [got] = attachments.parse(value((given, PNG)))
            self.assertEqual(got.image.name, kept, repr(given))


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        env = mock.patch.dict(os.environ, {"FACTORY_ENGINE_STATE": str(self.base / "state")})
        env.start()
        self.addCleanup(env.stop)

    def test_the_cli_reads_files_into_the_value_and_refuses_one_it_cannot_read_naming_it(self):
        shot = self.base / "shot.jpg"
        shot.write_bytes(PNG)  # a PNG under a .jpg name
        [got] = attachments.parse(attachments.from_files([str(shot)]))
        self.assertEqual((got.image.name, got.image.type, got.raw), ("shot.jpg", "image/png", PNG))
        gone = str(self.base / "gone.png")
        with self.assertRaises(ValueError) as caught:
            attachments.from_files([str(shot), gone])
        self.assertIn(gone, str(caught.exception))

    def test_names_are_distinct_on_a_case_insensitive_disk_and_carry_their_types_suffix(self):
        for given in (["shot.png", "shot.png", "shot-2.png"], ["Shot.PNG", "shot.png"], ["a.png", "a.png", "a.png"],
                      ["", "x"], ["photo.jpg", "photo.jpg"]):
            images = [image(n) for n in given]
            made = attachments.names(images, 255)
            self.assertEqual(len(made), len(images), given)
            self.assertEqual(len({m.casefold() for m in made}), len(made), made)
            self.assertTrue(all(m.endswith(".png") for m in made), made)  # every image here is a PNG
        self.assertEqual(attachments.names([image("photo.jpg", GIF)], 255), ["photo.gif"])
        self.assertEqual(attachments.names([image(".png")], 255), ["image.png"])  # never a hidden file

    def test_a_long_name_is_cut_to_the_disks_limit_leaving_room_for_the_suffix_and_the_counter(self):
        long = "é" * 200 + ".png"  # 400 bytes of stem in UTF-8: over any file-name limit
        images = [image(long), image(long), image(long, GIF)]
        made = attachments.names(images, 255)
        self.assertEqual(len({m.casefold() for m in made}), 3, made)
        self.assertTrue(all(len(m.encode()) <= 255 for m in made), [len(m.encode()) for m in made])
        self.assertEqual([m.rsplit(".", 1)[1] for m in made], ["png", "png", "gif"])
        refs = attachments.stage("u-long", "flow/o/r/p/x", [decoded(long), decoded(long), decoded(long, GIF)])
        self.assertEqual(sorted(p.name for p in outputs.uploads("u-long").iterdir()),  # the disk takes every name
                         sorted([*(r.file for r in refs), attachments.MARKER]))
        self.assertTrue(all(len(r.name.encode()) <= 255 for r in refs))  # the name a person reads is cut to it too

    def test_stage_then_promote_moves_each_file_into_the_runs_folder_once_and_twice_is_safe(self):
        given = [decoded("shot.png", PNG), decoded("Shot.PNG", PNG), decoded("shot-2.png", JPEG)]
        refs = attachments.stage("u1", "flow/o/r/task-intake/k", given)
        staged = outputs.uploads("u1")
        self.assertEqual((staged / attachments.MARKER).read_text(), "flow/o/r/task-intake/k")  # who owns the folder
        self.assertEqual([(r.name, r.type, r.size) for r in refs], [(d.image.name, d.image.type, d.image.size)
                                                                    for d in given])
        self.assertEqual(len({r.file.casefold() for r in refs}), 3)
        attachments.promote("r-1", "u1", refs)
        folder = outputs.given_images("r-1")
        self.assertTrue(folder.is_relative_to(outputs.root() / "r-1"))
        self.assertEqual(sorted((folder / r.file).read_bytes() for r in refs), sorted([PNG, PNG, JPEG]))
        self.assertFalse(staged.exists())  # the staged folder goes once its files are home
        before = sorted((f.name, f.stat().st_mtime_ns) for f in folder.iterdir())
        attachments.promote("r-1", "u1", refs)  # an activity's retry: the files are there at their sizes
        self.assertEqual(sorted((f.name, f.stat().st_mtime_ns) for f in folder.iterdir()), before)
        attachments.promote("r-2", "", [])
        self.assertFalse(outputs.given("r-2").exists())  # given none: nothing made

    def test_a_file_in_neither_the_staged_nor_the_runs_folder_is_said_naming_it_before_the_run_is_recorded(self):
        refs = attachments.stage("u2", "flow/o/r/p/k", [decoded("shot.png"), decoded("basket.png")])
        self.assertEqual(attachments.unkept("", "u2", refs), "")  # all staged
        (outputs.uploads("u2") / refs[1].file).unlink()
        self.assertEqual(attachments.unkept("", "u2", refs),
                         "basket.png was not kept with this run; start it again with the image.")
        self.assertEqual(attachments.unkept("", "", refs[:1]), outputs.NOT_KEPT.format(name="shot.png"))  # no folder
        attachments.promote("r-3", "u2", refs)  # one gone since the check: the rest move, and nothing raises
        self.assertEqual(attachments.unkept("r-3", "", refs[:1]), "")  # a retry finds it in the run's folder
        self.assertIn("basket.png", attachments.unkept("r-3", "", refs))

    def test_a_start_recorded_before_references_is_written_as_it_was_then(self):
        attachments.keep_old("r-old", [{"name": "shot.png", "type": "image/png", "data": b64(PNG)}])
        self.assertEqual([f.read_bytes() for f in outputs.given_images("r-old").iterdir()], [PNG])
        files, problem = outputs.restore_images("r-old", "")  # no record: the folder's files, as that build left them
        self.assertEqual(([f.read_bytes() for f in files], problem), ([PNG], ""))
        attachments.keep_old("r-none", [])
        self.assertFalse(outputs.given("r-none").exists())

    def test_discard_removes_a_staged_folder_and_staged_lists_them(self):
        attachments.stage("u3", "flow/o/r/p/a", [decoded("a.png")])
        attachments.stage("u4", "flow/o/r/p/b", [decoded("b.png")])
        self.assertEqual(list(attachments.staged()), ["u3", "u4"])
        attachments.discard("u3")
        attachments.discard("")  # no folder named: nothing to do
        self.assertEqual(list(attachments.staged()), ["u4"])

    def test_the_record_says_names_types_and_sizes_never_the_bytes(self):
        images = [image("shot.png", PNG), image("photo.jpg", JPEG)]
        said = attachments.summary(images)  # from the references alone
        self.assertEqual(json.loads(said), [{"name": "shot.png", "type": "image/png", "size": len(PNG)},
                                            {"name": "photo.jpg", "type": "image/jpeg", "size": len(JPEG)}])
        self.assertNotIn(b64(PNG), said)


class Sweep(unittest.TestCase):
    """The upkeep pass removes a staged folder no start owns (activities/upkeep.py `sweep_uploads`): its marked workflow
    is unknown to Temporal or closed, or it has no marker. One whose workflow is open, whose lock `act` holds, or whose
    workflow Temporal could not tell about stays: what can't be told is never removed."""

    setUp = Files.setUp

    def test_an_orphan_goes_and_an_owned_one_stays(self):
        from temporalio.client import WorkflowExecutionStatus
        from temporalio.service import RPCError, RPCStatusCode
        from engine.activities import upkeep
        from engine.factory import locks

        answers = {"wf-open": WorkflowExecutionStatus.RUNNING, "wf-closed": WorkflowExecutionStatus.COMPLETED,
                   "wf-unknown": RPCError("not found", RPCStatusCode.NOT_FOUND, b""),
                   "wf-unanswered": RPCError("unavailable", RPCStatusCode.UNAVAILABLE, b""),
                   "wf-held": WorkflowExecutionStatus.COMPLETED}

        class Client:
            def get_workflow_handle(self, workflow_id: str) -> object:
                class Handle:
                    async def describe(self) -> object:
                        got = answers[workflow_id]
                        if isinstance(got, Exception):
                            raise got
                        return mock.Mock(status=got)
                return Handle()

        for upload in ("open", "closed", "unknown", "unanswered", "held"):
            attachments.stage(upload, f"wf-{upload}", [decoded(f"{upload}.png")])
        outputs.uploads("unmarked").mkdir(parents=True)  # a crash before the marker: nothing can own it
        with locks.held(attachments.lock_of("held")):  # `act` between staging and starting
            gone = asyncio.run(upkeep.sweep_uploads(Client()))  # type: ignore[arg-type]
        self.assertEqual(gone, 3)
        self.assertEqual(list(attachments.staged()), ["held", "open", "unanswered"])

    def test_the_upkeep_pass_runs_the_sweep_after_the_signals_and_its_failure_never_stops_them(self):
        """`send_missed`, the upkeep pass's activity that holds the client, sweeps after it has told the waiting runs;
        a sweep that fails is logged, and the runs told are still its answer."""
        from temporalio.service import RPCError, RPCStatusCode
        from engine import ops
        from engine.activities import flows as flow_acts, upkeep
        from engine.settings import EngineSettings

        class Client:
            def get_workflow_handle(self, workflow_id: str) -> object:
                class Handle:
                    async def describe(self) -> object:
                        raise RPCError("not found", RPCStatusCode.NOT_FOUND, b"")
                return Handle()

        seen: list[list[str]] = []  # what was staged as each pass told the runs

        async def told(client: object, settings: object) -> list[str]:
            seen.append(list(attachments.staged()))
            return ["r-1"]

        async def owed(client: object, settings: object) -> dict[str, object]:
            return {}

        acts = flow_acts.FlowActivities(Client(), EngineSettings())  # type: ignore[arg-type]
        attachments.stage("orphan", "wf-gone", [decoded("orphan.png")])
        with mock.patch.object(flow_acts, "send_owed", owed), mock.patch.object(ops, "tell_waiters", told):
            self.assertEqual(asyncio.run(acts.send_missed()), ["r-1"])
            self.assertEqual(list(attachments.staged()), [])  # the orphan went, in the pass
            with mock.patch.object(upkeep, "sweep_uploads", side_effect=OSError("the lock folder can't be made")), \
                    self.assertLogs(flow_acts.log, "WARNING") as said:
                self.assertEqual(asyncio.run(acts.send_missed()), ["r-1"])
        self.assertEqual(seen, [["orphan"], []])  # the first pass told the runs before it swept
        self.assertIn("the lock folder can't be made", said.output[0])


def payload(start_: FlowInput, error_bytes: int) -> bytes:
    """The start as the client serializes it, before compression."""
    return data_converter(error_bytes, error_bytes).payload_converter.to_payloads([start_])[0].SerializeToString()


def with_refs(start_: FlowInput, refs: list[Image]) -> FlowInput:
    """The start as `actions.start_input` makes it: the references once, in `images`, and a staged folder's id."""
    return start_.model_copy(update={"images": refs, "upload": attachments.new_upload()})


class Limits(unittest.TestCase):
    def test_the_largest_allowed_start_fits_temporals_error_size_and_one_more_reference_would_not(self):
        error = 20_000  # small, so the count is small: the bound is the same at the server's own 2 MiB
        most = attachments.count_room(start(), error, 255)
        self.assertGreater(most, 1)
        worst = Image(name='"' * 255, type="image/webp", size=2**63, file='"' * 255)  # JSON grows `"` the most
        self.assertLessEqual(len(payload(with_refs(start(), [worst] * most), error)), error)
        self.assertGreater(len(payload(with_refs(start(), [worst] * (most + 1)), error)), error)
        self.assertEqual(attachments.count_room(start(), 10, 255), 0)  # no room at all: none
        longer = start(data={"action": "task.capture", "ask": "match this screen" + "!" * 5000})
        self.assertLess(attachments.count_room(longer, error, 255), most)  # the words take their room

    def test_the_start_holds_references_whose_size_does_not_grow_with_the_images(self):
        settings_bytes = 24 * 1024 * 1024
        small, large = image("a.png", PNG), image("a.png", PNG).model_copy(update={"size": settings_bytes})
        sizes = [len(payload(with_refs(start(), [i.model_copy(update={"file": "a.png"})]), 2**21))
                 for i in (small, large)]
        self.assertLess(sizes[1] - sizes[0], 10)  # only the size's digits differ: no bytes travel
        self.assertNotIn(b64(PNG).encode(), payload(with_refs(start(), [small]), 2**21))

    def test_over_the_bytes_or_the_count_is_refused_in_the_screens_words_measured_as_the_screen_measures(self):
        two = [decoded("small.png", PNG), decoded("Screenshot 09.14.png", PNG + b"x" * 300)]
        used = sum(attachments.room(d.image.size) for d in two)  # each image's base64, as the script counts it
        room = attachments.room(1_500_000)
        self.assertEqual(attachments.limit_problem(two, room - used, 1_500_000, 2), "")  # at the room, with the words
        # 1,500,000 raw bytes; / 1,048,576 = 1.43 → "1.4 MB": the largest image named, the limit as a file's size
        self.assertEqual(attachments.limit_problem(two, room - used + 1, 1_500_000, 2),
                         "Screenshot 09.14.png does not fit: the images may be about 1.4 MB in all, with the words. "
                         "Use a smaller or cropped image.")
        # raw images and words over `image_bytes`, yet within the room the screen counts: the screen sends it, so
        # `act` takes it
        words = 1_500_000 - sum(d.image.size for d in two) + 1
        self.assertLessEqual(used + words, room)
        self.assertEqual(attachments.limit_problem(two, words, 1_500_000, 2), "")
        self.assertEqual(attachments.limit_problem(two, 0, 1_500_000, 1),
                         "Screenshot 09.14.png: no more than 1 images can be added at once.")  # the first left out

    def test_the_room_and_the_body_follow_the_setting(self):
        self.assertEqual(attachments.room(3), 4)
        self.assertEqual(attachments.room(4), 8)  # base64 pads a partial group
        self.assertEqual(attachments.body_bytes(3), 12)  # each base64 byte may be `%2B`: three in a form
        self.assertEqual(attachments.room_words(attachments.room(1_500_000)), "1.4 MB")

    def test_the_screens_words_are_these_with_the_name_left_for_its_script(self):
        words = attachments.words(attachments.room(1_500_000), 1)
        self.assertEqual(words.room, "1.4 MB")
        self.assertEqual(words.too_big.replace("{name}", "big.png"),
                         attachments.limit_problem([decoded("big.png", PNG + b"x" * 1_500_000)], 0, 1_500_000, 1))
        self.assertEqual(words.too_many.replace("{name}", "b.png"),
                         attachments.limit_problem([decoded("a.png"), decoded("b.png")], 0, 1_500_000, 1))
        with self.assertRaises(ValueError) as caught:
            attachments.parse(value(("notes.txt", b"plain words")))
        self.assertEqual(words.wrong_type.replace("{name}", "notes.txt"), f"{caught.exception}.")

    def test_the_disks_own_name_limit_is_read(self):
        self.assertGreaterEqual(attachments.name_max(), 14)  # POSIX's least _POSIX_NAME_MAX


if __name__ == "__main__":
    unittest.main()
