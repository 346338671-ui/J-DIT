--[[
达芬奇脚本：标记点自动截取帧 v6
基于 v5 修复版，改动：
1. 源帧计算加入片段左裁切偏移 GetLeftOffset()，裁切过的 OK 条不再偏帧。
2. 搜索素材时排除目标轨道，重复运行不会把已生成的静帧当源素材；
   目标位置已有片段时跳过，避免重复堆叠。
3. 保留标记名称/颜色/类型，运行后在桌面输出候选帧清单 JSON，
   供后续截图核对（哪条素材、哪个源帧、哪个标记）。
DaVinci Resolve script: auto-grab frames at markers, v6. Based on the v5 fix; changes: 1.
Source-frame math includes clip left-crop offset GetLeftOffset(), so cropped OK takes no longer
land off-frame. 2. Source search excludes the target track, so reruns never treat generated
stills as source; positions already holding a clip are skipped to avoid stacking. 3. Marker
name/color/kind preserved; a candidate-frame JSON list is written to the Desktop for later
screenshot checks (which clip, which source frame, which marker).
--]]

local resolve = Resolve()
if not resolve then return end

local function jsonEscape(s)
    return tostring(s or ""):gsub('[%z\1-\31\\"]', function(c)
        if c == '"' then return '\\"' end
        if c == '\\' then return '\\\\' end
        return string.format('\\u%04x', string.byte(c))
    end)
end

local function getTimelineItemAtFrame(timeline, absoluteFrame, excludeTrack)
    local videoTrackCount = timeline:GetTrackCount("video")
    for trackIndex = videoTrackCount, 1, -1 do
        if trackIndex ~= excludeTrack then
            local items = timeline:GetItemListInTrack("video", trackIndex)
            if items then
                for _, item in ipairs(items) do
                    if item:GetStart() <= absoluteFrame and absoluteFrame < item:GetEnd() then
                        return item, trackIndex
                    end
                end
            end
        end
    end
    return nil, nil
end

