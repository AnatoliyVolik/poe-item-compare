-- Swaps an item into each slot it fits and reports the stat changes as JSON.
local json = require("dkjson")

local STATS = {
	"TotalEHP", "Life", "EnergyShield", "Mana",
	"FireResist", "ColdResist", "LightningResist", "ChaosResist",
	"Str", "Dex", "Int", "ReqStr", "ReqDex", "ReqInt",
	"TotalDPS", "TotalDot", "IgniteDPS", "PoisonDPS", "BleedDPS", "ImpaleDPS", "AverageHit",
	"Speed", "EffectiveMovementSpeedMod", "PreEffectiveCritChance", "CritMultiplier", "HitChance",
	"AreaOfEffectRadiusMetres", "ManaCost", "LifeCost",
	"Ward", "ManaUnreserved", "Armour", "PhysicalDamageReduction", "Evasion", "MeleeEvadeChance",
	"EffectiveBlockChance", "EffectiveSpellBlockChance", "EffectiveSpellSuppressionChance",
	"AttackDodgeChance", "SpellDodgeChance",
	"PhysicalMaximumHitTaken", "FireMaximumHitTaken", "ColdMaximumHitTaken",
	"LightningMaximumHitTaken", "ChaosMaximumHitTaken",
	"LifeRegenRecovery", "ManaRegenRecovery", "EnergyShieldRegenRecovery",
	"LifeLeechGainRate", "ManaLeechGainRate",
	"PowerChargesMax", "FrenzyChargesMax", "EnduranceChargesMax",
}

-- PoE 1 and PoE 2 PoB name a few mod line lists differently; missing lists are skipped.
local MOD_LINE_LISTS = { "enchantModLines", "scourgeModLines", "implicitModLines", "explicitModLines", "crucibleModLines", "runeModLines" }

