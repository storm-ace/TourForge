"""Local diagnostics and a bounded ANC restoration policy. No device addresses or audio."""

import time
from collections import deque
from datetime import datetime
from uuid import uuid4

from .protocol import GROUP, MODES

LIMIT = 350
TITLES = {
    'mode': 'Noise mode',
    'adaptive': 'Adaptive ANC',
    'level': 'Fixed level',
    'ambient': 'Ambient level',
    'pause': 'Auto pause',
    'talk': 'Smart Talk',
    'timer': 'Auto power off',
    'spatial': 'Spatial sound',
    'dynamic': 'Low volume EQ',
    'eq': 'Equalizer',
}
FILTERS = ['All events', 'Noise modes', 'Connections', 'Commands', 'Incidents', 'Battery']


POWER_TTL = 45


def battery_values(power, at):
    """Expire the JBL level and Bluetooth voltage independently."""

    def fresh(key):
        stamp = power.get(key)
        return stamp is not None and 0 <= at - stamp <= POWER_TTL

    level = power.get('battery') if fresh('battery_at') else None
    charging = power.get('charging') if level is not None else None
    mv = power.get('mv') if fresh('voltage_at') else None
    return level, charging, mv


def charging_label(charging):
    return 'Unknown' if charging is None else ('Charging' if charging else 'Not charging')


def power_labels(values):
    level, charging, mv = values
    return (
        'Unknown' if level is None else f'{level}%',
        charging_label(charging),
        'Unavailable' if mv is None else f'{mv / 1000:.3f} V',
    )


def power_text(values):
    level, charge, voltage = power_labels(values)
    if values[0] is None:
        level = 'Level unknown'
        charge = 'Charge status unknown'
    if values[2] is None:
        voltage = 'Voltage unavailable'
    return f'{level} · {charge} · {voltage}'


def setting(key, value):
    if key == 'mode':
        return MODES[value]
    if key in ('level', 'ambient'):
        return f'{value}/7'
    if key == 'timer':
        return f'{value} min' if value else 'Never'
    if key == 'spatial':
        return ('Off', 'Music', 'Movie', 'Game')[value]
    if key == 'eq':
        return '10 bands'
    return 'On' if value else 'Off'


def timestamp(stamp):
    return datetime.fromtimestamp(stamp).astimezone().isoformat(timespec='milliseconds')


def valid_event(item):
    if not isinstance(item, dict) or not all(
        isinstance(item.get(k), str) for k in ('session', 'origin', 'kind', 'text', 'key')
    ):
        return False
    return isinstance(item.get('at'), (int, float)) and 0 < item['at'] < 4102444800


def prior_events(events, day):
    """Import only recognizable events from the upgrade day. Older logs lack a year and command IDs."""
    for line in events:
        if not line.startswith(day.strftime('%d %b  ')):
            continue
        when, _, text = line.partition('    ')
        try:
            stamp = datetime.strptime(str(day.year) + ' ' + when, '%Y %d %b  %H:%M:%S').timestamp()
        except ValueError:
            continue
        key = ''
        if text.startswith(('Control disconnect reason · ', 'Disconnect reason · ')):
            origin = 'Control' if text.startswith('Control') else 'Audio'
            kind = 'timeout' if text.endswith('· Timeout') else 'disconnect'
        elif text in (
            'Control link lost',
            'Bluetooth audio disconnected',
            'Bluetooth audio connected',
        ):
            origin = 'Control' if text.startswith('Control') else 'Audio'
            kind = 'connected' if text == 'Bluetooth audio connected' else 'lost'
        elif text.startswith('Dropout marked · '):
            origin, kind = 'Marker', 'marker'
        elif text.startswith('Noise mode · '):
            origin, kind, key = 'Headset', 'legacy', 'mode'
        elif text.startswith(
            ('Audio profile · ', 'ANC · ', 'Fixed ANC level · ', 'Headset settings read · ')
        ):
            origin, kind = 'History', 'legacy'
        else:
            continue
        yield {
            'at': stamp,
            'session': 'earlier',
            'origin': origin,
            'kind': kind,
            'key': key,
            'text': text,
        }


