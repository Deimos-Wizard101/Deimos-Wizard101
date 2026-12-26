import unittest
from unittest.mock import patch

import pymem
from pymem.exception import ProcessError


class ProcessAttachTests(unittest.TestCase):
    def test_denied_attach_can_be_retried(self):
        process = pymem.Pymem()
        denied = RuntimeError('open /proc/123/mem: Permission denied (os error 13)')
        handle = object()
        with patch('pymem.zhol.Process') as native, patch(
            'pymem.Path.read_text', return_value='1\n'
        ):
            native.open.side_effect = [denied, handle]
            with self.assertRaisesRegex(ProcessError, 'Relaunch the game through Deimos'):
                process.open_process_from_id(123)
            self.assertIsNone(process.process_id)
            self.assertIsNone(process.process_handle)
            self.assertIs(process.open_process_from_id(123), handle)
            self.assertEqual(process.process_id, 123)

    def test_other_errors_are_not_reported_as_yama_denials(self):
        error = RuntimeError('No such process')
        with patch('pymem.zhol.Process') as native:
            native.open.side_effect = error
            with self.assertRaises(RuntimeError) as raised:
                pymem.Pymem().open_process_from_id(123)
            self.assertIs(raised.exception, error)
