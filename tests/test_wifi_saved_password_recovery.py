"""Run with: python3 -m unittest discover -s tests -p test_wifi_saved_password_recovery.py -v"""

import importlib.util
from pathlib import Path
import subprocess
import unittest
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'wifi_saved_password_recovery.py'
spec = importlib.util.spec_from_file_location('wifi_saved_password_recovery', SCRIPT)
recovery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recovery)

PROFILE = '9561576c-0f9b-46f3-b78f-7c1ed0d90c76'


class NetworkManagerOutputTests(unittest.TestCase):
    def test_device_states_preserve_an_empty_connection_uuid(self):
        for state, profile in ((100, PROFILE), (60, PROFILE), (30, ''), (120, '--'), (20, None)):
            with self.subTest(state=state):
                output = f'GENERAL.TYPE:wifi\nGENERAL.STATE:{state}\nGENERAL.AUTOCONNECT:yes\n'
                if profile is not None:
                    output += f'GENERAL.CON-UUID:{profile}\n'
                runner = mock.Mock()
                runner.run.side_effect = [
                    subprocess.CompletedProcess([], 0, stdout=output),
                    subprocess.CompletedProcess([], 0, stdout='enabled\n'),
                ]
                nm = recovery.NetworkManager(runner, 'wlo1')
                self.assertEqual(nm.snapshot(), {
                    'type': 'wifi', 'state': state, 'autoconnect': 'yes',
                    'uuid': PROFILE if profile == PROFILE else None, 'radio': 'enabled',
                })

    def test_profile_preserves_multiple_empty_trailing_fields(self):
        fields = ['802-11-wireless', '', 'yes', '', '100', 'Sugg Farm Public WiFi', '', '']
        runner = mock.Mock()
        output = ''.join(f'{key}:{value}\n' for key, value in zip(recovery.PROFILE_FIELDS, fields))
        runner.run.return_value = subprocess.CompletedProcess([], 0, stdout=output)
        nm = recovery.NetworkManager(runner, 'wlo1')
        self.assertEqual(nm.profile(PROFILE), dict(zip(recovery.PROFILE_FIELDS, fields)))

    def test_incomplete_device_output_still_fails(self):
        runner = mock.Mock()
        runner.run.return_value = subprocess.CompletedProcess([], 0, stdout='GENERAL.TYPE:wifi\nGENERAL.STATE:30\n')
        nm = recovery.NetworkManager(runner, 'wlo1')
        with self.assertRaisesRegex(recovery.RecoveryError, 'Cannot determine Wi-Fi device state'):
            nm.snapshot()


class RecoveryTests(unittest.TestCase):
    def test_retry_after_authentication_times_out_and_device_has_no_uuid(self):
        nm = recovery.NetworkManager(mock.Mock(), 'wlp4s0')
        nm.query = mock.Mock(side_effect=lambda *args: (
            'enabled' if args == ('radio', 'wifi') else device_output
        ))
        nm.saved_wifi_profiles = mock.Mock(return_value={PROFILE})
        nm.profile = mock.Mock(return_value=dict(zip(recovery.PROFILE_FIELDS, (
            '802-11-wireless', '', 'yes', '', '100', 'Home', 'wpa-psk', '0 (none)',
        ))))
        nm.ssids = mock.Mock(return_value={'Home'})
        nm.has_saved_password = mock.Mock(return_value=True)
        nm.runner.remaining.return_value = 90
        state = recovery.fresh_state('boot', 200)
        save = mock.Mock()
        read_history = mock.Mock(return_value=True)

        def device_state(number, profile=''):
            return (f'GENERAL.TYPE:wifi\nGENERAL.STATE:{number}\n'
                    f'GENERAL.AUTOCONNECT:yes\nGENERAL.CON-UUID:{profile}\n')

        def activate(_profile):
            nonlocal device_output
            device_output = device_state(100, PROFILE)
            return 0

        nm.activate = mock.Mock(side_effect=activate)
        device_output = device_state(60, PROFILE)
        self.assertEqual(recovery.recover_once(nm, state, {}, save, read_history, lambda: 200), 'waiting')
        nm.activate.assert_not_called()

        device_output = device_state(30)
        state['history']['failures'][PROFILE] = {'at_us': 300_000_000, 'real_us': 300_000_000}
        self.assertEqual(recovery.recover_once(nm, state, {}, save, read_history, lambda: 325), 'recovered')
        nm.activate.assert_called_once_with(PROFILE)


if __name__ == '__main__':
    unittest.main()
