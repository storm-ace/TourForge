"""Tour Control, a GTK 4 desktop companion for the JBL Tour One M2."""

import sys
import time
from pathlib import Path

import gi

gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk

from . import __version__, art, firmware
from .controller import Controller
from .diagnostics import (
    FILTERS,
    battery_values,
    counts,
    filtered,
    nearby,
    power_labels,
    report,
    timestamp,
)
from .linux import PROFILES
from .protocol import FREQUENCIES, MODES, PRESETS

ASSETS = Path(__file__).resolve().parents[1] / 'assets'
USER_DATA = Path(GLib.get_user_data_dir()) / 'tour-control'
V = Gtk.Orientation.VERTICAL
H = Gtk.Orientation.HORIZONTAL
CENTER = Gtk.Align.CENTER
TABS = ['Noise control', 'Equalizer', 'Connection', 'Diagnostics', 'Firmware']


def style(w, classes):
    for name in classes.split():
        w.add_css_class(name)
    return w


def toggle(w, name, on):
    if on:
        w.add_css_class(name)
    else:
        w.remove_css_class(name)


def box(*children, vertical=False, gap=10, css='', expand=False, even=False):
    b = Gtk.Box(orientation=V if vertical else H, spacing=gap, homogeneous=even, hexpand=expand)
    for child in children:
        b.append(child)
    return style(b, css)


def column(*children, **kwargs):
    return box(*children, vertical=True, **kwargs)


def label(text='', css='', expand=False):
    return style(Gtk.Label(label=text, xalign=0, hexpand=expand, valign=CENTER), css)


def device_header(status):
    model = label('JBL Tour One M2', 'model')
    model.set_halign(CENTER)
    device = column(model, status, gap=6, css='hardware')
    path = USER_DATA / 'tour-one-m2.png'
    if not path.is_file():
        path = ASSETS / 'tour-one-m2.png'
    try:
        photo = Gdk.Texture.new_from_filename(str(path))
    except GLib.Error:
        # The product photo is optional and kept outside version control.
        device.set_margin_top(18)
    else:
        image = Gtk.Picture.new_for_paintable(photo)
        image.set_content_fit(Gtk.ContentFit.CONTAIN)
        image.set_size_request(198, 198)
        image.set_halign(CENTER)
        image.set_alternative_text('JBL Tour One M2 headphones')
        device.prepend(image)
    return device


def button(text, cb, css=''):
    w = style(Gtk.Button(label=text, valign=CENTER), css)
    w.connect('clicked', lambda *_: cb())
    return w


def drawing(w, h, fn, *args):
    area = Gtk.DrawingArea(content_width=w, content_height=h, valign=CENTER)
    area.set_draw_func(fn, *args)
    return area


def panel(*rows):
    group = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
    style(group, 'boxed-list control-list')
    for item in rows:
        group.append(item)
    return group


def row(title, subtitle, control, note=None):
    item = Adw.ActionRow(title=title, subtitle=subtitle)
    if note is not None:
        item.add_suffix(note)
    control.set_valign(CENTER)
    control.update_property([Gtk.AccessibleProperty.LABEL], [title])
    item.add_suffix(control)
    if isinstance(control, (Gtk.Switch, Gtk.DropDown)):
        item.set_activatable_widget(control)
    return item


