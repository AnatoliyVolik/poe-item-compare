"""Tells the taskbar how to start the program again, so that a pinned icon works.

The window belongs to the overlay process, which is useless without its arguments; the launcher is what must be started.
"""
import ctypes as C
import uuid

IID_PROPERTY_STORE = uuid.UUID("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99").bytes_le
APP_USER_MODEL = uuid.UUID("9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3").bytes_le
RELAUNCH_COMMAND, RELAUNCH_ICON, RELAUNCH_NAME, APP_ID = 2, 3, 4, 5
VT_LPWSTR = 31
RELEASE, SET_VALUE, COMMIT = 2, 6, 7  # Places in the table of IPropertyStore.
NAME, PROGRAM_ID = "PoE Item Compare", "AnatoliyVolik.PoEItemCompare"


class Key(C.Structure):
    _fields_ = [("group", C.c_char * 16), ("number", C.c_uint32)]


class Value(C.Structure):
    _fields_ = [("kind", C.c_uint16), ("reserved", C.c_uint16 * 3), ("text", C.c_wchar_p), ("rest", C.c_void_p)]


def property_key(number):
    key = Key(number=number)
    C.memmove(C.byref(key), APP_USER_MODEL, 16)
    return key


def taskbar_identity(window, launcher):
    window.update_idletasks()
    hwnd = C.windll.user32.GetParent(window.winfo_id()) or window.winfo_id()
    store = C.c_void_p()
    if C.windll.shell32.SHGetPropertyStoreForWindow(C.c_void_p(hwnd), IID_PROPERTY_STORE, C.byref(store)) or not store:
        return False
    table = C.cast(C.cast(store, C.POINTER(C.c_void_p))[0], C.POINTER(C.c_void_p))
    set_value = C.WINFUNCTYPE(C.c_long, C.c_void_p, C.POINTER(Key), C.POINTER(Value))(table[SET_VALUE])
    good = True
    for number, text in ((RELAUNCH_COMMAND, f'"{launcher}"'), (RELAUNCH_ICON, f"{launcher},0"), (RELAUNCH_NAME, NAME),
                         (APP_ID, PROGRAM_ID)):
        good &= set_value(store, C.byref(property_key(number)), C.byref(Value(kind=VT_LPWSTR, text=text))) >= 0
    C.WINFUNCTYPE(C.c_long, C.c_void_p)(table[COMMIT])(store)
    C.WINFUNCTYPE(C.c_ulong, C.c_void_p)(table[RELEASE])(store)
    return good
