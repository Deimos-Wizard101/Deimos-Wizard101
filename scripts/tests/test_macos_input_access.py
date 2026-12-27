"""Deimos renews its own key press permission after an update."""
import sys
import types
import unittest
from unittest.mock import Mock, patch

from src import macos_input_access as access


class InputAccessTest(unittest.TestCase):
    def setUp(self):
        self.services = types.SimpleNamespace(
            AXIsProcessTrusted=Mock(return_value=False),
            AXIsProcessTrustedWithOptions=Mock(), kAXTrustedCheckOptionPrompt="prompt")
        bundle = Mock()
        bundle.mainBundle.return_value.bundleIdentifier.return_value = "com.example.app"
        for change in (
            patch.dict(sys.modules, ApplicationServices=self.services,
                       Foundation=types.SimpleNamespace(NSBundle=bundle)),
            patch.object(sys, "platform", "darwin"),
            patch.object(sys, "frozen", True, create=True),
        ):
            change.start()
            self.addCleanup(change.stop)

    def test_leaves_the_terminals_permission_alone(self):
        with patch.object(sys, "frozen", False):
            self.assertFalse(access.is_missing())

    def test_removes_only_its_own_entry_then_asks(self):
        self.assertTrue(access.is_missing())
        with patch.object(access.subprocess, "run") as run:
            access.request()
        self.assertEqual([call.args[0][1:] for call in run.call_args_list],
                         [["reset", "Accessibility", "com.example.app"], ["reset", "PostEvent", "com.example.app"]])
        self.services.AXIsProcessTrustedWithOptions.assert_called_once_with({"prompt": True})


if __name__ == "__main__":
    unittest.main()
