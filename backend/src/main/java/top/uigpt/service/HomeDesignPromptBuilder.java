package top.uigpt.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;
import top.uigpt.dto.home.HomeDesignProjectDetail;
import top.uigpt.entity.HomeDesignGenerationItem;

import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

@Component
@RequiredArgsConstructor
public class HomeDesignPromptBuilder {

    private final ObjectMapper objectMapper;

    public String systemPrompt() {
        return """
                You are a residential interior layout assistant. Reply with a single JSON object only.
                Allowed top-level keys: explanation, doors, windows, stairs, furniture, roomConfigPatch.
                Do not modify walls or room polygons. Do not invent rooms that are not listed.
                Do not move lockedFurniture. Keep all coordinates in the same grid units as the input.
                Never request, mention, or embed images, URLs, or base64 data.
                explanation must be a short Chinese summary of assumptions for the user to confirm.
                """;
    }

    public String buildLayoutPrompt(HomeDesignProjectDetail project, String knowledgeBlock) {
        ObjectNode payload = objectMapper.createObjectNode();
        payload.put("projectName", project.name());
        payload.set("houseInfo", nullToEmpty(project.houseInfo()));
        payload.set("globalConfig", nullToEmpty(project.globalConfig()));
        payload.put("usePublicKnowledge", project.usePublicKnowledge());

        ArrayNode floors = payload.putArray("floors");
        for (HomeDesignProjectDetail.HomeDesignFloorDto floor : project.floors()) {
            ObjectNode f = floors.addObject();
            f.put("id", floor.id());
            f.put("name", floor.name());
            f.put("sortOrder", floor.sortOrder());
            f.put("ceilingHeight", floor.ceilingHeight() == null ? null : floor.ceilingHeight().doubleValue());
            JsonNode layout = nullToEmpty(floor.layout());
            f.set("walls", layout.path("walls").isMissingNode() ? objectMapper.createArrayNode() : layout.path("walls"));
            f.set("doors", layout.path("doors").isMissingNode() ? objectMapper.createArrayNode() : layout.path("doors"));
            f.set("windows", layout.path("windows").isMissingNode() ? objectMapper.createArrayNode() : layout.path("windows"));
            f.set("stairs", layout.path("stairs").isMissingNode() ? objectMapper.createArrayNode() : layout.path("stairs"));
            ArrayNode allFurniture =
                    layout.path("furniture").isArray()
                            ? (ArrayNode) layout.path("furniture")
                            : objectMapper.createArrayNode();
            ArrayNode locked = objectMapper.createArrayNode();
            ArrayNode unlocked = objectMapper.createArrayNode();
            for (JsonNode item : allFurniture) {
                if (item.path("locked").asBoolean(false)) {
                    locked.add(item);
                } else {
                    unlocked.add(item);
                }
            }
            f.set("lockedFurniture", locked);
            f.set("unlockedFurniture", unlocked);
            f.put("gridSize", layout.path("gridSize").asDouble(0.5));
        }

        ArrayNode rooms = payload.putArray("rooms");
        for (HomeDesignProjectDetail.HomeDesignRoomDto room : project.rooms()) {
            ObjectNode r = rooms.addObject();
            r.put("id", room.id());
            r.put("floorId", room.floorId());
            r.put("name", room.name());
            r.put("roomType", room.roomType() == null ? "" : room.roomType());
            r.set("polygon", nullToEmpty(room.polygon()));
            r.set("config", nullToEmpty(room.config()));
            r.put(
                    "specialRequirements",
                    room.specialRequirements() == null ? "" : room.specialRequirements());
        }

        String knowledge =
                knowledgeBlock == null || knowledgeBlock.isBlank() ? "" : knowledgeBlock.strip();
        payload.put("knowledgeText", knowledge);

        StringBuilder sb = new StringBuilder();
        sb.append("Structured home design data (text only). ");
        sb.append("Do not modify walls or room polygons. ");
        sb.append("Respect lockedFurniture. ");
        sb.append("Return JSON with explanation and optional doors, windows, stairs, furniture, roomConfigPatch.\n\n");
        sb.append(payload);
        return sb.toString();
    }

