"""A StatusNotifierItem on the user's session bus. No GTK 3 dependency."""

import gi

from gi.repository import Gio, GLib

from .protocol import MODES

WATCHER = 'org.kde.StatusNotifierWatcher'
ITEM = 'org.kde.StatusNotifierItem'
PATH = '/StatusNotifierItem'
MENU = '/TourControlMenu'
INTERFACE = Gio.DBusNodeInfo.new_for_xml(f"""
<node>
  <interface name="{ITEM}">
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconPixmap" type="a(iiay)" access="read"/>
    <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
    <property name="Menu" type="o" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <method name="Activate"><arg type="i"/><arg type="i"/></method>
    <method name="SecondaryActivate"><arg type="i"/><arg type="i"/></method>
    <method name="ContextMenu"><arg type="i"/><arg type="i"/></method>
    <signal name="NewToolTip"/>
  </interface>
</node>""").interfaces[0]


def status_text(data):
    if not data['online']:
        return 'Disconnected'
    fields = data['fields']
    mode = fields.get('mode')
    text = MODES[mode] if data['ready'] and mode in range(len(MODES)) else 'Connected'
    battery = fields.get('battery')
    if battery is not None and 0 <= battery <= 100:
        text += f' · {battery}%'
    return text


def icon_pixmap(icon):
    """StatusNotifier pixels are ARGB in network byte order."""
    gi.require_version('GdkPixbuf', '2.0')
    from gi.repository import GdkPixbuf

    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(icon), 32, 32, False)
    if not pixbuf.get_has_alpha():
        pixbuf = pixbuf.add_alpha(False, 0, 0, 0)
    rgba = pixbuf.get_pixels()
    argb = bytearray(len(rgba))
    for channel in range(4):
        argb[channel::4] = rgba[(channel - 1) % 4::4]
    return (32, 32, bytes(argb))


class Tray:
    def __init__(self, bus, icon, show, mark, quit_app, availability):
        # Distributions without the GLib D-Bus menu binding can still run the app.
        gi.require_version('Dbusmenu', '0.4')
        from gi.repository import Dbusmenu

        self.bus = bus
        self.show = show
        self.availability = availability
        self.cancel = Gio.Cancellable()
        self.watcher = None
        self.owner = None
        self.props = {
            'Id': GLib.Variant('s', 'tour-control'),
            'Title': GLib.Variant('s', 'Tour Control'),
            'Category': GLib.Variant('s', 'Hardware'),
            'Status': GLib.Variant('s', 'Active'),
            'IconName': GLib.Variant('s', ''),
            'IconPixmap': GLib.Variant('a(iiay)', [icon_pixmap(icon)]),
            'ItemIsMenu': GLib.Variant('b', False),
            'Menu': GLib.Variant('o', MENU),
        }
        root = Dbusmenu.Menuitem.new()

        def item(title, callback=None):
            entry = Dbusmenu.Menuitem.new()
            entry.property_set('label', title)
            entry.property_set_bool('enabled', callback is not None)
            if callback:
                entry.connect('item-activated', lambda *_: callback())
            root.child_append(entry)
            return entry

        self.summary = item('Tour Control')
        item('Show Tour Control', show)
        self.mark = item('Mark a dropout', mark)
        item('Quit Tour Control', quit_app)
        self.server = Dbusmenu.Server.new(MENU)
        self.server.set_root(root)
        register = getattr(bus, 'register_object_with_closures2', bus.register_object)
        self.registration = register(PATH, INTERFACE, self._method, self._property)
        Gio.DBusProxy.new(
            bus, Gio.DBusProxyFlags.DO_NOT_AUTO_START, None, WATCHER,
            '/StatusNotifierWatcher', WATCHER, self.cancel, self._watch,
        )

    def update(self, data):
        text = status_text(data)
        self.mark.property_set_bool('enabled', data['paired'])
        if text != self.summary.property_get('label'):
            self.summary.property_set('label', text)
            self.props['ToolTip'] = GLib.Variant('(sa(iiay)ss)', ('', [], 'Tour Control', text))
            self.bus.emit_signal(None, PATH, ITEM, 'NewToolTip', None)

    def _method(self, bus, sender, path, interface, method, args, invocation):
        invocation.return_value(None)
        self.show()

    def _property(self, bus, sender, path, interface, name):
        return self.props.get(name)

    def _watch(self, source, result):
        try:
            watcher = Gio.DBusProxy.new_finish(result)
        except GLib.Error:
            return
        if self.cancel.is_cancelled():
            return
        self.watcher = watcher
        watcher.connect('notify::g-name-owner', self._sync)
        watcher.connect('g-properties-changed', self._sync)
        self._sync(watcher)

    def _sync(self, watcher, *_):
        host = watcher.get_cached_property('IsStatusNotifierHostRegistered')
        owner = watcher.get_name_owner() if host and host.get_boolean() else None
        if owner == self.owner or self.cancel.is_cancelled():
            return
        self.owner = owner
        self.availability(False)
        if owner:
            watcher.call(
                'RegisterStatusNotifierItem', GLib.Variant('(s)', (PATH,)),
                Gio.DBusCallFlags.NONE, 5000, self.cancel, self._registered, owner,
            )

    def _registered(self, watcher, result, owner):
        try:
            watcher.call_finish(result)
        except GLib.Error:
            return
        if self.owner == owner and not self.cancel.is_cancelled():
            self.availability(True)

    def close(self):
        self.cancel.cancel()
        self.bus.unregister_object(self.registration)
        self.server = None
        self.watcher = None
