"""PipeWire profile selection and local, bounded recovery policy."""

import json
import os
import subprocess
from collections import deque
from datetime import datetime
from pathlib import Path

from .diagnostics import LIMIT, prior_events, valid_event
from .protocol import Curve, address_tag

PROFILES = {
    'a2dp-sink-sbc': 'SBC',
    'a2dp-sink-sbc_xq': 'SBC-XQ',
    'a2dp-sink': 'AAC',
    'a2dp-sink-aac': 'AAC',
    'headset-head-unit': 'mSBC · calls',
    'headset-head-unit-cvsd': 'CVSD · calls',
}


def audio_card(objects, address):
    for obj in objects:
        if obj.get('type') != 'PipeWire:Interface:Device':
            continue
        info = obj.get('info', {})
        props = info.get('props', {})
        if props.get('device.api') != 'bluez5' or props.get('api.bluez5.address') != address:
            continue
        params = info.get('params', {})
        profiles = {
            p['name']: p['index']
            for p in params.get('EnumProfile', [])
            if p.get('name') in PROFILES and p.get('available') != 'no'
        }
        active = (params.get('Profile') or [{}])[0].get('name')
        return obj['id'], active, profiles
    return None, None, {}


def inspect_audio(address):
    raw = subprocess.check_output(['pw-dump', '-N'], timeout=4, stderr=subprocess.DEVNULL)
    return audio_card(json.loads(raw), address)


def select_profile(address, profile):
    # Resolve the current object ID immediately before writing. IDs change on reconnect.
    card, current, options = inspect_audio(address)
    if card is None or profile not in options:
        raise ValueError('This profile is no longer available.')
    if current != profile:
        subprocess.run(
            ['wpctl', 'set-profile', str(card), str(options[profile])],
            timeout=6,
            check=True,
            capture_output=True,
        )


class Recovery:
    """Only a confirmed timeout starts the 3, 10, 25 second retry sequence."""

    def __init__(self):
        self.due = deque()

    def lost(self, reason, enabled, now):
        self.due.clear()
        if enabled and reason == 'org.bluez.Reason.Timeout':
            self.due.extend(now + delay for delay in (3, 10, 25))

    def ready(self, now, connected, enabled, powered):
        if connected or not enabled or not powered:
            self.due.clear()
        if self.due and now >= self.due[0]:
            self.due.popleft()
            return True
        return False


class State:
    def __init__(self, address, root=None):
        directory = Path(root or os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state')
        self.path = directory / 'tour-control' / (address_tag(address).hex() + '.json')
        self.events = deque(maxlen=100)
        self.options = {'recover': True, 'restore': False, 'lock': False}
        self.history = deque(maxlen=LIMIT)
        self.original = None
        try:
            values = json.loads(self.path.read_text())
            self.events.extend(s for s in values['events'] if isinstance(s, str))
            self.history.extend(e for e in values.get('history', [])[:LIMIT] if valid_event(e))
            today = datetime.now().date()
            if (
                'history' not in values
                and datetime.fromtimestamp(self.path.stat().st_mtime).date() == today
            ):
                self.history.extend(prior_events(self.events, today))
            for key in self.options:
                if isinstance(values.get(key), bool):
                    self.options[key] = values[key]
            if values.get('original'):
                self.original = Curve.parse(bytes.fromhex(values['original']))
        except (OSError, ValueError, TypeError, KeyError):
            pass

    def append(self, text):
        self.events.appendleft(datetime.now().strftime('%d %b  %H:%M:%S') + '    ' + text)
        self.save()

    def save(self):
        self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        tmp = self.path.with_suffix('.tmp')
        data = dict(
            self.options,
            events=list(self.events),
            history=list(self.history),
            original=self.original.raw.hex() if self.original else None,
        )
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2))
        tmp.chmod(0o600)
        tmp.replace(self.path)