    /**
     * 供效果图模型使用的纯文本结构约束。模型无法读取画布截图，因此必须明确给出目标楼层
     * 的格子、门窗、楼梯和房间轮廓，并把它们声明为不可改变的几何条件。
     */
    public String buildRenderPrompt(HomeDesignProjectDetail project, HomeDesignGenerationItem item) {
        ObjectNode payload = objectMapper.createObjectNode();
        payload.put("projectName", project.name() == null ? "" : project.name());
        payload.set("houseInfo", nullToEmpty(project.houseInfo()));
        payload.set("globalConfig", nullToEmpty(project.globalConfig()));

        boolean birdsEye = "BIRDS_EYE".equals(item.getItemType());
        payload.put("renderMode", birdsEye ? "BIRDS_EYE" : "ROOM");
        if (birdsEye) {
            payload.put("birdsEyeView", item.getBirdsEyeView() == null ? "DOLLHOUSE" : item.getBirdsEyeView());
            ArrayNode floors = payload.putArray("exactFloors");
            for (HomeDesignProjectDetail.HomeDesignFloorDto floor : project.floors()) {
                floors.add(floorRenderData(floor, project.rooms()));
            }
        } else {
            HomeDesignProjectDetail.HomeDesignRoomDto targetRoom =
                    project.rooms().stream()
                            .filter(room -> room.id().equals(item.getRoomId()))
                            .findFirst()
                            .orElse(null);
            if (targetRoom == null) {
                payload.put("targetRoomMissing", true);
            } else {
                ObjectNode target = payload.putObject("targetRoom");
                target.put("id", targetRoom.id());
                target.put("floorId", targetRoom.floorId());
                target.put("name", targetRoom.name() == null ? "" : targetRoom.name());
                target.put("roomType", targetRoom.roomType() == null ? "" : targetRoom.roomType());
                target.set("polygon", nullToEmpty(targetRoom.polygon()));
                target.set("config", nullToEmpty(targetRoom.config()));
                target.put("specialRequirements", targetRoom.specialRequirements() == null ? "" : targetRoom.specialRequirements());
                project.floors().stream()
                        .filter(floor -> floor.id().equals(targetRoom.floorId()))
                        .findFirst()
                        .ifPresent(floor -> payload.set("exactFloor", floorRenderData(floor, project.rooms())));
            }
        }

        return """
                Generate one photorealistic residential interior render from the structured data below. This is an architectural-fidelity task, not free-form decoration.
                FLOOR PLAN IS A HARD GEOMETRY CONSTRAINT and the source of truth: gridBlueprint is a coordinate map (x grows right, y grows down); each symbol is exactly one listed room. Match its topology, adjacency, outline, openings and roomCount exactly.
                Do not add, remove, move, merge, split, or reinterpret any room, wall, opening, window, stair, or fixed furniture. Do not resize or relabel them either. A '.' cell is empty and must never become a room.
                Render exactly the rooms listed in each floor's rooms array; never infer a kitchen, corridor, balcony, storage room or any other space that is absent.
                Every listed room's specialRequirements and config are mandatory instructions for that room only. Apply all non-empty requirements visibly, do not transfer them to another room, and do not let style references override them.
                For a room render, show only targetRoom while preserving its relationship to exactFloor. For a birds-eye render, show every exactFloor in the requested view with no missing or extra rooms.

                """ + payload;
    }

    private ObjectNode floorRenderData(
            HomeDesignProjectDetail.HomeDesignFloorDto floor,
            List<HomeDesignProjectDetail.HomeDesignRoomDto> allRooms) {
        ObjectNode out = objectMapper.createObjectNode();
        out.put("id", floor.id());
        out.put("name", floor.name() == null ? "" : floor.name());
        out.put("sortOrder", floor.sortOrder());
        out.put("ceilingHeight", floor.ceilingHeight() == null ? null : floor.ceilingHeight().doubleValue());
        List<HomeDesignProjectDetail.HomeDesignRoomDto> paintedRooms = paintedRooms(floor, allRooms);
        out.set("layout", layoutWithoutCells(floor.layout()));
        out.put("roomCount", paintedRooms.size());
        out.put("gridBlueprint", gridBlueprint(floor.layout(), floor.id(), paintedRooms));
        out.put(
                "gridBlueprintRule",
                "Each boundary between different room symbols, or between a symbol and '.', is a wall unless a listed door opens it. All cells not present are not rooms and must stay empty.");
        out.put(
                "roomRequirementsRule",
                "Only rooms with painted grid cells are listed. Every non-empty specialRequirements and every config field is mandatory for its own room.");
        ArrayNode rooms = out.putArray("rooms");
        for (HomeDesignProjectDetail.HomeDesignRoomDto room : paintedRooms) {
            ObjectNode node = rooms.addObject();
            node.put("id", room.id());
            node.put("floorId", room.floorId());
            node.put("name", room.name() == null ? "" : room.name());
            node.put("roomType", room.roomType() == null ? "" : room.roomType());
            node.set("polygon", nullToEmpty(room.polygon()));
            node.set("config", nullToEmpty(room.config()));
            node.put("specialRequirements", room.specialRequirements() == null ? "" : room.specialRequirements());
        }
        return out;
    }

