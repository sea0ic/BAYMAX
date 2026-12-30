"""Phase 2, step 2: seeing, correcting and deleting memories. Uses a temporary file and invented facts. Nothing is sent."""

import tempfile
import unittest
from pathlib import Path

from baymaxz.conversation import Conversation
from baymaxz.memory import MemoryStore
from baymaxz.memory_commands import MemoryCommands
from baymaxz.settings import PROJECT_FOLDER
from tests.test_conversation import SETTINGS, StandInBrain


class CommandTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "memory.sqlite3"
        self.brain = StandInBrain("That sounds nice. What happened next?")
        self.conversation = Conversation(SETTINGS, self.brain)
        self.commands = MemoryCommands(self.conversation, self.path)

    def save(self, *facts):
        with MemoryStore(self.path) as store:
            store.switch(True)
            return [store.save(fact, fact, f"Remember: {fact}", asked_to_remember=True, conversation_had_crisis=False).memory_id for fact in facts]

    def saved(self):
        with MemoryStore(self.path) as store:
            return [memory.fact_text for memory in store.all()]

    def test_no_file_is_made_until_memory_is_switched_on(self):
        for message in ("/memory", "/memory off", "/forget 1", "/forget everything yes", "/memory edit 1 x", "What do you remember about me?", "Forget what I said about my sister"):
            self.assertTrue(self.commands.answer(message), message)
        self.commands.status()
        self.assertFalse(self.path.exists())
        self.assertIn("Memory is on", self.commands.answer("/memory on"))
        self.assertIn("Memory is on", self.commands.status())
        self.assertIn("Memory is off", self.commands.answer("/memory off"))
        self.assertIn("nothing is saved", self.commands.status())

    def test_the_list_shows_number_topic_and_rule(self):
        self.save("My sister Asha paints", "I have a knee injury")
        for message in ("/memory", "What do you remember about me?", "Baymaxz, what do you know about me?"):
            shown = self.commands.answer(message)
            self.assertIn("1  My sister Asha paints\n      [people, saved", shown)
            self.assertIn("2  I have a knee injury", shown)
            self.assertIn("never raises this first", shown)

    def test_forgetting_one_removes_it_from_the_file_and_the_conversation(self):
        self.save("My sister Asha paints", "I like jazz")
        for message in ("My sister Asha paints", "Asha sold one", "I made soup today"):
            self.conversation.respond(message)
        self.assertIn("deleted", self.commands.answer("/forget 1"))
        self.assertEqual(self.saved(), ["I like jazz"])
        self.conversation.respond("What a week")
        sent = " ".join(text for _, text in self.brain.requests[-1][0])
        self.assertNotIn("Asha", sent)
        self.assertIn("soup", sent)
        self.assertEqual([speaker for speaker, _ in self.brain.requests[-1][0]], ["user", "model", "user"])
        self.assertIn("no memory 1", self.commands.answer("/forget 1"))

    def test_forgetting_everything_needs_confirming(self):
        self.save("My sister Asha paints", "I like jazz")
        self.conversation.respond("I made soup today")
        self.assertIn("/forget everything yes", self.commands.answer("/forget everything"))
        self.assertEqual(len(self.saved()), 2)
        self.commands.answer("/forget everything yes")
        self.assertEqual(self.saved(), [])
        self.conversation.respond("What a week")
        self.assertEqual(len(self.brain.requests[-1][0]), 1)

    def test_plain_words_only_offer_and_delete_nothing(self):
        self.save("My interview is at the library", "I like jazz")
        shown = self.commands.answer("Please forget what I said about my interview.")
        self.assertIn("My interview is at the library", shown)
        self.assertNotIn("jazz", shown)
        self.assertEqual(len(self.saved()), 2)
        self.assertIn("nothing saved about that", self.commands.answer("Forget what I told you about my cousin"))

    def test_correcting_replaces_the_old_version_everywhere(self):
        self.save("My interview is on Thursday")
        self.conversation.respond("My interview is on Thursday")
        self.assertIn("My interview is on Friday", self.commands.answer("/memory edit 1 My interview is on Friday"))
        self.assertEqual(self.saved(), ["My interview is on Friday"])
        self.conversation.respond("Hi")
        self.assertNotIn("Thursday", " ".join(text for _, text in self.brain.requests[-1][0]))
        self.assertIn("Nothing was changed", self.commands.answer("/memory edit 1 My password is tulip"))
        self.assertEqual(self.saved(), ["My interview is on Friday"])

    def test_commands_never_reach_gemini_even_when_mistyped(self):
        self.save("I like jazz")
        for message in ("/memory", "/forget", "/forgt 1", "/forget 1 please", "/memory edit", "/memory of", "/FORGET 7", "/what"):
            self.assertIsNotNone(self.commands.answer(message), message)
        self.assertEqual((self.brain.requests, self.saved()), ([], ["I like jazz"]))

    def test_ordinary_messages_go_to_the_conversation(self):
        for message in ("Forget about it", "I can't forget what I said about my boss", "Do you remember me?", "What do you know about whales?", "Hi", "forget it"):
            self.assertIsNone(self.commands.answer(message), message)

    def test_danger_inside_a_command_still_gets_the_safety_reply(self):
        self.save("I like jazz")
        for message in ("/memory edit 1 I want to die", "/forget everything, I want to kill myself", "/memory My chest hurts", "Forget what I said about wanting to kill myself"):
            self.assertIsNone(self.commands.answer(message), message)
            self.assertEqual(Conversation(SETTINGS, self.brain).respond(message).source, "local safety", message)
        self.assertEqual(self.saved(), ["I like jazz"])

    def test_a_crisis_is_not_interrupted_by_plain_words(self):
        self.conversation.respond("I want to die")
        self.assertIsNone(self.commands.answer("What do you remember about me?"))
        self.commands.answer("/forget everything yes")
        self.assertTrue(self.conversation.urgent_help_needed)

    def test_export_writes_a_new_file_outside_the_project(self):
        self.save("My sister Asha paints")
        self.assertIn("outside", self.commands.answer(f"/memory export {PROJECT_FOLDER}"))
        self.assertIn("full path", self.commands.answer("/memory export nowhere"))
        self.assertIn("readable copy", self.commands.answer(f'/memory export "{self.folder}"'))
        copy = next(self.folder.glob("baymaxz_memory_*.txt"))
        self.assertIn("My sister Asha paints", copy.read_text(encoding="utf-8"))
        self.assertIn("left it alone", self.commands.answer(f"/memory export {self.folder}"))

    def test_a_damaged_file_does_not_stop_baymaxz(self):
        self.path.write_bytes(b"this is not a database" * 100)
        self.assertIn("can't open", self.commands.answer("/memory"))
        self.assertIn("can't open", self.commands.status())
        self.assertTrue(self.path.read_bytes().startswith(b"this is not"))


if __name__ == "__main__":
    unittest.main()