def choice(names, cb):
    w = Gtk.DropDown.new_from_strings(names)
    w.connect('notify::selected', lambda ctrl, _: cb(ctrl.get_selected()))
    return w


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        Adw.init()
        super().__init__(application=app, title='Tour Control')
        self.add_css_class('tour')
        self.set_default_size(932, 720)
        self.set_size_request(540, 442)
        self.updating = True
        self.last = {}
        self.switches = {}
        self.nav = []
        self.pending_eq = self.loaded_eq = None
        self.applied_eq = None
        self.profile_keys = ()
        self.level_source = None
        self.level_key = 'level'
        self.controller = Controller(self.render)
        self.stopped = False
        manager = Adw.StyleManager.get_default()
        self.theme_handler = manager.connect('notify::dark', self.theme_changed)
        self.theme_changed(manager)

        self.split = Adw.OverlaySplitView(
            min_sidebar_width=242, max_sidebar_width=270, sidebar_width_fraction=0.28
        )
        self.split.set_sidebar(self.device_panel())
        self.set_content(self.split)
        compact = Adw.Breakpoint.new(Adw.BreakpointCondition.parse('max-width: 800px'))
        compact.add_setter(self.split, 'collapsed', True)
        self.add_breakpoint(compact)

        self.page_title = Adw.WindowTitle(title=TABS[0])
        header = Adw.HeaderBar(title_widget=self.page_title)
        nav_button = Gtk.ToggleButton(
            icon_name='sidebar-show-symbolic', tooltip_text='Show or hide headphones and pages'
        )
        self.split.bind_property(
            'show-sidebar',
            nav_button,
            'active',
            GObject.BindingFlags.BIDIRECTIONAL | GObject.BindingFlags.SYNC_CREATE,
        )
        header.pack_start(nav_button)
        menu = Gio.Menu()
        menu.append('Hide in Tray', 'app.hide')
        menu.append('Close to Tray', 'app.close-to-tray')
        menu.append('Quit Tour Control', 'app.quit')
        self.menu = Gtk.MenuButton(
            icon_name='open-menu-symbolic', tooltip_text='Background and quit options',
            menu_model=menu,
        )
        header.pack_end(self.menu)
        self.refresh = button('', lambda: self.send('refresh'))
        self.refresh.set_icon_name('view-refresh-symbolic')
        self.refresh.set_tooltip_text('Refresh audio and headset settings (Ctrl+R)')
        header.pack_end(self.refresh)
        self.connect_audio = button('Connect', lambda: self.send('connect'), 'suggested-action')
        header.pack_end(self.connect_audio)

        self.stack = Gtk.Stack(
            transition_type=Gtk.StackTransitionType.CROSSFADE,
            transition_duration=130,
            vhomogeneous=False,
            hhomogeneous=False,
        )
        for i, page in enumerate(
            (self.noise(), self.equalizer(), self.connection(), self.diagnostics(), self.firmware_page())
        ):
            self.stack.add_named(page, str(i))
        inner = Adw.Clamp(
            maximum_size=734, tightening_threshold=555, child=style(self.stack, 'surface')
        )
        self.scroll = Gtk.ScrolledWindow(vexpand=True)
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scroll.set_child(inner)
        self.status = label('Looking for headphones…', 'hint', True)
        self.status.set_wrap(True)
        self.status.set_max_width_chars(65)
        self.spinner = Gtk.Spinner()
        self.mark = button('', lambda: self.send('mark'))
        self.mark.set_child(
            box(drawing(18, 18, art.symbol, 'flag'), label('Mark a dropout'), gap=6)
        )
        self.mark.set_tooltip_text('Record the time and headset status in Diagnostics (Ctrl+D)')
        layout = Adw.ToolbarView(content=self.scroll)
        layout.add_top_bar(header)
        layout.add_bottom_bar(box(self.spinner, self.status, self.mark, css='foot'))
        self.split.set_content(layout)
        keys = Gtk.EventControllerKey()
        keys.connect('key-pressed', self.shortcut)
        self.add_controller(keys)
        self.tab(0)
        self.render(
            {
                'fields': {},
                'options': {},
                'events': (),
                'busy': 'Looking for headphones…',
                'ready': False,
                'online': False,
                'profile': None,
                'profiles': (),
                'message': '',
                'problem': '',
                'original': None,
                'paired': False,
                'pending': 0,
            }
        )
        self.connect('close-request', self.closing)

    def theme_changed(self, manager, *_):
        toggle(self, 'night', manager.get_dark())

    def shortcut(self, controller, key, keycode, state):
        if state & Gtk.accelerator_get_default_mod_mask() != Gdk.ModifierType.CONTROL_MASK:
            return False
        if Gdk.KEY_1 <= key < Gdk.KEY_1 + len(TABS):
            self.tab(key - Gdk.KEY_1)
            return True
        action = {Gdk.KEY_r: self.refresh, Gdk.KEY_d: self.mark}.get(key)
        if action and action.is_sensitive():
            action.emit('clicked')
            return True
        return False

    def closing(self, *_):
        app = self.get_application()
        if app and app.close_action.get_state().get_boolean() and app.hide_to_tray():
            return True
        self.stop_monitoring()
        return False

    def stop_monitoring(self):
        if not self.stopped:
            self.stopped = True
            Adw.StyleManager.get_default().disconnect(self.theme_handler)
            self.controller.stop()

    def send(self, *args):
        if self.updating:
            return
        self.controller.send(*args)

    def tab(self, index):
        self.navigation.select_row(self.nav[index])
        if self.split.get_collapsed():
            self.split.set_show_sidebar(False)

    def page_selected(self, navigation, item):
        if item is not None:
            index = item.get_index()
            self.stack.set_visible_child_name(str(index))
            self.page_title.set_title(TABS[index])
            self.scroll.get_vadjustment().set_value(0)

    def device_panel(self):
        self.link = label()
        self.dot = label('●')
        self.meta = label('', 'hint rail-meta')
        self.meta.set_halign(CENTER)
        self.meta.set_wrap(True)
        self.meta.set_justify(Gtk.Justification.CENTER)
        self.charge = label('', 'numbers')
        self.meter = drawing(24, 16, art.battery, None)
        self.battery_box = box(self.meter, self.charge, gap=5)
        status = box(box(self.dot, self.link, gap=6), self.battery_box, gap=14, css='device-state')
        status.set_halign(CENTER)
        device = device_header(status)
        self.navigation = style(
            Gtk.ListBox(selection_mode=Gtk.SelectionMode.BROWSE), 'navigation-sidebar'
        )
        for index, (title, key) in enumerate(zip(TABS, ('noise', 'eq', 'bt', 'pulse', 'chip'))):
            item = Gtk.ListBoxRow(
                child=box(
                    style(drawing(20, 20, art.symbol, key), 'nav-symbol'), label(title), gap=13
                )
            )
            item.set_tooltip_text(f'{title} (Ctrl+{index + 1})')
            self.navigation.append(item)
            self.nav.append(item)
        self.navigation.connect('row-selected', self.page_selected)
        self.navigation.connect('row-activated', lambda _, item: self.tab(item.get_index()))
        spacer = Gtk.Box(vexpand=True)
        scroller = Gtk.ScrolledWindow(
            child=column(device, self.navigation, spacer, self.meta, gap=0)
        )
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        toolbar = Adw.ToolbarView(content=scroller)
        toolbar.add_top_bar(Adw.HeaderBar(title_widget=Adw.WindowTitle(title='Tour Control')))
        return toolbar

    def switch(self, key, title, caption, note=None):
        ctrl = Gtk.Switch()
        self.switches[key] = ctrl
        ctrl.connect(
            'notify::active',
            lambda w, _: self.send(
                'option' if key in ('recover', 'restore', 'lock') else 'set',
                key,
                int(w.get_active()),
            ),
        )
        return row(title, caption, ctrl, note)

    def noise(self):
        self.modes = []
        self.icons = []
        for i, title in enumerate(MODES):
            b = button('', lambda n=i: self.send('set', 'mode', n), 'mode flat')
            picture = style(drawing(56, 56, art.mode_icon, i), 'mode-symbol')
            picture.set_halign(CENTER)
            text = label(title)
            text.set_xalign(0.5)
            text.set_wrap(True)
            text.set_justify(Gtk.Justification.CENTER)
            b.set_child(column(picture, text, gap=10))
            b.update_property([Gtk.AccessibleProperty.LABEL], [title])
            self.modes.append(b)
            self.icons.append(picture)
        self.strength = Gtk.Scale.new_with_range(H, 0, 7, 1)
        self.strength.set_round_digits(0)
        self.strength.set_size_request(176, -1)
        self.strength.set_valign(CENTER)
        self.strength.connect('value-changed', self.level_changed)
        self.level_text = label('– / 7', 'numbers strong')
        self.level_row = row('Fixed ANC level', '', box(self.strength, self.level_text, gap=8))
        self.lock_note = label('', 'numbers lock-hint')
        lock_row = self.switch(
            'lock', 'ANC Lock', 'Undo mode changes from the headset or phone.', self.lock_note
        )
        lock_row.set_tooltip_text('Choosing a different listening mode here turns off ANC Lock.')
        return column(
            column(label('Listening mode', 'heading'), box(*self.modes, even=True, gap=4), gap=13),
            column(
                label('Noise settings', 'heading'),
                panel(
                    lock_row,
                    self.switch(
                        'adaptive', 'Adaptive ANC', 'Adjust cancellation to your surroundings.'
                    ),
                    self.level_row,
                ),
                gap=11,
            ),
            column(
                label('Automatic controls', 'heading'),
                panel(
                    self.switch('talk', 'Smart Talk', 'Switch to TalkThru when you speak.'),
                    self.switch(
                        'pause', 'Auto play and pause', 'Pause when you take off the headphones.'
                    ),
                ),
                gap=11,
            ),
            gap=24,
        )

    def level_changed(self, scale):
        if self.updating:
            return
        if self.level_source:
            GLib.source_remove(self.level_source)
        value = round(scale.get_value())
        self.level_text.set_text(f'{value} / 7')
        key = self.level_key

        def commit():
            self.level_source = None
            if key == self.level_key and self.strength.get_sensitive():
                self.send('set', key, value)
            return False

        self.level_source = GLib.timeout_add(450, commit)

    def equalizer(self):
        self.preset_buttons = {
            name: button(name, lambda vals=g: self.edit(vals), 'flat')
            for name, g in PRESETS.items()
        }
        self.bands = []
        self.values = []
        bands = box(even=True, gap=0)
        gains = box(even=True, gap=0)
        frequencies = box(even=True, gap=0)
        for hz in FREQUENCIES:
            name = str(hz) if hz < 1000 else f'{hz // 1000}k'
            gain = label('–', 'band accent numbers')
            gain.set_xalign(0.5)
            freq = label(name, 'hint numbers')
            freq.set_xalign(0.5)
            slider = Gtk.Scale.new_with_range(V, -6, 6, 0.5)
            slider.set_size_request(32, 170)
            slider.set_has_origin(False)
            slider.set_draw_value(False)
            slider.set_round_digits(1)
            slider.set_inverted(True)
            slider.set_halign(CENTER)
            slider.update_property([Gtk.AccessibleProperty.LABEL], [f'{hz} Hz gain in dB'])
            slider.connect('change-value', self.move_band)
            slider.connect('value-changed', self.band_changed)
            self.values.append(gain)
            self.bands.append(slider)
            bands.append(slider)
            gains.append(gain)
            frequencies.append(freq)
        self.plot = drawing(1, 182, art.eq_plot, self.bands)
        self.plot.set_valign(Gtk.Align.FILL)
        overlay = style(Gtk.Overlay(child=self.plot), 'faders')
        overlay.add_overlay(bands)
        self.eq_caption = label('', 'hint', True)
        self.reset = button('Revert', lambda: self.edit(self.loaded_eq.gains))
        self.original = button('Load original', self.load_original)
        self.original.set_tooltip_text(
            'Load the curve saved at first connection. Apply to write it back.'
        )
        self.apply_eq = button('Apply to headset', self.apply, 'suggested-action')
        self.eq_panel = column(
            column(
                label('Presets', 'heading'),
                box(*self.preset_buttons.values(), even=True, gap=5, css='presets'),
                gap=12,
            ),
            column(
                box(label('Frequency bands', 'heading', True), label('Gain in dB', 'hint')),
                column(gains, overlay, frequencies, gap=4),
                gap=16,
            ),
            box(self.eq_caption, self.original, self.reset, self.apply_eq, gap=8),
            gap=23,
        )
        self.eq_caption.set_wrap(True)
        self.scene = choice(
            ['Off', 'Music', 'Movie', 'Game'], lambda i: self.send('set', 'spatial', i)
        )
        return column(
            self.eq_panel,
            panel(
                row('Spatial sound', 'Choose a listening scene.', self.scene),
                self.switch(
                    'dynamic', 'Low volume EQ', 'Adjust the tone at lower listening volumes.'
                ),
            ),
            gap=26,
        )

    def edit(self, gains, original=None):
        if not self.loaded_eq:
            return
        self.pending_eq = original or (
            self.loaded_eq if gains == self.loaded_eq.gains else self.loaded_eq.edit(gains)
        )
        self.update_eq()

    def load_original(self):
        eq = self.last['original']
        if eq:
            self.edit(eq.gains, eq)

    @staticmethod
    def move_band(slider, scroll_type, value):
        # Apply the same half-decibel steps when dragging as when using arrow keys.
        # Readbacks from the device bypass this signal and retain their precision.
        slider.set_value(round(value * 2) / 2)
        return True

    def band_changed(self, *_):
        if not self.updating:
            self.edit(tuple(w.get_value() for w in self.bands))

    def apply(self):
        if self.pending_eq:
            self.applied_eq = self.pending_eq
            self.send('set', 'eq', self.pending_eq)

    def update_eq(self):
        was = self.updating
        self.updating = True
        draft = self.pending_eq
        dirty = bool(draft and draft != self.loaded_eq)
        for i, (w, v) in enumerate(zip(self.bands, self.values)):
            db = draft.gains[i] if draft else 0
            w.set_value(db)
            v.set_text((f'{db:+g}' if db else '0') if draft else '–')
            w.set_tooltip_text(f'{FREQUENCIES[i]} Hz · {db:g} dB')
        for key, b in self.preset_buttons.items():
            active = draft is not None and PRESETS[key] == draft.gains
            toggle(b, 'on', active)
            b.update_state([Gtk.AccessibleState.PRESSED], [int(active)])
        self.eq_caption.set_text(
            'Unsaved changes' if dirty else ('On headset' if draft else 'Waiting for EQ')
        )
        self.reset.set_sensitive(dirty)
        self.original.set_sensitive(
            self.last.get('original') is not None and self.last.get('original') != self.pending_eq
        )
        self.apply_eq.set_sensitive(dirty)
        self.plot.queue_draw()
        self.updating = was

    def connection(self):
        self.profile = choice([], self.choose_profile)
        self.timer = choice(['Never', '30 minutes', '1 hour', '2 hours'], self.choose_timer)
        self.restart = button('Restart stereo', self.repair)
        self.log_box = column(gap=0, css='log')
        self.copy = button('Copy activity', self.copy_events)
        self.retry_note = label('', 'hint')
        return column(
            box(label('Bluetooth audio', 'heading', True), self.retry_note, self.restart),
            panel(
                row(
                    'Audio profile',
                    'Try SBC for dropouts. Call profiles use the headset mic.',
                    self.profile,
                ),
                self.switch(
                    'recover',
                    'Reconnect on timeout',
                    'Retry up to three times while Tour Control is open.',
                ),
                self.switch(
                    'restore',
                    'Restore ANC on reconnect',
                    'Return to ANC after reconnecting. ANC Lock takes priority.',
                ),
                row('Auto power off', 'Turn off the headset after inactivity.', self.timer),
            ),
            box(
                label('Activity', 'heading', True),
                button('Diagnostics', lambda: self.tab(3)),
                self.copy,
            ),
            self.log_box,
            gap=12,
        )

    def firmware_page(self):
        self.fw_device = Adw.ActionRow(title='JBL Tour One M2')
        self.fw_status = Adw.ActionRow(
            title='Custom firmware unavailable',
            subtitle='We have yet to verify that the M2 can run our code or recover from a failed update.',
        )
        self.fw_test = button('Run simulation', self.simulate_update, 'suggested-action')
        self.fw_result = row(
            'Test automatic rollback',
            'Try a policy update in memory on a virtual board. No headset commands are sent.',
            self.fw_test,
        )
        warning = label(
            'Experimental firmware can permanently disable or damage your headphones. '
            'Use it at your own risk. To the extent permitted by law, TourForge contributors '
            'accept no liability for damage or loss. Simulation cannot guarantee safe updates.',
            'hint',
        )
        warning.set_wrap(True)
        warning.set_max_width_chars(75)
        return column(
            box(label('Headset firmware', 'heading', True), label(f'Tour Control {__version__}', 'hint')),
            panel(self.fw_device, self.fw_status),
            label('Development tests', 'heading'),
            panel(self.fw_result),
            label('Firmware risks', 'heading'),
            warning,
            gap=14,
        )

    def simulate_update(self):
        try:
            cuts = firmware.recovery_check()
        except ValueError as exc:
            self.fw_result.set_title('Simulation failed')
            self.fw_result.set_subtitle(str(exc))
        else:
            self.fw_result.set_title('Simulation passed')
            self.fw_result.set_subtitle(
                f'The old policy survived {cuts} interrupted writes, corrupted data and a failed trial. '
                'A confirmed update persisted. No headset was tested.'
            )

    def diagnostics(self):
        self.metrics = []
        tiles = box(even=True, css='stats', gap=8)
        for title in ('Unmatched modes', 'ANC restores', 'Audio timeouts', 'Control timeouts'):
            number = label('0', 'metric numbers')
            self.metrics.append(number)
            caption = label(title, 'hint')
            caption.set_wrap(True)
            tiles.append(column(number, caption, gap=3))
        self.diag_link = label('', 'hint', True)
        self.diag_link.set_wrap(True)
        self.diag_lock = label('', 'accent')
        self.diag_lock.set_wrap(True)
        self.power_values = []
        self.power_note = label('', 'hint')
        self.power_note.set_wrap(True)
        self.power_note.set_max_width_chars(40)
        power_row = box(even=True, gap=8, css='stats')
        for title in ('Level', 'Charging status', 'Voltage'):
            value = label('', 'power-value numbers')
            value.set_wrap(True)
            self.power_values.append(value)
            power_row.append(column(label(title, 'hint'), value, gap=3))
        self.diag_filter = choice(FILTERS, lambda i: self.draw_history())
        self.diag_filter.set_tooltip_text(
            'Filter the timeline. Reports always include all saved events.'
        )
        self.diag_copy = button('Copy report', self.copy_report)
        self.diag_save = button('Save report', self.save_report)
        self.diagnostic_rows = column(gap=0, css='timeline')
        self.diag_total = label('', 'hint', True)
        self.more = button('Show more', self.more_events)
        self.display_limit = 35
        explanation = label(
            'Unmatched modes have no matching command in this log. '
            'The timeline flags connection losses within 30 seconds of a change.',
            'hint',
        )
        explanation.set_wrap(True)
        explanation.set_max_width_chars(79)
        return column(
            box(label('Overview', 'heading', True), self.diag_copy, self.diag_save),
            box(self.diag_link, self.diag_lock),
            tiles,
            explanation,
            Gtk.Separator(),
            box(label('Battery', 'heading', True), self.power_note),
            power_row,
            Gtk.Separator(),
            box(label('Timeline', 'heading'), self.diag_total, self.diag_filter),
            self.diagnostic_rows,
            self.more,
            gap=11,
        )

    def draw_power(self, data):
        power = data.get('power', {}) if data['online'] else {}
        values = battery_values(power, time.time())
        level, charging, mv = values
        labels = power_labels(values)
        if level is None:
            fallback = data['fields'].get('battery') if data['online'] else None
            if fallback is not None and 0 <= fallback <= 100:
                labels = (f'{fallback}% · Linux', *labels[1:])
        if mv is None and data['ready'] and data.get('voltage_supported') is False:
            labels = (*labels[:2], 'Not reported')
        for w, text in zip(self.power_values, labels):
            w.set_text(text)
        toggle(self.power_values[1], 'online', charging is True)
        if not data['online'] or not (power or data['ready']):
            note = 'Controls offline · See timeline for past readings'
        elif level is None and mv is None:
            note = 'Waiting for a fresh reading'
        else:
            times = []
            if level is not None:
                times.append(
                    ('Updated ' if mv is None else 'Level ') + timestamp(power['battery_at'])[11:19]
                )
            if mv is not None:
                times.append('Voltage ' + timestamp(power['voltage_at'])[11:19])
            note = '  ·  '.join(times)
        self.power_note.set_text(note)
        self.power_values[2].set_tooltip_text(
            'Bluetooth battery service'
            if mv is not None
            else 'No recent voltage from the battery service. The app never estimates it from percentage.'
        )

    def more_events(self):
        self.display_limit += 35
        self.draw_history(reset=False)

    def draw_history(self, reset=True):
        if not hasattr(self, 'diagnostic_rows'):
            return
        if reset:
            self.display_limit = 35
        history = self.last.get('history', ())
        for w, count in zip(self.metrics, counts(history)):
            w.set_text(str(count))
        self.diag_copy.set_sensitive(bool(history))
        self.diag_save.set_sensitive(bool(history))
        rows = self.diagnostic_rows
        while rows.get_first_child():
            rows.remove(rows.get_first_child())
        events = list(filtered(history, self.diag_filter.get_selected()))
        self.diag_total.set_text(f'{len(events)} of {len(history)} events')
        self.more.set_visible(len(events) > self.display_limit)
        if not events:
            rows.append(label('No events in this view yet.', 'hint entry'))
        for i, event in enumerate(events[: self.display_limit]):
            if i:
                rows.append(Gtk.Separator())
            stamp = timestamp(event['at'])
            clock = label(
                stamp[11:19] if event['session'] == 'earlier' else stamp[11:23], 'numbers hint'
            )
            clock.set_tooltip_text(stamp + '  ·  Session ' + event['session'])
            clock.set_width_chars(12)
            source = label(event['origin'], 'source')
            source.set_width_chars(10)
            kind = event['kind']
            toggle(source, 'warning', kind in ('unmatched', 'timeout', 'lost', 'failed', 'pause'))
            toggle(source, 'accent', kind in ('confirmed', 'matched', 'connected', 'marker'))
            message = label(
                ('Earlier · ' if event['session'] == 'earlier' else '') + event['text'], 'entrytext'
            )
            message.set_wrap(True)
            message.set_max_width_chars(57)
            message.set_selectable(True)
            detail = column(message, expand=True, gap=3)
            if note := nearby(event, history):
                link = label(note, 'warning hint')
                link.set_wrap(True)
                link.set_max_width_chars(52)
                detail.append(link)
            rows.append(box(clock, source, detail, css='entry', gap=9))

    def copy_report(self):
        self.get_clipboard().set(report(self.last.get('history', ())))
        self.diag_copy.set_label('Copied')
        GLib.timeout_add(1700, lambda: self.diag_copy.set_label('Copy report'))

    def save_report(self):
        content = report(self.last.get('history', ()))
        dialog = Gtk.FileDialog(
            title='Save diagnostic report', initial_name='Tour-Control-Diagnostics.txt'
        )

        def done(dlg, result):
            try:
                file = dlg.save_finish(result)
            except GLib.Error:
                return
            try:
                file.replace_contents(content.encode('utf-8'), None, False, 0, None)
                self.diag_save.set_label('Saved')
                GLib.timeout_add(1700, lambda: self.diag_save.set_label('Save report'))
            except GLib.Error as exc:
                Gtk.AlertDialog(message='Could not save report', detail=exc.message).show(self)

        dialog.save(self, None, done)

    def choose_timer(self, i):
        if i < 4:
            self.send('set', 'timer', (0, 30, 60, 120)[i])

    def choose_profile(self, i):
        if i < len(self.profile_keys):
            self.send('profile', self.profile_keys[i])

    def repair(self):
        dlg = Gtk.AlertDialog(
            message='Restart stereo audio?',
            detail='Playback will briefly stop as Linux reconnects the JBL stereo profile.',
            buttons=['Cancel', 'Restart stereo'],
            cancel_button=0,
            default_button=0,
        )

        def done(dialog, result):
            if dialog.choose_finish(result) == 1:
                self.send('repair')

        dlg.choose(self, None, done)

    def copy_events(self):
        self.get_clipboard().set('\n'.join(self.last['events']))
        self.copy.set_label('Copied')
        GLib.timeout_add(1600, lambda: self.copy.set_label('Copy activity'))

    def activity(self, events):
        while self.log_box.get_first_child():
            self.log_box.remove(self.log_box.get_first_child())
        for i, event in enumerate(events[:30] or ['No activity recorded yet.']):
            if i:
                self.log_box.append(Gtk.Separator())
            text = label(event, 'numbers event')
            text.set_selectable(True)
            text.set_wrap(True)
            text.set_max_width_chars(80)
            self.log_box.append(text)
        self.copy.set_sensitive(bool(events))

    def render(self, data):
        if self.stopped:
            return False
        self.updating = True
        old, self.last = self.last, data
        f = data['fields']
        ready = data['ready'] and not data['busy']
        free = not data['busy']
        self.spinner.set_visible(not free)
        self.spinner.set_spinning(not free)
        online = data['online']
        self.connect_audio.set_visible(not online and data['paired'])
        self.connect_audio.set_sensitive(free)
        self.refresh.set_sensitive(free)
        self.mark.set_sensitive(data['paired'])
        app = self.get_application()
        if app and app.tray:
            app.tray.update(data)
        self.link.set_text('Connected' if online else ('Disconnected' if free else 'Searching…'))
        toggle(self.dot, 'online', online)
        toggle(self.dot, 'hint', not online)
        codec = PROFILES.get(data['profile'], '')
        self.meta.set_text(
            '   ·   '.join(
                x for x in [codec, ('Firmware ' + f['firmware']) if 'firmware' in f else ''] if x
            )
        )
        product = f.get('product')
        if online and product is not None and f.get('firmware'):
            self.fw_device.set_subtitle(f"Product 0x{product:04X} · Firmware {f['firmware']}")
        else:
            self.fw_device.set_subtitle('Connect the headset to read its product and firmware.')
        self.draw_power(data)
        battery = f.get('battery')
        self.battery_box.set_visible(online and battery is not None and 0 <= battery <= 100)
        self.charge.set_text(f'{battery}%' if battery is not None else '')
        if battery is not None and battery != old.get('fields', {}).get('battery'):
            self.meter.set_draw_func(art.battery, min(100, battery))
        status = (
            (
                (
                    'Controls connected'
                    + ('   ·   ' + data['transport'] if data.get('transport') else '')
                )
                if data['ready']
                else 'Audio connected · Controls unavailable'
            )
            if online
            else (
                'Power on your headphones, then choose Connect.'
                if data['paired']
                else 'Pair your Tour One M2 in Bluetooth Settings, then refresh.'
            )
        )
        self.status.set_text(data['busy'] or data['problem'] or data['message'] or status)
        toggle(self.status, 'warning', bool(data['problem']))
        mode = f.get('mode')
        for i, b in enumerate(self.modes):
            toggle(b, 'on', mode == i)
            b.update_state([Gtk.AccessibleState.PRESSED], [int(mode == i)])
            b.set_sensitive(ready and mode is not None)
            self.icons[i].queue_draw()
        locked = data['options'].get('lock', False)
        lock_state = data.get('lock_status', '')
        self.lock_note.set_text(lock_state)
        self.lock_note.set_visible(locked)
        toggle(self.lock_note, 'accent', locked and ready and mode == 0)
        toggle(self.lock_note, 'warning', locked and (not ready or mode != 0))
        self.diag_lock.set_text(lock_state or 'ANC Lock off')
        toggle(self.diag_lock, 'accent', locked)
        self.diag_link.set_text(
            '   ·   '.join(
                x
                for x in [
                    'Audio connected' if online else 'Audio offline',
                    'Controls online' if data['ready'] else 'Controls offline',
                    codec,
                    data.get('transport'),
                ]
                if x
            )
        )
        for k, w in self.switches.items():
            if k in ('recover', 'restore', 'lock'):
                w.set_sensitive(free and data['paired'] and not (k == 'restore' and locked))
                w.set_active(data['options'].get(k, False))
            else:
                w.set_sensitive(ready and k in f and (k != 'adaptive' or mode == 0))
                w.set_active(bool(f.get(k, False)))
        self.level_key = key = 'ambient' if mode == 1 else 'level'
        level_title = 'Ambient level' if mode == 1 else 'Fixed ANC level'
        self.level_row.set_title(level_title)
        self.strength.update_property([Gtk.AccessibleProperty.LABEL], [level_title])
        self.strength.set_sensitive(
            ready and key in f and (mode == 1 or (mode == 0 and f.get('adaptive') == 0))
        )
        if not self.level_source:
            self.strength.set_value(f.get(key, 0))
            self.level_text.set_text(str(f.get(key, '–')) + ' / 7')
        if self.loaded_eq != f.get('eq'):
            self.loaded_eq = f.get('eq')
            self.pending_eq = self.loaded_eq
        if self.applied_eq and free:
            if self.loaded_eq == self.applied_eq:
                self.pending_eq = self.loaded_eq
            self.applied_eq = None
        self.eq_panel.set_sensitive(ready and 'eq' in f)
        if not old or old['fields'].get('eq') != f.get('eq') or old['original'] != data['original']:
            self.update_eq()
        for w, k, opts in [
            (self.scene, 'spatial', (0, 1, 2, 3)),
            (self.timer, 'timer', (0, 30, 60, 120)),
        ]:
            w.set_sensitive(ready and k in f)
            w.set_selected(opts.index(f[k]) if k in f else Gtk.INVALID_LIST_POSITION)
        if self.profile_keys != data['profiles']:
            self.profile_keys = data['profiles']
            self.profile.set_model(Gtk.StringList.new([PROFILES[n] for n in self.profile_keys]))
        self.profile.set_sensitive(online and free and bool(self.profile_keys))
        self.profile.set_selected(
            self.profile_keys.index(data['profile'])
            if data['profile'] in self.profile_keys
            else Gtk.INVALID_LIST_POSITION
        )
        self.restart.set_sensitive(
            online and free and not (data['profile'] or '').startswith('headset')
        )
        self.retry_note.set_text(f'{data["pending"]} retries left' if data['pending'] else '')
        if old.get('events') != data['events']:
            self.activity(data['events'])
        if not old or old.get('history') != data.get('history'):
            self.draw_history(reset=False)
        self.updating = False
        return False