    private List<HomeDesignProjectDetail.HomeDesignRoomDto> paintedRooms(
            HomeDesignProjectDetail.HomeDesignFloorDto floor,
            List<HomeDesignProjectDetail.HomeDesignRoomDto> allRooms) {
        Set<Long> paintedRoomIds = paintedRoomIds(floor.layout());
        return allRooms.stream()
                .filter(room -> floor.id().equals(room.floorId()))
                .filter(room -> paintedRoomIds.contains(room.id()))
                .toList();
    }

    private Set<Long> paintedRoomIds(JsonNode layout) {
        Set<Long> ids = new HashSet<>();
        if (layout == null || !layout.path("cells").isArray()) {
            return ids;
        }
        for (JsonNode cell : layout.path("cells")) {
            if (cell.path("roomId").canConvertToLong()) {
                ids.add(cell.path("roomId").asLong());
            }
        }
        return ids;
    }

    private JsonNode layoutWithoutCells(JsonNode layout) {
        if (layout == null || !layout.isObject()) {
            return nullToEmpty(layout);
        }
        ObjectNode compact = ((ObjectNode) layout).deepCopy();
        compact.remove("cells");
        return compact;
    }

    private String gridBlueprint(
            JsonNode layout, Long floorId, List<HomeDesignProjectDetail.HomeDesignRoomDto> allRooms) {
        JsonNode cells = layout == null ? null : layout.path("cells");
        if (cells == null || !cells.isArray() || cells.isEmpty() || allRooms.isEmpty()) {
            return "Grid blueprint (x→right, y→down): no painted room cells.";
        }
        Map<Long, Character> symbols = new HashMap<>();
        StringBuilder legend = new StringBuilder();
        int symbolIndex = 0;
        for (HomeDesignProjectDetail.HomeDesignRoomDto room : allRooms) {
            if (!floorId.equals(room.floorId())) {
                continue;
            }
            char symbol = symbolFor(symbolIndex++);
            symbols.put(room.id(), symbol);
            legend.append(symbol)
                    .append('=')
                    .append(room.name() == null ? "room" : room.name())
                    .append("(id=")
                    .append(room.id())
                    .append("); ");
        }
        Map<String, Character> painted = new HashMap<>();
        int minX = Integer.MAX_VALUE;
        int maxX = Integer.MIN_VALUE;
        int minY = Integer.MAX_VALUE;
        int maxY = Integer.MIN_VALUE;
        for (JsonNode cell : cells) {
            int x = cell.path("x").asInt();
            int y = cell.path("y").asInt();
            long roomId = cell.path("roomId").asLong(Long.MIN_VALUE);
            Character symbol = symbols.get(roomId);
            if (symbol == null) {
                continue;
            }
            painted.put(x + "," + y, symbol);
            minX = Math.min(minX, x);
            maxX = Math.max(maxX, x);
            minY = Math.min(minY, y);
            maxY = Math.max(maxY, y);
        }
        if (painted.isEmpty()) {
            return "Grid blueprint (x→right, y→down): no painted room cells.";
        }
        StringBuilder blueprint = new StringBuilder("Grid blueprint (x→right, y→down; .=not a room). ");
        blueprint.append("Legend: ").append(legend).append('\n');
        for (int y = minY; y <= maxY; y++) {
            blueprint.append("y=").append(y).append(' ');
            for (int x = minX; x <= maxX; x++) {
                blueprint.append(painted.getOrDefault(x + "," + y, '.'));
            }
            blueprint.append('\n');
        }
        return blueprint.toString();
    }

    private static char symbolFor(int index) {
        String symbols = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";
        return index < symbols.length() ? symbols.charAt(index) : '?';
    }

    private JsonNode nullToEmpty(JsonNode node) {
        return node == null || node.isNull() ? objectMapper.createObjectNode() : node;
    }
}
