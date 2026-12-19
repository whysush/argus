"""Give the keyboard to an override-redirect window. Tk refuses to do this itself, so it is done through Xlib."""
from __future__ import annotations

import ctypes
import ctypes.util
import tkinter as tk


def load_x11() -> ctypes.CDLL:
    x11 = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
    x11.XOpenDisplay.restype = ctypes.c_void_p
    pointer = ctypes.POINTER(ctypes.c_ulong)
    x11.XQueryTree.argtypes = [ctypes.c_void_p, ctypes.c_ulong, pointer, pointer, ctypes.POINTER(pointer),
                               ctypes.POINTER(ctypes.c_uint)]
    x11.XFree.argtypes = [ctypes.c_void_p]
    return x11


_HANDLER = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
_ignore_error = _HANDLER(lambda display, event: 0)


def survive_x_errors() -> None:
    """Xlib ends the program on any X error, for example when a window has just disappeared. Call this before Tk starts:
    Tk then passes every error that it does not handle itself to this function, which ignores it."""
    x11 = load_x11()
    x11.XSetErrorHandler.restype = ctypes.c_void_p
    x11.XSetErrorHandler(_ignore_error)


def wrapper_id(x11: ctypes.CDLL, display: int, window: tk.Toplevel) -> int:
    """X id of the outermost window. Tk puts every toplevel inside a wrapper window, which is a child of the root."""
    xid = window.winfo_id()
    # `display` is a second connection. Tk must finish creating the window first, and asking for the pointer position waits
    # until the X server has processed everything that Tk has sent.
    window.winfo_pointerxy()
    while True:
        root, parent, count = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_uint()
        children = ctypes.POINTER(ctypes.c_ulong)()
        if not x11.XQueryTree(display, xid, ctypes.byref(root), ctypes.byref(parent), ctypes.byref(children),
                              ctypes.byref(count)):
            return xid
        if children:
            x11.XFree(children)
        if parent.value in (0, root.value):
            return xid
        xid = parent.value


class KeyboardFocus:
    def __init__(self) -> None:
        self.x11 = load_x11()
        self.x11.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.x11.XSetInputFocus.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
        self.x11.XGetInputFocus.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_int)]
        # A window that is not visible yet makes XSetInputFocus fail with BadMatch. Xlib would end the process, so ignore it.
        handler = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
        self._ignore = handler(lambda display, event: 0)
        self.display = self.x11.XOpenDisplay(None)
        self._handler = handler

    def holder(self) -> int:
        window, revert = ctypes.c_ulong(), ctypes.c_int()
        self.x11.XGetInputFocus(self.display, ctypes.byref(window), ctypes.byref(revert))
        return window.value

    def give(self, window: tk.Toplevel) -> None:
        target = wrapper_id(self.x11, self.display, window)
        if not window.winfo_viewable() or self.holder() == target:
            return
        self.x11.XSetErrorHandler.restype = ctypes.c_void_p
        previous = self.x11.XSetErrorHandler(self._ignore)
        self.x11.XSetInputFocus(self.display, target, 2, 0)  # 2 = revert to the parent, 0 = current time.
        self.x11.XSync(self.display, 0)
        self.x11.XSetErrorHandler(ctypes.cast(previous, self._handler) if previous else None)