local function main()
    print("============================================================")
    print("达芬奇标记点自动截取帧脚本 v6 / DaVinci Resolve marker frame-grab script v6")
    print("============================================================")

    local project = resolve:GetProjectManager():GetCurrentProject()
    local timeline = project:GetCurrentTimeline()
    if not timeline then print("✗ 错误：未找到活动时间线 / Error: no active timeline found") return end

    local timelineStart = timeline:GetStartFrame()
    local mediaPool = project:GetMediaPool()
    local videoTrackCount = timeline:GetTrackCount("video")

    -- 1. 收集标记（保留名称/颜色/类型，同帧优先时间线标记）
    -- 1. Collect markers (keep name/color/kind; timeline markers win ties on the same frame)
    local allMarkers = {}
    for t = 1, videoTrackCount do
        local items = timeline:GetItemListInTrack("video", t)
        if items then
            for _, item in ipairs(items) do
                local clipMarkers = item:GetMarkers()
                if clipMarkers then
                    local leftOffset = item.GetLeftOffset and item:GetLeftOffset() or 0
                    for frameOffset, info in pairs(clipMarkers) do
                        -- 片段标记偏移相对源素材，须减左裁切才是时间线位置
                        -- Clip-marker offsets are relative to source media; subtract left crop for
                        -- timeline position.
                        local absFrame = item:GetStart() + tonumber(frameOffset) - leftOffset
                        if absFrame >= item:GetStart() and absFrame < item:GetEnd() then
                            allMarkers[absFrame] = { kind = "clip", name = info.name or "", color = info.color or "" }
                        end
                    end
                end
            end
        end
    end
    local tlMarkers = timeline:GetMarkers()
    if tlMarkers then
        for frameOffset, info in pairs(tlMarkers) do
            local absFrame = timelineStart + tonumber(frameOffset)
            allMarkers[absFrame] = { kind = "timeline", name = info.name or "", color = info.color or "" }
        end
    end

    local sortedFrames = {}
    for f, _ in pairs(allMarkers) do table.insert(sortedFrames, f) end
    table.sort(sortedFrames)
    if #sortedFrames == 0 then print("✗ 警告：未找到任何标记点 / Warning: no markers found") return end
    print(string.format("✓ 找到 %d 个标记点 / Found %d markers", #sortedFrames, #sortedFrames))

    -- 2. 目标轨道：顶层空轨道，否则提示新建
    -- 2. Target track: topmost empty track, else prompt to create one.
    local targetTrack = videoTrackCount
    local topItems = timeline:GetItemListInTrack("video", videoTrackCount)
    if topItems and #topItems > 0 then
        local added = timeline.AddTrack and timeline:AddTrack("video")
        if added then
            targetTrack = videoTrackCount + 1
            print(string.format("✓ 已自动新建视频轨道 %d / Created new video track %d", targetTrack, targetTrack))
        else
            print(string.format("⚠ 警告：最顶层轨道 %d 已有素材且自动新建失败，请手动新建空视频轨道再运行。/ Warning: top track %d already has clips and auto-create failed; create an empty video track manually and rerun.", videoTrackCount, videoTrackCount))
            targetTrack = videoTrackCount + 1
        end
    else
        print(string.format("✓ 将输出到顶层空轨道 %d / Output to top empty track %d", targetTrack, targetTrack))
    end
    -- 已占用位置（防重复运行堆叠）
    -- Occupied positions (prevent rerun stacking)
    local occupied = {}
    local existing = timeline:GetItemListInTrack("video", targetTrack)
    if existing then
        for _, it in ipairs(existing) do occupied[it:GetStart()] = true end
    end

    -- 3. 执行截帧并记录清单
    -- 3. Grab frames and record the list
    local successCount, skipCount = 0, 0
    local records = {}
    for _, absFrame in ipairs(sortedFrames) do
        local marker = allMarkers[absFrame]
        print(string.format("\n处理 [%s标记: %s] (绝对帧: %.0f) / Processing [%s marker: %s] (absolute frame: %.0f)", marker.kind, marker.name, absFrame, marker.kind, marker.name, absFrame))
        if occupied[math.floor(absFrame)] then
            print("  ↷ 跳过：目标位置已有片段（可能已运行过）/ Skipped: target position already has a clip (may have run before)")
            skipCount = skipCount + 1
        else
            local item, sourceTrack = getTimelineItemAtFrame(timeline, absFrame, targetTrack)
            if item and item:GetMediaPoolItem() then
                local mediaPoolItem = item:GetMediaPoolItem()
                local offsetInItem = absFrame - item:GetStart()
                local leftOffset = 0
                if item.GetLeftOffset then leftOffset = item:GetLeftOffset() or 0 end
                local clipProperties = mediaPoolItem:GetClipProperty()
                local sourceStart = tonumber(clipProperties["Start"]) or 0
                local sourceFrame = sourceStart + leftOffset + offsetInItem
                local result = mediaPool:AppendToTimeline({{
                    mediaPoolItem = mediaPoolItem,
                    startFrame = math.floor(sourceFrame),
                    endFrame = math.floor(sourceFrame) + 1,
                    mediaType = 1,
                    trackIndex = targetTrack,
                    recordFrame = math.floor(absFrame)
                }})
                if result and #result > 0 then
                    print(string.format("  ✓ 成功：%s 源帧 %.0f（左裁切 %.0f）→ 轨道 %d / OK: %s source frame %.0f (left crop %.0f) -> track %d",
                        item:GetName() or "", sourceFrame, leftOffset, targetTrack,
                        item:GetName() or "", sourceFrame, leftOffset, targetTrack))
                    successCount = successCount + 1
                    table.insert(records, {
                        clip = item:GetName() or "",
                        markerKind = marker.kind, markerName = marker.name, markerColor = marker.color,
                        timelineFrame = math.floor(absFrame),
                        sourceFrame = math.floor(sourceFrame),
                        leftOffset = math.floor(leftOffset),
                        sourceTrack = sourceTrack
                    })
                else
                    print(string.format("  ✗ 失败：无法添加到轨道 %d。请确保该轨道已手动创建且未被锁定。/ Failed: cannot add to track %d. Make sure the track was created manually and is not locked.", targetTrack, targetTrack))
                end
            else
                print("  ✗ 警告：该位置下方没有视频素材 / Warning: no video clip below this position")
            end
        end
    end

    -- 4. 输出候选帧清单 JSON 到桌面
    -- 4. Write candidate-frame JSON to the Desktop
    local home = os.getenv("HOME") or ""
    local stamp = os.date("%Y%m%d_%H%M%S")
    local path = home .. "/Desktop/J-DIT_候选帧清单_" .. stamp .. ".json"
    local f = io.open(path, "w")
    if f then
        f:write('{\n  "project": "' .. jsonEscape(project:GetName()) .. '",\n')
        f:write('  "timeline": "' .. jsonEscape(timeline:GetName()) .. '",\n')
        f:write('  "generatedAt": "' .. os.date("%Y-%m-%d %H:%M:%S") .. '",\n  "frames": [\n')
        for i, r in ipairs(records) do
            f:write(string.format(
                '    {"clip": "%s", "markerKind": "%s", "markerName": "%s", "markerColor": "%s", "timelineFrame": %d, "sourceFrame": %d, "leftOffset": %d, "sourceTrack": %d}%s\n',
                jsonEscape(r.clip), r.markerKind, jsonEscape(r.markerName), jsonEscape(r.markerColor),
                r.timelineFrame, r.sourceFrame, r.leftOffset, r.sourceTrack,
                i < #records and "," or ""))
        end
        f:write("  ]\n}\n")
        f:close()
        print("✓ 候选帧清单已输出 / Candidate frame list written: " .. path)
    else
        print("⚠ 候选帧清单写入失败 / Candidate frame list write failed: " .. path)
    end

    print("\n============================================================")
    print(string.format("处理完成！成功: %d, 跳过: %d, 失败: %d / Done! OK: %d, skipped: %d, failed: %d",
        successCount, skipCount, #sortedFrames - successCount - skipCount,
        successCount, skipCount, #sortedFrames - successCount - skipCount))
    print("============================================================")
end

local status, err = pcall(main)
if not status then print("\n运行时错误 / Runtime error: " .. tostring(err)) end
