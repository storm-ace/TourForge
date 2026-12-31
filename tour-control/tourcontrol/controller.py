"""One worker serializes GATT requests. Gio delivers signals on the GTK loop."""

import queue
import subprocess
import threading
import time
import traceback

from gi.repository import Gio, GLib

from .bluetooth import A2DP, ADAPTER, DEVICE, BlueZ, Headset, LinkError, paired
from .diagnostics import AncLock, Trace, battery_values
from .linux import PROFILES, Recovery, State, inspect_audio, select_profile
from .protocol import GROUP, MODES, QUERIES


class Controller(threading.Thread):
    def __init__(self, render):
        super().__init__(name='headset', daemon=True)
        self.render = render
        self.stopping = threading.Event()
        self.requests = queue.Queue()
        self.recovery = Recovery()
        self.blue = self.h = self.db = self.address = self.path = None
        self.device = {}
        self.online = self.ready = self.again = False
        self.busy = 'Looking for headphones…'
        self.problem = self.message = ''
        self.active = None
        self.profiles = {}
        self.next_check = self.next_audio = self.next_sync = self.next_power = 0
        self.known = {}
        self.lost_link = False
        self.retry_controls = None
        self.transport = None
        self.trace = None
        self.lock = AncLock()

    def send(self, command, *args):
        if command == 'mark' and not args:
            args = (time.time(),)
        self.requests.put((command, args))

    def stop(self):
        self.stopping.set()
        self.send('stop')

    def post(self):
        if self.stopping.is_set():
            return
        fields = self.h.fields.copy() if self.h and self.h.verified else {}
        if self.locked:
            self.lock.track(True, fields.get('mode') if self.ready else None, time.monotonic())
        power = self.trace.power.copy() if self.trace and self.online and self.h.verified else {}
        values = battery_values(power, time.time())
        if self.h and self.h.verified:
            fields.update(battery=values[0], charging=values[1])
        if self.online and fields.get('battery') is None and 'battery' in self.device:
            fields['battery'] = self.device['battery']
        GLib.idle_add(
            self.render,
            {
                'fields': fields,
                'power': power,
                'voltage_supported': bool(self.h and self.h.verified and self.h.voltage_paths),
                'online': self.online,
                'ready': self.ready,
                'paired': bool(self.device),
                'busy': self.busy,
                'problem': self.problem,
                'message': self.message,
                'profile': self.active,
                'transport': self.transport,
                'profiles': tuple(self.profiles),
                'pending': len(self.recovery.due),
                'events': tuple(self.db.events) if self.db else (),
                'history': tuple(self.db.history) if self.db else (),
                'lock_status': self.lock.status(self.locked, self.ready, time.monotonic()),
                'options': self.db.options.copy() if self.db else {},
                'original': self.db.original if self.db else None,
            },
        )

    def log(self, message):
        if self.db:
            self.db.append(message)

    @property
    def locked(self):
        return bool(self.db and self.db.options['lock'])

    def record(self, origin, kind, message, key='', at=None):
        if self.trace:
            self.trace.log(origin, kind, message, key, at)

    def set_lock(self, enabled, reason):
        self.db.options['lock'] = bool(enabled)
        self.db.save()
        self.lock.track(
            enabled, self.h.fields.get('mode') if self.ready else None, time.monotonic()
        )
        self.message = 'ANC Lock on' if enabled else 'ANC Lock off'
        self.log(self.message + ' · ' + reason)
        self.record('App', 'option', self.message + ' · ' + reason, 'lock')

    @staticmethod
    def error_note(exc):
        if isinstance(exc, GLib.Error):
            return (Gio.DBusError.get_remote_error(exc) or 'Bluetooth request timed out').split(
                '.'
            )[-1]
        if isinstance(exc, (ValueError, LinkError)):
            return str(exc)
        return 'Local request failed'

    def change(self, origin, key, value):
        self.trace.begin(origin, key, value)
        try:
            self.h.change(key, value, before_write=self.trace.sending)
        except (GLib.Error, ValueError, LinkError, OSError) as exc:
            self.trace.finish(self.error_note(exc))
            raise
        self.trace.finish()
        self.changes()

    def protect(self):
        # Runs only on the controller worker, never inside a notification callback.
        now = time.monotonic()
        available = self.ready and self.online and self.h.verified
        mode = self.h.fields.get('mode') if available else None
        self.lock.track(self.locked, mode, now)
        old_until = self.lock.blocked_until
        if not self.lock.ready(now):
            if self.lock.blocked_until > old_until:
                self.record('ANC Lock', 'pause', 'Repeated changes · Pausing corrections', 'lock')
            return
        objects = self.blue.objects()
        if not all(
            objects.get(path, {}).get(DEVICE, {}).get('Connected')
            for path in (self.path, self.h.le)
        ):
            self.next_check = 0
            return
        self.busy = 'Restoring noise cancelling…'
        self.post()
        try:
            self.change('ANC Lock', 'mode', 0)
        except (GLib.Error, ValueError, LinkError, OSError) as exc:
            self.lock.failed(time.monotonic())
            self.lock.track(True, self.h.fields.get('mode'), time.monotonic())
            self.problem = 'ANC Lock · ' + self.error_note(exc)
            self.log(self.problem)
            if isinstance(exc, GLib.Error) or str(exc).startswith('No '):
                self.release()
                self.retry_controls = time.monotonic() + 8
        else:
            self.problem = ''
            self.message = 'Noise cancelling confirmed'
            self.log('ANC Lock · Noise cancelling confirmed')
        finally:
            self.busy = ''
            self.post()

    def changes(self):
        if not self.h.verified:
            return
        f = self.h.fields
        for key in ('mode', 'adaptive', 'level', 'talk'):
            if key not in f or f[key] == self.known.get(key):
                continue
            value = f[key]
            if key == 'mode':
                self.log('Noise mode · ' + MODES[value])
            elif key == 'adaptive':
                self.log('ANC · ' + ('Adaptive' if value else 'Fixed'))
            elif key == 'level' and not f.get('adaptive'):
                self.log(f'Fixed ANC level · {value}/7')
            elif key == 'talk' and key in self.known:
                self.log('Smart Talk · ' + ('On' if value else 'Off'))
            self.known[key] = value

    def disconnected(self, bus, sender, path, interface, name, args):
        if path == self.path:
            link = 'Audio'
        elif self.h and self.h.verified and path == self.h.le:
            link = 'Control'
        else:
            return
        self.send('lost', path, args.unpack()[0], time.time(), link)

    def audio(self):
        self.next_audio = time.monotonic() + 6
        if not self.online:
            self.active, self.profiles = None, {}
            return
        try:
            _, active, self.profiles = inspect_audio(self.address)
        except (OSError, ValueError, subprocess.SubprocessError):
            active, self.profiles = None, {}
        if self.active != active:
            self.active = active
            text = 'Audio profile · ' + PROFILES.get(active, 'Unavailable')
            self.log(text)
            self.record('PipeWire', 'profile', text)

    def poll_power(self, refresh=False):
        if not self.h.verified or not self.trace:
            return
        self.next_power = time.monotonic() + 30
        # A missing optional measurement must never release the control link.
        if self.h.battery_at is not None and not self.trace.power:
            self.trace.sample(self.h.fields, self.h.battery_at)
        if self.h.voltage_paths:
            mv = self.h.battery_voltage()
            self.h.drain()
            self.trace.sample({'mv': mv}, time.time())
        now = time.time()
        if refresh or self.h.battery_at is None or now - self.h.battery_at >= 25:
            try:
                self.h.request_battery()
            except (GLib.Error, LinkError, OSError):
                pass

    def refresh_controls(self):
        if not self.online:
            return
        self.problem = self.message = ''
        self.retry_controls = None
        connected = self.h.verified
        if not connected:
            self.record('Control', 'discovery', 'Looking for the control link')
            self.busy = 'Finding the control link…'
            self.post()
            self.h.open(self.device)
            self.trace.reset_power()
            self.record(
                'Control',
                'connected',
                'Verified JBL control link · Firmware ' + self.h.fields['firmware'],
            )
        self.poll_power(refresh=connected)
        self.busy = 'Reading headset settings…'
        self.post()
        missed = []
        for group in QUERIES:
            if group == 'info':
                continue
            try:
                self.h.query(group)
            except LinkError:
                if group == 'mode' or self.stopping.is_set():
                    raise
                missed.append(group)
                for key in GROUP:
                    if GROUP[key] == group:
                        self.h.fields.pop(key, None)
            self.post()
        if 'eq' in self.h.fields and self.db.original is None:
            self.db.original = self.h.fields['eq']
            self.db.save()
        self.ready = True
        self.record('Headset', 'snapshot', self.snapshot(), 'mode')
        self.next_sync = time.monotonic() + (3 if self.locked else 8)
        self.changes()
        self.log('Headset settings read · Firmware ' + self.h.fields['firmware'])
        if missed:
            self.problem = 'Unavailable settings · ' + ', '.join(missed)
        if (
            self.again
            and not self.locked
            and self.db.options['restore']
            and self.h.fields.get('mode') != 0
        ):
            self.again = False
            self.change('Reconnect', 'mode', 0)
            self.log('Restored noise cancelling after reconnect')
            self.changes()
        self.again = False
        self.busy = ''
        self.post()

    def snapshot(self):
        f = self.h.fields
        mode = MODES[f['mode']] if 'mode' in f else 'Mode unavailable'
        adaptive = (
            ('Adaptive' if f.get('adaptive') else f'Fixed {f.get("level", "–")}/7')
            if 'adaptive' in f
            else 'ANC strength unknown'
        )
        talk = ('on' if f.get('talk') else 'off') if 'talk' in f else 'unknown'
        battery = battery_values(self.trace.power, time.time())[0] if self.trace else None
        return f'{mode} · {adaptive} · Smart Talk {talk}' + (
            f' · {battery}%' if battery is not None else ''
        )

    def release(self):
        self.ready = False
        self.lock.track(self.locked, None, time.monotonic())
        self.known.clear()
        if self.h:
            self.h.close()

    def connect_audio(self):
        if not self.device or not self.device.get('Paired'):
            raise LinkError('Pair your Tour One M2 in Bluetooth Settings first.')
        self.busy = 'Connecting audio…'
        self.post()
        self.blue.call(self.path, DEVICE, 'Connect', timeout=20000)
        if not self.blue.objects().get(self.path, {}).get(DEVICE, {}).get('Connected'):
            raise LinkError('Audio connection was not confirmed. Try Connect again.')
        self.next_check = 0

    def check(self, force=False):
        objects = self.blue.objects()
        self.next_check = time.monotonic() + 2.5
        path, d = paired(objects, self.address)
        if path:
            self.path = path
            if self.address is None:
                self.address = d['Address']
                self.db = State(self.address)
                self.trace = Trace(self.db)
                self.h.observe = self.trace.observe
                self.record('App', 'option', 'ANC Lock ' + ('on' if self.locked else 'off'), 'lock')
            battery = objects[path].get('org.bluez.Battery1', {}).get('Percentage')
            if battery is not None:
                d['battery'] = battery
        self.device = d
        powered = objects.get(d.get('Adapter'), {}).get(ADAPTER, {}).get('Powered', False)
        now = time.monotonic()
        was, self.online = self.online, bool(d.get('Connected'))
        if self.online != was:
            text = 'Bluetooth audio connected' if self.online else 'Bluetooth audio disconnected'
            self.log(text)
            self.record('Audio', 'connected' if self.online else 'lost', text)
            self.problem = self.message = ''
            if was:
                self.lost_link = True
                self.release()
            else:
                self.again = self.lost_link
                self.lost_link = False
        transport = playback_state(objects, path) if self.online else None
        if transport != self.transport:
            self.transport = transport
            self.record('Audio', 'stream', 'Stereo stream · ' + (transport or 'Unavailable'))
        if self.recovery.ready(now, self.online, self.db and self.db.options['recover'], powered):
            self.log('Trying to reconnect after a timeout')
            self.record('Reconnect', 'request', 'Retrying audio connection after timeout')
            self.connect_audio()
            return
        if not self.online or not was or force or now >= self.next_audio:
            self.audio()
        if not self.online:
            self.busy = ''
            self.post()
            return
        retry = self.retry_controls is not None and now >= self.retry_controls
        if self.h.verified and not objects.get(self.h.le, {}).get(DEVICE, {}).get('Connected'):
            self.log('Control link lost')
            self.record('Control', 'lost', 'Control link lost')
            self.h.own = False
            self.release()
            self.retry_controls = now + 5
            self.message = 'Control link lost. Looking again shortly…'
            retry = False
        # The audio card can lag several seconds behind Device1.Connected.
        # Let the stereo link settle before another LE inquiry.
        if not was and self.again and not force:
            self.busy = ''
            self.message = 'Audio reconnected. Waiting for the audio profile…'
            self.retry_controls = now + 6
        elif not was or force or retry:
            self.refresh_controls()
        elif self.ready and now >= self.next_sync:
            self.h.query('mode')
            self.h.query('advanced')
            self.changes()
            self.next_sync = time.monotonic() + (3 if self.locked else 8)
        if self.ready and now >= self.next_power:
            self.poll_power()
        self.post()

    def action(self, command, *args):
        if command == 'lost':
            path, reason = args[:2]
            at = args[2] if len(args) > 2 else time.time()
            link = args[3] if len(args) > 3 else ('Audio' if path == self.path else 'Control')
            suffix = reason.split('.')[-1]
            kind = 'timeout' if suffix == 'Timeout' else 'disconnect'
            if link == 'Audio' and path == self.path and self.db:
                self.record('Audio', kind, 'Disconnect reason · ' + suffix, at=at)
                self.log('Disconnect reason · ' + reason.split('.')[-1])
                self.recovery.lost(reason, self.db.options['recover'], time.monotonic())
                self.next_check = 0
            elif link == 'Control' and (
                len(args) > 3 or (self.h and path == self.h.le and self.h.verified)
            ):
                self.record('Control', kind, 'Disconnect reason · ' + suffix, at=at)
                self.log('Control disconnect reason · ' + reason.split('.')[-1])
                self.next_check = 0
            return
        if command == 'option':
            name, enabled = args
            if name == 'lock':
                self.set_lock(enabled, 'Changed in Tour Control')
                return
            self.record(
                'App',
                'option',
                {'recover': 'Reconnect on timeout', 'restore': 'Restore on reconnect'}[name]
                + (' on' if enabled else ' off'),
            )
            self.db.options[name] = bool(enabled)
            self.db.save()
            if name == 'recover' and not enabled:
                self.recovery.due.clear()
            return
        self.problem = self.message = ''
        if command == 'refresh':
            self.record('App', 'request', 'Refresh headset and audio')
            self.check(force=True)
        elif command == 'connect':
            self.record('App', 'request', 'Connect audio')
            self.recovery.due.clear()
            self.connect_audio()
        elif command == 'repair':
            self.record('App', 'request', 'Restart stereo')
            self.busy = 'Restarting stereo audio…'
            self.post()
            if not self.online:
                raise LinkError('Connect Bluetooth first.')
            param = GLib.Variant('(s)', (A2DP,))
            if self.active and self.active.startswith('headset'):
                raise LinkError('Switch to a stereo profile first.')
            if self.active and self.active.startswith('a2dp'):
                self.blue.call(self.path, DEVICE, 'DisconnectProfile', param, timeout=10000)
                time.sleep(0.65)
            self.blue.call(self.path, DEVICE, 'ConnectProfile', param, timeout=15000)
            self.log('Stereo link restart requested')
            for _ in range(10):
                if self.stopping.wait(0.35):
                    return
                self.audio()
                if (self.active or '').startswith('a2dp') and playback_state(
                    self.blue.objects(), self.path
                ):
                    break
            else:
                raise LinkError('Stereo audio was not confirmed. Check Bluetooth Settings.')
            self.message = 'Stereo link restarted. Check playback.'
            self.record('Audio', 'confirmed', 'Stereo profile and transport detected')
            self.next_check = self.next_audio = 0
        elif command == 'profile':
            self.busy = 'Switching audio profile…'
            self.post()
            self.record('App', 'request', 'Select profile · ' + PROFILES.get(args[0], 'Unknown'))
            select_profile(self.address, args[0])
            for _ in range(8):
                if self.stopping.wait(0.35):
                    return
                self.audio()
                if self.active == args[0]:
                    break
            if self.active != args[0]:
                raise LinkError('PipeWire did not confirm the requested profile.')
            self.message = 'Audio profile confirmed by PipeWire'
            self.record('PipeWire', 'confirmed', self.message + ' · ' + PROFILES[args[0]])
        elif command == 'mark':
            self.record('Marker', 'marker', 'Dropout marked', at=args[0] if args else None)
            self.transport = playback_state(self.blue.objects(), self.path) if self.online else None
            self.audio()
            self.log(
                'Dropout marked · '
                + PROFILES.get(self.active, 'No audio profile')
                + ' · '
                + (self.transport or 'No stereo transport')
            )
            self.record(
                'Marker',
                'snapshot',
                PROFILES.get(self.active, 'No profile')
                + ' · '
                + (self.transport or 'No stereo transport')
                + ' · '
                + ('Controls online' if self.ready else 'Controls offline'),
            )
            self.message = 'Dropout added to Diagnostics'
            if self.ready:
                self.poll_power(refresh=True)
                self.h.query('mode')
                self.h.query('advanced')
                f = self.h.fields
                self.record('Marker', 'snapshot', self.snapshot(), 'mode')
                self.log(
                    'At marker · '
                    + MODES[f['mode']]
                    + ' · '
                    + ('Adaptive' if f.get('adaptive') else f'Fixed {f.get("level", "–")}/7')
                )
        elif command == 'set':
            self.busy = 'Waiting for the headset…'
            self.post()
            key, value = args
            if key == 'mode' and value != 0 and self.locked:
                self.set_lock(False, 'Another mode selected in Tour Control')
            self.change('App', key, value)
            self.message = 'Confirmed by headset'
            if key == 'eq':
                self.log('Equalizer applied and verified')
        self.busy = ''

    def run(self):
        watch = None
        try:
            while not self.stopping.is_set():
                command = 'check'
                try:
                    if self.blue is None:
                        self.blue = BlueZ()
                        self.h = Headset(self.blue, self.stopping)
                        watch = self.blue.watch(DEVICE, 'Disconnected', None, self.disconnected)
                    try:
                        command, args = self.requests.get(timeout=0.18)
                    except queue.Empty:
                        if time.monotonic() >= self.next_check:
                            self.check()
                        elif self.h.verified and not self.h.incoming.empty():
                            self.h.drain()
                            self.changes()
                            self.post()
                        if self.locked:
                            self.protect()
                        continue
                    if command != 'stop':
                        self.action(command, *args)
                    self.post()
                except (
                    GLib.Error,
                    LinkError,
                    ValueError,
                    OSError,
                    subprocess.SubprocessError,
                ) as exc:
                    if self.stopping.is_set():
                        break
                    if isinstance(exc, GLib.Error):
                        name = (Gio.DBusError.get_remote_error(exc) or 'Try Refresh').split('.')[-1]
                        error = 'Bluetooth request failed · ' + name
                        if command == 'repair':
                            error += ' · Use Connect or try Restart stereo again.'
                    elif isinstance(exc, (ValueError, LinkError)):
                        error = str(exc)
                    elif isinstance(exc, subprocess.SubprocessError):
                        error = 'PipeWire request failed. Check your audio service.'
                    else:
                        traceback.print_exc()
                        error = 'Could not read the device or save local settings.'
                    if command in ('check', 'refresh') or (
                        command in ('set', 'mark')
                        and (isinstance(exc, GLib.Error) or error.startswith('No '))
                    ):
                        self.release()
                        self.retry_controls = time.monotonic() + (
                            8 if error.endswith('InProgress') else 60
                        )
                    if error != self.problem:
                        try:
                            self.log(error)
                            self.record('App', 'failed', error)
                        except OSError:
                            pass
                    self.busy = self.message = ''
                    self.problem = error
                    self.next_check = time.monotonic() + 3
                    self.post()
                    if not self.blue:
                        self.stopping.wait(3)
        finally:
            self.release()
            if watch is not None:
                self.blue.bus.signal_unsubscribe(watch)


def playback_state(objects, path):
    for obj in objects.values():
        transport = obj.get('org.bluez.MediaTransport1', {})
        if (
            path
            and transport.get('Device') == path
            and transport.get('UUID', '').startswith('0000110')
        ):
            return {'active': 'Streaming', 'idle': 'Idle', 'pending': 'Starting'}.get(
                transport.get('State')
            )
    return None
