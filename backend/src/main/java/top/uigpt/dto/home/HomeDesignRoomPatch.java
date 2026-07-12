package top.uigpt.dto.home;

import com.fasterxml.jackson.databind.JsonNode;

public record HomeDesignRoomPatch(
        String name, String roomType, JsonNode polygon, JsonNode config, String specialRequirements) {}
