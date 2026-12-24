-- PoE Item Compare: passive tree on demand
-- Stands in for TreeData/<version>/tree.lua of an older passive tree. The first time Path of Building opens a build
-- with that tree, the real files are downloaded from its own repository; the last one replaces this file.
local version = "@VERSION@"
local folder = "TreeData/" .. version .. "/"
if POB_LOG then
	error("open this build in Path of Building once: it will download the passive tree " .. version, 0)
end

local function attribute(text, name)
	return text:match("%f[%w]" .. name .. '="([^"]*)"')
end

local file = assert(io.open("manifest.xml", "rb"))
local manifest = file:read("*a")
file:close()
local branch, url
local names = {}
for tag, text in manifest:gmatch("<(%a+)%s([^>]*)>") do
	if tag == "Version" then
		branch = attribute(text, "branch")
	elseif tag == "Source" and attribute(text, "part") == "tree" then
		url = attribute(text, "url")
	elseif tag == "File" then
		local name = attribute(text, "name")
		if name:sub(1, #folder) == folder and not name:find("..", 1, true) then
			names[#names + 1] = name
		end
	end
end
assert(branch and url and #names > 0, "unknown passive tree " .. version)
url = url:gsub("{branch}", branch)

local curl = require("lcurl.safe")
local easy = curl.easy()
easy:setopt(curl.OPT_FAILONERROR, true)
easy:setopt(curl.OPT_ACCEPT_ENCODING, "")
if launch and launch.connectionProtocol then
	easy:setopt(curl.OPT_IPRESOLVE, launch.connectionProtocol)
end
if launch and launch.proxyURL then
	easy:setopt(curl.OPT_PROXY, launch.proxyURL)
end
local tree
for _, name in ipairs(names) do
	ConPrintf("Downloading %s", name)
	local parts, done, reason = {}, nil, nil
	easy:setopt_url(url .. name:gsub("{space}", "%%20"):gsub(" ", "%%20"))
	easy:setopt_writefunction(function(data)
		parts[#parts + 1] = data
		return true
	end)
	for _ = 1, 3 do
		parts = {}
		done, reason = easy:perform()
		if done then break end
	end
	if not done then
		easy:close()
		error("The passive tree " .. version .. " could not be downloaded (" .. reason:msg() .. "). Check the internet connection and open the build again.", 0)
	end
	local content = table.concat(parts)
	if name == folder .. "tree.lua" then
		tree = content
	else
		local output = assert(io.open((name:gsub("{space}", " ")), "wb"))
		output:write(content)
		output:close()
	end
end
easy:close()
local load = assert(loadstring(tree or ""))
file = assert(io.open(folder .. "tree.lua", "wb"))
file:write(tree)
file:close()
return load()
