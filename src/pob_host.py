"""Runs Path of Building's calculation code without its window, via lua51.dll."""
import ctypes as C
import os
import pathlib
import time
import zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
POB_DIR = ROOT / "vendor" / "pob"
USER_DIR = ROOT / ".pob-user"
LUA_GLOBALSINDEX = -10002
LUA_MULTRET = -1

LuaCFunction = C.CFUNCTYPE(C.c_int, C.c_void_p)


class LuaError(RuntimeError):
    pass


class PobHost:
    def __init__(self, pob_dir=POB_DIR, user_dir=USER_DIR):
        """One process hosts one PoB copy: the DLLs and the working folder are per process."""
        user_dir.mkdir(exist_ok=True)
        os.chdir(pob_dir)
        C.windll.kernel32.SetDllDirectoryW(str(pob_dir))
        self.lua = C.CDLL(str(pob_dir / "lua51.dll"))
        self._bind()
        self.L = self.lua.luaL_newstate()
        if not self.L:
            raise LuaError("could not create Lua state")
        self.lua.luaL_openlibs(self.L)
        self._callbacks = []
        self._register("Deflate", self._deflate)
        self._register("Inflate", self._inflate)
        user_path = str(user_dir).replace("\\", "/") + "/"
        self.run(f"POB_USER_PATH = {lua_quote(user_path)}")
        self.run_file(ROOT / "src" / "pob_stubs.lua")
        started = time.perf_counter()
        status = self.eval("return POB_boot()")
        self.boot_seconds = time.perf_counter() - started
        if status != "ok":
            raise LuaError(f"{status}\n{self.log_tail()}")

    def _bind(self):
        lua = self.lua
        lua.luaL_newstate.restype = C.c_void_p
        lua.luaL_openlibs.argtypes = [C.c_void_p]
        lua.luaL_loadstring.argtypes = [C.c_void_p, C.c_char_p]
        lua.luaL_loadstring.restype = C.c_int
        lua.luaL_loadfile.argtypes = [C.c_void_p, C.c_char_p]
        lua.luaL_loadfile.restype = C.c_int
        lua.lua_pcall.argtypes = [C.c_void_p, C.c_int, C.c_int, C.c_int]
        lua.lua_pcall.restype = C.c_int
        lua.lua_gettop.argtypes = [C.c_void_p]
        lua.lua_gettop.restype = C.c_int
        lua.lua_settop.argtypes = [C.c_void_p, C.c_int]
        lua.lua_tolstring.argtypes = [C.c_void_p, C.c_int, C.POINTER(C.c_size_t)]
        lua.lua_tolstring.restype = C.c_void_p
        lua.lua_pushlstring.argtypes = [C.c_void_p, C.c_char_p, C.c_size_t]
        lua.lua_pushnil.argtypes = [C.c_void_p]
        lua.lua_pushcclosure.argtypes = [C.c_void_p, LuaCFunction, C.c_int]
        lua.lua_setfield.argtypes = [C.c_void_p, C.c_int, C.c_char_p]

    def _register(self, name, func):
        callback = LuaCFunction(func)
        self._callbacks.append(callback)
        self.lua.lua_pushcclosure(self.L, callback, 0)
        self.lua.lua_setfield(self.L, LUA_GLOBALSINDEX, name.encode())

    def _read(self, L, index):
        size = C.c_size_t()
        ptr = self.lua.lua_tolstring(L, index, C.byref(size))
        return None if not ptr else C.string_at(ptr, size.value)

    def _transform(self, L, transform):
        data = self._read(L, 1)
        try:
            result = transform(data)
        except (zlib.error, TypeError):
            self.lua.lua_pushnil(L)
            return 1
        self.lua.lua_pushlstring(L, result, len(result))
        return 1

    def _deflate(self, L):
        return self._transform(L, zlib.compress)

    def _inflate(self, L):
        return self._transform(L, zlib.decompress)

    def _finish(self, code, top):
        if code == 0:
            code = self.lua.lua_pcall(self.L, 0, LUA_MULTRET, 0)
        if code != 0:
            message = self._read(self.L, -1) or b"unknown Lua error"
            self.lua.lua_settop(self.L, top)
            raise LuaError(message.decode("utf-8", "replace"))
        value = None
        if self.lua.lua_gettop(self.L) > top:
            raw = self._read(self.L, top + 1)
            value = None if raw is None else raw.decode("utf-8", "replace")
        self.lua.lua_settop(self.L, top)
        return value

    def eval(self, code):
        top = self.lua.lua_gettop(self.L)
        return self._finish(self.lua.luaL_loadstring(self.L, code.encode("utf-8")), top)

    run = eval

    def run_file(self, path):
        top = self.lua.lua_gettop(self.L)
        return self._finish(self.lua.luaL_loadfile(self.L, str(path).encode("mbcs")), top)

    def log_tail(self, count=15):
        return self.eval(
            f"return table.concat(POB_LOG, '\\n', math.max(1, #POB_LOG - {count}), #POB_LOG)"
        ) or ""


def lua_quote(text):
    escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "")
    return f'"{escaped}"'


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    from games import GAMES
    game = GAMES[sys.argv[1] if len(sys.argv) > 1 else "poe1"]
    host = PobHost(game.pob_dir, game.user_dir)
    print(f"PoB loaded in {host.boot_seconds:.1f}s")
    print("version:", host.eval("return launch.versionNumber"))
    print("mode:", host.eval("return main.mode or launch.main.mode"))
