-- Headless replacement for the SimpleGraphic host API used by Path of Building.
-- Nothing here draws, opens a window, or touches the network.

package.path = "./?.lua;./lua/?.lua;./lua/?/init.lua;" .. package.path
package.cpath = "./?.dll;" .. package.cpath
arg = arg or {}

POB_LOG = {}
local mainObject
local noop = function() end

function SetMainObject(obj) mainObject = obj end
function runCallback(name, ...)
	if mainObject and mainObject[name] then
		return mainObject[name](mainObject, ...)
	end
end

local imageHandle = {}
imageHandle.__index = imageHandle
function imageHandle:Load() self.valid = true end
function imageHandle:Unload() self.valid = false end
function imageHandle:IsValid() return self.valid == true end
function imageHandle:IsLoading() return false end
function imageHandle:SetLoadingPriority() end
function imageHandle:ImageSize() return 1, 1 end
function NewImageHandle() return setmetatable({}, imageHandle) end

for _, name in ipairs({
	"RenderInit", "SetWindowTitle", "SetClearColor", "SetDrawLayer", "SetViewport",
	"SetDrawColor", "DrawImage", "DrawImageQuad", "DrawString", "SetCursorPos",
	"ShowCursor", "ConExecute", "ConClear", "ConPrintTable", "Copy", "OpenURL",
	"SetProfiling", "Restart", "Exit", "TakeScreenshot", "SetForeground",
	"SpawnProcess", "AbortSubScript", "SetDPIScaleOverridePercent", "LoadFont",
}) do
	_G[name] = noop
end

function ConPrintf(fmt, ...)
	local ok, text = pcall(string.format, fmt, ...)
	POB_LOG[#POB_LOG + 1] = ok and text or tostring(fmt)
end

function GetTime() return os.clock() * 1000 end
function GetCursorPos() return 0, 0 end
function GetScreenSize() return 1920, 1080 end
function GetVirtualScreenSize() return 1920, 1080 end
function GetScreenScale() return 1 end
function GetDPIScaleOverridePercent() return 1 end
function GetDrawLayer() return 0, 0 end
function GetDrawColor() return 1, 1, 1, 1 end
function GetAsyncCount() return 0 end
function GetCloudProvider() return nil end
function IsKeyDown() return false end
function Paste() return nil end
function DrawStringWidth(height, _, text) return #tostring(text or "") * (height or 12) * 0.5 end
function DrawStringCursorIndex() return 0 end
function StripEscapes(text)
	return (text:gsub("%^%d", ""):gsub("%^x%x%x%x%x%x%x", ""))
end

function GetScriptPath() return "." end
function GetRuntimePath() return "." end
function GetUserPath() return POB_USER_PATH end
function GetWorkDir() return "." end
function SetWorkDir() end
function MakeDir() return true end
function RemoveDir() return true end
function NewFileSearch() return nil end

-- Background scripts are only used for updates and web requests.
function LaunchSubScript() return nil end
function IsSubScriptRunning() return false end

function PCall(func, ...)
	local args, count = { ... }, select("#", ...)
	local ret = { xpcall(function() return func(unpack(args, 1, count)) end, debug.traceback) }
	if ret[1] then
		table.remove(ret, 1)
		return nil, unpack(ret)
	end
	return ret[2]
end

local function resolve(fileName)
	return fileName:match("%.lua$") and fileName or (fileName .. ".lua")
end

function LoadModule(fileName, ...)
	local func, err = loadfile(resolve(fileName))
	if not func then error("LoadModule: " .. tostring(err)) end
	return func(...)
end

function PLoadModule(fileName, ...)
	local func, err = loadfile(resolve(fileName))
	if not func then return "PLoadModule: " .. tostring(err) end
	return PCall(func, ...)
end

function POB_boot()
	local chunk = assert(loadfile("Launch.lua"))
	chunk()
	launch.CheckForUpdate = noop
	runCallback("OnInit")
	runCallback("OnFrame")
	if launch.promptMsg then
		return "PoB error: " .. tostring(launch.promptMsg)
	end
	if not launch.main then
		return "PoB error: main module did not load"
	end
	return "ok"
end