class App(Adw.Application):
    def __init__(self):
        super().__init__(
            application_id='net.stormace.TourControl',
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self.add_main_option(
            'tray', 0, GLib.OptionFlags.NONE, GLib.OptionArg.NONE,
            'Start in the system tray if available', None,
        )
        self.window = None
        self.tray = None
        self.tray_wait = None
        self.hidden_in_tray = False
        self.preference = Path(GLib.get_user_config_dir()) / 'tour-control' / 'close-to-tray'

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.hide_action = Gio.SimpleAction.new('hide', None)
        self.hide_action.connect('activate', lambda *_: self.hide_to_tray())
        self.close_action = Gio.SimpleAction.new_stateful(
            'close-to-tray', None, GLib.Variant('b', self.preference.is_file())
        )
        self.close_action.connect('change-state', self.set_close_to_tray)
        quit_action = Gio.SimpleAction.new('quit', None)
        quit_action.connect('activate', lambda *_: self.quit())
        for action in (self.hide_action, self.close_action, quit_action):
            self.add_action(action)
        self.set_accels_for_action('app.hide', ['<Control>h'])
        self.set_accels_for_action('app.quit', ['<Control>q'])
        self.tray_available(False)

    def set_close_to_tray(self, action, state):
        try:
            if state.get_boolean():
                self.preference.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                self.preference.touch(mode=0o600)
            else:
                self.preference.unlink(missing_ok=True)
        except OSError as exc:
            Gtk.AlertDialog(message='Could not save tray preference', detail=str(exc)).show(self.window)
            return
        action.set_state(state)

    def ensure_window(self):
        if self.window:
            return
        css = Gtk.CssProvider()
        css.load_from_path(str(ASSETS / 'style.css'))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        self.window = Window(self)
        bus = self.get_dbus_connection()
        if bus:
            try:
                from .tray import Tray

                self.tray = Tray(
                    bus, ASSETS / 'tour-control.svg', self.activate, self.mark_dropout,
                    self.quit, self.tray_available,
                )
            except (ImportError, ValueError, GLib.Error) as exc:
                print(f'System tray unavailable: {exc}', file=sys.stderr)
            if self.tray:
                self.tray.update(self.window.last)
        self.window.controller.start()

    def mark_dropout(self):
        if self.window.mark.get_sensitive():
            self.window.send('mark')

    def tray_available(self, available):
        self.hide_action.set_enabled(available)
        self.close_action.set_enabled(available)
        if available and self.tray_wait:
            self.hide_to_tray()
        elif not available and self.hidden_in_tray:
            self.activate()

    def cancel_wait(self):
        if self.tray_wait:
            GLib.source_remove(self.tray_wait)
            self.tray_wait = None

    def hide_to_tray(self):
        if not self.hide_action.get_enabled():
            return False
        self.cancel_wait()
        self.hidden_in_tray = True
        self.window.set_visible(False)
        return True

    def do_command_line(self, command):
        if command.get_options_dict().contains('tray'):
            self.ensure_window()
            if self.hide_to_tray():
                return 0
            if self.tray and not self.window.get_visible():
                if not self.tray_wait:
                    self.tray_wait = GLib.timeout_add(2500, self.tray_timeout)
                return 0
        self.activate()
        return 0

    def tray_timeout(self):
        self.tray_wait = None
        self.activate()
        return GLib.SOURCE_REMOVE

    def do_activate(self):
        self.ensure_window()
        self.cancel_wait()
        self.hidden_in_tray = False
        self.window.present()

    def do_shutdown(self):
        self.cancel_wait()
        if self.tray:
            self.tray.close()
            self.tray = None
        if self.window:
            self.window.stop_monitoring()
            self.window.controller.join(timeout=4)
        Adw.Application.do_shutdown(self)
