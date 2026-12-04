"""StatusNotifierItem and DBusMenu implementation using the GLib D-Bus API."""

from __future__ import annotations

import os

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib


ITEM_PATH = "/StatusNotifierItem"
MENU_PATH = "/Menu"
ITEM_IFACE = "org.kde.StatusNotifierItem"
MENU_IFACE = "com.canonical.dbusmenu"
WATCHER = "org.kde.StatusNotifierWatcher"

INTROSPECTION = """
<node>
  <interface name="org.kde.StatusNotifierItem">
    <method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="Scroll"><arg type="i" direction="in"/><arg type="s" direction="in"/></method>
    <signal name="NewTitle"/><signal name="NewIcon"/><signal name="NewAttentionIcon"/>
    <signal name="NewOverlayIcon"/><signal name="NewToolTip"/>
    <signal name="NewStatus"><arg type="s"/></signal>
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="WindowId" type="u" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconPixmap" type="a(iiay)" access="read"/>
    <property name="OverlayIconName" type="s" access="read"/>
    <property name="OverlayIconPixmap" type="a(iiay)" access="read"/>
    <property name="AttentionIconName" type="s" access="read"/>
    <property name="AttentionIconPixmap" type="a(iiay)" access="read"/>
    <property name="AttentionMovieName" type="s" access="read"/>
    <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <property name="Menu" type="o" access="read"/>
    <property name="XAyatanaLabel" type="s" access="read"/>
    <property name="XAyatanaLabelGuide" type="s" access="read"/>
    <property name="XAyatanaOrderingIndex" type="u" access="read"/>
  </interface>
  <interface name="com.canonical.dbusmenu">
    <method name="GetLayout"><arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="as" direction="in"/><arg type="u" direction="out"/><arg type="(ia{sv}av)" direction="out"/></method>
    <method name="GetGroupProperties"><arg type="ai" direction="in"/><arg type="as" direction="in"/><arg type="a(ia{sv})" direction="out"/></method>
    <method name="Event"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/><arg type="u" direction="in"/></method>
    <method name="EventGroup"><arg type="a(isvu)" direction="in"/><arg type="ai" direction="out"/></method>
    <method name="AboutToShow"><arg type="i" direction="in"/><arg type="b" direction="out"/></method>
    <method name="AboutToShowGroup"><arg type="ai" direction="in"/><arg type="ai" direction="out"/><arg type="aiai" direction="out"/></method>
    <property name="Version" type="u" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="TextDirection" type="s" access="read"/>
    <property name="IconThemePath" type="as" access="read"/>
    <signal name="LayoutUpdated"><arg type="u"/><arg type="i"/></signal>
    <signal name="ItemsPropertiesUpdated"><arg type="a(ia{sv})"/><arg type="a(ias)"/></signal>
    <signal name="ItemActivationRequested"><arg type="i"/><arg type="u"/></signal>
  </interface>
</node>
"""


