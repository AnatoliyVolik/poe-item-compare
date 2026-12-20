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
