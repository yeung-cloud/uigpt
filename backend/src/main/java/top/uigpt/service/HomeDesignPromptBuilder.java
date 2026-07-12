package top.uigpt.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;
import top.uigpt.dto.home.HomeDesignProjectDetail;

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

    private JsonNode nullToEmpty(JsonNode node) {
        return node == null || node.isNull() ? objectMapper.createObjectNode() : node;
    }
}