class Trace:
    """Compare every decoded packet with the ongoing write, including packets between reads."""

    def __init__(self, state):
        self.state = state
        self.session = uuid4().hex[:8]
        self.number = 0
        self.pending = None
        self.reset_power()
        self.log('App', 'start', 'Monitoring started')

    def reset_power(self):
        self.power = {}
        self.last_sample = None
        self.last_sample_at = 0

    def sample(self, fields, at):
        # JBL notifications and standard GATT reads arrive independently.
        if 'battery' in fields and at >= self.power.get('battery_at', 0):
            self.power.update(
                battery=fields['battery'], charging=fields.get('charging'), battery_at=at
            )
        if 'mv' in fields and at >= self.power.get('voltage_at', 0):
            self.power.update(mv=fields['mv'], voltage_at=at)
        if at < self.last_sample_at:
            return
        values = battery_values(self.power, at)
        if self.last_sample is not None:
            old_level, old_charge, old_mv = self.last_sample
            level, charge, mv = values
            # Keep the 350-event history useful even with ten-second notifications.
            if (
                at - self.last_sample_at < 300
                and level == old_level
                and charge == old_charge
                and (
                    mv == old_mv
                    or (mv is not None and old_mv is not None and abs(mv - old_mv) < 25)
                )
            ):
                return
        self.last_sample = values
        self.last_sample_at = at
        self.log('Battery', 'sample', power_text(values), 'battery', at)

    def power_context(self, at):
        level, charge, mv = battery_values(self.power, at)
        details = []
        if level is not None:
            age = at - self.power['battery_at']
            details.append(f'{level}% · {charging_label(charge)} ({age:.0f}s earlier)')
        if mv is not None:
            age = at - self.power['voltage_at']
            details.append(f'{mv / 1000:.3f} V ({age:.0f}s earlier)')
        return ' · '.join(details)

    def log(self, origin, kind, text, key='', at=None):
        entry = {
            'at': time.time() if at is None else at,
            'session': self.session,
            'origin': origin,
            'kind': kind,
            'text': text,
            'key': key,
        }
        if kind in ('timeout', 'disconnect', 'lost', 'marker') and (
            context := self.power_context(entry['at'])
        ):
            entry['text'] += ' · Last battery reading · ' + context
        self.state.history.appendleft(entry)
        self.state.save()

    def begin(self, origin, key, value):
        self.number += 1
        self.pending = {
            'id': self.number,
            'origin': origin,
            'key': key,
            'value': value,
            'sent': None,
        }
        self.log(
            origin,
            'request',
            f'#{self.number}  Request · {TITLES[key]} → {setting(key, value)}',
            key,
        )

    def sending(self):
        p = self.pending
        p['sent'] = time.time()
        k = p['key']
        self.log(
            p['origin'],
            'write',
            f'#{p["id"]}  Sending · {TITLES[k]} → {setting(k, p["value"])}',
            k,
            p['sent'],
        )

    def finish(self, error=None):
        p, self.pending = self.pending, None
        k = p['key']
        if error:
            text = f'Unconfirmed · {error}'
            kind = 'failed'
        elif p['sent'] is None:
            text = 'Already set · No write needed'
            kind = 'skip'
        else:
            text = 'Confirmed by readback'
            kind = 'confirmed'
        self.log(
            p['origin'], kind, f'#{p["id"]}  {text} · {TITLES[k]} → {setting(k, p["value"])}', k
        )

    def observe(self, previous, fields, at, during_read):
        """A matching value is evidence of agreement, never proof of which device caused it."""
        if 'battery' in fields:
            self.sample(fields, at)
        for key, value in fields.items():
            if key not in GROUP or previous.get(key) == value:
                continue
            if key not in previous:
                if key == 'mode':
                    self.log('Headset', 'baseline', 'First reading · ' + MODES[value], key, at)
                continue
            p = self.pending
            matched = bool(
                p
                and p['sent'] is not None
                and at >= p['sent']
                and p['key'] == key
                and p['value'] == value
            )
            kind = 'matched' if matched else 'unmatched'
            suffix = f'Matches #{p["id"]}' if matched else 'No matching app write'
            source = 'Read' if during_read else 'Notification'
            delta = (
                'Curve changed'
                if key == 'eq'
                else f'{setting(key, previous[key])} → {setting(key, value)}'
            )
            self.log('Headset', kind, f'{TITLES[key]} · {delta} · {source} · {suffix}', key, at)


def filtered(history, index):
    for e in sorted(history, key=lambda item: item['at'], reverse=True):
        if (
            index == 0
            or (
                index == 5
                and (
                    e['key'] == 'battery'
                    or e['kind'] in ('timeout', 'disconnect', 'lost', 'marker')
                )
            )
            or (index == 1 and e['key'] in ('mode', 'level', 'adaptive', 'lock'))
            or (index == 2 and e['origin'] in ('Audio', 'Control', 'Reconnect', 'PipeWire'))
            or (index == 3 and e['kind'] in ('request', 'write', 'confirmed', 'skip', 'failed'))
            or (
                index == 4
                and e['kind'] in ('unmatched', 'failed', 'timeout', 'lost', 'marker', 'pause')
            )
        ):
            yield e