local function unsupportedLines(item)
	local lines = {}
	for _, listName in ipairs(MOD_LINE_LISTS) do
		for _, modLine in ipairs(item[listName] or {}) do
			if modLine.extra then
				lines[#lines + 1] = modLine.line
			end
		end
	end
	return lines
end

-- Mirrors PoB's Mageblood handling: which magic utility flasks an item keeps active.
local function constantFlasks(tab, item)
	if not item then
		return {}
	end
	local left, right = 0, 0
	for _, mod in ipairs(item.modList or (item.slotModList and item.slotModList[1]) or {}) do
		if mod.name == "LeftActiveMagicUtilityFlasks" then
			left = left + mod.value
		elseif mod.name == "RightActiveMagicUtilityFlasks" then
			right = right + mod.value
		end
	end
	if left == 0 and right == 0 then
		return {}
	end
	local flasks = {}
	for _, slot in ipairs(tab.orderedSlots) do
		local flask = tab.items[slot.selItemId]
		if flask and flask.type == "Flask" and flask.rarity == "MAGIC"
			and not (flask.baseName:match("Life Flask") or flask.baseName:match("Mana Flask") or flask.baseName:match("Hybrid Flask")) then
			flasks[#flasks + 1] = flask.name
		end
	end
	local chosen, seen = {}, {}
	for index, name in ipairs(flasks) do
		if (index <= left or index > #flasks - right) and not seen[index] then
			seen[index] = true
			chosen[#chosen + 1] = name
		end
	end
	return chosen
end

local function missingFrom(names, other)
	local present, result = {}, {}
	for _, name in ipairs(other) do
		present[name] = true
	end
	for _, name in ipairs(names) do
		if not present[name] then
			result[#result + 1] = name
		end
	end
	return result
end

local function clean(value)
	if type(value) ~= "number" or value ~= value or value == math.huge or value == -math.huge then
		return 0
	end
	return value
end

local function build()
	return main.modes.BUILD
end

local function frames(count)
	for _ = 1, count do
		runCallback("OnFrame")
	end
	if launch.promptMsg then
		error(tostring(launch.promptMsg), 0)
	end
end

function POB_frames(count)
	frames(count or 2)
end

-- A new empty character, used by tests when no saved build exists.
function POB_new_build()
	main:SetMode("BUILD", false, "Test")
	frames(3)
	return "ok"
end

function POB_load_xml()
	main:SetMode("BUILD", false, "Imported", POB_INPUT)
	frames(3)
	return "ok"
end

local function dpsMode(calc)
	local full = calc({}, true)
	return clean(full.FullDPS) > 0
end

local function dpsOf(output, useFull)
	if useFull then
		return clean(output.FullDPS)
	end
	return clean(output.CombinedDPS) + clean(output.Minion and output.Minion.CombinedDPS)
end

local function snapshot(output, useFull)
	local stats = { DPS = dpsOf(output, useFull) }
	for _, key in ipairs(STATS) do
		stats[key] = clean(output[key])
	end
	return stats
end

-- PoE 1 PoB stores useSecondWeaponSet, PoE 2 PoB stores weaponSet.
local function activeWeaponSet(tab)
	return tab.activeItemSet.weaponSet or (tab.activeItemSet.useSecondWeaponSet and 2 or 1)
end

local function weaponSetCount(tab)
	return tab.GetWeaponSetCount and tab:GetWeaponSetCount() or 2
end

-- Weapon slots of every weapon set count, not only the active one: a build's main
-- skill can sit on the swap weapons.
local function slotUsable(tab, slot)
	if slot.inactive then
		return false
	end
	if slot.weaponSet then
		return slot.weaponSet <= weaponSetCount(tab)
	end
	return slot.shown()
end

local function fittingSlots(tab, item)
	local slots = {}
	for name, slot in pairs(tab.slots) do
		if slotUsable(tab, slot) and tab:IsItemValidForSlot(item, name) then
			slots[#slots + 1] = slot
		end
	end
	table.sort(slots, function(a, b) return a.slotName < b.slotName end)
	return slots
end

-- The weapon set PoB calculates with: PoE 2 follows the main skill's set.
local function calcWeaponSet(tab)
	local skills = build().skillsTab
	if tab.activeItemSet.weaponSet and skills.GetSocketGroupWeaponSet then
		return skills:GetSocketGroupWeaponSet(skills.socketGroupList[build().mainSocketGroup])
	end
	return activeWeaponSet(tab)
end

-- The skill group that represents a weapon set: the one with the highest DPS there.
-- The first group of a set is often a buff or support that deals no damage.
local setGroups = {}

local function groupForSet(set, calc, useFull)
	if setGroups[set] ~= nil then
		return setGroups[set] or nil
	end
	local best, bestDps
	for index, group in ipairs(build().skillsTab.socketGroupList) do
		if group.enabled and group["set" .. set] ~= false then
			local dps = dpsOf(calc({ weaponSet = set, mainSocketGroup = index }, useFull), useFull)
			if not bestDps or dps > bestDps then
				best, bestDps = index, dps
			end
		end
	end
	setGroups[set] = best or false
	return best
end

-- Runs fn(override) as if the given weapon set were in use, and restores the build.
local function withWeaponSet(tab, set, calc, useFull, fn)
	if not set or set == calcWeaponSet(tab) then
		return fn({})
	end
	local itemSet = tab.activeItemSet
	if itemSet.weaponSet then
		return fn({ weaponSet = set, mainSocketGroup = groupForSet(set, calc, useFull) })
	end
	local saved = itemSet.useSecondWeaponSet
	itemSet.useSecondWeaponSet = set == 2
	local ok, result = pcall(fn, {})
	itemSet.useSecondWeaponSet = saved
	if not ok then
		error(result)
	end
	return result
end

local function merged(base, extra)
	local result = {}
	for key, value in pairs(base) do result[key] = value end
	for key, value in pairs(extra) do result[key] = value end
	return result
end

function POB_compare()
	local tab = build().itemsTab
	local item = new("Item"):Item(POB_INPUT)
	if not item.base then
		return json.encode({ error = "unknown_item" })
	end
	tab:UpdateSockets()
	local calc = build().calcsTab:GetMiscCalculator()
	local useFull = dpsMode(calc)
	local before = snapshot(calc({}, useFull), useFull)
	setGroups = {}
	local results = {}
	local newFlasks = constantFlasks(tab, item)
	for _, slot in ipairs(fittingSlots(tab, item)) do
		local current = tab.items[slot.selItemId]
		local swapped = slot.weaponSet and slot.weaponSet ~= calcWeaponSet(tab)
		local pair = withWeaponSet(tab, slot.weaponSet, calc, useFull, function(override)
			return {
				swapped and snapshot(calc(override, useFull), useFull) or before,
				snapshot(calc(merged(override, { repSlotName = slot.slotName, repItem = item }), useFull), useFull),
			}
		end)
		local slotBefore, after = pair[1], pair[2]
		local oldFlasks = constantFlasks(tab, current)
		results[#results + 1] = {
			slot = slot.slotName,
			replaces = current and current.name or "",
			replacesType = current and current.type or "",
			before = slotBefore,
			after = after,
			effectsGained = missingFrom(newFlasks, oldFlasks),
			effectsLost = missingFrom(oldFlasks, newFlasks),
		}
	end
	local activation
	if item.type == "Flask" then
		activation = snapshot(calc({ toggleFlask = item }, useFull), useFull)
	elseif item.type == "Tincture" then
		activation = snapshot(calc({ toggleTincture = item }, useFull), useFull)
	elseif item.type == "Charm" then
		activation = snapshot(calc({ toggleCharm = item }, useFull), useFull)
	end
	return json.encode({
		item = item.name,
		itemType = item.type,
		dpsSource = useFull and "FullDPS" or "CombinedDPS",
		before = before,
		slots = results,
		activation = activation,
		unsupported = unsupportedLines(item),
	})
end

function POB_stats()
	local calc = build().calcsTab:GetMiscCalculator()
	local useFull = dpsMode(calc)
	return json.encode(snapshot(calc({}, useFull), useFull))
end

function POB_gear()
	local tab = build().itemsTab
	local result = {}
	for _, slot in ipairs(tab.orderedSlots) do
		if slotUsable(tab, slot) then
			local item = tab.items[slot.selItemId]
			-- PoE 2 limb and coin slots stay hidden while they are empty.
			local special = slot.slotName:match("^Arm %d") or slot.slotName:match("^Leg %d") or slot.slotName:match("^Prospero")
			if item or (not slot.nodeId and not special) then
				result[#result + 1] = { slot = slot.slotName, item = item and item.name or "",
					rarity = item and item.rarity or "" }
			end
		end
	end
	return json.encode(result)
end

-- Changes only the build held in memory. The PoB build file is never written.
function POB_equip(slotName)
	local tab = build().itemsTab
	local item = new("Item"):Item(POB_INPUT)
	local slot = tab.slots[slotName]
	if not item.base or not slot or not tab:IsItemValidForSlot(item, slotName) then
		return "invalid"
	end
	tab:AddItem(item, true)
	slot:SetSelItemId(item.id)
	if slotName:match("^Weapon 1") then
		local offHandName = slotName:gsub("^Weapon 1", "Weapon 2")
		local offHand = tab.slots[offHandName]
		local held = offHand and tab.items[offHand.selItemId]
		if held and not tab:IsItemValidForSlot(held, offHandName) then
			offHand:SetSelItemId(0)
		end
	end
	tab:PopulateSlots()
	build().buildFlag = true
	frames(2)
	return "ok"
end

-- Upgrade advice. Every modifier that can roll on an item is tried on, one at a time.

-- The item's text as a rare with the given explicit modifiers: base, quality, implicits and sockets stay.
local function rareRaw(item, explicitModLines)
	local explicit = item.explicitModLines
	item.explicitModLines = explicitModLines
	local ok, raw = pcall(item.BuildRaw, item)
	item.explicitModLines = explicit
	if not ok then
		error(raw)
	end
	-- Magic and normal items have their base inside the name line; rares have a title and a base line.
	local lines, index = {}, 0
	for line in (raw .. "\n"):gmatch("([^\n]*)\n") do
		index = index + 1
		if index > (item.title and 3 or 2) and not line:match("^Unique ID:") then
			lines[#lines + 1] = line
		end
	end
	return "Rarity: RARE\nNew Item\n" .. item.baseName .. "\n" .. table.concat(lines, "\n")
end

-- PoE 1 PoB keeps drop-only, corrupted and mercenary modifiers in the same table; only common ones can be planned for.
local function isCommon(item, modId)
	local mods = data.itemMods
	return not (mods.Explicit and item.affixes == mods.Item and not mods.Explicit[modId]) and not modId:match("^Delve")
end

-- The best tier of every modifier group that can appear on this item at this level.
local function rollableMods(item, maxLevel)
	local best = {}
	for modId, mod in pairs(item.affixes or {}) do
		if (mod.type == "Prefix" or mod.type == "Suffix") and isCommon(item, modId) and mod.weightKey and mod[1] and (mod.level or 1) <= maxLevel
			and item:GetModSpawnWeight(mod) > 0 then
			-- Damage types and the like share a group, so the text without numbers is part of the key.
			local key = mod.type .. "|" .. tostring(mod.group) .. "|" .. mod[1]:gsub("[%d%.%-%(%)]+", "#")
			if not best[key] or mod.level > best[key].level then
				best[key] = mod
			end
		end
	end
	local list = {}
	for key, mod in pairs(best) do
		list[#list + 1] = { key = key, mod = mod }
	end
	table.sort(list, function(a, b) return a.key < b.key end)
	return list
end

local function skeleton(line)
	return (line:gsub("%([%d%.%-]+%)", "#"):gsub("%d+%.?%d*", "#"))
end

-- Modifier text without numbers -> "Prefix" or "Suffix" for everything that can be on this item.
local function affixSides(item)
	local single, hybrid = {}, {}
	for modId, mod in pairs(item.affixes or {}) do
		if (mod.type == "Prefix" or mod.type == "Suffix") and isCommon(item, modId) and mod.weightKey and item:GetModSpawnWeight(mod) > 0 then
			for _, line in ipairs(mod) do
				(mod[2] and hybrid or single)[skeleton(line)] = mod.type
			end
		end
	end
	-- A line that also exists alone is more likely to be that modifier than a part of a two-line one.
	return setmetatable(single, { __index = hybrid })
end

-- slotName: where the item goes. With useInput the copied item in POB_INPUT is examined as it is
-- (what to craft on it); otherwise the worn item's base without modifiers (what to look for).
function POB_slot_mods(slotName, maxLevel, useInput)
	local tab = build().itemsTab
	local slot = tab.slots[slotName]
	local worn = slot and tab.items[slot.selItemId]
	local item = useInput and new("Item"):Item(POB_INPUT) or worn
	if not item or not item.base then
		return json.encode({ error = "no_item" })
	end
	if useInput then
		maxLevel = item.itemLevel or 100
	end
	tab:UpdateSockets()
	local calc = build().calcsTab:GetMiscCalculator()
	local useFull = dpsMode(calc)
	setGroups = {}
	local raw = rareRaw(item, useInput and item.explicitModLines or {})
	local result = withWeaponSet(tab, slot.weaponSet, calc, useFull, function(override)
		local function try(candidate)
			local output = calc(merged(override, { repSlotName = slotName, repItem = candidate }), useFull)
			return { dpsOf(output, useFull), clean(output.TotalEHP) }
		end
		local found = { now = try(item), blank = try(new("Item"):Item(raw)), mods = {}, lines = {} }
		for _, entry in ipairs(rollableMods(item, maxLevel)) do
			local mod, text, lines = entry.mod, raw, {}
			for _, line in ipairs(mod) do
				text = text .. "\n{range:0.5}" .. line
				lines[#lines + 1] = line
			end
			local value = try(new("Item"):Item(text))
			local stats = {}
			for hash, hashLines in pairs(mod.tradeHashes or {}) do
				stats[#stats + 1] = { id = tostring(hash), line = table.concat(hashLines, "\n") }
			end
			found.mods[#found.mods + 1] = { lines = lines, type = mod.type, group = mod.group, level = mod.level,
				dps = value[1], ehp = value[2], stats = stats }
		end
		if useInput then
			-- What each present modifier is worth: the result without it.
			local explicit, sides = item.explicitModLines, affixSides(item)
			for index, modLine in ipairs(explicit) do
				local rest = {}
				for other, line in ipairs(explicit) do
					if other ~= index then
						rest[#rest + 1] = line
					end
				end
				local value = try(new("Item"):Item(rareRaw(item, rest)))
				found.lines[#found.lines + 1] = { line = modLine.line, dps = value[1], ehp = value[2],
					side = sides[skeleton(modLine.line)] }
			end
		end
		return found
	end)
	result.type = item.type
	result.item, result.base, result.rarity, result.slot = item.name, item.baseName, item.rarity, slotName
	return json.encode(result)
end

local UPGRADE_SLOTS = {}
for _, name in ipairs({ "Helmet", "Body Armour", "Gloves", "Boots", "Amulet", "Ring", "Belt", "Weapon" }) do
	UPGRADE_SLOTS[name] = true
end

-- Slots worth checking for upgrades: worn equipment, without flasks, charms and jewels.
function POB_upgrade_slots()
	local tab = build().itemsTab
	local result = {}
	for _, slot in ipairs(tab.orderedSlots) do
		local item = tab.items[slot.selItemId]
		if item and item.base and item.affixes and not slot.nodeId and slotUsable(tab, slot)
			and (not slot.weaponSet or tab.activeItemSet.weaponSet or slot.weaponSet == calcWeaponSet(tab))
			and (slot.weaponSet or UPGRADE_SLOTS[(slot.slotName:gsub(" %d$", ""))]) then
			result[#result + 1] = slot.slotName
		end
	end
	return json.encode(result)
end

-- What map modifiers do to the build. POB_INPUT: JSON list of groups, each a list of
-- { who = "player" | "enemy", stat, type, value }. Returns the totals for the base, every group and all together.
function POB_map_effects()
	local config = build().configTab
	local groups = json.decode(POB_INPUT)
	local lists = { player = config.modList, enemy = config.enemyModList }
	local sizes = { player = #config.modList, enemy = #config.enemyModList }
	local function measure(chosen)
		for _, group in ipairs(chosen) do
			for _, mod in ipairs(group) do
				lists[mod.who]:NewMod(mod.stat, mod.type, mod.value, "Map")
			end
		end
		local ok, calc = pcall(function()
			local calc = build().calcsTab:GetMiscCalculator()
			local useFull = dpsMode(calc)
			local output = calc({}, useFull)
			return { dpsOf(output, useFull), clean(output.TotalEHP) }
		end)
		for who, list in pairs(lists) do
			for index = #list, sizes[who] + 1, -1 do
				list[index] = nil
			end
		end
		if not ok then
			error(calc)
		end
		return calc
	end
	local result = { base = measure({}), all = measure(groups), each = {} }
	for index, group in ipairs(groups) do
		result.each[index] = #group > 0 and measure({ group }) or result.base
	end
	return json.encode(result)
end

-- Facts about the main skill that decide which map modifiers matter.
function POB_traits()
	local calc = build().calcsTab:GetMiscCalculator()
	local output = calc({}, false)
	local hits = output.MainHand and output.MainHand.PhysicalHitAverage and output.MainHand or output
	local result = {}
	for _, kind in ipairs({ "Physical", "Fire", "Cold", "Lightning", "Chaos" }) do
		result[kind] = clean(hits[kind .. "HitAverage"])
	end
	for _, key in ipairs({ "Life", "EnergyShield", "Mana", "LifeRegenRecovery", "EnergyShieldRegenRecovery", "LifeLeechGainRate",
		"ManaLeechGainRate", "ManaCost", "TotalDPS", "TotalDot", "IgniteDPS", "PoisonDPS", "BleedDPS", "CombinedDPS" }) do
		result[key] = clean(output[key])
	end
	return json.encode(result)
end

-- Every loadout of the loaded build as a file for the game's Build Planner (PoE 2 only), made by PoB's own exporter.
function POB_tree_files(name)
	local exporter = LoadModule("Modules/BuildExportPoE2")
	local current = build()
	local loadouts = exporter.GetLoadouts(current)
	if #loadouts == 0 then
		for index, spec in ipairs(current.treeTab.specList) do
			loadouts[index] = { name = spec.title or tostring(index), specIndex = index,
				skillSetId = current.skillsTab.activeSkillSetId, itemSetId = current.itemsTab.activeItemSetId }
		end
	end
	local files = {}
	for _, loadout in ipairs(loadouts) do
		local spec = exporter.ResolveSelection(current, loadout)
		if spec then
			local title = #loadouts > 1 and (name .. " - " .. loadout.name) or name
			local content = exporter.BuildTable(current, { name = title }, loadout)
			-- Older exporters leave out which attribute to pick on a travel node.
			local picks = {}
			for nodeId, override in pairs(spec.hashOverrides or {}) do
				local node = spec.allocNodes[nodeId]
				if node and node.stringId and override.isAttribute and override.dn then
					picks[node.stringId] = "Allocate " .. override.dn
				elseif node and node.stringId and override.variantEffectId then
					for number, option in ipairs(spec.tree.nodes[nodeId].options or {}) do
						if option.effectId == override.variantEffectId then
							picks[node.stringId] = "<gold>{" .. number .. " · " .. (option.dn or option.name) .. "}"
						end
					end
				end
			end
			for _, passive in ipairs(content.passives) do
				passive.additional_text = passive.additional_text or picks[passive.id]
			end
			table.sort(content.passives, function(a, b) return a.id < b.id end)
			local taken = false
			for _, node in pairs(spec.allocNodes) do
				taken = taken or (node.type ~= "ClassStart" and node.type ~= "AscendClassStart")
			end
			if taken then
				files[#files + 1] = { title, json.encode(content, { indent = true }) }
			end
		end
	end
	return json.encode(files)
end