class StatusNotifierItem:
    """Expose a tray item without the deprecated GTK Ayatana binding."""

    def __init__(self, activate, menu_action):
        self.activate_callback = activate
        self.menu_action = menu_action
        self.connection = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.bus_name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
        self.pixmaps: list[tuple[int, int, bytes]] = []
        self.tooltip = "Choose a location in Weather Tray settings."
        self.location = "Weather Tray"
        self.status = "Active"
        self.revision = 1
        self.menu_nodes: dict[int, dict] = {}
        self._build_menu([])

        self._request_name()
        info = Gio.DBusNodeInfo.new_for_xml(INTROSPECTION)
        self.item_registration = self.connection.register_object(
            ITEM_PATH,
            info.lookup_interface(ITEM_IFACE),
            self._item_method,
            self._item_property,
            None,
        )
        self.menu_registration = self.connection.register_object(
            MENU_PATH,
            info.lookup_interface(MENU_IFACE),
            self._menu_method,
            self._menu_property,
            None,
        )
        self._registered = False
        self._closed = False
        self._retry_source: int | None = GLib.timeout_add_seconds(5, self._watcher_retry)
        self._watcher_subscription = self.connection.signal_subscribe(
            "org.freedesktop.DBus",
            "org.freedesktop.DBus",
            "NameOwnerChanged",
            "/org/freedesktop/DBus",
            WATCHER,
            Gio.DBusSignalFlags.NONE,
            self._watcher_changed,
            None,
        )
        self._query_watcher_owner()

    def _request_name(self) -> None:
        reply = self.connection.call_sync(
            "org.freedesktop.DBus",
            "/org/freedesktop/DBus",
            "org.freedesktop.DBus",
            "RequestName",
            GLib.Variant("(su)", (self.bus_name, 4)),
            GLib.VariantType("(u)"),
            Gio.DBusCallFlags.NONE,
            3000,
            None,
        )
        result = reply.unpack()[0]
        if result not in (1, 4):
            raise RuntimeError(f"Could not acquire StatusNotifierItem bus name (result {result}).")

    def _query_watcher_owner(self) -> None:
        if self._closed or self._registered:
            return
        self.connection.call(
            "org.freedesktop.DBus",
            "/org/freedesktop/DBus",
            "org.freedesktop.DBus",
            "NameHasOwner",
            GLib.Variant("(s)", (WATCHER,)),
            GLib.VariantType("(b)"),
            Gio.DBusCallFlags.NONE,
            1500,
            None,
            self._watcher_owner_ready,
            None,
        )

    def _watcher_owner_ready(self, connection, result, _data) -> None:
        if self._closed:
            return
        try:
            has_owner = bool(connection.call_finish(result).unpack()[0])
        except GLib.Error:
            has_owner = False
        if has_owner:
            connection.call(
                WATCHER,
                "/StatusNotifierWatcher",
                WATCHER,
                "RegisterStatusNotifierItem",
                GLib.Variant("(s)", (self.bus_name,)),
                None,
                Gio.DBusCallFlags.NONE,
                2000,
                None,
                self._registration_ready,
                None,
            )

    def _registration_ready(self, connection, result, _data) -> None:
        if self._closed:
            return
        try:
            connection.call_finish(result)
            self._registered = True
        except GLib.Error:
            self._registered = False

    def _watcher_retry(self) -> bool:
        if self._closed or self._registered:
            self._retry_source = None
            return False
        self._query_watcher_owner()
        return True

    def _watcher_changed(self, _connection, _sender, _path, _interface, _signal, parameters, _data) -> None:
        _name, _old_owner, new_owner = parameters.unpack()
        self._registered = False
        if new_owner and not self._closed:
            if self._retry_source is None:
                self._retry_source = GLib.timeout_add_seconds(5, self._watcher_retry)
            self._query_watcher_owner()

    def _item_property(self, _connection, _sender, _path, _interface, name):
        scalar = {
            "Category": ("s", "ApplicationStatus"),
            "Id": ("s", "weather-tray"),
            "Title": ("s", "Weather Tray"),
            "Status": ("s", self.status),
            "WindowId": ("u", 0),
            "IconName": ("s", ""),
            "OverlayIconName": ("s", ""),
            "AttentionIconName": ("s", ""),
            "AttentionMovieName": ("s", ""),
            "ItemIsMenu": ("b", False),
            "Menu": ("o", MENU_PATH),
            "XAyatanaLabel": ("s", ""),
            "XAyatanaLabelGuide": ("s", ""),
            "XAyatanaOrderingIndex": ("u", 0),
        }
        if name in scalar:
            signature, value = scalar[name]
            return GLib.Variant(signature, value)
        if name in ("IconPixmap", "OverlayIconPixmap", "AttentionIconPixmap"):
            return GLib.Variant("a(iiay)", self.pixmaps if name == "IconPixmap" else [])
        if name == "ToolTip":
            return GLib.Variant(
                "(sa(iiay)ss)",
                ("", self.pixmaps, "Weather Tray", self.tooltip),
            )
        return None

    def _item_method(self, _connection, _sender, _path, _interface, method, _parameters, invocation):
        if method in ("Activate", "SecondaryActivate"):
            GLib.idle_add(self.activate_callback)
        invocation.return_value(GLib.Variant("()", ()))

    def update(self, pixmaps: list[tuple[int, int, bytes]], location: str, tooltip: str) -> None:
        self.pixmaps = pixmaps
        self.location = location
        self.tooltip = tooltip
        self.connection.emit_signal(
            None,
            ITEM_PATH,
            "org.freedesktop.DBus.Properties",
            "PropertiesChanged",
            GLib.Variant(
                "(sa{sv}as)",
                (
                    ITEM_IFACE,
                    {
                        "IconPixmap": GLib.Variant("a(iiay)", self.pixmaps),
                        "ToolTip": GLib.Variant("(sa(iiay)ss)", ("", self.pixmaps, "Weather Tray", self.tooltip)),
                    },
                    [],
                ),
            ),
        )
        self._signal(ITEM_IFACE, "NewIcon")
        self._signal(ITEM_IFACE, "NewToolTip")

    def update_menu(self, menu: list[dict]) -> None:
        self.revision += 1
        self._build_menu(menu)
        self.connection.emit_signal(
            None,
            MENU_PATH,
            MENU_IFACE,
            "LayoutUpdated",
            GLib.Variant("(ui)", (self.revision, 0)),
        )

    def _build_menu(self, menu: list[dict]) -> None:
        self.menu_nodes = {}

        def add(node: dict) -> dict:
            item = dict(node)
            item["children"] = [add(child) for child in node.get("children", [])]
            self.menu_nodes[int(item["id"])] = item
            return item

        self.menu_tree = [add(item) for item in menu]

    @staticmethod
    def _menu_properties(item: dict, wanted: list[str] | None = None) -> dict:
        properties = {}
        if item.get("separator"):
            properties["type"] = GLib.Variant("s", "separator")
        else:
            properties["type"] = GLib.Variant("s", "standard")
            properties["label"] = GLib.Variant("s", str(item.get("label", "")))
            properties["enabled"] = GLib.Variant("b", bool(item.get("enabled", True)))
            properties["visible"] = GLib.Variant("b", bool(item.get("visible", True)))
            if item.get("children"):
                properties["children-display"] = GLib.Variant("s", "submenu")
        if wanted:
            properties = {key: value for key, value in properties.items() if key in wanted}
        return properties

    def _layout_node(self, item: dict, depth: int, wanted: list[str] | None) -> GLib.Variant:
        children = []
        if depth != 0:
            next_depth = depth - 1 if depth > 0 else -1
            for child in item.get("children", []):
                # The av constructor wraps each child in a variant.
                children.append(self._layout_node(child, next_depth, wanted))
        props = self._menu_properties(item, wanted)
        return GLib.Variant("(ia{sv}av)", (int(item["id"]), props, children))

    def _menu_method(self, _connection, _sender, _path, _interface, method, parameters, invocation):
        values = parameters.unpack()
        if method == "GetLayout":
            parent_id, depth, wanted = values
            parent = {"id": 0, "label": "", "children": self.menu_tree} if parent_id == 0 else self.menu_nodes.get(parent_id)
            if parent is None:
                invocation.return_dbus_error("org.freedesktop.DBus.Error.InvalidArgs", "Unknown menu item")
                return
            layout = self._layout_node(parent, int(depth), list(wanted))
            invocation.return_value(
                GLib.Variant.new_tuple(GLib.Variant("u", self.revision), layout)
            )
            return
        if method == "GetGroupProperties":
            ids, wanted = values
            selected = self.menu_nodes.values() if not ids else (self.menu_nodes.get(int(item_id)) for item_id in ids)
            result = []
            for item in selected:
                if item is not None:
                    result.append((int(item["id"]), self._menu_properties(item, list(wanted))))
            invocation.return_value(GLib.Variant("(a(ia{sv}))", (result,)))
            return
        if method == "Event":
            item_id, event, _event_data, _timestamp = values
            self._dispatch(int(item_id), str(event))
            invocation.return_value(GLib.Variant("()", ()))
            return
        if method == "EventGroup":
            events = values[0]
            failed = []
            for item_id, event, _event_data, _timestamp in events:
                if int(item_id) not in self.menu_nodes:
                    failed.append(int(item_id))
                else:
                    self._dispatch(int(item_id), str(event))
            invocation.return_value(GLib.Variant("(ai)", (failed,)))
            return
        if method == "AboutToShow":
            invocation.return_value(GLib.Variant("(b)", (False,)))
            return
        if method == "AboutToShowGroup":
            ids = values[0]
            invocation.return_value(GLib.Variant("(aiai)", ([], [])))
            return
        invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", method)

    def _menu_property(self, _connection, _sender, _path, _interface, name):
        values = {"Version": ("u", 3), "Status": ("s", "normal"), "TextDirection": ("s", "ltr")}
        if name == "IconThemePath":
            return GLib.Variant("as", [])
        if name in values:
            signature, value = values[name]
            return GLib.Variant(signature, value)
        return None

    def _dispatch(self, item_id: int, event: str) -> None:
        item = self.menu_nodes.get(item_id)
        if item and event == "clicked" and item.get("enabled", True) and item.get("action"):
            self.menu_action(str(item["action"]))

    def _signal(self, interface: str, name: str, parameters: GLib.Variant | None = None) -> None:
        self.connection.emit_signal(None, ITEM_PATH, interface, name, parameters or GLib.Variant("()", ()))

    def close(self) -> None:
        self._closed = True
        if self._retry_source is not None:
            try:
                GLib.source_remove(self._retry_source)
            except GLib.Error:
                pass
            self._retry_source = None
        if self._watcher_subscription is not None:
            self.connection.signal_unsubscribe(self._watcher_subscription)
            self._watcher_subscription = None
        for registration in (self.item_registration, self.menu_registration):
            try:
                self.connection.unregister_object(registration)
            except GLib.Error:
                pass
        try:
            self.connection.call_sync(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "ReleaseName",
                GLib.Variant("(s)", (self.bus_name,)),
                GLib.VariantType("(u)"),
                Gio.DBusCallFlags.NONE,
                1000,
                None,
            )
        except GLib.Error:
            pass