def nearby(event, history):
    audio_timeout = event['kind'] == 'timeout' and event['origin'] == 'Audio'
    if (
        not audio_timeout
        and event['kind'] != 'marker'
        and not (event['kind'] in ('unmatched', 'legacy') and event['key'] == 'mode')
    ):
        return ''
    links = {}
    for e in history:
        if e['session'] != event['session'] or e['kind'] not in ('timeout', 'lost'):
            continue
        dt = e['at'] - event['at']
        origin = e['origin']
        if audio_timeout and (origin != 'Control' or dt > 0):
            continue
        if abs(dt) > 30:
            continue
        # Prefer the actual BlueZ signal over a nearby poll detecting the same loss.
        if origin in links:
            prior, kind = links[origin]
            if abs(prior - dt) < 3 and kind != e['kind']:
                if kind == 'timeout':
                    continue
            elif abs(prior) <= abs(dt):
                continue
        links[origin] = (dt, e['kind'])
    return '   ·   '.join(
        f'{link} {("timeout" if kind == "timeout" else "loss")} {abs(dt):.1f}s '
        + ('earlier' if dt < 0 else 'later')
        for link, (dt, kind) in links.items()
    )


def counts(history):
    return (
        sum(e['kind'] == 'unmatched' and e['key'] == 'mode' for e in history),
        sum(e['kind'] == 'confirmed' and e['origin'] == 'ANC Lock' for e in history),
        sum(e['kind'] == 'timeout' and e['origin'] == 'Audio' for e in history),
        sum(e['kind'] == 'timeout' and e['origin'] == 'Control' for e in history),
    )


def report(history):
    unexplained, restored, audio, control = counts(history)
    lines = [
        'Tour Control · JBL Tour One M2',
        f'Exported {timestamp(time.time())}',
        f'{len(history)} events · {unexplained} unmatched mode changes · {restored} lock restores',
        f'{audio} audio timeouts · {control} control timeouts',
        'Times are local. Command numbers restart for each app session.',
        'Unmatched means no matching Tour Control write was in progress.',
        'Nearby losses (±30 seconds) show timing only. The trigger is unknown.',
        '',
    ]
    if any(e['key'] == 'battery' for e in history):
        lines.insert(
            -1, 'Battery readings expire after 45 seconds. Missing voltage is never estimated.'
        )
        lines.insert(-1, 'A lost Bluetooth link cannot establish whether a charger was connected.')
    if any(e['session'] == 'earlier' for e in history):
        lines.extend(
            [
                'Earlier activity was logged to the second, before command tracking.',
                'Those mode readings do not establish who changed the setting.',
                '',
            ]
        )
    for e in reversed(list(filtered(history, 0))):
        lines.append(f'{timestamp(e["at"])}  [{e["session"]}]  {e["origin"]}  {e["text"]}')
        if related := nearby(e, history):
            lines.append('    ' + related)
    return '\n'.join(lines) + '\n'


class AncLock:
    """One correction at a time. Debounce, re-read before writing, back off on repeated changes."""

    def __init__(self):
        self.due = None
        self.attempts = deque()
        self.blocked_until = 0
        self.failures = 0

    def track(self, enabled, mode, now):
        if not enabled:
            self.__init__()
        elif mode in (None, 0):
            self.due = None
            if mode == 0:
                self.failures = 0
        elif self.due is None:
            self.due = now + 0.65

    def ready(self, now):
        while self.attempts and now - self.attempts[0] >= 30:
            self.attempts.popleft()
        if self.due is None or now < max(self.due, self.blocked_until):
            return False
        if len(self.attempts) >= 3:
            self.blocked_until = self.attempts[0] + 30
            return False
        self.due = None
        self.attempts.append(now)
        return True

    def failed(self, now):
        self.failures = min(self.failures + 1, 4)
        self.blocked_until = now + (3, 8, 15, 30)[self.failures - 1]

    def status(self, enabled, ready, now):
        if not enabled:
            return ''
        if not ready:
            return 'Waiting for controls'
        if self.due is None:
            return 'ANC locked'
        if self.blocked_until > now:
            return f'Retry in {int(self.blocked_until - now) + 1}s'
        return 'Restoring ANC…'
